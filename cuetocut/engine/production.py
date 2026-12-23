import hashlib
import json
import logging
import math
import os
import shutil
import tempfile
import time
from functools import partial
from pathlib import Path

from .. import config
from . import brief as requirements
from . import art_direction, remotion, scene_route, spatial, storytelling, web_scene
from . import action, audible, caption_focus, claims, cutout, editorial, footage, measured_diagram, opening, paint, piston, preservation, research, retouch, schematic, sequence, surface, voice_review
from .captions import CaptionTimingError
from .cut import assemble, check_story_timing, narration_order_options, opening_duration
from .framing import (
    detail_positions,
    motion_positions,
    portrait_reference,
    remove_printed_border,
)
from .media import MATERIAL_STYLES, Graphics, digest, extract_frame, frame_fingerprint, probe, reference_frame
from .metrics import measure
from .providers import INT, STRING, generate, obj
from .quality import (
    DrawingRetake,
    MotionRetake,
    QualityFailure,
    RetryProgress,
    check_edited_motion,
    isolated_motion_retake,
    keep_review_copy,
    keep_review_frame,
    package,
    rejected_cut_key,
    retain_visual_findings,
    retry_stop_reason,
    review_sheet,
    scene_grid,
    technical,
)
from .sound import SHORE_CREDIT, music_credits
from .voice import CLOUD_VOICE_CREDIT, TURKISH_VOICES, turkish_narrator, windows_english_voice


class AssemblyRetake(MotionRetake):
    """A disputed take on an already screened multi-camera mechanical assembly."""

    def __init__(self, scene, findings, model):
        super().__init__(scene, findings)
        self.target = {"model": model, "scenes": [scene]}


class RequestedFootageMissing(QualityFailure):
    def __init__(self, scene, query):
        self.scene = scene
        self.query = query
        super().__init__(f"{scene}. sahne için istenen gerçek görüntü bulunamadı. "
                         f"Denenen arama: {query}. Aynı konuyu farklı bir arşiv terimiyle ara.")


def choose_photo(provider, shot, candidates):
    if rules := shot.get("original_constraints"):
        candidates = [item for item in candidates if requirements.fits_source(item, rules)]
    if not candidates:
        raise QualityFailure("Konuyla eşleşen açık lisanslı kaynak bulunamadı.")
    prompt = (
        "Find clearly identified reuse-eligible documentary footage or a photograph. Prefer actual video where equally accurate. Match the precise model, part "
        "and visible subject, not merely a vehicle containing the part. Choose a zero-based index or -1 if evidence "
        "is insufficient. Return reason. Shot and candidates: "
        + json.dumps([shot, candidates], ensure_ascii=False)
    )
    choice = generate(provider, prompt, obj(index=INT, reason=STRING))
    index = choice["index"]
    if type(index) is not int or not 0 <= index < len(candidates):
        raise QualityFailure(
            "Teknik sahne için tam eşleşen, lisanslı gerçek görsel bulunamadı. Doğrulanmış bir genel mekanizma anlatımı kur."
        )
    return candidates[index]


def documentary_media(provider, shot, cache, linked=(), history=None):
    history = history or {}
    failures = []
    limited = None
    excluded = set(history.get("recent", ()))
    for catalog in (None, research.commons_candidates, research.museum_candidates):
        if catalog is None and not linked:
            continue
        try:
            options = linked if catalog is None else catalog(shot["query"])
            for _ in range(3):
                candidates = [item for item in options if item["source"] not in excluded]
                candidate = choose_photo(provider, shot, candidates)
                try:
                    return research.checked_download(research.dated_catalog_license(candidate), cache, history)
                except research.RepeatedMedia as error:
                    excluded.add(candidate["source"])
                    failures.append(str(error))
        except OSError as error:
            limited = error
        except QualityFailure as error:
            failures.append(str(error))
    if limited:
        if isinstance(limited, research.SourceCooldown):
            raise limited
        raise RuntimeError("Aranan gerçek görüntüye erişilemedi. " + str(limited))
    raise QualityFailure(" ".join(dict.fromkeys(failures)))


def note_scenes(notes, previous):
    result = []
    spans = previous["scenes"]
    numbers = {scene["number"] for scene in spans}
    for note in notes:
        note = note.copy()
        if note.get("scene") in numbers:
            note["scenes"] = [note["scene"]]
            result.append(note)
            continue
        note["scenes"] = [
            s["number"]
            for s in spans
            if note["start"] < s["end"]
            and (note["end"] > s["start"] or note["start"] == note["end"] == s["start"])
        ]
        if not note["scenes"]:
            note["scenes"] = [spans[-1]["number"]]
        result.append(note)
    return result


def revision_source(folder, scene):
    name = scene.get("source_file")
    if isinstance(name, str) and name:
        try:
            source = (folder / name).resolve(strict=True)
            if source.parent == folder.resolve() and source.is_file():
                if "source_sha256" not in scene or digest(source) == scene["source_sha256"]:
                    return source
        except (OSError, RuntimeError):
            pass
    raise ValueError(f"{scene['number']}. sahnenin kaynak dosyası bulunamadı veya değişmiş. "
                     "Revizyona devam etmek için önceki sürümün özgün sahne dosyasını geri yükle.")


def checked_drawing(job, gfx, number, shot, path, portrait=None, next_shot=None, continuity_frame=None):
    illustrated = gfx.project["genre"] == "fiction"
    inspect = partial(
        action.inspect_starting_frame,
        job["provider"],
        shot=shot,
        cache=gfx.cache,
        brief=gfx.project.get("brief", ""),
        style_card=gfx.style_card if illustrated else None,
        expected_medium=gfx.style if gfx.project.get("device_draft") else None,
        portrait=portrait,
        story_beat=illustrated and job.get("kind") == "produce",
        next_shot=next_shot,
        continuity_frame=continuity_frame,
    )

    def check(image, previous_medium=None):
        result = inspect(image, previous_medium=previous_medium)
        if illustrated and result["state"] == "contradicted":
            trimmed = remove_printed_border(image, result.get("artwork_bounds"), gfx.cache)
            if trimmed:
                return trimmed, inspect(trimmed, previous_medium=previous_medium)
        return image, result

    path, first = check(path)
    if illustrated and first["state"] == "contradicted":
        edit = action.drawing_edit(job["provider"], path, shot, first["detail"], gfx.cache, portrait=portrait,
                                   continuity_frame=continuity_frame)
        if edit:
            path, first = check(gfx.repair_drawing(number, path, edit, portrait=portrait, continuity_frame=continuity_frame))
    if first["state"] != "contradicted" and first.get("medium") == "mismatch":
        finding = first["medium_detail"]
        composition = path if first["state"] == "compatible" else None
        instruction = ""
        if gfx.story["style"] in MATERIAL_STYLES:
            instruction = action.drawing_edit(job["provider"], path, shot, finding, gfx.cache,
                                              portrait=portrait, style_card=gfx.style_card)
        repaired = gfx.repaint(number, path, shot, portrait=portrait, instruction=instruction)
        path, first = check(repaired, previous_medium=(path, finding))
        if (job.get("kind") == "produce" and gfx.story["style"] == "gouache" and composition
                and (first["state"] == "contradicted" or first.get("medium") == "mismatch")):
            painting = paint.gouache(composition, gfx.cache)
            if painting:
                painting, review = check(painting, previous_medium=(composition, finding))
                if review["state"] == "compatible" and review.get("medium") == "compatible":
                    return painting
    if first["state"] == "contradicted" or first.get("medium") == "mismatch":
        rejected = gfx.cache / (job["id"] + "-rejected.jpg")
        extract_frame(path, rejected, width=480)
        detail = first["detail"] if first["state"] == "contradicted" else first["medium_detail"]
        issue = {"scene": number, "category": "visual", "severity": "blocking", "redraw": True, "detail": detail}
        keep_review_frame(rejected, gfx.cache / (job["id"] + "-review-frame.json"), issue)
        if (illustrated and job.get("kind") == "produce" and not shot.get("drawing_take")
                and not shot.get("asset_number") and not shot.get("cutout")):
            raise DrawingRetake(number, json.dumps([issue], ensure_ascii=False))
        raise QualityFailure(json.dumps([issue], ensure_ascii=False))
    return path


def checked_layers(job, gfx, shot, take, next_shot=None, continuity_frame=None):
    if not take:
        return None
    frame = reference_frame({"path": take[0], "video": True}, "start", gfx.cache)
    review = action.inspect_starting_frame(job["provider"], frame, shot, gfx.cache,
                                           brief=gfx.project.get("brief", ""), style_card=gfx.style_card,
                                           expected_medium=gfx.style if gfx.project.get("device_draft") else None,
                                           story_beat=job.get("kind") == "produce" and gfx.project.get("genre") == "fiction",
                                           next_shot=next_shot, continuity_frame=continuity_frame)
    if review["state"] == "contradicted" or review.get("medium") == "mismatch":
        return None
    return take


def remembered_drawing(job, gfx, number, shot, original, portrait, next_shot, continuity_frame=None):
    """Recheck a previously repaired opening against the new following shot before redrawing it."""
    if not next_shot or not original.is_file() or job.get("kind") != "produce" or gfx.project["genre"] != "fiction":
        return checked_drawing(job, gfx, number, shot, original, portrait, next_shot, continuity_frame)
    key = hashlib.sha256(json.dumps([job["id"], number, job["provider"], digest(original), shot,
                                     digest(portrait) if portrait else None], sort_keys=True).encode()).hexdigest()
    receipt = gfx.cache / ("accepted-drawing-" + key + ".json")
    if receipt.is_file():
        saved = json.loads(receipt.read_bytes())
        candidate = (gfx.cache / saved["file"]).resolve()
        if candidate.is_relative_to(gfx.cache.resolve()) and candidate.is_file() and digest(candidate) == saved["sha256"]:
            review = action.inspect_starting_frame(job["provider"], candidate, shot, gfx.cache,
                                                   brief=gfx.project.get("brief", ""), style_card=gfx.style_card,
                                                   expected_medium=gfx.style if gfx.project.get("device_draft") else None,
                                                   portrait=portrait, story_beat=True, next_shot=next_shot,
                                                   continuity_frame=continuity_frame)
            if review["state"] == "compatible" and review.get("medium", "compatible") == "compatible":
                return candidate
    approved = checked_drawing(job, gfx, number, shot, original, portrait, next_shot, continuity_frame)
    if approved != original and approved.resolve().is_relative_to(gfx.cache.resolve()):
        with tempfile.TemporaryDirectory(dir=gfx.cache) as temp:
            staged = Path(temp) / "drawing.json"
            staged.write_text(json.dumps({"file":str(approved.resolve().relative_to(gfx.cache.resolve())),
                                         "sha256":digest(approved)}), encoding="utf-8")
            staged.replace(receipt)
    return approved


def checked_water_impact(job, gfx, number, shot, drawing, portrait, next_shot, continuity_frame=None):
    def prepare(image, instruction):
        repaired = gfx.repair_drawing(number, image, instruction, portrait=portrait, continuity_frame=continuity_frame)
        try:
            return checked_drawing(job, gfx, number, shot, repaired, portrait, next_shot, continuity_frame)
        except QualityFailure:
            # This optional water surface failed the drawing check. The original drawing already passed.
            return None

    take = surface.drop_take(job["provider"], drawing, shot, gfx.cache, prepare)
    if take:
        clip, image = take
        review = action.inspect_action(job["provider"], clip, shot.get("action_cue", "").strip(),
                                       shot["narration"], gfx.cache, motion=shot["motion"],
                                       check_artifacts=True, opening=(image, shot["visual"]),
                                       story_brief=gfx.project.get("brief", ""))
        if review["state"] == "visible":
            return clip, review
    return None


def visual_progress(media, count):
    if not media:
        return ""
    reused = [str(i) for i, source in enumerate(media, 1) if source.get("reused_source")]
    label = f" · Görüntüsü hazır {len(media)}/{count}"
    if reused:
        label += " · Korunan sahneler " + ", ".join(reused)
    return label


def restage_target(cache, score, findings):
    """A retake can also survive a restart or a subsequent continuity note on that shot."""
    from .render import FPS
    try:
        issues = json.loads(findings)
        if not isinstance(issues,list) or len(issues) != 1 or not isinstance(issues[0],dict):
            return None
        category = issues[0].get("category")
        if (category not in ("accuracy", "continuity")
                and not (category=="visual" and issues[0].get("retake_motion") is True)):
            return None
        number = issues[0]["scene"]
        if type(number) is not int or not 1 <= number <= len(score):
            return None
        path = cache/"direction.json"
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            return None
        previous = json.loads(path.read_bytes())
        if previous["edition"] != storytelling.EDITION or previous["fps"] != FPS:
            return None
        # A changed incoming pose must flow into a continuous take, but hints about
        # the next angle and listener notes alone don't change the current action.
        ignore = {"next_opening","effect","story_stage","turn","program_beats","program_index"}
        def identity(beat):
            return {k:v for k,v in beat.items() if k not in ignore and (k!="incoming" or beat["join"]=="continue")}
        for index,(old,new) in enumerate(zip(previous["shots"],score,strict=True),1):
            if (old["scene"] != index or new["scene"] != index
                    or old["narration"] != new["narration"] or old.get("look") != new.get("look")
                    or old["references"] != new["references"] or old.get("frames") != new.get("frames")
                    or (index != number and identity(old) != identity(new))):
                return None
        return number
    except (AttributeError,KeyError,OSError,ValueError,TypeError):
        return None


def inspected_program(cache, provider, beat):
    """Reuse only an unambiguous, independently inspected take for an unchanged shot."""
    from .code_scene import source_text
    if beat.get("program_kind") not in ("webgl","three_code") or not beat.get("frames") or not beat.get("action_cue"):
        return None
    matches = []
    for path in sorted((cache/"graphics").glob(beat["program_kind"]+"-*.mp4"))[:48]:
        record = path.with_suffix(".json")
        if path.is_symlink() or record.is_symlink() or not record.is_file() or record.stat().st_size>100000:
            continue
        try:
            check = action.inspect_action(provider,path,beat["action_cue"],beat["narration"],cache,
                    motion=beat["motion"],check_artifacts=True,procedural=True,cached_only=True)
            if not check or check.get("state") != "visible":
                continue
            source_text(json.loads(record.read_bytes()))
            video = next(s for s in probe(path)["streams"] if s["codec_type"]=="video")
            if int(video.get("nb_frames",0)) == beat["frames"]:
                matches.append(path)
        except (KeyError,ValueError,OSError,TypeError,StopIteration):
            continue
    return matches[0] if len(matches) == 1 else None


def make_media(job, project_info, story, base, cache, assets, previous, visual_notes=(), sources=(), *, notify, evidence=(), findings=""):
    send = notify
    existing_only = project_info.get("existing_only", False)
    gfx = None if existing_only else Graphics(cache, project_info, story, job["id"])
    visuals = [a for a in assets if a["kind"] in ("image", "video")]
    refs = [a for a in assets if a["kind"] == "reference"]
    from . import studio
    if not previous and job.get("kind") == "produce" and findings:
        try:
            issues = json.loads(findings)
        except (TypeError, ValueError):
            issues = None
        if (isinstance(issues,list) and len(issues)==1 and isinstance(issues[0],dict)
                and issues[0].get("retake_motion") and issues[0].get("category")=="visual"):
            project_info = dict(project_info, isolated_retake=True)
    score = studio.plan(project_info, story, reuse=bool(previous))
    settled_index = art_direction.opening_end(score)
    routes = [beat["route"] for beat in score]
    single = None
    if (not previous and not assets and job.get("kind") == "produce" and project_info.get("auto_direct")
            and project_info.get("direct_story") and project_info.get("genre")=="factual" and findings):
        single = restage_target(cache,score,findings)
    if project_info.get("device_draft"):
        studio.record_score(cache, score)
    group, take_indices = studio.constructed_group(score)
    animated = set() if existing_only else scene_route.moving(story, routes, project_info["motion"], visuals)
    if any(route in ("constructed", "web", "three") and (i not in animated or not story["shots"][i].get("motion_value")
                                              or story["shots"][i]["kind"] != "diagram")
           for i, route in enumerate(routes)):
        raise ValueError("Özel 3B çekimler ve web animasyonları hareketli olmalı.")
    if group:
        from . import director
        if existing_only or previous or assets or job["provider"] != "codex":
            raise ValueError("İstenen 3B çekimin her sahnesi hareketli ve kaynağa dayalı olmalı.")
        try:
            graph, model_id = studio.build(cache, project_info, group, sources, notify, findings=findings)
        except director.DirectorTimeout as exc:
            raise RuntimeError("3B tasarım zaman aşımına uğradı. Ses ve metin korundu.") from exc
    diagrams = {}
    if not existing_only and project_info["genre"] == "factual":
        for i, shot in enumerate(story["shots"]):
            if routes[i] == "measured":
                diagrams[i] = measured_diagram.plan(shot, evidence, project_info["language"], i+1, i in animated)
    media = []
    def notify(stage, progress):
        send(stage + visual_progress(media, len(story["shots"])), progress)

    credits = []
    prior_folder = base / "versions" / project_info["current_version"] if previous else None
    cast = cutout.CutoutAssets(previous, prior_folder, job["provider"])
    art = {}
    for i, s in enumerate(story["shots"]):
        next_shot = story["shots"][i + 1] if i + 1 < len(story["shots"]) else None
        notify(f"Sahne {i + 1} · Görüntü", 25 + int(28 * i / len(story["shots"])))
        prior = None
        diagram_kind = None
        camera = None
        old_file = None
        retouched = None
        portrait = None
        continuity_frame = None
        reference_input = None
        changed_reference = None
        layers = {}
        excerpt = None
        locked = preservation.includes(project_info.get("revision_locks", {}), i + 1, "visual")
        if locked:
            prior = revision_source(prior_folder, previous["scenes"][i])
        if (not locked and visual_notes and previous and project_info["genre"] == "fiction"
                and s["kind"] == "illustration" and not s.get("asset_number")):
            old_scene = previous["scenes"][i]
            old_shot = previous["story"]["shots"][i]
            request = retouch.requested_background(visual_notes, old_scene)
            src = old_scene.get("source_file")
            if (not existing_only and request and old_scene["animated"] and src and old_shot["kind"] == "illustration"
                    and not old_shot.get("asset_number") and not old_shot.get("cutout")):
                old_file = revision_source(prior_folder, old_scene)
                notify(f"Sahne {i + 1} · Görüntüde yorumlanan alan", 28 + int(24 * i / len(story["shots"])))
                retouched = retouch.background_take(job["provider"], gfx, old_file, request, old_shot,
                                                    prior_folder / "video.mp4", old_scene)
        if not locked and previous and all(
            previous["story"]["shots"][i].get(key) == s.get(key)
            for key in (
                "visual",
                "motion",
                "motion_value",
                "motion_take",
                "drawing_take",
                "piston_view",
                "spatial_view",
                "render_method",
                "orbit_take",
                "program_kind",
                "cutout",
                "asset_number",
                "kind",
                "query",
                "subject_view",
                "original_constraints",
                "show_character",
                "reference_shot",
                "reference_moment",
            )
        ):
            prior_scene = previous["scenes"][i]
            if prior_scene.get("source_file"):
                prior = old_file or revision_source(prior_folder, prior_scene)
        reference_number = s.get("reference_shot")
        if (not locked and prior and not retouched and reference_number and s["kind"] == "illustration"
                and not s.get("asset_number") and not s.get("cutout") and not s.get("piston_view")):
            referenced = media[reference_number - 1]
            if not referenced["reused_source"]:
                moment = s.get("reference_moment")
                reference_input = reference_frame(referenced, moment, cache)
                before = previous["scenes"][reference_number - 1]
                unchanged = False
                try:
                    if before.get("source_file"):
                        old_path = revision_source(prior_folder, before)
                        old_frame = reference_frame({"path": old_path, "video": before.get("animated", False)}, moment, cache)
                        unchanged = (digest(old_frame) == digest(reference_input)
                                     or frame_fingerprint(old_frame) == frame_fingerprint(reference_input))
                except (OSError, RuntimeError, ValueError):
                    pass
                if not unchanged:
                    prior = None
                    changed_reference = reference_number
                    notify(f"Sahne {i + 1} · Bağlı görsel güncelleniyor", 25 + int(28 * i / len(story["shots"])))
        if not locked and prior and previous["scenes"][i].get("diagram_kind") and (
                s["narration"] != previous["story"]["shots"][i]["narration"]):
            prior = None
        if existing_only and not prior and (previous or not visuals or not s.get("asset_number")):
            raise RuntimeError(f"{i + 1}. sahnenin kaynak dosyası gerekli. Yeni görüntü oluşturulmadı.")
        if retouched:
            path = retouched
            source_method = "retouched"
            prior = None
            for key in ("offset_x", "offset_y", "match_subject", "transition", "action_cue", "motion_value"):
                if key in old_shot:
                    s[key] = old_shot[key]
                else:
                    s.pop(key, None)
            s.pop("cutout", None)
            credits.extend(c for c in previous.get("credits", []) if c.get("scene") == i + 1)
        elif prior:
            path = prior
            source_method = previous["scenes"][i].get("source_method", "previous")
            diagram_kind = previous["scenes"][i].get("diagram_kind")
            camera = previous["scenes"][i].get("camera")
            layers = cast.previous[i]
            excerpt = previous["scenes"][i].get("excerpt")
            credits.extend(c for c in previous.get("credits", []) if c.get("scene") == i + 1)
        elif routes[i] == "previous":
            raise ValueError(f"{i+1}. sahnenin onaylı kaynak görüntüsü gerekli.")
        elif routes[i] == "upload":
            a = visuals[s["asset_number"] - 1]
            path = base / a["relpath"]
            source_method = "upload"
            if existing_only and a["kind"] == "video":
                appearances = [n for n, item in enumerate(story["shots"]) if item["asset_number"] == s["asset_number"]]
                if len(appearances) > 1:
                    path, excerpt = footage.upload_section(path, a["fingerprint"], cache, appearances.index(i),
                                                           len(appearances), project_info.get("target_seconds", 30),
                                                           len(story["shots"]))
            credits.append({"title": a["filename"], "source": "Kullanıcı yüklemesi", "scene": i + 1})
        elif routes[i] == "catalog":
            if not s.get("query", "").strip():
                raise RequestedFootageMissing(i + 1, s.get("visual", ""))
            notify(f"Sahne {i + 1} · İzinli gerçek görüntü aranıyor", 25 + int(28 * i / len(story["shots"])))
            source_method = "catalog"
            progress = 25 + int(28 * i / len(story["shots"]))
            try:
                path, credit = research.retry_within_deadline(
                    partial(documentary_media, job["provider"], s, cache, project_info.get("linked_assets", []),
                            project_info.get("media_history")),
                    job.get("started", 0) + config.JOB_LIMIT - job.get("elapsed", 0),
                    lambda message, progress=progress: notify(message, progress),
                )
            except QualityFailure as error:
                requested = project_info.get('footage_search', {}).get('requested_scenes', [])
                if 0 in requested or i + 1 in requested or s.get("original_constraints"):
                    raise RequestedFootageMissing(i + 1, s['query']) from error
                raise
            if credit.get("media_type") == "video":
                prior_ranges = [m["excerpt"] for m in media if m.get("excerpt")]
                try:
                    path, excerpt = footage.choose_excerpt(job["provider"], path, s, cache, prior_ranges)
                except footage.ExcerptMismatch as exc:
                    issue = {"scene": i + 1, "category": "visual", "severity": "blocking", "detail": str(exc)}
                    raise QualityFailure(json.dumps([issue], ensure_ascii=False)) from exc
                if excerpt:
                    credit = {**credit, "footage_range": excerpt, "excerpt_sha256": digest(path)}
                    if job["kind"] == "produce":
                        # The excerpt editor already inspected the full source and chose a vertical crop.
                        s.update(offset_x=0, offset_y=0, match_subject=False)
            credits.append({**credit, "scene": i + 1})
        elif routes[i] in ("web", "three"):
            source_method = routes[i]
            label = {"three_code":"Özgün Three.js kodu", "webgl":"Özgün WebGL çizimi"}.get(
                s.get("program_kind"), "Three.js ile 3B çekim" if source_method == "three" else "Özel web animasyonu")
            notify(f"Sahne {i + 1} · {label}", 32 + int(24*i/len(story["shots"])))
            try:
                stable = (single and i+1 != single
                          and all(b["scene"] != single for b in score[i].get("program_beats", ()))
                          and not (i == single and score[i].get("join") == "continue")
                          and not (single <= settled_index+1 and score[i].get("closing")))
                prior_take = inspected_program(cache, job["provider"],score[i]) if stable else None
                take_info = project_info
                if (single == i+1 and project_info.get("isolated_retake") and score[i].get("drawing_review")):
                    rejected = inspected_program(cache,job["provider"],score[i])
                    if rejected:
                        frame = reference_frame({"path":rejected,"video":True},"end",cache)
                        take_info = dict(project_info,retake_evidence=frame)
                intro = media[0] if media and story.get("narrative") else None
                if (intro and 0 < settled_index < len(media) and
                        art_direction.can_reference(media[settled_index])):
                    intro = dict(intro, settled=media[settled_index])
                path = prior_take or web_scene.take(job["provider"], take_info, score[i], sources, cache, notify,
                                      previous=media[-1] if media else None,
                                      opening=intro)
            except ValueError as error:
                if job["kind"] != "produce" or s.get("motion_take"):
                    raise
                raise MotionRetake(i+1, str(error)) from error
            if path.name.startswith("orbit-"):
                from . import planetarium
                credits.extend(dict(row, scene=i+1) for row in planetarium.credits())
        elif routes[i] == "constructed":
            source_method = "blender"
            take_index = take_indices[i]
            camera = {"action":"constructed","scene_id":model_id,"index":take_index,"view":graph["takes"][take_index]["camera"]}
            notify(f"Sahne {i + 1} · Blender ile özgün 3B çekim", 32 + int(24*i/len(story["shots"])))
            if "assembly" in graph:
                from . import workshop
                camera["assembly"] = graph["assembly"]["takes"][take_index]["view"]
                path = workshop.render(cache, graph["assembly"], take_index, score[i].get("frames"))
            else:
                path = spatial.render(cache, {"action":"constructed","graph":graph,"index":take_index},
                                      frames=score[i].get("frames"))
        elif routes[i] == "mechanism":
            camera = spatial.direct(project_info, story, s, i) if i in animated else None
            if camera:
                source_method = "blender"
                notify(f"Sahne {i + 1} · Blender ile 3B çekim", 32 + int(24 * i / len(story["shots"])))
                path = spatial.render(cache, camera)
            elif s.get("spatial_view"):
                raise QualityFailure("3B çekim için Blender, doğrulanmış kaynak ve hareketli sahne gerekli.")
            else:
                source_method = "library" if s["piston_view"] in ("v_model", *piston.CAD_VIEWS) else "diagram"
                notify(f"Sahne {i + 1} · Motor kesiti", 32 + int(24 * i / len(story["shots"])))
                path = piston.render(cache, s["piston_view"], project_info["language"], i in animated)
                if s["piston_view"] in piston.CAD_VIEWS:
                    credits.extend({**credit, "scene": i + 1} for credit in piston.CAD_CREDITS)
        else:
            source_method = "illustration"
            ref = base / refs[0]["relpath"] if refs and s.get("show_character", True) else None
            if reference_number:
                ref = reference_input or reference_frame(media[reference_number - 1], s.get("reference_moment"), cache)
                if s.get("reference_moment") == "portrait":
                    portrait = portrait_reference(job["provider"], ref, s, cache)
                    ref = portrait
                elif project_info["genre"] == "fiction" and (job["kind"] == "produce" or changed_reference):
                    continuity_frame = ref
            take = None
            if routes[i] == "layers" and i in animated:
                notify(f"Sahne {i + 1} · Katman animasyonu", 32 + int(24 * i / len(story["shots"])))
                take = checked_layers(job, gfx, s, cast.film(gfx, i, s["cutout"], ref), next_shot, continuity_frame)
            if take:
                path, layers = take
            else:
                path = None
                if routes[i] in ("measured", "schematic"):
                    notify(f"Sahne {i + 1} · Teknik çizim", 32 + int(24 * i / len(story["shots"])))
                    measured = diagrams.get(i)
                    if measured:
                        diagram_kind, design = measured
                        colors = score[i].get("look", {}).get("colors")
                        path = schematic.measured_take(design, cache, i in animated,
                                                       **({"colors": colors} if colors else {}))
                    else:
                        direction = score[i]
                        if s.get("drawing_review"):
                            direction = dict(direction,review=s["drawing_review"])
                        path = schematic.take(job["provider"], project_info["brief"], s, sources,
                                              project_info["language"], cache, i in animated,
                                              direction=direction,art=art)
                    if path:
                        source_method = "schematic"
                        first = reference_frame({"path": path, "video": i in animated}, "start", cache)
                        try:
                            checked_drawing(job, gfx, i + 1, s, first)
                        except QualityFailure as exc:
                            if not measured and job["kind"]=="produce" and not s.get("drawing_take"):
                                raise DrawingRetake(i+1,str(exc)) from exc
                            raise
                if not path and routes[i] in ("measured", "schematic"):
                    detail = ("Bu görüntü çizime aktarılamadı. Aynı bilgiyi tek ve belirgin bir hareketle göster."
                              if s.get("references") and routes[i]=="schematic" else
                              "Çizim için doğrulanmış kaynak veya ölçü eksik. Kaynaklı bir çizim ya da gerçek görüntü seç.")
                    raise QualityFailure(json.dumps([dict(scene=i + 1, category="visual", severity="blocking",detail=detail)],
                        ensure_ascii=False))
                if not path:
                    path = gfx.draw(i + 1, dict(s, camera_plan=score[i]["camera_plan"])
                                    if score[i].get("camera_plan") else s, ref)
        is_video = path.suffix.lower() in {".mov", ".mp4", ".webm", ".mkv", ".ogv"}
        generated_motion = (i in animated and not is_video and not prior and
                            routes[i] in ("illustration", "upload", "layers") and not project_info.get("sources_only"))
        drawn_still = not existing_only and project_info["genre"] == "fiction" and s["kind"] == "illustration" and not is_video and not prior
        if (generated_motion or drawn_still) and not s.get("asset_number"):
            notify(f"Sahne {i + 1} · İlk kare kontrolü", 30 + int(24 * i / len(story["shots"])))
            path = remembered_drawing(job, gfx, i + 1, s, path, portrait, next_shot, continuity_frame)
            if generated_motion and s.get("cutout"):
                identity = s["cutout"].get("appearance") or story["subject"]
                sprite = cutout.isolate_reference(job["provider"], path, identity, cache / "layers")
                take = checked_layers(job, gfx, s, cast.film(gfx, i, s["cutout"], path, subject=sprite, opening=path),
                                      next_shot, continuity_frame)
                if take:
                    path, layers = take
                    is_video, generated_motion = True, False
        opening = (path, s["visual"]) if generated_motion else None
        water_take = None
        if generated_motion:
            notify(f"Sahne {i + 1} · Hareket", 32 + int(24 * i / len(story["shots"])))
            if drawn_still and job["kind"] == "produce" and not s.get("cutout") and not s.get("asset_number"):
                water_take = checked_water_impact(job, gfx, i + 1, s, path, portrait, next_shot, continuity_frame)
            if water_take:
                path = water_take[0]
                source_method = "water_impact"
            else:
                motion = art_direction.animation_motion(s["motion"], score[i])
                path = gfx.animate(i + 1, path, motion, s.get("motion_take", 0))
                source_method = "animated_upload" if s.get("asset_number") else "generated_video"
            is_video = True
        elif layers and not prior:
            source_method = "layers"
        source = {"path": path, "video": is_video, "documentary": routes[i] == "catalog",
                  "source_method": source_method, "reused_source": bool(prior),
                  "can_retake_motion": generated_motion and not water_take}
        framing = previous["scenes"][i].get("camera_plan") if prior else score[i].get("camera_plan")
        if framing:
            source["camera_plan"] = framing
        if source_method == "schematic" and is_video:
            if path.stem.endswith(remotion.CACHE_TAG) or (prior and previous["scenes"][i].get("renderer") == "remotion"):
                source["renderer"] = "remotion"
                notify(f"Sahne {i+1} · Remotion çizimi hazır", 35 + int(24*i/len(story["shots"])))
            elif not prior and os.environ.get(remotion.ENV):
                notify(f"Sahne {i+1} · Remotion yerine yedek çizim kullanıldı", 35 + int(24*i/len(story["shots"])))
        if source_method in ("web", "three") and score[i].get("frames") and not prior:
            source["motion_frames"] = score[i]["frames"]
        if s.get("program_kind"):
            if prior:
                previous_scene = previous["scenes"][i]
                for key in ("program_kind","program_sha256"):
                    if key in previous_scene:
                        source[key] = previous_scene[key]
            else:
                source.update(program_kind=s["program_kind"], program_sha256=digest(path.with_suffix(".json")))
        if diagram_kind:
            source["diagram_kind"] = diagram_kind
        if camera:
            source["camera"] = camera
            if camera.get("action")=="constructed" and score[i].get("frames") and not prior:
                source["motion_frames"] = score[i]["frames"]
        if changed_reference:
            source["reference_scene"] = changed_reference
        if excerpt:
            source.update(excerpt=excerpt, fit_short_clip=True)
        if is_video and (
            s.get("piston_view") or source_method in ("schematic", "blender", "web", "three") or generated_motion or layers
            or ((prior or retouched) and previous["scenes"][i].get("fit_short_clip"))
        ):
            source["fit_short_clip"] = True
        if is_video and s.get("asset_number"):
            same_upload = (
                previous and previous["story"]["shots"][i].get("asset_number") == s["asset_number"]
            )
            source["fit_short_clip"] = (
                previous["scenes"][i].get("fit_short_clip", False) if same_upload else True
            )
        if layers:
            source["layers"] = layers
        cue = s.get("action_cue", "").strip()
        prior_action = previous["scenes"][i].get("action") if prior else None
        if is_video and (cue or generated_motion or retouched or layers or prior_action or s.get("piston_view")
                         or source_method in ("schematic", "blender", "web", "three")):
            if water_take:
                source["action"] = water_take[1]
            elif prior_action and all(
                previous["story"]["shots"][i].get(k) == s.get(k) for k in ("action_cue", "narration")
            ):
                source["action"] = prior_action
            else:
                notify(
                    f"Sahne {i + 1} · Hareket ve anlatım kontrolü", 36 + int(24 * i / len(story["shots"]))
                )
                shadow_plate = None
                if layers and (s.get("cutout") or {}).get("render_as") == "cast_shadow":
                    shadow_plate = layers.get("plate")
                brief = project_info.get("brief") if drawn_still and not s.get("asset_number") and job["kind"] == "produce" else None
                later_beat = {key: next_shot.get(key) for key in ("narration", "motion")} if brief and next_shot else None
                authored = (source_method in ("web", "three") and not prior and job["kind"] == "produce"
                            and not path.name.startswith("orbit-"))
                direction_checks = {}
                if authored and job["provider"] != "ollama" and score[i].get("camera_plan"):
                    camera = score[i]["camera_plan"]
                    if any(camera.get("travel", [])):
                        direction_checks["camera_move"] = camera["move"]
                    if art_direction.directional(score[i]):
                        direction_checks["directional"] = True
                    if (camera.get("role") == "insert" and not camera.get("hold") and media
                            and art_direction.can_reference(media[-1])):
                        direction_checks["insert_frame"] = reference_frame(media[-1], "end", cache)
                    if (score[i].get("closing", {}).get("ending") == "resolve" and camera.get("role") == "resolve"
                            and settled_index < len(media) and art_direction.can_reference(media[settled_index])):
                        direction_checks["return_frame"] = reference_frame(media[settled_index], "end", cache)
                observation = action.inspect_action(
                    job["provider"],
                    path,
                    cue,
                    s["narration"],
                    cache,
                    motion=s["motion"] if generated_motion or retouched or shadow_plate or source_method in ("schematic", "blender", "web", "three") or not cue else "",
                    check_artifacts=bool(generated_motion or retouched or authored),
                    opening=opening,
                    shadow_plate=shadow_plate,
                    story_brief=brief,
                    later_beat=later_beat,
                    cylinder=source_method == "diagram" and s.get("piston_view") in piston.STROKES,
                    procedural=source_method in ("blender", "diagram", "schematic", "web", "three"),
                    # Retain the reviewer only between CPU drawings. Cycles needs the GPU for the next take.
                    follow_up=(source_method != "blender" and routes[i:i + 2] == ["mechanism", "mechanism"]
                               and not spatial.direct(project_info, story, next_shot, i+1)),
                    **direction_checks,
                )
                if (authored and source_method == "web" and not s.get("program_kind")
                        and observation.get("generated_artifact") and not s.get("motion_take")):
                    notify(f"Sahne {i+1} · Görüntü sınırları ve katmanlar düzeltiliyor", 36 + int(24*i/len(story["shots"])))
                    fixed = web_scene.repair_layout(job["provider"], path, score[i], observation, cache)
                    if fixed:
                        review = action.inspect_action(job["provider"], fixed, cue, s["narration"], cache,
                                                       motion=s["motion"], check_artifacts=True, procedural=True)
                        if review["state"] == "visible":
                            path, observation = fixed, review
                            source.update(path=path)
                if (observation.get("generated_artifact") and source_method == "generated_video"
                        and drawn_still and job["kind"] == "produce" and not observation.get("redraw")):
                    fixed = retouch.clean_background(job["provider"], path, opening[0], s, observation, cache)
                    if fixed:
                        review = action.inspect_action(job["provider"], fixed, cue, s["narration"], cache,
                                                       motion=s["motion"], check_artifacts=True, opening=opening,
                                                       story_brief=brief, later_beat=later_beat)
                        if review["state"] == "visible":
                            path, observation = fixed, review
                            source.update(path=path, source_method="cleaned_video")
                if observation["state"] == "contradicted" and layers and job["kind"] == "produce":
                    notify(
                        f"Sahne {i + 1} · Hareket yolu düzeltiliyor",
                        38 + int(24 * i / len(story["shots"])),
                    )
                    repair = cutout.redirect(
                        job["provider"], project_info["brief"], s, source, observation, cache
                    )
                    if repair:
                        path, s["cutout"] = repair
                        source["path"] = path
                        observation = action.inspect_action(
                            job["provider"],
                            path,
                            cue,
                            s["narration"],
                            cache,
                            motion=s["motion"] if shadow_plate or not cue else "",
                            shadow_plate=shadow_plate,
                        )
                source["action"] = observation
                if observation["state"] == "contradicted":
                    shutil.copyfile(
                        cache / observation["evidence_file"], cache / (job["id"] + "-rejected.jpg")
                    )
                    issue = {
                        "scene": i + 1,
                        "category": "visual",
                        "severity": "blocking",
                        "source_grid": True,
                        "detail": observation["detail"],
                        "retake_motion": not s.get("asset_number") and s["kind"] != "documentary",
                    }
                    if generated_motion and not s.get("asset_number") and observation.get("redraw"):
                        issue.update(redraw=True, retake_motion=False)
                    if (generated_motion or layers) and path.suffix.lower() == ".mp4":
                        keep_review_copy(path, cache / (job["id"] + "-review-take.mp4"),
                                         [{"number": i + 1, "start": 0}], [issue])
                    findings = json.dumps([issue], ensure_ascii=False)
                    if (job.get("mechanical_recovery") and job["kind"] == "produce" and not prior
                            and camera and camera.get("assembly") and len(group) == len(score)):
                        raise AssemblyRetake(i + 1, findings, model_id)
                    if (source_method in ("blender", "web", "three") or routes[i]=="schematic") and job["kind"] == "produce" and not prior and not s.get("motion_take"):
                        raise MotionRetake(i + 1, findings)
                    if source_method == "generated_video" and drawn_still and job["kind"] == "produce" and issue["retake_motion"]:
                        raise MotionRetake(i + 1, findings)
                    raise QualityFailure(findings)
        if (not prior and source_method == "web" and not source.get("program_kind")
                and not path.name.startswith("orbit-") and path.with_suffix(".json").is_file()):
            source["program_sha256"] = digest(path.with_suffix(".json"))
        match = (source.get("action") or {}).get("flat_reframing")
        if not match and prior and previous:
            match = previous["scenes"][i].get("flat_reframing")
        if match:
            source["flat_reframing"] = match
        media.append(source)
    return media, credits


def produce(job, local):
    wid = job["workspace"]
    pid = job["project_id"]
    jid = job["id"]
    base = config.project_dir(wid, pid)
    cache = base / "work"
    cache.mkdir(parents=True, exist_ok=True)
    staging = base / "staging"
    staging.mkdir(exist_ok=True)
    (base / "versions").mkdir(exist_ok=True)
    p, profile, preferences, assets, previous, notes = local.inputs()
    from . import mechanical_retry
    p.pop("mechanical_retake", None)
    recovery_key = (job.get("mechanical_recovery") if p.get("generated_guide") and not
                    (assets or previous or notes) else None)
    resume = mechanical_retry.load(cache, recovery_key)
    prior_id = resume["id"] if resume else None
    if not previous and p.get("sources_only") and p.get("genre") == "factual":
        graphics = web_scene.available()
        probe_three = (graphics and job["provider"] in ("codex", "claude", "gemini")
                       and p.get("style") in art_direction.DIRECTED_STYLES and p.get("motion", 1)
                       and (not scene_route.needs_blender(p["brief"]) or scene_route.mixed_3d(p["brief"])))
        three = bool(probe_three and web_scene.three_available())
        scene_route.configure(p, job["provider"], graphics, three=three,
                              webgl=bool(probe_three and (three or web_scene.probe_graphics())),
                              blender=not assets and bool(spatial.executable()))
    progress_detail = ""
    progress_guard = RetryProgress()

    def notify(stage, progress, *, retry=False):
        progress_guard.observe(stage, progress)
        local.notify(stage + progress_detail, progress, retry=retry)

    original_story = previous["story"] if previous else None
    locks = p.get("revision_locks", {})
    presentation_revision = bool(previous and notes and all(
        note["channel"] in {"captions", "sound"} for note in notes
    ))
    if p["genre"] == "factual" and not presentation_revision:
        rules = requirements.collect(p["brief"]) if not previous else previous.get("brief_rules", {})
        if previous:
            all_scenes = set(range(1, len(original_story["shots"]) + 1))
            for note in notes:
                if note["channel"] in ("scene", "visual") and set(note["scenes"]) == all_scenes:
                    changes = requirements.collect(note["text"])
                    if changes.get("model") and changes["model"] != rules.get("model"):
                        rules = {k: v for k, v in rules.items() if k not in {"family", "year"}}
                    rules = {**rules, **changes}
        if rules:
            p["brief_rules"] = rules
            notify("İstekteki koşullar · " + requirements.describe(rules), 5)
    prior_sheet = base / "versions" / p["current_version"] / "contact.jpg" if previous else None
    if prior_sheet and not prior_sheet.is_file():
        prior_sheet = None
    notify("Kaynaklar ve yayın profili", 6)
    audio = next((base / a["relpath"] for a in assets if a["kind"] == "audio"), None)
    pronunciations = [rule for rule in p.get("pronunciations", ()) if rule["language"] == p["language"]] if not audio else []
    if any(kind in ("sound", "both") for kind in locks.values()):
        pronunciations = original_story.get("pronunciations", [])
    cloud_voice = job.get("cloud_voice") is True
    if cloud_voice and (audio or previous or assets):
        raise ValueError("Cloud AI için dosyasız bir konu ile başla.")
    from . import voxcpm
    from .vox_assets import FULL, NARRATOR as VOX
    use_vox = not (cloud_voice or audio) and (
        original_story.get("narrator") == VOX if original_story else os.environ.get("STUDIO_TR_VOICE") == VOX)
    if use_vox:
        voxcpm.current()
        p["direct_voice"] = True
    narrator = ("gemini" if cloud_voice else VOX if use_vox else
                turkish_narrator(original_story) if p["language"] == "tr" and not audio else None)
    from . import channel_studio
    if not narrator and p["language"] == "en" and not audio and os.name == "nt" and not channel_studio.speaker():
        windows_english_voice()
    p["word_timed_narration"] = narrator == "ema" or bool(use_vox and os.environ.get(FULL))
    recorded = None
    if audio:
        from .transcription import align_script, transcript

        recorded = transcript(audio, cache, p["language"])
        script = next((base / a["relpath"] for a in assets if a["kind"] == "script"), None)
        if script:
            recorded = align_script(recorded, script.read_text(encoding="utf-8-sig"))
        elif p.get("provided_narration"):
            recorded = align_script(recorded, " ".join(p.pop("provided_narration")))
        p["recorded_narration"] = [" ".join(c["text"] for c in group) for group in recorded["groups"]]
    supplied_narration = p.get("provided_narration") if not audio else None
    fixed_narration = bool(supplied_narration or any(a["kind"] == "script" for a in assets))
    input_frames = []
    catalog_frames = []
    example_frames = local.example_frames(preferences, cache) if any(
        rule.get("kind") == "example" for rule in preferences
    ) else {}
    visual_assets = [asset for asset in assets if asset["kind"] in ("image", "video")]
    p["uploaded_visuals"] = []
    for index, asset in enumerate(visual_assets, 1):
        path = base / asset["relpath"]
        frame = cache / f"input-{asset['id']}.jpg"
        if not frame.exists():
            t = min(0.8, float(probe(path)["format"]["duration"]) / 2) if asset["kind"] == "video" else 0
            extract_frame(path, frame, t, 320)
        input_frames.append(frame)
        p["uploaded_visuals"].append({"number": index, "name": asset["filename"], "kind": asset["kind"]})
    sources = []
    if p["genre"] == "factual":
        coverage = None
        previous_credits = previous.get("credits", []) if previous else []
        sources = research.revision_evidence(previous_credits)
        cited = {ref for shot in (original_story or {}).get("shots", []) for ref in shot.get("references", [])}
        presentation_only = notes and all(n["channel"] in {"sound", "captions"} for n in notes)
        if presentation_only and cited and cited <= {s["id"] for s in sources}:
            p["linked_assets"] = []
        else:
            source_record = cache / (jid + "-sources.json")
            if prior_id and prior_id != jid and not source_record.exists():
                shutil.copy2(cache / (prior_id + "-sources.json"), source_record)
            fresh, p["linked_assets"] = research.retry_within_deadline(
                lambda: research.project_evidence(p, job["provider"], cache / (jid + "-sources.json"),
                                                  notes, original_story, search_since=job.get("created", 0),
                                                  notify=lambda message: notify(message, 8)),
                job["started"] + config.JOB_LIMIT - job["elapsed"],
                lambda message: notify(message, 6),
            )
            sources = research.revision_evidence(previous_credits, fresh) if previous else fresh
            if publisher_titles := [s["title"] for s in fresh if s.get("retrieval") == "publisher_html"]:
                notify("Yayıncı sayfasında doğrulandı · " + " / ".join(publisher_titles)[:240], 8)
            coverage = p.get("footage_search")
            if coverage:
                description = {
                    "matched": "Konuyla eşleşen arşiv görüntüsü bulundu",
                    "no_match": "Arşivde bu modele veya konuya ait görüntü doğrulanamadı",
                    "unavailable": "Görüntü arşivine şu anda erişilemedi",
                }.get(coverage["state"])
                if description:
                    notify(description + " · " + coverage["query"], 9)
                # A full rewrite of a film made from diagrams or generated shots has no original
                # footage to reuse. Complete the catalogue search before writing the new script.
                if (coverage["state"] in {"no_match", "unavailable"} and coverage.get("query_aliases")
                        and coverage.get("openverse_checked") and not (p["uploaded_visuals"] or p["linked_assets"])
                        and previous and previous["scenes"]
                        and editorial.whole_film_feedback(original_story, notes)
                        and {s["number"] for s in previous["scenes"]} <= set(coverage.get("requested_scenes", ()))
                        and all(s.get("source_method") in {"diagram", "schematic", "library", "illustration", "blender", "web", "three",
                                                          "generated_video", "cleaned_video", "layers", "water_impact"}
                                for s in previous["scenes"])):
                    raise research.MissingOriginal(min(coverage["requested_scenes"]), coverage)
        p["linked_preview_count"] = 0
        for asset in ([] if p.get("construct_scene") else p["linked_assets"][:2]):
            try:
                original, credit = research.checked_download(asset, cache, p.get("media_history", {}))
            except (OSError, ValueError):
                continue
            duration = float(probe(original)["format"]["duration"]) if asset.get("media_type") == "video" else 0
            if duration > 10:
                frame, _ = footage.timeline_sheet(original, cache, duration, credit["sha256"])
            else:
                frame = cache / (original.stem + "-preview.jpg")
                if not frame.is_file():
                    extract_frame(original, frame, duration / 2, 480)
            if coverage and (origin := coverage.get("origins", {}).get(asset["source"])):
                stats = coverage.setdefault("counts", {}).setdefault(origin, {})
                stats["ready"] = stats.get("ready", 0) + 1
            input_frames.append(frame)
            catalog_frames.append((asset["source"], frame))
            p["linked_preview_count"] += 1

    checkpoint = cache / (jid + "-plan.json")
    rejected_sheet = cache / (jid + "-rejected.jpg")
    prior_attempt = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.is_file() else {}
    if not prior_attempt and prior_id:
        prior_attempt = json.loads((cache / (prior_id + "-plan.json")).read_text(encoding="utf-8"))
    source_urls = {s["id"]: s["url"] for s in sources}
    plan_inputs = [
        {"direction": storytelling.EDITION},
        {key: p.get(key) for key in ("title", "brief", "language", "genre", "style", "motion", "current_version")},
        profile, preferences, sources, notes, [(a["id"], a["fingerprint"]) for a in assets],
    ]
    if studio_revision := channel_studio.revision():
        plan_inputs.append({"channel_studio": studio_revision})
    capabilities = ("mixed_scene", "web_scenes", "auto_direct", "three_scenes", "webgl_scenes", "blender_scenes")
    if any(p.get(k) for k in capabilities):
        plan_inputs.append({k: True for k in capabilities if p.get(k)})
    if locks:
        plan_inputs.append({"revision_locks": locks})
    if p.get("existing_only"):
        plan_inputs.append({"existing_only": True})
    if p.get("sources_only"):
        plan_inputs.append({"sources_only": True})
    if p.get("scene_guide"):
        plan_inputs.append({"scene_guide": p["scene_guide"]})
        notify("Çekim planı ve kaynaklar denetleniyor", 12)
    if p.get("brief_rules"):
        plan_inputs.append(p["brief_rules"])
    if pronunciations:
        plan_inputs.append(pronunciations)
    if p.get("source_links"):
        plan_inputs.append([(a["source"], a["download"], a["license"])
                            for a in p.get("linked_assets", [])])
    plan_key = hashlib.sha256(json.dumps(plan_inputs, sort_keys=True).encode()).hexdigest()
    if ((sources and prior_attempt.get("source_urls") != source_urls)
            or prior_attempt.get("plan_key", plan_key) != plan_key):
        prior_attempt = {}
        rejected_sheet.unlink(missing_ok=True)
    candidate = prior_attempt.get("story")
    shot_count = len(candidate["shots"]) if candidate else None
    failures = []
    broken_last_report = False
    for entry in prior_attempt.get("failures", []):
        broken_last_report = False
        if not isinstance(entry, str):
            broken_last_report = True
        elif entry.lstrip().startswith(("[{", "[]")):
            try:
                findings = json.loads(entry)
                broken_last_report = not findings or any(
                    type(f.get("scene")) is not int or f["scene"] < 1 or
                    (shot_count is not None and f["scene"] > shot_count) for f in findings
                )
            except (ValueError, TypeError, AttributeError):
                # Older workers truncated long JSON mid-finding before saving the next attempt.
                broken_last_report = True
        if not broken_last_report:
            failures.append(entry)
    # Old interrupted jobs can resubmit their saved draft to the current reviewer.
    review_legacy = candidate and not failures and job.get("elapsed", 0) > 0 and job["kind"] == "produce"
    phase = prior_attempt.get("phase", "review_plan" if review_legacy else "plan")
    if broken_last_report and candidate and phase == "plan":
        phase = "review_plan"
    visual_history = prior_attempt.get("visual_history", {})
    last_rejected_cut = prior_attempt.get("last_rejected_cut") or {}
    localized_feedback_tried = prior_attempt.get("localized_feedback_tried", False)
    missing_originals = prior_attempt.get('missing_originals', {})
    motion_retries = set(prior_attempt.get("motion_retries", []))
    approved_plan = prior_attempt.get("approved_plan")
    reframe = prior_attempt.get("mechanical_retake")
    if recovery_key and p.get("construct_scene") and approved_plan and phase == "film":
        if reframe:
            p["mechanical_retake"] = reframe
        if prior_id and prior_id != jid:
            # A fresh cloud job still has to pass the script, duration and cut checks.
            phase = "review_plan"
            notify("Kayıtlı senaryo ve çekim süreleri doğrulanıyor", 17)
    spoken_review = job["kind"] == "produce" and p.get("device_draft") and not (audio or fixed_narration or previous)
    p["direct_story"] = bool(spoken_review)
    approved_text = prior_attempt.get("approved_text") if spoken_review else None

    if (phase == "review_plan" and approved_text and approved_plan and candidate
            and p.get("auto_direct") and p["genre"] == "factual" and not assets):
        from . import studio
        interrupted = studio.interrupted_retake(cache, candidate, failures)
        if interrupted:
            recovered, recorded_score = interrupted
            proof = {}
            stamp = storytelling.review(job["provider"], p, recovered["shots"], narrative=proof)
            if stamp == approved_text:
                recovered["narrative"] = proof
                candidate = recovered
                p["recorded_score"] = recorded_score
                notify("Onaylı seslendirme ve bağımsız çekimler geri yükleniyor", 17)

    def listen():
        nonlocal approved_text
        if spoken_review:
            narrative = candidate.setdefault("narrative", {}) if candidate.get("arc") else None
            approved_text = storytelling.review(job["provider"], {**p, "direct_story": bool(candidate.get("arc"))},
                                                candidate["shots"], approved_text, narrative=narrative)
    # Resume a rejected original shot with a new camera instead of discarding a reviewed script.
    if p.get("construct_scene") and phase == "plan" and candidate and failures and approved_plan:
        from .construction import retry_scene
        number = retry_scene(failures[-1], shot_count, motion_retries)
        if number:
            candidate["shots"][number-1]["motion_take"] = 1
            motion_retries.add(number)
            phase = "film"
            notify(f"Sahne {number} · Kayıtlı modelde kamera ve hareket düzeltiliyor", 22)

    @measure("file_write")
    def save_candidate():
        tmp = checkpoint.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "story": candidate,
                    "phase": phase,
                    "plan_key": plan_key,
                    "failures": failures,
                    "visual_history": visual_history,
                    "last_rejected_cut": last_rejected_cut,
                    "source_urls": source_urls,
                    "localized_feedback_tried": localized_feedback_tried,
                    "missing_originals": missing_originals,
                    "motion_retries": sorted(motion_retries),
                    "approved_plan": approved_plan,
                    "mechanical_retake": p.get("mechanical_retake"),
                    "approved_text": approved_text,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        tmp.replace(checkpoint)
        if recovery_key and phase == "film" and p.get("construct_scene") and approved_plan:
            mechanical_retry.remember(cache, recovery_key, jid, p.get("scene_guide"))

    import itertools

    for attempt in itertools.count(1):
        if getattr(local, "metrics", None):
            local.metrics.begin_attempt()
        visual_notes = ()
        retry_targets = None
        progress_detail = ""
        try:
            if (phase == "plan" and candidate and spoken_review and p.get("auto_direct") and not assets
                    and approved_text and approved_plan and p["genre"] == "factual"
                    and failures and last_rejected_cut.get("issues")
                    and failures[-1] == json.dumps(last_rejected_cut["issues"],ensure_ascii=False)):
                number = editorial.repair_program_accuracy(job["provider"],candidate,
                                 last_rejected_cut["issues"],sources,rejected_sheet)
                if number:
                    phase = "review_plan"
                    notify(f"Sahne {number} · Görüntüdeki neden ve sonuç yeniden planlandı", 17)
                    save_candidate()
            if not candidate or phase not in ("review_plan", "film"):
                notify(f"Senaryo ve çekim planı · {attempt}", 12)
                planning_frames = list(input_frames)
                views = {s.get("piston_view") for s in candidate["shots"]} if failures and candidate else set()
                p["linkage_preview"] = bool(views.intersection(("v_model", "v_layout", "v_drive")))
                p["stroke_preview"] = bool(views.intersection(piston.STROKES)) and not spatial.executable()
                p["cad_preview"] = bool(views.intersection(piston.CAD_VIEWS))
                if p["linkage_preview"]:
                    planning_frames.append(piston.linkage_preview(cache, p["language"]))
                if p["stroke_preview"]:
                    planning_frames.append(piston.stroke_preview(cache, p["language"]))
                if p["cad_preview"]:
                    planning_frames.append(piston.cad_preview(cache, p["language"]))
                frame_numbers = {}
                for rule_id, frame in example_frames.items():
                    planning_frames.append(frame)
                    frame_numbers[rule_id] = len(planning_frames)
                planning_preferences = [
                    {**rule, "example_image_index": frame_numbers[rule["rule_id"]]}
                    if rule.get("rule_id") in frame_numbers else rule for rule in preferences
                ] if frame_numbers else preferences
                old_plan = candidate
                candidate = editorial.plan(
                    job["provider"], p, profile, sources, planning_preferences, original_story, notes, failures,
                    candidate, planning_frames, rejected_sheet if rejected_sheet.exists() else None,
                )
                if (old_plan and failures and approved_plan
                        and approved_plan == editorial.plan_stamp(old_plan, sources, p["brief"])):
                    editorial.preserve_visual_retry(old_plan, candidate, failures[-1])
                motion_retries.clear()
                p.pop("mechanical_retake", None)
                phase = "review_plan"
                save_candidate()
                rejected_sheet.unlink(missing_ok=True)
            story = candidate
            if not original_story and p.get("auto_direct") and story.get("film_look"):
                story["finish"] = "studio-v1"
                story["edit_version"] = "rhythm-2"
                if not caption_focus.requested_position(p["brief"]):
                    story["adaptive_captions"] = True
            elif original_story and original_story.get("finish"):
                story["finish"] = original_story["finish"]
                if original_story.get("edit_version"):
                    story["edit_version"] = original_story["edit_version"]
                if original_story.get("adaptive_captions"):
                    story["adaptive_captions"] = True
                if (original_story.get("chapters") and len(story["shots"]) == len(original_story["shots"])
                        and all(note["channel"] in ("sound", "captions") for note in notes)):
                    story["chapters"] = original_story["chapters"]
            preservation.enforce(story, original_story, locks)
            story["social_caption_layout"] = original_story.get("social_caption_layout", False) if original_story else True
            story["check_caption_speed"] = original_story.get("check_caption_speed", False) if original_story else True
            if narrator:
                story["narrator"] = narrator
            if pronunciations:
                story["pronunciations"] = pronunciations
            else:
                story.pop("pronunciations", None)
            motion_changed = job["kind"] == "produce" and editorial.complete_scene_motion(job["provider"], story, p)
            if editorial.repair_shot_directions(job["provider"], story, p, original_story) or motion_changed:
                phase = "review_plan"
                save_candidate()
                notify("Hareket ve arka plan tarifleri düzeltildi", 17)
            preservation.enforce(story, original_story, locks)
            local_narration = bool(job["kind"] == "produce" and (p["genre"] == "fiction" or p.get("device_draft")) and not audio
                                   and not supplied_narration
                                   and not any(a["kind"] == "script" for a in assets))
            if local_narration and editorial.repair_narration_language(job["provider"], story, p["language"], p["brief"]):
                phase = "review_plan"
                save_candidate()
                notify("Seslendirme seçilen dile uyarlandı", 17)
            if local_narration and p["genre"] == "factual" and editorial.clear_stale_cues(story["shots"]):
                phase = "review_plan"
                save_candidate()
            editable_narration = bool(job["kind"] == "produce" and not audio and not fixed_narration)
            if editable_narration:
                voice_review.check_load(story["shots"], p["language"])
            if spoken_review:
                if phase == "review_plan":
                    notify("Giriş, gelişme ve sonuç birlikte dinleniyor", 18)
                listen()
            factual = p["genre"] == "factual"
            evidence = []
            if factual:
                notify("Anlatımdaki sayılar ve birimler kaynaklarla karşılaştırılıyor", 18)
                evidence = claims.inspect(job["provider"], story, sources, p["language"])
            if phase == "review_plan" and presentation_revision:
                phase = "film"
                save_candidate()
            if phase == "review_plan":
                notify("Senaryonun kalite kontrolü", 18)
                planned_hold = None
                opening_count = 0
                if job["kind"] == "produce" and p.get("motion", 0) > 0:
                    animated = set(editorial.animated_shots(story, p["motion"]))
                    for i, shot in enumerate(story["shots"]):
                        if i in animated or shot.get("kind") not in {"diagram", "illustration"} or shot.get("asset_number"):
                            break
                        opening_count += 1
                    if opening_count:
                        planned_hold = opening_duration(story, cache, p["language"], recorded, opening_count)
                def check_plan(hold):
                    compare_brief = bool(job["kind"] == "produce" and p["genre"] == "fiction")
                    review = editorial.critique(
                        job["provider"], story, sources, preferences, brief=p["brief"], notes=notes,
                        previous=original_story, originals=catalog_frames, opening_hold=hold, opening_count=opening_count,
                        synthesized_audio=audio is None, audience=profile.get("audience", ""),
                        follow_up=compare_brief,
                        brief_rules=p.get("brief_rules"), editable_narration=editable_narration,
                    )
                    if p["genre"] == "fiction" and not review["passed"]:
                        notify("Senaryo bulguları doğrulanıyor", 19)
                        review = editorial.verify_fiction_plan(job["provider"], review, story, p["brief"])
                    if factual and sources and local_narration and not review["passed"]:
                        notify("İtiraz edilen anlatım kendi kaynaklarıyla karşılaştırılıyor", 19)
                        review = editorial.verify_reference_disputes(job["provider"], review, story, sources)
                    if compare_brief and review["passed"]:
                        notify("İstekle sahneler karşılaştırılıyor", 19)
                        if mismatches := editorial.changed_story_details(job["provider"], story, p["brief"]):
                            review.update(passed=False, issues=mismatches)
                    return review

                assessment = check_plan(planned_hold)
                if (job["kind"] == "produce" and p["genre"] == "fiction" and not assessment["passed"]
                        and not supplied_narration
                        and editorial.repair_spoken_lines(job["provider"], story, p["brief"], assessment["issues"],
                                                          language=p["language"], guide=p.get("scene_guide"))):
                    if local_narration:
                        editorial.repair_narration_language(job["provider"], story, p["language"], p["brief"])
                    notify("Anlatımdaki çelişkiler düzeltildi", 19)
                    listen()
                    save_candidate()
                    hold = opening_duration(story, cache, p["language"], recorded, opening_count) if opening_count else None
                    assessment = check_plan(hold)
                if not assessment["passed"]:
                    raise QualityFailure(json.dumps(assessment["issues"], ensure_ascii=False))
                if factual and sources and local_narration:
                    approved_plan = editorial.plan_stamp(story, sources, p["brief"])
            if local_narration and not visual_assets and p.get("device_draft"):
                notify("Anlatım ve çekim süreleri karşılaştırılıyor", 21)
                p["voice_frames"] = check_story_timing(
                    story, cache, p, editorial.animated_shots(story, p.get("motion", 0)),
                    lambda message: notify(message, 21))
            if phase != "film":
                phase = "film"
                save_candidate()
            rules = p.get("brief_rules", {})
            fixed_voice = bool(recorded or supplied_narration)
            if p["genre"] == "factual":
                requirements.bind_media(story, p, original_story, notes)
            sequence_plan = None
            if not presentation_revision and len(story["shots"]) > 1:
                notify("Her sahnenin anlatıma katkısı denetleniyor", 21)
                sequence_plan = sequence.review_plan(job["provider"], story["shots"], p["genre"])
            protected = requirements.check(rules, story, fixed_voice=fixed_voice)
            if factual and not presentation_revision and opening.product_review(p["brief"], rules):
                if story["shots"][0].get("kind") != "documentary":
                    raise QualityFailure(json.dumps([dict(scene=1, category="visual", severity="blocking",
                        opening_check=True, detail="Ürün incelemesinin ilk planında istenen modelin gerçek görüntüsü gerekli.")],
                        ensure_ascii=False))
                protected = sorted(set(protected).union({1}))
            if rules or protected:
                for number, shot in enumerate(story["shots"], 1):
                    if number in protected:
                        shot["original_constraints"] = ({**rules, "required_media":shot["required_media"]}
                                                        if shot.get("required_media") else rules)
                    else:
                        shot.pop("original_constraints", None)
            preservation.enforce(story, original_story, locks)
            visual_notes = notes if not localized_feedback_tried else ()
            media, credits = make_media(job, p, story, base, cache, assets, previous, visual_notes, sources,
                                        notify=notify, evidence=evidence,
                                        findings=failures[-1] if failures else "")
            if p.get("construct_scene") or p.get("mixed_scene") or p.get("web_scenes") or p.get("auto_direct"):
                scene_route.check_delivery(p, story, media)
            progress_detail = visual_progress(media, len(story["shots"]))
            requirements.check(rules, story, media, credits, fixed_voice=fixed_voice)
            if (
                job["kind"] == "produce"
                and p["genre"] == "fiction"
                and not audio
                and not supplied_narration
                and not any(a["kind"] == "script" for a in assets)
            ):
                options = narration_order_options(story, media, cache, p["language"], p["brief"])
                editorial.match_narration(job["provider"], story, media, p["brief"], p["language"], options)
                if local_narration:
                    editorial.repair_narration_language(job["provider"], story, p["language"], p["brief"])
                if editable_narration:
                    voice_review.check_load(story["shots"], p["language"])
                listen()
                save_candidate()
            if supplied_narration and [shot["narration"] for shot in story["shots"]] != supplied_narration:
                raise ValueError("Çekim planındaki anlatım hazır senaryo ile eşleşmiyor.")
            vid = jid
            with tempfile.TemporaryDirectory(dir=staging) as t:
                out = Path(t) / "revision"
                caption_checks = []
                observation = Path(t) if not presentation_revision else None
                observations = {}
                track_story = p["genre"] == "fiction"

                def inspect_layout(cut_scenes):
                    if observation:
                        notify("Altyazıların yüz ve ayrıntıları kapatma riski ölçülüyor", 82)
                        def layout_progress(number, total, cached):
                            stage = "kayıtlı ölçüm doğrulandı" if cached else "yerleşim inceleniyor"
                            notify(f"Altyazı · Sahne {number}/{total} · {stage}", 82)

                        options = {}
                        if recovery_key and approved_plan and p.get("construct_scene"):
                            options.update(layout_cache=cache, progress=layout_progress)
                        observations.update(editorial.observe_cut(job["provider"], observation, len(cut_scenes),
                                                                   track_story=track_story, protect_text=True, **options))
                        return observations
                    # A caption or sound revision must not require a new visual model pass.
                    old = (previous or {}).get("scenes",[])
                    prior = (previous or {}).get("visual_observations",{})
                    return {str(n):prior[str(n)] for n,(before,after) in enumerate(zip(old,cut_scenes),1)
                            if str(n) in prior and before.get("picture_sha256") == after.get("picture_sha256")}

                scenes = assemble(story, media, out, cache, p["language"], audio, notify, recorded,
                                  platform_exports=True, inspect_motion=check_edited_motion,
                                  caption_checks=caption_checks, observation=observation,
                                  inspect_layout=inspect_layout,
                                  placement_locked=bool(previous or caption_focus.requested_position(p["brief"])),
                                  locks=locks, previous_scenes=previous["scenes"] if locks else ())
                cut_key = rejected_cut_key(out / "video.mp4", story)
                if cut_key == last_rejected_cut.get("key") and last_rejected_cut.get("issues"):
                    if p.get("mechanical_retake"):
                        raise RuntimeError("Yeni kadraj görüntüyü değiştirmedi. Önceki kurgu ve inceleme kaydı korundu.")
                    notify("Kurgu aynı kaldı · önceki bulgu yeniden çekime gönderiliyor", 85)
                    shutil.copyfile(review_sheet(out, scenes), rejected_sheet)
                    repeated = [{**issue, "identical_edit": True} for issue in last_rejected_cut["issues"]]
                    raise QualityFailure(json.dumps(repeated, ensure_ascii=False))
                notify("Teknik ve görsel kalite kontrolü", 85)
                checks, duration = technical(
                    out / "video.mp4",
                    out / "captions.srt",
                    scenes,
                    " ".join(s["narration"] for s in story["shots"]),
                    target_seconds=p.get("target_seconds"),
                    check_caption_speed=story["check_caption_speed"],
                )
                if not all(c["passed"] for c in checks):
                    raise QualityFailure(" · ".join(f"{c['name']}: {c['detail']}" for c in checks if not c["passed"]),
                                         category="technical")
                if not all(check["passed"] for check in caption_checks):
                    raise QualityFailure(caption_checks[0]["detail"], category="captions")
                checks.extend(caption_checks)
                cylinders = {i for i, shot in enumerate(story["shots"]) if shot.get("kind") == "diagram"
                             and shot.get("piston_view") in piston.STROKES and not shot.get("asset_number")}
                ignition = {i+1 for i in cylinders if story["shots"][i]["piston_view"] == "power"}
                cylinders = {i for i in cylinders if media[i].get("source_method") != "blender"}
                sheet = review_sheet(out, scenes, ignition=ignition)
                positions = motion_positions(sheet, scenes, cylinders)
                for scene in scenes:
                    if scene["number"] in positions:
                        scene["measured_motion"] = positions[scene["number"]]
                if factual:
                    claims.check_cut(story, scenes, sources, evidence, p["language"])
                    if evidence:
                        checks.insert(0, {"name": "Sayısal kaynak denetimi", "passed": True,
                                          "detail": f"{len(evidence)} kaynak eşleşmesi kurgudaki anlatımla karşılaştırıldı."})
                order = spatial.cut_evidence(out / "video.mp4", scenes, media, story["shots"])
                opening_check = None
                if observation:
                    notify("İlk iki saniye sessiz ve altyazısız inceleniyor", 88)
                    detail = observation / "opening-detail.jpg"
                    first_look = opening.observe(job["provider"], observation / "opening.jpg",
                                                 detail if detail.is_file() else None)
                    opening_check = opening.assess(job["provider"], first_look, p["brief"], p["genre"],
                                                   story["shots"], scenes, rules, credits, hook=spoken_review)
                    if not observations:
                        notify("Altyazısız çekimlerde hareket ve devamlılık denetleniyor", 88)
                        observations = editorial.observe_cut(job["provider"], observation, len(scenes), track_story=track_story)
                    if track_story:
                        notify("Karakter, nesne ve eylem sonuçları karşılaştırılıyor", 89)
                        editorial.compare_story(job["provider"], observations, story["shots"])
                opening_count = next((i for i, s in enumerate(scenes) if s["animated"]), len(scenes))
                if order:
                    notify("Kurgudaki hareketler kaynak çekimlerle karşılaştırılıyor", 89)
                review = editorial.critique(
                    job["provider"],
                    story,
                    sources,
                    preferences,
                    [sheet, prior_sheet] if prior_sheet else [sheet],
                    p["brief"],
                    notes,
                    original_story,
                    approved_plan=approved_plan if factual and local_narration else None,
                    captions_only=bool(prior_sheet and preservation.caption_revision(previous, scenes, notes)),
                    audience=profile.get("audience", ""),
                    measured_positions=positions,
                    verified_order=order,
                    observations=observations,
                    brief_rules=rules,
                    still_scenes=[s["number"] for s in scenes if not s["animated"]],
                    opening_hold=(scenes[opening_count - 1]["end"] - scenes[0]["start"] if job["kind"] == "produce"
                                  and p.get("motion", 0) > 0 and opening_count else None),
                    opening_count=opening_count,
                    reframed_scenes=[s["number"] for s in scenes if s.get("flat_reframing")],
                    uncertain_actions={
                        s["number"]: s["action"]["detail"]
                        for s in scenes
                        if s.get("action", {}).get("state") == "uncertain" and
                        (s["action"].get("cue") or s.get("source_method") in ("blender", "schematic", "diagram", "web", "three")
                         or (p["genre"] == "fiction" and s.get("source_method") == "generated_video"))
                    },
                )
                if rules or protected:
                    requirements.check(rules, story, scenes, credits, fixed_voice=fixed_voice)
                if rules:
                    checks.insert(0, {"name": "İstekteki koşullar", "passed": True, "detail": requirements.describe(rules)})
                editorial.apply_observations(review, observations, story["shots"])
                editorial.route_frame_disputes(review)
                targets = {
                    issue["scene"]
                    for issue in review["issues"]
                    if issue["category"] in {"visual", "continuity"}
                }
                inspect = [s for s in scenes if s["number"] in targets and s["animated"]]
                grids = {}
                if inspect:
                    notify("İtiraz edilen sahnelerin ayrıntılı kare kontrolü", 90)
                    grids = {s["number"]: scene_grid(out / "video.mp4", s, Path(t), review["issues"]) for s in inspect}
                    review = editorial.verify_visual_findings(
                        job["provider"],
                        review,
                        story,
                        p["brief"],
                        sheet,
                        grids,
                        notes,
                        prior_sheet,
                        {i: detail_positions(grid, i, cylinder=i-1 in cylinders) for i, grid in grids.items()},
                        spatial_scenes={s["number"] for s in scenes if s.get("source_method") in ("blender", "three")},
                        verified_order=order,
                    )
                # A later full-scene review must not excuse a late reveal in the first two seconds.
                if opening_check:
                    opening.apply(review, opening_check)
                if review.get("closing"):
                    storytelling.check_ending(review, len(scenes))
                sequence_cut = None
                if sequence_plan and review["passed"]:
                    notify("Kurgu, sahnelerde görülenlerle karşılaştırılıyor", 91)
                    sequence_rows = {k: {**row, "change": order[int(k)]["observed_on_source"]}
                                     if int(k) in order and not row.get("change") else row for k, row in observations.items()}
                    sequence_cut = sequence.audit(job["provider"], story["shots"], p["genre"], sequence_rows)
                    if (p.get("construct_scene") or p.get("mixed_scene") or p.get("auto_direct")) and observation:
                        sequence.compare_disputed_cuts(job["provider"],sequence_cut,observation,scenes)
                    if cylinders:
                        sequence.verify_stroke_links(sequence_cut, story["shots"], scenes)
                    if repeats := sequence.findings(sequence_cut, story["shots"], scenes):
                        review["passed"] = False
                        review["issues"].extend(repeats)
                retain_visual_findings(visual_history, review, scenes, grids)
                if not review["passed"]:
                    keep_review_copy(out / "video.mp4", cache / (jid + "-review.mp4"), scenes, review["issues"])
                    if recovery_key and approved_plan and p.get("construct_scene"):
                        retry_targets = mechanical_retry.requested(media, review["issues"])
                    if job["kind"] == "produce" and not retry_targets:
                        if retake := isolated_motion_retake(review["issues"], media):
                            raise retake
                        cutout.suggest_final_repair(
                            job["provider"], p["brief"], story, media, review["issues"], grids, cache
                        )
                    last_rejected_cut = {"key": cut_key, "issues": review["issues"]}
                    shutil.copyfile(sheet, rejected_sheet)
                    raise QualityFailure(json.dumps(review["issues"], ensure_ascii=False))
                measured_views = [f"{i}. {measured_diagram.NAMES[source['diagram_kind']]}"
                                  for i, source in enumerate(media,1) if source.get("diagram_kind")]
                if measured_views:
                    checks.insert(0, {"name":"Ölçülü çizimler", "passed":True, "detail":" · ".join(measured_views)})
                if sequence_cut:
                    checks.insert(0, {"name": "Sahne akışı", "passed": True, "detail": sequence.describe(sequence_cut)})
                performances = [row for scene in scenes for row in scene.get("performance", [])]
                if performances:
                    floor = min(r["similarity"] for r in performances)
                    steps = [r["step_st"] for r in performances if r.get("step_st") is not None]
                    detail = f"{len(performances)} kayıt aynı ses örneğiyle karşılaştırıldı. En düşük benzerlik {floor:.2f}."
                    if steps:
                        detail += f" Ardışık kayıtlarda ortanca perde farkı en çok {max(steps):.1f} yarım ses."
                    checks.insert(0, {"name":"Ses tutarlılığı", "passed":True, "detail":detail})
                if approved_text:
                    flow = "İlk cümledeki kanca ve sonraki karşılığı anlatım metninde doğrulandı. Akış ve tekrarlar incelendi."
                    if links := story.get("narrative", {}).get("bridges"):
                        flow = (f"Açılış ile sonuç arasındaki {len(links)} sahne sırayla incelendi. "
                                + story["narrative"]["link"])
                    checks.insert(0, {"name":"Anlatım akışı", "passed":True,
                                      "detail":flow})
                if review.get("closing"):
                    detail = review["closing"]["observation"]
                    if (tail := scenes[-1].get("voice_tail_ms")) is not None:
                        detail += f" Son sözden sonra yaklaşık {tail} ms."
                    checks.insert(0, {"name": "Kapanış", "passed": True, "detail": detail})
                if opening_check:
                    checks.insert(0, {"name": "İlk iki saniye", "passed": True,
                                      "detail": "Sessiz ve altyazısız izlendi. " + opening_check["detail"]})
                if observations:
                    checks.insert(0, {"name": "Görüntü ve devamlılık", "passed": True,
                                      "detail": f"{len(scenes)} sahnede altyazısız beşer kare incelendi. "
                                                f"Ayrıntılı incelenen sahne sayısı {len(grids)}."})
                checks.append(
                    {"name": "Editoryal ve görsel inceleme", "passed": True, "detail": review["summary"]}
                )
                if channel_summary := review.get("channel_summary"):
                    checks.append({"name": "Kanal ve hedef kitle", "passed": True, "detail": channel_summary})
                for scene, source in zip(scenes, media, strict=True):
                    if source.get("camera"):
                        scene["camera"] = source["camera"]
                    if scene["number"] in order:
                        scene["source_frame_matches"] = order[scene["number"]]["matched_percent"]
                    if source.get("diagram_kind"):
                        scene["diagram_kind"] = source["diagram_kind"]
                    for role, part in source.get("layers", {}).items():
                        part_name = f"layer-{digest(part)[:32]}.png"
                        if not (out / part_name).exists():
                            with measure("file_write"):
                                shutil.copyfile(part, out / part_name)
                        scene.setdefault("layers", {})[role] = part_name
                    name = f"source-{scene['number']}{source['path'].suffix.lower()}"
                    dest = out / name
                    try:
                        os.link(source["path"], dest)
                    except OSError:
                        with measure("file_write"):
                            shutil.copyfile(source["path"], dest)
                    scene["source_file"] = name
                    scene["source_sha256"] = digest(dest)
                    if source.get("reference_scene"):
                        scene["reference_scene"] = source["reference_scene"]
                speech_check = audible.review(out, scenes, p["language"], pronunciations,
                                              rules or (previous or {}).get("brief_rules", {}), notify, cloud_voice=cloud_voice)
                notify("Yayın paketi hazırlanıyor", 95)
                if narrator:
                    narrator_credits = voxcpm.credits(performances) if use_vox else [
                        CLOUD_VOICE_CREDIT if cloud_voice else TURKISH_VOICES[narrator]]
                    credits.extend({**credit, "role": "narrator"} for credit in narrator_credits)
                if channel_studio.speaker() and p["language"]=="en" and not audio and not narrator:
                    credits.append({"role":"narrator","title":"Kokoro v1.0 · "+channel_studio.speaker(),
                                    "artist":"hexgrad", "license":"Apache-2.0",
                                    "source":"https://huggingface.co/hexgrad/Kokoro-82M"})
                if any(shot.get("sound") == "shore" for shot in story["shots"]):
                    credits.append({**SHORE_CREDIT, "role": "sound"})
                credits.extend(music_credits(story))
                caption_report = {}
                if caption_checks and (measurement := caption_checks[0].get("measurement")):
                    caption_report["instagram"] = measurement
                platform_issue = package(out, story, sources + credits,
                                         expect_platforms=bool(story.get("social_caption_layout")),
                                         caption_checks=checks, caption_report=caption_report)
                manifest = {
                    "scenes": scenes,
                    "story": story,
                    "credits": sources + credits,
                    "provider": job["provider"],
                    "review_notes": review.get("notes", []),
                }
                if speech_check is not None:
                    manifest["speech_check"] = speech_check
                if review.get("closing"):
                    manifest["closing_review"] = review["closing"]
                if sequence_cut:
                    manifest["sequence_review"] = {"plan":sequence_plan, "cut":sequence_cut}
                if opening_check:
                    manifest["opening_check"] = opening_check
                if evidence:
                    manifest["claim_evidence"] = evidence
                if rules or (presentation_revision and previous.get("brief_rules")):
                    manifest["brief_rules"] = rules or previous["brief_rules"]
                if observations:
                    manifest["visual_observations"] = observations
                    requested = p.get("footage_search", {}).get("requested_scenes", [])
                    manifest["original_required"] = sorted(set(requested).union(protected))
                if review.get("preference_checks"):
                    manifest["preference_checks"] = review["preference_checks"]
                if caption_report:
                    manifest["caption_contrast"] = caption_report
                if platform_issue:
                    manifest["platform_issue"] = platform_issue
                if p.get("auto_direct") and job["kind"] == "produce":
                    from . import scene_review
                    try:
                        # The local inspection page never enters publish.zip or the cloud record.
                        scene_review.write(out, scenes, media, story["title"])
                    except (OSError, ValueError, KeyError, RuntimeError) as exc:
                        logging.getLogger(__name__).warning("Yerel çekim sayfası hazırlanamadı: %s", exc)
                final = base / "versions" / vid
                local.publish(out, final, manifest, checks, duration, previous, notes)
                try:
                    mechanical_retry.clear(cache, recovery_key)
                    preview = cache / (jid + "-review.mp4")
                    preview.unlink(missing_ok=True)
                    preview.with_suffix(".json").unlink(missing_ok=True)
                    (cache / (jid + "-review-frame.json")).unlink(missing_ok=True)
                    take = cache / (jid + "-review-take.mp4")
                    take.unlink(missing_ok=True)
                    take.with_suffix(".json").unlink(missing_ok=True)
                except OSError as exc:
                    logging.getLogger(__name__).warning("Eski inceleme kopyası kaldırılamadı: %s", exc)
                return {"version": vid}
        except channel_studio.VoiceSetupError:
            raise
        except (QualityFailure, ValueError) as exc:
            if isinstance(exc, CaptionTimingError) and (audio or fixed_narration or job["kind"] == "revise"):
                if audio:
                    action_needed = "Bu bölümü daha yavaş okuyup yeni kaydı ekle."
                elif fixed_narration:
                    action_needed = "Hazır metindeki bu bölümü kısaltıp yeniden dene."
                else:
                    action_needed = "Bu sahnenin anlatımını kısaltan bir yorum bırak."
                raise QualityFailure(f"{exc} {action_needed}", category="captions") from exc
            if isinstance(exc, RequestedFootageMissing):
                queries = missing_originals.setdefault(str(exc.scene), [])
                queries.append(exc.query)
                if len(queries) >= 2:
                    save_candidate()
                    raise research.MissingOriginal(exc.scene, p.get("footage_search")) from exc
            message = str(exc)
            # Keep structured scene findings intact so that a resumed director can still read them.
            if not isinstance(exc, QualityFailure) or not message.startswith("[{"):
                message = message[:8500]
            failures = (failures + [message])[-3:]
            if isinstance(exc, AssemblyRetake) and recovery_key and approved_plan:
                retry_targets = exc.target
            retry_motion = isinstance(exc, MotionRetake) and exc.scene not in motion_retries
            retry_drawing = isinstance(exc, DrawingRetake)
            if retry_targets:
                if p.get("mechanical_retake"):
                    raise QualityFailure("Mekanik çekim düzeltmesi sonuç vermedi. " + message[:500],
                                         category="visual") from exc
                p["mechanical_retake"] = retry_targets
                phase = "film"
            elif retry_motion or retry_drawing:
                shot = candidate["shots"][exc.scene - 1]
                if shot.get("kind")=="diagram" and not p.get("construct_scene") and shot.get("render_method") != "constructed":
                    shot["drawing_review"] = message[:900]
                if retry_drawing:
                    shot["drawing_take"] = 1
                else:
                    motion_retries.add(exc.scene)
                    shot["motion_take"] = shot.get("motion_take", 0) + 1
                phase = "film"
            else:
                phase = "plan"
            if visual_notes:
                localized_feedback_tried = True
            save_candidate()
            progress_detail = ""
            local.report(str(exc), category=getattr(exc, "category", None))
            tracker = getattr(local, "metrics", None)
            selected = retry_targets["scenes"] if retry_targets else (exc.scene if retry_motion or retry_drawing else None)
            measured = tracker.retry_seconds(selected) if tracker else None
            remaining = config.JOB_LIMIT - job.get("elapsed", 0) - (time.time() - job["started"])
            if reason := retry_stop_reason(failures, remaining, measured) or progress_guard.failed(message):
                notify("Kalite düzeltmesi durdu", 24 if retry_motion or retry_targets else 16, retry=True)
                if retry_targets and measured and measured > remaining:
                    labels = ", ".join(map(str, selected))
                    reason = (f"Sahne {labels} için çekim, kurgu ve kontrol tahmini {math.ceil(measured)} sn. "
                              f"Kalan süre {max(0, int(remaining))} sn. Senaryo ve hazır çekimler korundu.")
                raise QualityFailure(reason, category=getattr(exc, "category", None)) from exc
            if retry_targets:
                notify("Yalnızca eksik çekimler yenileniyor · " + ", ".join(map(str, selected)), 24, retry=True)
            elif retry_drawing:
                notify(f"Sahne {exc.scene} · İlk kare yeniden çiziliyor", 24, retry=True)
            elif retry_motion:
                notify(f"Sahne {exc.scene} · Hareket yeniden çekiliyor", 24, retry=True)
            else:
                notify(f"Kalite düzeltmesi · {attempt}. deneme", 16, retry=True)
