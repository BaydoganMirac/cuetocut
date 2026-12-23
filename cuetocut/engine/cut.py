"""Frame-accurate edit, timed scene map, captions and revision previews."""

from contextlib import nullcontext
from pathlib import Path

import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import textwrap
import wave

from . import caption_focus, film_look, finishing, piston, preservation, remotion, source_detail, voice_review, whole_voice
from .action import spoken_anchor, spoken_time
from .vox_assets import CHATTERBOX
from .captions import CaptionTimingError, caption_contrast, fit_caption_cues
from .media import (
    media_scratch,
    FPS,
    TAKE_SECONDS,
    action_timing,
    digest,
    extract_frame,
    ff,
    probe,
    render_video,
    spoken_lines,
    write_captions,
)
from .piston import STROKES
from .quality import DURATION_LIMITS, QualityFailure
from .sound import write_effects, write_music
from .voice import Voice, caption_starts, finish_speech, keep_measurements_together, speech_batch


def master_audio(samples):
    # Fast speech transients can overshoot after resampling and AAC encoding. Leave
    # headroom at the oversampled rate and compensate lookahead before the final trim.
    return ("loudnorm=I=-18:TP=-1.5:LRA=7,"
            "alimiter=limit=0.50:attack=5:release=50:level=0:latency=1,"
            f"aresample=48000,apad,atrim=end_sample={samples},asetpts=N/SR/TB")


def join_list(folder, name, files):
    path = folder / name
    path.write_text("\n".join(f"file '{p.name}'" for p in files), encoding="utf-8")
    # FFmpeg resolves the entries as URLs relative to this file.
    # Keep the parent directory out of that resolution, including its Windows # character.
    return path.name


def seconds_wav(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def voice_fingerprints(files):
    result = {}
    for wav in files.values():
        result[wav.name] = digest(wav)
        words = wav.with_suffix(".words.json")
        if words.is_file():
            result[words.name] = digest(words)
    return result


def spoken_audio(voice, shot):
    options = {"delivery": shot.get("delivery", "neutral")} if getattr(voice, "speaker", None) else {}
    lines = spoken_lines(shot["narration"], voice.pronunciations.keep_together)
    if getattr(voice, "channel_voice", None) == "af_conversational":
        # Give a written comic pause its own recording and a measurable reaction gap.
        lines = [part for line in lines for part in re.split(r"(?<=…)\s+|(?<=\.\.\.)\s+", line) if part]
    for i, line in enumerate(lines):
        if options and shot.get("cadence") and i == len(lines) - 1:
            options["cadence"] = shot["cadence"]
        yield line, voice.speak(line, shot.get("pace", 1), **options)


def narration_frames(seconds):
    return max(round(2.7 * FPS), math.ceil((seconds + 0.18) * FPS))


def speech_timeline(lines, origin=0):
    """Round cumulative recording time to frames, exactly as heard in the concatenated track."""
    cues, files = [], {}
    seconds = 0.0
    end = origin
    for line, wav in lines:
        start = end
        seconds += seconds_wav(wav)
        end = max(start + 1, origin + round(seconds * FPS))
        cues.append((start, end, line))
        files[start] = wav
    return cues, files, seconds


def take_floor(length, method):
    # Keep the natural acting time in a generated shot even when the narrator finishes early.
    if method in {"generated_video", "water_impact"} and abs(length - TAKE_SECONDS) <= 1 / FPS:
        return round(length * FPS)
    return math.ceil(length * FPS / 1.35)


@speech_batch()
def narration_order_options(story, media, cache, language, brief):
    """Measure whether two existing lines can put their spoken cue on the observed movement."""
    if not media or language != "tr" or story.get("narrator") != "ema":
        return {}
    voice = Voice(language, cache, "ema", story.get("pronunciations", ()))
    creator_text = " ".join(brief.split()).casefold()
    options = {}
    for number, (shot, source) in enumerate(zip(story["shots"], media, strict=True), 1):
        observed = source.get("action") or {}
        if (observed.get("state") != "visible" or not observed.get("cue") or not source.get("fit_short_clip")
                or source.get("source_method") not in {"generated_video", "cleaned_video", "water_impact", "layers"}):
            continue
        sentences = spoken_lines(shot["narration"], voice.pronunciations.keep_together)
        if len(sentences) != 2 or any(line.casefold() in creator_text for line in sentences):
            continue
        length = float(probe(source["path"])["format"]["duration"])
        if not 0 < length <= 8 + 1 / FPS:
            continue
        lines = list(spoken_audio(voice, shot))
        errors = []
        for order in (lines, lines[::-1]):
            cues, files, seconds = speech_timeline(order)
            frames = max(narration_frames(seconds), take_floor(length, source.get("source_method")))
            anchor = spoken_anchor(observed, cues, 0, files, voice.pronunciations)
            mapping = action_timing(length, frames / FPS, anchor, True)
            if not mapping:
                break
            errors.append(abs(mapping[1] - anchor[1]))
        if len(errors) == 2 and errors[0] >= .5 and errors[1] <= .15:
            options[number] = " ".join(line for line, _ in reversed(lines))
    return options


def recorded_frames(recording, index, cursor):
    groups = recording["groups"]
    boundary = groups[index + 1][0]["start"] if index + 1 < len(groups) else recording["duration"]
    return max(1, round(boundary * FPS) - cursor)


@speech_batch()
def opening_duration(story, cache, language, recorded=None, shot_count=1):
    """Time the opening shots with the same speech, per-shot padding and rounding as the edit."""
    frames = 0
    if recorded:
        for index in range(shot_count):
            frames += recorded_frames(recorded, index, frames)
        return frames / FPS
    voice = Voice(language, cache, story.get("narrator"), story.get("pronunciations", ()))
    voice.continuity = bool(getattr(voice, "speaker", None))
    whole_voice.prepare(voice, story["shots"], turn=(story.get("narrative") or {}).get("turn"))
    for number, shot in enumerate(story["shots"][:shot_count], 1):
        if clip := getattr(voice, "passages", {}).get(number):
            frames += whole_voice.frames(clip, number == len(story["shots"]))
            continue
        seconds = sum(seconds_wav(wav) for _, wav in spoken_audio(voice, shot))
        frames += narration_frames(seconds)
    return frames / FPS


def readable_cues(cues, phrases=(), speech_files=None, pronunciations=None, *, mechanical=False):
    result = []
    breaks = set()
    total_words = 0
    for phrase in phrases:
        total_words += len(phrase.split())
        breaks.add(total_words)
    word_cursor = 0
    wrapper = textwrap.TextWrapper(width=24, break_long_words=False, break_on_hyphens=False)
    keep_together = pronunciations.keep_together if pronunciations else keep_measurements_together
    for start, end, text in cues:
        groups = []
        words = text.split()
        if phrases:
            boundary = word_cursor
            for atom in keep_together(" ".join(words)).split(" "):
                following = boundary + atom.count("\u00a0") + 1
                breaks.difference_update(range(boundary + 1, following))
                boundary = following
        first = 0
        for index in range(1, len(words) + 1):
            if word_cursor + index not in breaks and index < len(words):
                continue
            passage = words[first:index]
            lines = wrapper.wrap(keep_together(" ".join(passage)))
            cards = [" ".join(lines[i : i + 2]) for i in range(0, len(lines), 2)]
            # Never leave one word on a flash card when wrapping a single planned phrase.
            if phrases and len(cards) > 1 and len(cards[-1].split()) == 1:
                preceding = cards[-2].split(" ")
                if len(preceding) >= 4 and len(wrapper.wrap(" ".join([*preceding[-2:], cards[-1]]))) <= 2:
                    cards[-2:] = [" ".join(preceding[:-2]), " ".join([*preceding[-2:], cards[-1]])]
            if not phrases and len(cards) == 2:
                # Prefer a spoken clause boundary when both sides still fit on a two-line card.
                choices = []
                for split in range(2, len(passage) - 1):
                    if passage[split - 1].endswith((",", ";", ":")):
                        left, right = " ".join(passage[:split]), " ".join(passage[split:])
                        if pronunciations and pronunciations.splits_term(" ".join(passage), len(left)):
                            continue
                        pair = (keep_together(left), keep_together(right))
                        if all(len(wrapper.wrap(part)) <= 2 for part in pair):
                            choices.append(pair)
                if choices:
                    cards = min(choices, key=lambda pair: abs(len(pair[0]) - len(pair[1])))
            if mechanical and not phrases:
                cards = finishing.mechanical_cards(keep_together(" ".join(passage))) or cards
            groups.extend(cards)
            first = index
        word_cursor += len(words)
        if not phrases and len(groups) > 1 and len(groups[-1].split()) == 1:
            preceding = groups[-2].split(" ")
            if len(preceding) >= 3:
                groups[-1] = " ".join([*preceding[-2:], groups[-1]])
                groups[-2] = " ".join(preceding[:-2])
        groups = [group.replace("\u00a0", " ") for group in groups]
        if speech_files and start in speech_files:
            times = caption_starts(speech_files[start], groups, pronunciations)
            if times:
                bounds = [start, *(start + round(t * FPS) for t in times[1:]), end]
                if all(a < b for a, b in zip(bounds, bounds[1:])):
                    result.extend(zip(bounds[:-1], bounds[1:], groups, strict=True))
                    continue
        total = sum(map(len, groups))
        used = 0
        cursor = start
        for group in groups:
            used += len(group)
            boundary = start + round((end - start) * used / total)
            result.append((cursor, boundary, group))
            cursor = boundary
    return result


def captioned_narration(voice, shot, cursor, min_frames, scene, check_speed, notify, *, check_delivery=False, lock_speed=False, directed=False):
    if voice.narrator == whole_voice.NARRATOR and (clip := getattr(voice, "passages", {}).get(scene)):
        frames = whole_voice.frames(clip, scene == voice.last_scene)
        # Preserve every interior sample. The visual should follow the word,
        # not insert a fresh pad after each shot of a continuous recording.
        if scene == voice.last_scene:
            frames = max(frames, min_frames)
        spoken = [(cursor, cursor + round(seconds_wav(clip)*FPS), shot["narration"])]
        files = {cursor: clip}
        cards = (finishing.phrase_cues(spoken, files, voice.pronunciations)
                 if directed and not shot.get("caption_phrases") else None)
        captions = cards or readable_cues(spoken, shot.get("caption_phrases", []), files, voice.pronunciations)
        if check_speed:
            captions = fit_caption_cues(captions, cursor + frames, scene, FPS)
        voice.previous = clip
        return spoken, files, captions, frames
    pace = shot.get("pace", 1)
    allow_retime = check_speed and not lock_speed
    attempts = (pace, .8) if allow_retime and pace > .8 else (pace,)
    reason = "Altyazı"
    prior = getattr(voice, "previous", None)
    for speed in attempts:
        if speed != pace:
            if getattr(voice, "speaker", None):
                voice.previous = prior
            notify(f"Sahne {scene} · {reason} için anlatım yavaşlatılıyor")
        spoken, files, seconds = speech_timeline(spoken_audio(voice, {**shot, "pace": speed}), cursor)
        frames = max(min_frames, narration_frames(seconds))
        cards = (finishing.phrase_cues(spoken, files, voice.pronunciations)
                 if directed and voice.narrator == "ema" and not shot.get("caption_phrases") else None)
        captions = cards or readable_cues(spoken, shot.get("caption_phrases", []),
                                 files if voice.narrator == "ema" else None, voice.pronunciations)
        if check_delivery and voice.narrator == "ema" and speed != attempts[-1]:
            lines = voice_review.scene(spoken, files, voice.pronunciations, FPS, cursor, None)
            if any(row.get("word_source") == "ema" and row["words"] >= 8
                   and row["words_per_second"] > 4 for row in lines):
                reason = "Konuşma temposu"
                continue
        if check_speed:
            try:
                captions = fit_caption_cues(captions, cursor + frames, scene, FPS)
            except CaptionTimingError:
                if speed == attempts[-1]:
                    raise
                continue
        if speed != pace:
            shot["pace"] = speed
        if (getattr(voice, "speaker", None) or getattr(voice, "channel_voice", None)) and not shot.get("caption_phrases"):
            captions = finishing.align_pauses(captions, files)
        return spoken, files, captions, frames


def fit_documentary_photo(source, target, region=None, caption_above=False):
    foreground = ""
    if region:
        left, top, right, bottom = region
        foreground = (
            f"crop=max(2\\,iw*{right - left:.6f}):max(2\\,ih*{bottom - top:.6f}):"
            f"iw*{left:.6f}:ih*{top:.6f},"
        )
    # Keep the whole selected area visible when the reading band is above the artwork.
    height = 810 if caption_above else 1000
    placement_y = "max(395,(H-h)/2)" if caption_above else "(H-h)/2"
    ff(
        "-i",
        source,
        "-filter_complex",
        "split[back][front];[back]scale=720:1280:force_original_aspect_ratio=increase,"
        "crop=720:1280,boxblur=28:2,eq=brightness=-0.18[bg];"
        f"[front]{foreground}scale=680:{height}:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=x='(W-w)/2':y='{placement_y}'",
        "-frames:v",
        "1",
        target,
    )


def reframe_video(source, destination, dx, dy, size=(720, 1280)):
    # Leave enough original picture beyond each shifted edge to cover the output.
    w, h = size
    filters = (
        f"scale={w + 2 * abs(dx)}:{h + 2 * abs(dy)}:"
        "force_original_aspect_ratio=increase:force_divisible_by=2,"
        f"crop={w}:{h}:(iw-ow)/2-({dx}):(ih-oh)/2-({dy}),setsar=1"
    )
    ff("-i", source, "-vf", filters, "-c:v", "libx264", "-pix_fmt", "yuv420p", destination)


def settle_motion(durations, target, *, reserved=0):
    """Give each continuous shot at most a fifth of a second for the action to land."""
    if not durations:
        return durations
    shortfall = target*FPS-sum(durations)-reserved
    # Keep the original timing if the voice needs a rewrite, or the target is met.
    if shortfall<=0 or sum(durations)+reserved+len(durations)*(FPS//5)<DURATION_LIMITS[target][0]*FPS:
        return durations
    return [n+min(max(0,240-n),FPS//5,(shortfall+i)//len(durations)) for i,n in enumerate(durations)]


def time_assembly(durations, target):
    """Use extra time for moving shots, never cut a word or freeze a finished take."""
    remaining = target * FPS - sum(durations)
    # Allow the animated reactions and physical close-ups to share the spare time.
    # Bound total silence relative to the film instead of a fixed second per cut.
    if remaining < 0 or max(durations) > 240 or remaining > target * FPS / 5:
        reason = "kısalt" if remaining < 0 or max(durations) > 240 else "genişlet"
        raise QualityFailure(
            f"Sesli plan {sum(durations)/FPS:.2f} sn, hedef {target} sn. Anlatımı {reason}. "
            f"Sahne süreleri (sn): {[round(d/FPS, 2) for d in durations]}. Her çekim en fazla 10 sn.",
            category="plan_duration",
        )
    result = list(durations)
    while remaining:
        available = [i for i, n in enumerate(result) if n < 240]
        if not available:
            raise QualityFailure("3B çekim süresi hedefi karşılamıyor.", category="plan_duration")
        for i in reversed(available):
            result[i] += 1
            remaining -= 1
            if not remaining:
                break
    return result


@speech_batch()
def check_story_timing(story, cache, project, animated, notify):
    """Use the same cached speech and caption timings as the edit, before drawing any pictures."""
    target = project.get("target_seconds")
    if target not in DURATION_LIMITS:
        return
    voice = Voice(project["language"], cache, story.get("narrator"), story.get("pronunciations", ()))
    voice.continuity = bool(getattr(voice, "speaker", None))
    whole_voice.prepare(voice, story["shots"], turn=(story.get("narrative") or {}).get("turn"))
    cursor, issues, durations = 0, [], []
    for i, shot in enumerate(story["shots"]):
        moving = i in animated and shot.get("kind") == "illustration" and not shot.get("cutout")
        minimum = take_floor(TAKE_SECONDS, "generated_video") if moving else 0
        # The assembler keeps the full procedural take, even when the voice stops sooner.
        if (i in animated and shot.get("kind") == "diagram" and not shot.get("asset_number")
                and shot.get("piston_view") in (*piston.STROKES, "v_layout", "v_drive")):
            minimum = math.ceil(piston.FRAMES / 1.35)
        directed = bool(story.get("finish"))
        if directed and voice.narrator == "ema" and shot.get("pace", 1) == 1:
            shot["pace"] = .92
        _, files, _, frames = captioned_narration(
            voice, shot, cursor, minimum, i + 1, story.get("check_caption_speed", False), notify, check_delivery=True,
            directed=directed,
        )
        if i == len(story["shots"])-1 and shot.get("cadence"):
            room = DURATION_LIMITS[target][1]*FPS - cursor - frames
            narrative = bool(story.get("narrative"))
            frames += finishing.release_frames(shot["cadence"], files, frames, room, narrative=narrative)
            if narrative and shot["cadence"] in ("resolve", "reflect") and files:
                end = finishing.speech_end(files[max(files)])
                if end is not None and frames - (max(files)-min(files)) < (end + .55)*FPS:
                    raise QualityFailure("Son cümleden sonra sonuç için yer kalmadı. Gelişmedeki bir "
                                         "ayrıntıyı kısalt ve kapanış cümlesini koru.", category="plan_duration")
            shot["closing_frames"] = frames
        cursor += frames
        durations.append(frames)
        # Flag the full-take average. Do not constrain a deliberate slow-motion request.
        if moving and TAKE_SECONDS * FPS / frames < 0.80 and not re.search(
                r"\b(?:ağır çekim\w*|yavaş çekim\w*|slow[ -]motion)\b", project.get("brief", ""), re.I):
            issues.append(dict(scene=i + 1, category="shot_duration",
                               narration_ms=round(frames * 1000 / FPS),
                               detail=f"Anlatımla birlikte {frames / FPS:.2f} sn, çekim {TAKE_SECONDS:.2f} sn. "
                                      "Eylemi ve sonucu koruyarak yalnız bu sahnenin sözünü dört saniyenin altına kısalt."))
    if issues:
        raise QualityFailure(json.dumps(issues, ensure_ascii=False), category="shot_duration")
    if (project.get("construct_scene") or (story.get("finish") and all(
            s.get("render_method") in ("web","three","constructed") for s in story["shots"]))
            ) and not project.get("recorded_narration") and not getattr(voice, "passages", None):
        if (project.get("construct_scene") and getattr(voice, "channel_voice", None)
                and not project.get("current_version")):
            durations = time_assembly(durations, target)
        elif story.get("arc"):
            # Keep the ending chosen above. Spend spare time on earlier motion.
            durations = settle_motion(durations[:-1], target, reserved=durations[-1]) + durations[-1:]
        else:
            durations = settle_motion(durations,target)
        cursor = sum(durations)
    low, high = DURATION_LIMITS[target]
    if not low <= cursor / FPS <= high:
        remedy = ("Sonucu ayrı bir detay çekiminde göster veya anlatımı genişlet." if cursor / FPS < low
                  else "Anlatımı kısalt. Gelişmedeki tekrarları çıkar ve kapanışın anlamını koru.")
        raise QualityFailure(f"Sesli plan {cursor / FPS:.2f} sn, hedef {target} sn. {remedy}", category="plan_duration")
    return durations


def scene_timing(cues, frames, length, full_take, action):
    """Keep speech windows, source length and the observed event separate. A cue is not a duration."""
    timing = {"speech_seconds": round(sum(end - start for start, end, _ in cues) / FPS, 3),
              "edit_seconds": round(frames / FPS, 3)}
    if length:
        timing["source_seconds"] = round(length, 3)
        if full_take:
            timing["mean_speed"] = round(length * FPS / frames, 3)
    if action and action.get("state") == "visible" and action.get("source_seconds") is not None:
        timing["event_at_seconds"] = round(action["source_seconds"], 3)
    if interval := (action or {}).get("visible_interval"):
        timing["observed_action_seconds"] = round(interval["end"] - interval["start"], 3)
        timing["sample_step_seconds"] = round(interval["step"], 3)
    return timing


def mechanical_cues(spoken, files, pronunciations, fallback, scene_end, number):
    """Preserve the recorded speech and fall back when short phrases would flash."""
    cards = readable_cues(spoken, speech_files=files, pronunciations=pronunciations, mechanical=True)
    if not cards or any(b-a < .85*FPS for a,b,_ in cards):
        return fallback
    try:
        cards = fit_caption_cues(cards, scene_end, number, FPS)
    except CaptionTimingError:
        return fallback
    return finishing.align_pauses(cards, files) if files else cards


def caption_positions(story, scene_map, scene_cues, title_on_screen, observations, placement_locked,
                      *, assemblies=()):
    social = story.get("social_caption_layout", False)
    cutaway = bool(assemblies and social and not story.get("chapters"))
    if cutaway and not placement_locked:
        from .bench_spec import TWIN_CAMERAS
        if all(view in TWIN_CAMERAS for view in assemblies):
            # These cameras reserve a common strip. Keep checking it for conflicts,
            # but never jump below the crank at a cut or on a missing observation.
            for shot in story["shots"]:
                shot["caption_position"] = "upper"
            placement_locked = True
    caption_styles = []
    for i, (shot, scene, cues) in enumerate(zip(story["shots"], scene_map, scene_cues, strict=True)):
        position = shot.get("caption_position","lower")
        edit = scene.get("edit", {})
        reserved = bool((title_on_screen and scene["start"] < 3)
                        or (edit.get("label") and edit.get("overlay") == "remotion"))
        if not cutaway and story.get("adaptive_captions") and social and shot.get("kind") != "documentary":
            chapter = story["chapters"][i] if story.get("chapters") else None
            decision, band = caption_focus.compose(shot, cues, (observations or {}).get(str(i+1)), chapter,
                    title=reserved, locked=placement_locked)
            if not chapter and story.get("edit_version") == "rhythm-2":
                band["compact"] = True
            scene.update(caption_focus=decision, caption_band=band)
            position = shot["caption_position"] = decision["position"]
        elif observations:
            decision = caption_focus.layout(shot, cues, observations.get(str(i+1)),
                locked=placement_locked, title=reserved, cutaway=cutaway)
            scene["caption_focus"] = decision
            if decision["status"] == "moved":
                position = shot["caption_position"] = decision["position"]
        font = shot.get("caption_size",37)
        caption_styles.extend([(font,position)]*len(cues))
        visual_edit = [scene["picture_sha256"], title_on_screen if i == 0 else story["title"],
                       shot["narration"],font,cues]
        if position != "lower":
            visual_edit.append(position)
        signature = [cues,font,position,social]
        if cutaway:
            signature.append("mechanical-v2")
            visual_edit.append("mechanical-v2")
        if "caption_band" in scene:
            signature.append(scene["caption_band"])
            visual_edit.append(scene["caption_band"])
        scene["review_sha256"] = hashlib.sha256(json.dumps(visual_edit).encode()).hexdigest()
        scene["caption_sha256"] = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    return caption_styles


def motion_layer(plan, index, count, colors, cache, work, vid, size, frames):
    """Animate only the pre-approved text or transition. Never alter the speech timeline."""
    from pathlib import Path
    root = os.environ.get(remotion.ENV)
    if not root or not colors:
        return vid
    sweep = plan["frames"] if plan["transition"] == "wipe" else 0
    label = plan.get("label", "")
    if not sweep and not label:
        return vid
    start = plan.get("start", 0)
    # A late callout has its own clock. A wipe starts on the cut itself.
    settings = dict(label=label, palette=colors, frames=plan.get("duration", sweep),
                    type=("accent" if index else "title") if label else "sweep",
                    count=count, index=index+1, sweep=sweep if not start else 0)
    output = work / f"graphic{index}.mp4"
    try:
        layer = remotion.overlay(Path(root), settings, cache)
        ff("-i", vid, "-i", layer, "-filter_complex",
           f"[1:v]scale={size[0]}:{size[1]},format=rgba,setpts=PTS-STARTPTS+{start}/{FPS}/TB[fg];"
           "[0:v][fg]overlay=eof_action=pass:repeatlast=0[v]",
           "-map", "[v]", "-an", "-frames:v", str(frames), "-c:v", "libx264", "-preset", "fast",
           "-crf", "15", "-pix_fmt", "yuv420p", output)
        if int(probe(output)["streams"][0]["nb_frames"]) != frames:
            raise ValueError("Hareketli yazı çekim süresini değiştirdi.")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, KeyError, IndexError) as error:
        logging.getLogger(__name__).warning("Remotion katmanı hazırlanamadı (%s).", type(error).__name__)
        plan["overlay"] = "fallback"
        return vid
    plan["overlay"] = "remotion"
    return output


@speech_batch()
def assemble(story, media, output, cache, language, narration_audio, notify, recorded=None, *,
             platform_exports=False, inspect_motion=None, caption_checks=None, observation=None,
             inspect_layout=None, placement_locked=False, locks=None, previous_scenes=(), checkpoint=None):
    output.mkdir(parents=True, exist_ok=True)

    def finish(timeline):
        return finish_mix(story, media, output, language, narration_audio, platform_exports, caption_checks,
                          observation, inspect_layout, placement_locked, locks, previous_scenes, checkpoint,
                          **timeline)

    if checkpoint and checkpoint.mix:
        return finish(checkpoint.mix)
    voice = Voice(language, cache, story.get("narrator"), story.get("pronunciations", ()))
    subtitles = []
    scene_cues = []
    scene_map = []
    cursor = 0
    opening = story["shots"][0]
    directed = story.get("finish") == "studio-v1"
    rhythm = directed and story.get("edit_version") in ("rhythm-1", "rhythm-2")
    colors = film_look.PALETTES.get(story.get("film_look", {}).get("palette")) if directed else None
    hd = (directed and any(s.get("source_method") in ("web","three") for s in media)
          or any((s.get("camera") or {}).get("assembly") for s in media))
    size = (1080, 1920) if hd else (720, 1280)
    from . import channel_studio
    views = [(item.get("camera") or {}).get("assembly") for item in media]
    mechanical = channel_studio.FULL_3D.get() and any(views) and not locks
    mix_scenes = []
    check_caption_speed = story.get("check_caption_speed", False)
    title_on_screen = story["title"]
    if opening.get("piston_view") in STROKES and opening.get("kind") == "diagram" and not opening.get("asset_number"):
        title_on_screen = ""
    if narration_audio and (not recorded or len(recorded["groups"]) != len(story["shots"])):
        raise ValueError("Ses kaydı için zamanlanmış konuşma dökümü gerekli.")
    if not narration_audio:
        whole_voice.prepare(voice, story["shots"], locks, previous_scenes,
                            turn=(story.get("narrative") or {}).get("turn"))
    if checkpoint:
        scratch = checkpoint.folder / "mix"
        scratch.mkdir()
        # cmd.exe and FFmpeg both need a normal (non-device) working directory.
        scratch = Path(str(scratch).removeprefix("\\\\?\\")) if os.name == "nt" else scratch
    with (nullcontext(scratch) if checkpoint else media_scratch(output)) as temp:

        work = Path(temp)
        videos = []
        audios = []
        for i, (shot, source) in enumerate(zip(story["shots"], media, strict=True)):
            voice.protected_scene = i + 1 if preservation.includes(locks or {}, i + 1, "sound") else None
            performance_info = {}
            if getattr(voice, "speaker", None) and not narration_audio:
                # A protected revision must hit its original cache even after a different lead-in.
                voice.locked_link = previous_scenes[i].get("voice_link") if voice.protected_scene else None
                voice.continuity = not voice.protected_scene or bool(voice.locked_link)
                prior = voice.previous
                if voice.continuity:
                    performance_info["voice_link"] = voice.voice_link()
            first_cue = len(subtitles)
            speech_files = {}
            notify("Ses ve kurgu", 56 + int(25 * i / len(media)))
            metadata = probe(source["path"])
            length = float(metadata["format"]["duration"]) if source["video"] else None
            # A short supplied shot often contains one whole action. Leave its ending in the edit.
            fit_short_clip = bool(source.get("fit_short_clip") and length and length <= 8 + 1 / FPS)
            if narration_audio:
                groups = recorded["groups"]
                frames = recorded_frames(recorded, i, cursor)
                spoken_cues = []
                for cue in groups[i]:
                    begin = max(cursor, round(cue["start"] * FPS))
                    end = min(cursor + frames, round(cue["end"] * FPS))
                    if end > begin:
                        spoken_cues.append((begin, end, cue["text"]))
                captions = readable_cues(spoken_cues, shot.get("caption_phrases", []))
                if check_caption_speed:
                    captions = fit_caption_cues(captions, cursor + frames, i + 1, FPS)
            else:
                min_frames = take_floor(length, source.get("source_method")) if fit_short_clip else 0
                if source.get("motion_frames"):
                    min_frames = max(min_frames,source["motion_frames"])
                if i == len(media)-1 and shot.get("cadence"):
                    min_frames = max(min_frames, shot.get("closing_frames", 0))
                spoken_cues, files, captions, frames = captioned_narration(
                    voice, shot, cursor, min_frames, i + 1, check_caption_speed,
                    lambda stage: notify(stage, 56 + int(25 * i / len(media))),
                    lock_speed=bool(voice.protected_scene), directed=directed,
                )
                if voice.narrator == "ema" or i + 1 in getattr(voice, "passages", {}):
                    speech_files = files
                if performance_info:
                    performance_info["performance"] = voice.speaker.report(files.values(), prior)
                parts = []
                for j, wav in enumerate(files.values()):
                    dest = work / f"a{i}_{j}.wav"
                    shutil.copyfile(wav, dest)
                    parts.append(dest)
                audio = work / f"sound{i}.wav"
                ff(
                    "-f",
                    "concat",
                    "-safe",
                    "1",
                    "-i",
                    join_list(work, f"voice{i}.txt", parts),
                    "-af",
                    "apad",
                    "-t",
                    f"{frames / FPS:.8f}",
                    "-c:a",
                    "pcm_s16le",
                    audio,
                    cwd=work,
                )
                audios.append(audio)
            if (mechanical and story.get("social_caption_layout") and not shot.get("caption_phrases")
                    and not placement_locked and not story.get("chapters")):
                captions = mechanical_cues(spoken_cues, None if narration_audio else files,
                                           voice.pronunciations, captions, cursor+frames, i+1)
            subtitles.extend(captions)
            anchor = spoken_anchor(source.get("action"), spoken_cues, cursor, speech_files, voice.pronunciations)
            cue = spoken_time(shot.get("action_cue") or "", spoken_cues, cursor, speech_files, voice.pronunciations)
            speech_review = []
            if not narration_audio:
                speech_review = voice_review.scene(spoken_cues, files, voice.pronunciations, FPS, cursor, cue)
            clock_onset = None
            if shot.get("sound") == "clock_start" and speech_files:
                clock_onset = anchor[1] if anchor else spoken_time(
                    shot.get("action_cue", ""), spoken_cues, cursor, speech_files, voice.pronunciations)
            tracks = [
                {"kind": kind, "start": cues[0][0] / FPS, "end": cues[-1][1] / FPS}
                for kind, cues in (("narration", spoken_cues), ("captions", captions)) if cues
            ]
            vid = work / f"shot{i}.mp4"
            documentary_photo = source.get("documentary") and not source["video"]
            region = shot.get("detail_region") if shot.get("detail_crop") else None
            caption_position = shot.get("caption_position", "lower")
            if caption_position == "above_artwork" and not documentary_photo:
                caption_position = shot["caption_position"] = "upper"
            if documentary_photo and (not shot.get("detail_crop") or region):
                fitted = work / f"full{i}.jpg"
                fit_documentary_photo(source["path"], fitted, region, caption_position == "above_artwork")
                source = {**source, "path": fitted}
            offset = (shot.get("offset_x", 0), shot.get("offset_y", 0))
            focus = (0.5, 0.5)
            if documentary_photo and shot.get("detail_crop"):
                # Choose the original pixels before narrowing landscape artwork to a vertical frame.
                if not region:
                    focus = tuple(0.5 - v / 0.6 for v in offset)
                offset = (0, 0)
            full_take = fit_short_clip and length <= frames / FPS * 1.35
            synced_at = render_video(
                source["path"],
                frames,
                source["video"],
                vid.name,
                work,
                size,
                bool(i % 2),
                length,
                focus,
                anchor,
                full_take,
                hold_still=shot.get("kind") == "diagram" and shot.get("motion_value") == 0,
                allow_setup_hold=shot.get("piston_view") == "power" and shot.get("kind") == "diagram" and not shot.get("asset_number"),
            )
            if videos and shot.get("match_subject"):
                from .framing import match_offset

                offset = match_offset(videos[-1], vid) or offset
            dx = 2 * round(offset[0] * size[0] / 2)
            dy = 2 * round(offset[1] * size[1] / 2)
            if dx or dy:
                shifted = work / f"shift{i}.mp4"
                reframe_video(vid, shifted, dx, dy, size)
                vid = shifted
            measurement = inspect_motion(shot, source, vid, i + 1, cursor / FPS, frames / FPS) if inspect_motion else None
            transition_from = None
            continuous = directed and (shot.get("join") == "continue" or (
                i and shot.get("orbit_take") and story["shots"][i-1].get("orbit_take")))
            edit = {}
            if rhythm:
                if preservation.includes(locks or {}, i+1, "visual"):
                    edit = dict(previous_scenes[i].get("edit", {}))
                else:
                    accent = spoken_time(shot.get("accent") or "", spoken_cues, cursor, speech_files, voice.pronunciations)
                    edit = finishing.edit_plan(story, i, frames, continuous, synced_at if synced_at is not None else cue,
                                               accent, title_on_screen,
                                               captions=[(a-cursor, b-cursor, line) for a,b,line in captions])
            transition = edit.get("transition", shot.get("transition"))
            if videos and not continuous and transition in ("dissolve", "fade", "wipe"):
                edited = work / f"transition{i}.mp4"
                if transition == "fade":
                    ff(
                        "-i",
                        vid,
                        "-vf",
                        "fade=t=in:d=0.32",
                        "-an",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        edited,
                    )
                else:
                    previous = work / f"last{i}.png"
                    ff("-sseof", "-0.06" if edit else "-0.09", "-i", videos[-1], "-frames:v", "1", previous)
                    transition_from = digest(previous)
                    ff(
                        "-i",
                        vid,
                        "-loop",
                        "1",
                        "-framerate",
                        str(FPS),
                        "-i",
                        previous,
                        "-filter_complex",
                        finishing.transition_filter(edit) if edit else
                        "[1:v]format=yuva420p,fade=t=out:d=0.36:alpha=1[old];[0:v][old]overlay=shortest=1[v]",
                        "-map",
                        "[v]",
                        "-frames:v",
                        str(frames),
                        "-an",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        edited,
                    )
                vid = edited
            if edit and edit.get("overlay", "auto") != "fallback":
                locked = preservation.includes(locks or {}, i+1, "visual")
                if not locked or edit.get("overlay") == "remotion":
                    edit.pop("overlay", None)
                    vid = motion_layer(edit, i, len(media), colors, cache, work, vid, size, frames)
                if edit.get("overlay") == "remotion" and i == 0:
                    title_on_screen = ""
                elif edit.get("overlay") == "fallback":
                    notify(f"Sahne {i+1} · Remotion katmanı kullanılamadı, temel kurgu korundu.", 80)
            videos.append(vid)
            cover = output / f"scene-{i + 1}.jpg"
            extract_frame(vid, cover, min(0.3, frames / FPS / 2), 320)
            cues = [(start - cursor, end - cursor, text) for start, end, text in subtitles[first_cue:]]
            scene_cues.append(cues)
            picture_digest = digest(vid)
            scene_map.append(
                {
                    "number": i + 1,
                    **({"edit":edit} if edit else {}),
                    **({"routing":shot["routing"]} if shot.get("routing") else {}),
                    **({"camera_plan":source["camera_plan"]} if source.get("camera_plan") else {}),
                    "source_detail": source_detail.measure(metadata, source, shot, dx, dy, output_width=size[0]),
                    **({"speech_review": speech_review} if speech_review else {}),
                    "voice_files": {} if narration_audio else voice_fingerprints(files),
                    **performance_info,
                    "picture_sha256": picture_digest,
                    "start": cursor / FPS,
                    "end": (cursor + frames) / FPS,
                    "narration": shot["narration"],
                    "tracks": tracks,
                    "timing": scene_timing(spoken_cues, frames, length, full_take, source.get("action")),
                    "image": cover.name,
                    "animated": source["video"],
                    **({"picture_motion": measurement} if inspect_motion else {}),
                    **({"clock_onset": clock_onset} if clock_onset is not None else {}),
                    **({"effect_onset":cue} if shot.get("sound") in ("wood","latch","impact","metal") and cue is not None else {}),
                    **({"flat_reframing": source["flat_reframing"]} if source.get("flat_reframing") else {}),
                    **({"source_method": source["source_method"]} if source.get("source_method") else {}),
                    **({k:source[k] for k in ("program_kind","program_sha256","renderer") if k in source}),
                    **({"transition_from_sha256": transition_from} if transition_from else {}),
                    **({"excerpt": source["excerpt"]} if source.get("excerpt") else {}),
                    **({"fit_short_clip": True} if fit_short_clip else {}),
                    **(
                        {"narration_edit": source["narration_edit"]}
                        if source.get("narration_edit")
                        else {}
                    ),
                    **(
                        {"action": {**source["action"], "target_seconds": synced_at}}
                        if source.get("action")
                        else {}
                    ),
                }
            )
            cursor += frames
            timing = dict(scene_map[-1])
            if mechanical and views[i] and not source.get("reused_source"):
                timing["assembly"] = views[i]
                if (views[i] == "return" and i == len(media)-1 and channel_studio.playful()
                        and getattr(voice, "channel_voice", None) == "af_conversational" and not narration_audio
                        and len(spoken_cues)>1 and re.search(r"\b(sorry|apologi[sz]e)\b", spoken_cues[0][2], re.I)
                        and re.search(r"\b(tire|tyre|wheel)s?\b", opening["narration"], re.I)):
                    timing["comeback"] = (spoken_cues[-1][0] - spoken_cues[0][0])/FPS - .31
            mix_scenes.append(timing)
        finish_speech()
        timeline = dict(scene_map=scene_map, scene_cues=scene_cues, mix_scenes=mix_scenes, subtitles=subtitles,
                        cursor=cursor, videos=videos, audios=audios, title_on_screen=title_on_screen,
                        directed=directed, rhythm=rhythm, mechanical=mechanical, size=size, colors=colors)
        if checkpoint:
            checkpoint.ready(timeline)
        return finish(timeline)


def finish_mix(story, media, output, language, narration_audio, platform_exports, caption_checks,
               observation, inspect_layout, placement_locked, locks, previous_scenes, checkpoint, *,
               scene_map, scene_cues, mix_scenes, subtitles, cursor, videos, audios, title_on_screen,
               directed, rhythm, mechanical, size, colors):
    """Finish an already timed edit without calling a renderer or a narrator."""
    from . import channel_studio

    work = videos[0].parent
    if os.name == "nt":
        work = Path(str(work).removeprefix("\\\\?\\"))
    if observation is not None:
        from .quality import observation_sheets, opening_strip

        observation_sheets(videos, scene_map, observation)
        opening_strip(videos, scene_map, observation)
        first = story["shots"][0]
        if (scene_map[0]["end"] >= 2 and first.get("kind") == "diagram"
                and first.get("piston_view") in piston.STROKES and not first.get("asset_number")
                and media[0].get("source_method") != "blender"
                and not first.get("offset_x") and not first.get("offset_y")):
            opening_strip(videos, scene_map, observation, detail=True)
    social = story.get("social_caption_layout", False)
    observations = inspect_layout(scene_map) if social and inspect_layout else {}
    assemblies = [(item.get("camera") or {}).get("assembly") for item in media] if mechanical else ()
    caption_styles = caption_positions(story, scene_map, scene_cues, title_on_screen, observations,
                                       placement_locked, assemblies=assemblies)
    bands = [dict(scene["caption_band"], start=round(scene["start"]*FPS), end=round(scene["end"]*FPS))
             for scene in scene_map if scene.get("caption_band")]
    if bands and bands[0].get("chapter") and bands[0]["start"] == 0:
        title_on_screen = ""
    diagrams = mix_scenes if mechanical and language == "en" else ()
    write_captions(
        work, subtitles, title_on_screen, (720, 1280), columns=24,
        styles=caption_styles, margins=(65, 108, 220), social=story.get("social_caption_layout", False), colors=colors,
        bands=bands, balanced=rhythm or mechanical, diagrams=diagrams, mechanical_scenes=mix_scenes if mechanical else (),
    )
    args = ["-f", "concat", "-safe", "1", "-i", join_list(work, "video.txt", videos)]
    if narration_audio:
        args += ["-i", narration_audio]
    else:
        args += ["-f", "concat", "-safe", "1", "-i", join_list(work, "audio.txt", audios)]
    samples = round(cursor / FPS * 48000)
    for scene, effect in zip(scene_map, write_effects(work / "effects.wav", story, mix_scenes), strict=True):
        if effect is not None:
            scene["tracks"].append(effect)
    args += ["-i", work / "effects.wav"]
    mix_inputs = ["[1:a]", "[2:a]"]
    music_tracks = write_music(work / "music.wav", story, mix_scenes)
    if music_tracks:
        args += ["-i", work / "music.wav"]
        mix_inputs.append("[3:a]")
        for index, track in music_tracks:
            scene_map[index]["tracks"].append(track)
    preservation.stamp_audio(scene_map, audios, narration_audio, work / "effects.wav",
                             work / "music.wav" if music_tracks else None)
    preservation.verify(locks, previous_scenes, scene_map)
    chatter = any(t.get("engine") == CHATTERBOX for s in scene_map for t in s.get("performance", ()))
    mix = (finishing.mix_graph(mix_inputs, samples, duck=rhythm or mechanical, extra_headroom=chatter)
           if directed or mechanical else
           f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0,"
           f"{master_audio(samples)}[mix]")
    branded = channel_studio.stage_logo(work)
    video_map = ["-map", "0:v:0", "-vf", "ass=baslik-ve-altyazi.ass"]
    if branded:
        args += ["-i", "wordmark.png"]
        branding = channel_studio.overlay(size[0])
        mix += ";" + branding.replace("[logo]", f"[{len(mix_inputs)+1}:v]") + ";[branded]ass=baslik-ve-altyazi.ass[final]"
        video_map = ["-map", "[final]"]
    if not (checkpoint and checkpoint.encoded):
        ff(
            *args,
            "-filter_complex",
            mix,
            *video_map,
            "-map",
            "[mix]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "15" if directed or mechanical else "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "224k" if directed or mechanical else "128k" if platform_exports else "112k",
            "-movflags",
            "+faststart",
            # Without edit lists, B-frame reordering moves the first picture two frames past audio.
            *(("-bf", "0", "-use_editlist", "0", "-maxrate", "25M", "-bufsize", "25M") if platform_exports else ()),
            output / "video.mp4",
            cwd=work,
        )
        if checkpoint:
            checkpoint.rendered(output / "video.mp4", observations)
    if branded:
        from .branding import verify_overlay
        verify_overlay(output / "video.mp4", scene_map)
    if (directed or mechanical) and audios:
        finishing.check_sync(output / "video.mp4", audios, scene_map)
    if story.get("arc") and audios:
        final = scene_map[-1]
        end = finishing.speech_end(audios[-1])
        if end is None:
            raise QualityFailure("Son sahnede konuşma algılanmadı.", category="sound")
        final["voice_tail_ms"] = round((final["end"] - final["start"] - end)*1000)
        if final["voice_tail_ms"] < 100:
            raise QualityFailure("Son sözcüğün bitişi için yeterli süre kalmadı.", category="sound")
    shutil.copyfile(work / "captions.srt", output / "captions.srt")
    if caption_checks is not None and story.get("social_caption_layout"):
        caption_checks.append(caption_contrast(output / "video.mp4", work / "baslik-ve-altyazi.ass", subtitles))
    if platform_exports and story.get("social_caption_layout"):
        variants = output / "platform-render"
        variants.mkdir(exist_ok=True)
        try:
            picture = (["-i", "wordmark.png", "-filter_complex", branding.replace("[logo]", "[1:v]"),
                        "-map", "[branded]", "-c:v", "libx264", "-crf", "15", "-pix_fmt", "yuv420p"]
                       if branded else ["-c:v", "copy"])
            ff("-f", "concat", "-safe", "1", "-i", "video.txt", *picture, "-an", variants / "picture.mp4", cwd=work)
            if branded:
                verify_overlay(variants / "picture.mp4", scene_map)
            write_captions(work, subtitles, title_on_screen, (720, 1280), columns=24, styles=caption_styles,
                           social="tiktok", colors=colors, bands=bands, balanced=rhythm or mechanical,
                           diagrams=diagrams, mechanical_scenes=mix_scenes if mechanical else ())
            shutil.copyfile(work / "baslik-ve-altyazi.ass", variants / "tiktok.ass")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            for name in ("picture.mp4", "tiktok.ass"):
                (variants / name).unlink(missing_ok=True)
            variants.rmdir()
            logging.getLogger(__name__).warning("Platform çıktısının görüntüsü hazırlanamadı: %s", error)
    extract_frame(output / "video.mp4", output / "cover.jpg", min(1, cursor / FPS / 2))
    return scene_map
