"""Run the studio engine in a local subprocess with files for job recovery."""

import csv
import hashlib
import json
import importlib.util
import os
import re
import shutil
import socket
from contextlib import contextmanager, nullcontext
import subprocess
import sys
import tempfile
import textwrap
import time
import traceback
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
if __package__:
    from .archives import PLATFORM_FILES, VERSION_FILES, publication_file_sizes
    from .comfy_models import MODELS, configured_model_directories, device_plan
    from .cuetocut_client import (VISUAL_CLEANUP_PENDING, disk_key, draft_media_manifest, draft_media_metadata,
                                 measure_job_duration, presentation_edit, read_json, stop_child_process, visual_cleanup_endpoint, write_local)
    from .ffmpeg_tools import DOWNLOAD_BYTES as VIDEO_DOWNLOAD_BYTES
    from .local_storage import DeviceBusy, device_slot, file_digest, file_identity, memory_status, physical_memory, protect
else:
    from archives import PLATFORM_FILES, VERSION_FILES, publication_file_sizes
    from comfy_models import MODELS, configured_model_directories, device_plan
    from cuetocut_client import (VISUAL_CLEANUP_PENDING, disk_key, draft_media_manifest, draft_media_metadata,
                                measure_job_duration, presentation_edit, read_json, stop_child_process, visual_cleanup_endpoint, write_local)
    from ffmpeg_tools import DOWNLOAD_BYTES as VIDEO_DOWNLOAD_BYTES
    from local_storage import DeviceBusy, device_slot, file_digest, file_identity, memory_status, physical_memory, protect

from cuetocut.engine.duration import SHOT_COUNTS
from cuetocut.engine.ema_assets import EMA_FILES, EMA_REPO, cached_ema_files, installed_ema_files, valid_ema_file


def save(path, value):
    write_local(path, json.dumps(value, ensure_ascii=False, allow_nan=False).encode())


def concise(value, limit):
    value = value.strip()
    if len(value) <= limit:
        return value
    return value[:limit - 1].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"


def scene_details(scene, duration_ms):
    start = round(scene["start"] * 1000)
    end = min(round(scene["end"] * 1000), duration_ms)
    result = {"number": scene["number"], "start_ms": start, "end_ms": end, "narration": scene["narration"][:300]}
    tracks = []
    for item in scene.get("tracks", ()):
        begin = max(start, round(item["start"] * 1000))
        finish = min(end, round(item["end"] * 1000))
        if begin < finish:
            tracks.append({"kind": item["kind"], "start_ms": begin, "end_ms": finish})
    if tracks:
        result["tracks"] = tracks
    return result


def revision_changes(manifest, previous, notes):
    from cuetocut.preferences import compare_manifests

    targets = {number for note in notes for number in note["scenes"]}
    settings = {item["scene"]: item for item in compare_manifests(manifest, previous)}
    current = {scene["number"]: scene for scene in manifest["scenes"]}
    original = {scene["number"]: scene for scene in previous["scenes"]}
    groups = {
        "visual": {"visual", "detail_region", "offset_x", "offset_y"},
        "motion": {"animated", "motion", "action_seconds", "start_x", "start_y", "end_x", "end_y", "arc", "tilt", "width"},
        "narration": {"narration", "pace"},
        "sound": {"sound", "music"},
        "captions": {"caption_size", "caption_position"},
        "edit": {"transition"},
    }
    changes = []
    for number in sorted(current.keys() | original.keys()):
        fields = settings.get(number, {})
        keys = fields.get("preferred", {}).keys()
        aspects = [name for name, values in groups.items() if values.intersection(keys)]
        if number not in original:
            aspects = ["added"]
        elif number not in current:
            aspects = ["removed"]
        else:
            before, after = original[number], current[number]
            if fields.get("different_footage") and "visual" not in aspects:
                aspects.insert(0, "visual")
            old_captions, new_captions = before.get("caption_sha256"), after.get("caption_sha256")
            if old_captions and new_captions and old_captions != new_captions and "captions" not in aspects:
                aspects.append("captions")
            old_length_ms = round((before["end"] - before["start"]) * 1000)
            new_length_ms = round((after["end"] - after["start"]) * 1000)
            if old_length_ms != new_length_ms:
                aspects.append("length")
            old_cut, new_cut = before.get("review_sha256"), after.get("review_sha256")
            if not aspects and old_cut and new_cut and old_cut != new_cut:
                aspects.append("edit")
        if aspects:
            change = {"number": number, "aspects": aspects, "requested": number in targets}
            if fields.get("different_footage") and number in current and current[number].get("reference_scene"):
                change["reference_scene"] = current[number]["reference_scene"]
            changes.append(change)
    return changes


def local_services(config):
    from cuetocut.readiness import local_endpoint

    return local_endpoint(config.OLLAMA_URL) and local_endpoint(config.COMFY_URL)


def cleanup_gpu(path, job, *, interrupt):
    from cuetocut.engine.comfy import release, yield_idle_gpu

    log = path.with_name("cleanup.log")
    try:
        release(job, interrupt=interrupt)
        yield_idle_gpu(strict=True)
        path.with_name(VISUAL_CLEANUP_PENDING).unlink(missing_ok=True)
        log.unlink(missing_ok=True)
    except (OSError, RuntimeError, ValueError):
        try:
            write_local(log, traceback.format_exc(limit=10).encode())
        except OSError:
            pass


def cleanup_stopped_job(path):
    from cuetocut import config
    from cuetocut.readiness import local_endpoint

    if not local_endpoint(config.COMFY_URL):
        return
    pending = read_json(path.with_name(VISUAL_CLEANUP_PENDING))
    if pending is not None and (not isinstance(pending, dict)
                                or pending.get("endpoint") != visual_cleanup_endpoint(config.COMFY_URL)):
        return
    details = json.loads(path.read_text(encoding="utf-8"))
    job = details["job"]
    if not pending and (details.get("existing_only") or details.get("sources_only") or presentation_edit(job)):
        return
    try:
        with device_slot(config.DATA, compute=True):
            cleanup_gpu(path, {"workspace": disk_key(details["scope"]), "project_id": disk_key(job["project"]),
                               "id": disk_key(job["id"])}, interrupt=True)
    except DeviceBusy:
        # The receipt stays available for cleanup when the stopped job resumes.
        return


def voice_cached():
    return bool(installed_ema_files() or cached_ema_files(EMA_FILES))


def download_voice_files():
    from huggingface_hub import hf_hub_download, try_to_load_from_cache

    for name, (size, digest) in EMA_FILES.items():
        cached = try_to_load_from_cache(EMA_REPO, name)
        if valid_ema_file(cached, size, digest):
            continue
        path = hf_hub_download(EMA_REPO, name, token=False, force_download=isinstance(cached, str))
        if not valid_ema_file(path, size, digest):
            raise ValueError("Ses modelinin dosya doğrulaması başarısız.")


def computer_resources():
    details = []
    if memory := physical_memory():
        total, available = memory
        details.append(f"RAM {total / 1024**3:.1f} GiB · Boş {available / 1024**3:.1f} GiB")
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                                 "--format=csv,noheader,nounits"], capture_output=True, timeout=3, check=True,
                                text=True, errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for name, driver, memory in csv.reader(result.stdout.splitlines(), skipinitialspace=True):
            details.append(f"{name} · {int(memory) / 1024:.1f} GiB VRAM · Sürücü {driver}")
    except (OSError, subprocess.SubprocessError, ValueError):
        details.append("NVIDIA ekran kartı veya sürücü bilgisi okunamadı.")
    return details


def check_setup():
    from cuetocut import config, storage
    from cuetocut.engine.voice import ENGLISH_VOICE_NEEDED, windows_english_voice
    from cuetocut.readiness import services

    if os.name == "nt":
        configure_review_device()
    checks = {}

    def check(key, ready, detail, action=None, **fields):
        checks[key] = {"ready": ready, "detail": detail, "action": action if not ready else None, **fields}

    modules = ("websockets", "ema_lightning", "huggingface_hub", "pocket_tts_turkish", "cv2")
    missing = {module for module in modules if importlib.util.find_spec(module) is None}
    core_ready = not missing.intersection({"websockets", "cv2"})
    check("engine", core_ready, "Üretim bileşenleri kurulu." if core_ready else
          "Tam kurulum yerleşik Türkçe ses paketlerini de içerir. Kendi kaydın veya hazır VoxCPM için temel kurulum yeterli.", "engine")
    video_tools = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    install_tools = (f"Video araçlarını kur ile yaklaşık {VIDEO_DOWNLOAD_BYTES / 10**6:.0f} MB indirilir. "
                     "Hazır bir klasörü de seçebilirsin." if os.name == "nt" else
                     "FFmpeg ve FFprobe’u kurup yeniden denetle.")
    check("ffmpeg", not video_tools, install_tools if video_tools else "Video araçları bulundu.", "ffmpeg")
    config.DATA.mkdir(parents=True, exist_ok=True)
    free = storage.free_bytes()
    temporary = storage.free_bytes(tempfile.gettempdir())
    disk_ready = min(free, temporary) >= config.DISK_RESERVE
    disk_detail = (f"Üretim diskinde {free / 1024**3:.1f} GiB, geçici dosya diskinde {temporary / 1024**3:.1f} GiB boş. "
                   f"Her diskte {config.DISK_RESERVE / 1024**3:.1f} GiB boş alan korunur.")
    check("disk", disk_ready, disk_detail if disk_ready else disk_detail + " Alan açıp yeniden denetle.", "disk")
    writer, graphics = services(local_only=True)
    if writer["ready"]:
        deferred = writer.get("on_demand", False)
        check("writer", True, writer["detail"] if deferred else "Konu ve senaryo modeli hazır.",
              model=writer.get("model", "qwen3.5:4b"), on_demand=deferred, model_bytes=writer.get("model_bytes"))
    elif writer.get("local") is False:
        check("writer", False, "Fikir modeli bu bilgisayarda çalışmalı. Kurulum kılavuzundan yerel adresi kontrol et.", "guide")
    elif writer.get("reachable"):
        size = " İndirme yaklaşık 4 GB." if writer["model"] == "qwen3.5:4b" else ""
        check("writer", False, f"{writer['model']} indirilmeli." + size, "pull-writer",
              model=writer["model"], endpoint=config.OLLAMA_URL)
    else:
        check("writer", False, "Ollama’yı bu bilgisayarda kurup aç.", "ollama")
    if graphics["ready"]:
        check("graphics", True, "Görsel ve hareket modelleri ile iş akışları hazır.")
    elif graphics.get("local") is False:
        check("graphics", False, "Görsel üretim aracı bu bilgisayarda çalışmalı. Yerel adresi kontrol et.", "guide")
    elif graphics.get("problem") in ("cpu_mode", "device_unverified"):
        check("graphics", False, graphics["detail"], "comfy-gpu", problem=graphics["problem"])
    elif graphics.get("problem") in ("workflow_incompatible", "workflow_check"):
        check("graphics", False, graphics["detail"], "comfy-update", problem=graphics["problem"])
    elif graphics.get("reachable"):
        missing_graphics = graphics["missing"]
        folders = {path.split("/")[1] for path in missing_graphics}
        sizes = {"models/" + model.path: model.size for model in MODELS}
        total = sum(sizes.get(path, 0) for path in set(missing_graphics))
        estimate = (f"Toplam {total / 10**9:.2f} GB. " if set(missing_graphics) <= sizes.keys() else "")
        check("graphics", False, f"ComfyUI açık. {len(missing_graphics)} model dosyası hazırlanacak. "
              + estimate + "Klasörü seçtiğinde kalan indirmeyi görebilirsin.", "comfy-models", missing=missing_graphics,
              directories=configured_model_directories(config.COMFY_URL, folders=folders) if os.name == "nt" else [])
    else:
        check("graphics", False, "ComfyUI’ı bu bilgisayarda aç ve yeniden denetle.", "comfy")
    device = graphics.get("device")
    if device:
        package, recommendation = device_plan(device, physical_memory())
        checks["graphics"].update(recommended=package, recommendation=recommendation)
    if device and device["type"] != "cpu":
        selected = "ComfyUI ekran kartı · " + device.get("name", device["type"])
        if "vram_total" in device:
            selected += f" · Boş {device['vram_free'] / 1024**3:.1f} / {device['vram_total'] / 1024**3:.1f} GiB"
        checks["graphics"]["detail"] += "\n" + selected
    edit_ready = all(item["ready"] for key, item in checks.items() if key != "graphics")
    common_ready = edit_ready and checks["graphics"]["ready"]
    if {"ema_lightning", "huggingface_hub", "pocket_tts_turkish"}.intersection(missing):
        check("voice", False, "Yerleşik Türkçe ses için Bileşenleri kur ile tam kurulumu tamamla.", "engine")
    elif voice_cached():
        check("voice", True, "Türkçe anlatım modeli diskte hazır.")
    else:
        check("voice", False, "EMA Lightning ses dosyaları üretim diskine indirilir. Yaklaşık 35 MB gerekiyor.", "pull-voice")

    if os.name == "nt":
        try:
            windows_english_voice()
            check("voice_en", True, "Windows İngilizce anlatım sesi hazır.")
        except (OSError, RuntimeError, UnicodeError):
            check("voice_en", False, ENGLISH_VOICE_NEEDED, "windows-speech")
    else:
        english = bool(shutil.which("espeak-ng") or shutil.which("espeak"))
        check("voice_en", english, "İngilizce anlatım sesi hazır." if english else "İngilizce ses için espeak-ng kurulmalı.", "guide")

    edit_languages = [lang for lang, key in (("tr", "voice"), ("en", "voice_en")) if edit_ready and checks[key]["ready"]]
    languages = edit_languages if common_ready else []
    ready = bool(languages)
    edit_recording = False
    if edit_ready:
        from cuetocut.engine.transcription import model_installed, model_path

        edit_recording = model_installed(model_path()) and transcription_tool_available()
    recorded_voice_ready = edit_recording if common_ready else None
    message = ({"tr": "Türkçe üretime hazır", "en": "İngilizce üretime hazır", "tr,en": "Türkçe ve İngilizce üretime hazır"}
               .get(",".join(languages), "Video için hazırlık gerekiyor. CueToCut’ta Üretim hazırlığına bak."))
    if not ready and recorded_voice_ready:
        message = "Kayıtlı anlatımla üretime hazır."
    elif checks["graphics"].get("problem") in ("cpu_mode", "device_unverified"):
        message = "Video için ComfyUI’ı ekran kartıyla aç."
    elif checks["graphics"].get("problem"):
        message = "ComfyUI görsel ve hareket iş akışı hazır değil. Windows’ta Üretim hazırlığına bak."
    if not ready and writer["ready"] and not recorded_voice_ready:
        message = "Fikirler için hazır. " + message
    graphics_free = device.get("vram_free") if device and device["type"] != "cpu" else None
    if not common_ready and (edit_languages or edit_recording):
        message = "Fikirler için hazır. Mevcut medyayla kurgu hazır. " + (
            "Yeni görüntü için ComfyUI’ı ekran kartıyla aç." if checks["graphics"].get("problem") in ("cpu_mode", "device_unverified")
            else "Yeni görüntü için Üretim hazırlığına bak.")
    from cuetocut.engine import spatial, storytelling
    try:
        storytelling.guidance(storytelling.ANIMATION + storytelling.VISUALS)
        blender_ready = bool(spatial.executable())
    except ValueError:
        blender_ready = False
    result = {"ready": ready, "message": message, "edit_languages": edit_languages, "edit_recording": edit_recording,
              "blender_ready": blender_ready,
              "production_languages": languages, "checks": checks, "hardware": computer_resources(),
              "graphics_free_mib": graphics_free // 1024**2 if graphics_free is not None else None}
    if recorded_voice_ready is not None:
        result["recorded_voice_ready"] = recorded_voice_ready
    return result


def script_passages(script, seconds):
    text = " ".join(script.split())
    words = text.split()
    if len(words) < 3:
        raise ValueError("Hazır senaryo için en az üç kelime yaz.")
    sentences = re.split(r"(?<=[.!?…]) +", text)
    if 3 <= len(sentences) <= 8 and all(len(sentence) <= 270 for sentence in sentences):
        return sentences
    count = min(len(words), SHOT_COUNTS[seconds])
    passages = []
    for number in range(count):
        passage = " ".join(words[number * len(words) // count:(number + 1) * len(words) // count])
        passages.extend(textwrap.wrap(passage, width=270, break_long_words=False, break_on_hyphens=False))
    if len(passages) > 8 or any(len(passage) > 270 for passage in passages):
        raise ValueError("Hazır senaryoyu daha kısa cümlelerle düzenle.")
    return passages


QUALITY_FINDINGS = frozenset({"accuracy", "continuity", "visual", "narration", "pacing", "captions", "sound", "technical"})


def recorded_quality_findings(categories):
    # Keep the engine's motion retake category under the Cloud's existing image finding.
    aliases = {"motion":"visual", "spoken_load":"narration", "story_arc":"narration",
               "shot_duration":"pacing", "plan_duration":"pacing"}
    normalized = {aliases.get(kind,kind) for kind in categories if isinstance(kind,str)}
    return normalized & QUALITY_FINDINGS


def summarize_quality_findings(message):
    try:
        findings = json.loads(message)
    except ValueError:
        return None
    if not isinstance(findings, list):
        return None
    categories = set()
    lines = {}
    for item in findings:
        if not isinstance(item, dict) or item.get("severity") not in (None, "blocking"):
            continue
        scene, detail = item.get("scene"), item.get("detail")
        if type(scene) is not int or scene < 0 or not isinstance(detail, str) or not detail.strip():
            continue
        if item.get("severity") == "blocking":
            categories.update(recorded_quality_findings((item.get("category"),)))
        label = f"Sahne {scene}" if scene else "Video geneli"
        line = f"{label} — " + " ".join(detail.split())
        lines.setdefault(line, scene)
    # Show one finding per affected scene before listing further findings from the same scene.
    first = {}
    additional = []
    for line, scene in lines.items():
        if scene in first:
            additional.append(line)
        else:
            first[scene] = line
    details = list(first.values()) + additional
    if not details:
        return "Kalite denetimi bu aşamada tamamlanamadı.", categories
    visible = details[:9]
    # Leave room for the production stage and the extra findings count in the job error.
    line_limit = 1240 // len(visible)
    visible = [concise(line, line_limit) for line in visible]
    if len(details) > len(visible):
        visible.append(f"{len(details) - len(visible)} bulgu daha var.")
    return "\n".join(visible), categories


def source_link(value):
    if not isinstance(value, str) or len(value) > 500 or any(char.isspace() for char in value) or "\\" in value:
        return None
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.hostname and not (url.username or url.password):
            return value
    except ValueError:
        return None
    return None


def verified_media_credit(credit, scene):
    """Match this specific source file or its recorded excerpt to a supported catalog receipt."""
    from cuetocut.engine.research import reuse_license

    proof = credit.get("license_proof")
    if proof not in {"wikimedia_imageinfo", "met_collection_api", "flickr_oembed", "publisher_image_object",
                     "archive_item_metadata", "peertube_api"}:
        return False
    if (credit.get("role") in ("narrator", "sound") or not source_link(credit.get("source"))
            or credit.get("scene") != scene["number"]):
        return False
    original = credit.get("sha256")
    if not isinstance(original, str) or not re.fullmatch(r"[0-9a-f]{64}", original):
        return False
    expected = credit.get("excerpt_sha256") if credit.get("footage_range") else original
    if not expected or expected != scene.get("source_sha256"):
        return False
    try:
        if date.fromisoformat(credit.get("license_checked_on", "")) > date.today():
            return False
    except (TypeError, ValueError):
        return False
    name = credit.get("license")
    label = {"CC0 1.0": "CC0", "Public domain": "PDM"}.get(name, name)
    license_url = credit.get("license_url")
    if not license_url and proof == "wikimedia_imageinfo" and label == "PDM":
        return True
    verified = reuse_license(license_url)
    return bool(verified and verified[0] == label and (
        not label.startswith("CC BY") or (credit.get("artist") or "").strip()
    ))


def style_sample(job, manifest, summary, timing):
    """Only a finished original take with an observed moving scene can represent a style."""
    options = job.get("options") or {}
    style = manifest["story"].get("style")
    seconds = options.get("target_seconds")
    elapsed = (timing or {}).get("elapsed_seconds")
    checks = summary.get("release_checks")
    if (job.get("kind") != "produce" or not style or style == "auto" or seconds not in SHOT_COUNTS
            or options.get("genre") not in ("fiction","factual") or not checks or any(checks.values())
            or summary.get("speech_check",{}).get("pending")
            or any(item["status"] in ("unknown","review") for item in summary.get("caption_focus",{}).values())
            or not summary.get("quality_passed") or type(elapsed) is not int or not 1 <= elapsed <= 4500):
        return None
    methods = {"generated_video", "layers", "water_impact"}
    from cuetocut.engine.art_direction import LOOKS
    if style in LOOKS:
        methods.update({"web", "three"})
    if style == "technical":
        methods.update({"schematic","diagram","library","blender","web","three"})
    if style == "documentary":
        methods.add("catalog")
    for scene in manifest["scenes"]:
        n = scene["number"]
        row = manifest.get("visual_observations",{}).get(str(n),{})
        if (scene.get("animated") and scene.get("source_method") in methods and row.get("risk") == "none"
                and not scene.get("flat_reframing") and scene["end"] - scene["start"] >= 1):
            return dict(style=style, scene=n, genre=options["genre"], target_seconds=seconds, elapsed_seconds=elapsed)


def release_checks(manifest):
    """Scenes that need human review even though a technically valid preview exists."""
    from cuetocut.engine.brief import fits_source

    pending = {"action": [], "continuity": [], "source": []}
    observed = manifest.get("visual_observations", {})
    requested = set(manifest.get("original_required", []))
    for scene, shot in zip(manifest["scenes"], manifest["story"]["shots"], strict=True):
        number = scene["number"]
        action = scene.get("action") or {}
        observation = observed.get(str(number))
        timed = shot.get("action_cue") or action.get("cue")
        comparison = (observation or {}).get("story_check", {})
        if (action.get("state") == "contradicted"
                or (timed and (action.get("state") != "visible" or not action.get("visible_interval")))
                or ((shot.get("visible_result") or comparison) and comparison.get("outcome") != "shown")):
            pending["action"].append(number)
        if (not observation or observation["risk"] != "none" or observation.get("scale_reference")
                or (comparison and comparison.get("continuity") != "consistent")
                or (shot.get("show_character") and observation.get("actor_scale") == "unknown")):
            pending["continuity"].append(number)
        method = scene.get("source_method")
        constraints = dict(shot.get("original_constraints") or {})
        if kind := shot.get("required_media"):
            constraints["required_media"] = kind
        if (constraints or number in requested or 0 in requested or method in ("catalog", "upload", "animated_upload")) and (
            method != "catalog" or (kind and scene.get("animated") is not (kind == "video"))
            or not any(verified_media_credit(c, scene) and fits_source(c, constraints) for c in manifest["credits"])
        ):
            pending["source"].append(number)
    return pending


def review_sources(manifest):
    shots = manifest["story"]["shots"]
    records = {}
    for credit in manifest["credits"]:
        scene = credit.get("scene")
        scenes = [scene] if type(scene) is int and 1 <= scene <= len(shots) else []
        label = credit.get("title")
        link = source_link(credit.get("source")) or source_link(credit.get("url"))
        role = credit.get("role")
        if credit.get("source") == "Kullanıcı yüklemesi":
            kind, label = "upload", "Eklediğin görsel veya klip"
        elif role in ("narrator", "sound"):
            kind = role
        elif scenes:
            kind = "media"
        elif link:
            kind = "reference"
            reference = credit.get("id")
            if reference:
                scenes = [number for number, shot in enumerate(shots, 1) if reference in (shot.get("references") or [])]
        else:
            continue
        if not isinstance(label, str) or not label.strip():
            label = "Kaynak kaydı"
        record = {"kind": kind, "title": concise(label, 180)}
        if kind != "upload":
            for field, limit in (("artist", 180), ("license", 100), ("changes", 240), ("license_proof", 60)):
                if isinstance(credit.get(field), str) and credit[field].strip():
                    record[field] = concise(credit[field], limit)
            if link:
                record["url"] = link
            if license_url := source_link(credit.get("license_url")):
                record["license_url"] = license_url
            checked_on = credit.get("license_checked_on")
            if "license" in record and isinstance(checked_on, str):
                try:
                    record["license_checked_on"] = date.fromisoformat(checked_on).isoformat()
                except ValueError:
                    pass
        key = tuple(record.items())
        previous = records.setdefault(key, {**record, "scenes": []})
        previous["scenes"] = sorted(set(previous["scenes"]).union(scenes))

    selected = []
    remaining = 12 * 1024
    cited = {row["source"] for row in manifest.get("claim_evidence", [])}
    required = {c.get("url") for c in manifest["credits"] if c.get("id") in cited}
    for record in sorted(records.values(), key=lambda item: (item.get("url") not in required, item["kind"] == "reference")):
        size = len(json.dumps(record, ensure_ascii=False).encode()) + 2
        if size <= remaining:
            selected.append(record)
            remaining -= size
        if len(selected) == 24:
            break
    return selected


def media_index(manifest, records):
    """Index only an original whose digest and rights can be tied to the delivered scene."""
    from cuetocut.engine.brief import fits_source

    scenes = {row["number"]: row for row in manifest.get("scenes", [])}
    index = {}
    for number, record in enumerate(records, 1):
        if record["kind"] != "media" or not record.get("url"):
            continue
        matches = []
        for credit in manifest["credits"]:
            scene = scenes.get(credit.get("scene"))
            if (not scene or scene["number"] not in record["scenes"] or scene.get("source_method") != "catalog"
                    or credit.get("source") != record["url"] or credit.get("license") != record.get("license")
                    or credit.get("media_type") not in {"video", "photo"} or not verified_media_credit(credit, scene)):
                continue
            shot = manifest["story"]["shots"][scene["number"]-1]
            view = shot.get("subject_view")
            item = {"sha256": credit["sha256"], "type": credit["media_type"],
                    "view": view if view in {"exterior", "mechanism"} else "other"}
            rules = shot.get("original_constraints") or manifest.get("brief_rules") or {}
            if rules.get("model") and fits_source(credit, rules):
                item["variant"] = concise(" ".join(rules[k] for k in ("family", "model", "year") if k in rules), 90)
            matches.append(item)
        if matches and len({m["sha256"] for m in matches}) == 1:
            index[str(number)] = matches[0]
    return index


def claim_evidence(manifest, records):
    """Refer to the exact source record uploaded with this cut, never a guessed or local URL."""
    urls = {c["id"]:source_link(c.get("url")) for c in manifest["credits"] if c.get("id")}
    rows = []
    for row in manifest.get("claim_evidence", []):
        url = urls.get(row["source"])
        number = next((n for n, record in enumerate(records, 1) if url and record["kind"] == "reference"
                       and record.get("url") == url and row["scene"] in record["scenes"]), None)
        if not number:
            raise ValueError(f"Sahne {row['scene']} için sayısal bilginin kaynak bağlantısı eksik.")
        rows.append({**row, "source": number})
    return rows


def portable_production_record(job, manifest):
    story = manifest["story"]
    options = job.get("options", {})
    models = {"writer_provider": manifest.get("provider"), "narrator": story.get("narrator")}
    if models["writer_provider"] == "ollama":
        models["writer_model"] = os.environ.get("STUDIO_OLLAMA_MODEL", "qwen3.5:4b")[:120]
    if voice := next((credit.get("title") for credit in manifest["credits"] if credit.get("role") == "narrator"), None):
        models["narrator_model"] = voice
    scenes = []
    for scene, shot in zip(manifest["scenes"], story["shots"]):
        scenes.append({**{key: scene[key] for key in ("number", "start", "end", "source_method", "reference_scene", "timing", "diagram_kind", "source_detail", "speech_review", "caption_focus") if key in scene},
                       **{key: shot[key] for key in ("narration", "visual", "motion", "visible_result", "kind", "transition", "sound", "music",
                                                    "caption_position", "caption_size", "reference_shot") if key in shot}})
    sources = []
    for credit in manifest["credits"]:
        item = {key: credit[key] for key in ("id", "title", "artist", "license", "license_url", "license_proof",
                                             "license_checked_on", "asset_sha256", "changes", "role", "scene") if credit.get(key)}
        for key in ("source", "url"):
            if isinstance(credit.get(key), str) and credit[key].startswith("https://"):
                item[key] = credit[key]
        if item:
            sources.append(item)
    record = {"schema_version": 1, "settings": {key: options[key] for key in ("language", "style", "genre", "target_seconds")
                                               if key in options}, "selected_style": story.get("style"),
            "models": {key: value for key, value in models.items() if value}, "scenes": scenes, "sources": sources}
    if manifest.get("preserved"):
        record["preserved"] = manifest["preserved"]
    if speech_check := manifest.get("speech_check"):
        record["speech_check"] = speech_check
    if sequence_review := manifest.get("sequence_review"):
        record["sequence_review"] = sequence_review
    if opening_check := manifest.get("opening_check"):
        record["opening_check"] = opening_check
    if evidence := manifest.get("claim_evidence"):
        record["claim_evidence"] = evidence
    if platform_issue := manifest.get("platform_issue"):
        record["platform_issue"] = platform_issue
    if preference_checks := manifest.get("preference_checks"):
        record["preference_checks"] = preference_checks
    return record


class LocalProduction:
    def __init__(self, job, project_dir, status, *, measure_duration=None, existing_only=False):
        self.job = job
        self.existing_only = existing_only or presentation_edit(job)
        self.project_dir = project_dir
        self.status = status
        self.measure_duration = measure_duration
        self.metrics = None
        self.last_report = ""
        self.retry_progress = None
        self.attempt_progress = 0
        previous = read_json(status) or {}
        self.quality_findings = recorded_quality_findings(previous.get("quality_findings", []))
        self.recent_stages = previous.get("recent_stages", [])[-6:]

    def inputs(self):
        base = self.job["base"]
        previous = None
        notes = []
        if self.job["kind"] == "revise":
            from cuetocut.engine.production import note_scenes, revision_source

            base = disk_key(base)
            path = self.project_dir / "versions" / base / "receipt.json"
            if not path.is_file():
                raise ValueError("Önceki sürüm bu bilgisayarda bulunamadı. Arşivden geri yükle.")
            previous = json.loads(path.read_text(encoding="utf-8"))["manifest"]
            notes = note_scenes([
                {"channel": note.get("channel", "scene"), "start": note["start_ms"] / 1000, "end": note["end_ms"] / 1000,
                 "text": note["body"], "scene": note.get("scene")}
                for note in self.job["comments"]
            ], previous)
        from cuetocut.engine import preservation
        locks = preservation.resolve(self.job.get("revision_locks", {}), previous, notes)
        if locks:
            for scene in previous["scenes"]:
                if preservation.includes(locks, scene["number"], "visual"):
                    revision_source(path.parent, scene)
        project = {
            "id": self.job["project"], "title": self.job["title"], "brief": self.job["topic"], "profile_id": self.job["channel"],
            "current_version": base, "motion": 8, "device_draft": True, **self.job["options"],
        }
        if locks:
            project["revision_locks"] = locks
        if self.job.get("source_links"):
            project["source_links"] = self.job["source_links"]
        if self.job.get("media_history"):
            project["media_history"] = self.job["media_history"]
        if self.job.get("pronunciations"):
            project["pronunciations"] = self.job["pronunciations"]
        script = project.pop("script", None)
        project.pop("scene_guide", None)
        if not previous and not script and self.job.get("scene_guide"):
            from cuetocut.engine.director import validate
            project["scene_guide"] = validate({"shots": self.job["scene_guide"]}, project["target_seconds"])
            if self.job.get("generated_guide"):
                project["generated_guide"] = True
        if script and not any(note["channel"] == "narration" for note in notes):
            project["provided_narration"] = ([shot["narration"] for shot in previous["story"]["shots"]] if previous
                                             else script_passages(script, project["target_seconds"]))
        profile = {
            "id": self.job["channel"], "name": self.job["channel_name"], "concept": self.job["concept"],
            "language": self.job["language"], "examples": "", "platforms": "instagram,tiktok",
        }
        if audience := self.job.get("audience"):
            profile["audience"] = audience
        if media := self.job.get("media"):
            assets = read_json(draft_media_manifest(self.project_dir, media["version"]))
            if not assets or draft_media_metadata(assets) != media["items"]:
                raise ValueError("Taslağa eklenen dosyalar bu bilgisayarda bulunamadı. Yerel taslak dosyalarını kontrol et.")
        else:
            assets = read_json(self.project_dir / "inputs.json") or []
        repair_hint = " Windows’ta Taslak dosyaları → Dosyayı onar ile sağlam kopyayı seç." if media else ""
        for asset in assets:
            path = (self.project_dir / asset["relpath"]).resolve()
            label = f"{concise(asset['filename'], 140)} dosyası" if media else "Bu projeye eklenen yerel medya"
            if path.parent != (self.project_dir / "inputs").resolve() or not path.is_file():
                raise ValueError(f"{label} bulunamadı.{repair_hint}")
            try:
                with path.open("rb") as source:
                    intact = hashlib.file_digest(source, "sha256").hexdigest() == asset["fingerprint"]
            except FileNotFoundError:
                raise ValueError(f"{label} bulunamadı.{repair_hint}") from None
            if not intact:
                raise ValueError(f"{label} değişmiş veya bozulmuş.{repair_hint}")
        if any(asset["kind"] in ("image", "video") for asset in assets):
            project["use_local_media"] = True
        project.pop("existing_only", None)
        project.pop("sources_only", None)
        # A remote request cannot grant rendering capabilities on this device.
        for key in ("auto_direct", "construct_scene", "mixed_scene", "web_scenes", "three_scenes", "blender_scenes"):
            project.pop(key, None)
        if getattr(self, "sources_only", False):
            project["sources_only"] = True
            if project["style"] == "auto" and self.job.get("mode") not in ("hybrid", "cloud"):
                project["style"] = "technical"
        if self.existing_only:
            if self.job["kind"] == "produce":
                if not project.get("use_local_media"):
                    raise ValueError("Mevcut medyayla üretim için projeye bir fotoğraf veya klip ekle.")
                project["motion"] = 0
            elif not presentation_edit(self.job):
                raise ValueError("Görüntüyü değiştiren yorumlar için görsel üretimi hazırla.")
            project["existing_only"] = True
        return project, profile, self.job.get("preferences", []), assets, previous, notes

    def notify(self, stage, progress, *, retry=False):
        from cuetocut import storage

        storage.require_space()
        label = concise(stage, 120)
        if retry and self.retry_progress is not None:
            self.retry_progress = min(self.retry_progress, progress)
        if not retry and self.retry_progress is not None and progress>self.retry_progress:
            # Keep the finding in the quality history, not as the current stage's error.
            self.retry_progress = None
            self.last_report = ""
        # Only the displayed percentage is monotone within a pass. Keep raw stages for error recovery.
        self.attempt_progress = progress if retry else max(progress, self.attempt_progress)
        progress = self.attempt_progress
        if label and self.recent_stages[-1:] != [label]:
            self.recent_stages = (self.recent_stages + [label])[-6:]
            if self.metrics:
                self.metrics.stage(label)
        save(self.status, {"state": "running", "stage": label, "progress": progress, "recent_stages": self.recent_stages,
                           "error": self.last_report or None, "quality_findings": sorted(self.quality_findings)})

    def example_frames(self, preferences, cache):
        from cuetocut.engine.media import extract_frame

        frames = {}
        for rule in preferences:
            if rule.get("kind") != "example" or not (example := rule.get("example")):
                continue
            root = self.project_dir.parent.resolve()
            try:
                path = (root / disk_key(example["project"]) / "versions" / disk_key(example["version"]) / "video.mp4").resolve()
                start, end = example["start_ms"], example["end_ms"]
                if not path.is_relative_to(root) or not path.is_file() or not 0 <= start < end <= 3_600_000:
                    continue
                stat = path.stat()
                key = hashlib.sha256(f"{example['version']}:{start}:{end}:{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()
                frame = cache / f"channel-example-{key[:24]}.jpg"
                if not frame.is_file():
                    try:
                        extract_frame(path, frame, (start + end) / 2000, 480)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired):
                        frame.unlink(missing_ok=True)
                        continue
                frames[rule["rule_id"]] = frame
                if len(frames) == 2:
                    break
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return frames

    def report(self, message, *, category=None):
        self.quality_findings.update(recorded_quality_findings((category,)))
        if summary := summarize_quality_findings(message):
            self.last_report, categories = summary
            self.quality_findings.update(categories)
        else:
            self.last_report = concise(message, 1000)
        if current := read_json(self.status):
            self.retry_progress = current.get("progress",0)
            save(self.status, {**current, "error": self.last_report, "quality_findings": sorted(self.quality_findings)})

    def publish(self, out, final, manifest, checks, duration, previous=None, notes=()):
        if not checks or not all(check["passed"] for check in checks):
            raise ValueError("Kalite kontrolünden geçmeyen sürüm yayımlanamaz.")
        video = out / "video.mp4"
        info = video.stat()
        video_sha256 = file_digest(video, file_identity(info), info.st_ctime_ns)
        sources = list(dict.fromkeys(item.get("url") or item.get("source") for item in manifest["credits"]))
        duration_ms = round(duration * 1000)
        summary = {
            "duration_ms": duration_ms,
            "quality_passed": True,
            "script": " ".join(s["narration"] for s in manifest["story"]["shots"])[:1200],
            "quality": " · ".join(check["name"] for check in checks)[:450],
            "sources": [url for url in sources if isinstance(url, str) and url.startswith("https://")
                        and len(url) <= 350][:3],
            "scenes": [scene_details(scene, duration_ms) for scene in manifest["scenes"]],
        }
        if any("caption_focus" in s for s in manifest["scenes"]):
            from cuetocut.engine.caption_focus import report as focus_report
            summary["caption_focus"] = focus_report(manifest["scenes"])
        if speech_check := manifest.get("speech_check"):
            summary["speech_check"] = speech_check
        if any("source_detail" in s for s in manifest["scenes"]):
            from cuetocut.engine.source_detail import report
            summary["source_detail"] = report(manifest["scenes"])
        if manifest.get("visual_observations"):
            summary["release_checks"] = release_checks(manifest)
        measured = [{"name": concise(check["name"], 80), "detail": concise(check["detail"], 280)}
                    for check in checks if check.get("detail", "").strip()]
        if measured:
            summary["quality_checks"] = measured[:16]
        if caption_report := manifest.get("caption_contrast"):
            summary["caption_contrast"] = caption_report
        if preference_checks := manifest.get("preference_checks"):
            summary["preference_checks"] = preference_checks
        if previous is not None:
            from cuetocut.engine import preservation
            requested = self.job.get("revision_locks", {})
            locks = preservation.resolve(requested, previous, notes)
            preservation.verify(locks, previous["scenes"], manifest["scenes"], sources=True)
            summary["changes"] = revision_changes(manifest, previous, notes)
            for change in summary["changes"]:
                number, aspects = change["number"], set(change["aspects"])
                if (preservation.includes(locks, number, "visual") and aspects & {"visual","motion"}
                        or preservation.includes(locks, number, "sound") and aspects & {"narration","sound"}):
                    raise RuntimeError(f"Sahne {number} için korunan ayarlar değişti. Yeni sürüm durduruldu.")
            if locks:
                legacy = [str(s["number"]) for s in previous["scenes"]
                          if preservation.includes(locks, s["number"], "visual") and not s.get("picture_sha256")
                          or preservation.includes(locks, s["number"], "sound") and not s.get("audio_sha256")]
                note = ("Kaynaklar ve ayarlar korundu. Eski kayıtta eksik ölçüm var. Birebir karşılaştırılamayan sahneler · "
                        + ", ".join(legacy) if legacy else
                        "Seçilen görüntüler altyazıdan önce, sesler son seviye ayarından önce karşılaştırıldı. Fark bulunmadı.")
                rows = summary.setdefault("quality_checks", [])
                rows.insert(0, {"name": "Sahne koruması", "detail": note})
                del rows[16:]
            if requested:
                manifest["preserved"] = summary["preserved"] = requested
        if source_records := review_sources(manifest):
            summary["source_records"] = source_records
            if index := media_index(manifest, source_records):
                summary["media_index"] = index
        if evidence := claim_evidence(manifest, source_records):
            summary["claim_evidence"] = evidence
        save(out / "production.json", portable_production_record(self.job, manifest))
        for attribute, filename, limit in (
            ("cover_size", "cover.jpg", 5 * 1024**2), ("package_size", "publish.zip", 4 * 1024**3),
            ("captions_size", "captions.srt", 256 * 1024),
            ("production_size", "production.json", 512 * 1024),
        ):
            file = out / filename
            if file.is_file() and 0 < (size := file.stat().st_size) <= limit:
                summary[attribute] = size
        copy = {}
        for platform in ("instagram", "tiktok"):
            path = out / f"{platform}.txt"
            if not path.is_file():
                break
            with path.open("rb") as text:
                data = text.read(6001)
            if not 0 < len(data) <= 6000:
                break
            try:
                copy[platform] = data.decode("utf-8")
            except UnicodeDecodeError:
                break
        if len(copy) == 2:
            summary["publication_copy"] = copy
        if platform_issue := manifest.get("platform_issue"):
            summary["platform_issue"] = platform_issue
        elif len(copy) == 2 and summary.get("captions_size"):
            platform_assets = {}
            for artifact, name in PLATFORM_FILES.items():
                file = out / name
                limit = 2 * 1024**3 if file.suffix == ".mp4" else 5 * 1024**2
                if not file.is_file() or not 16 <= (size := file.stat().st_size) <= limit:
                    break
                platform_assets[artifact] = size
            if platform_assets.keys() == PLATFORM_FILES.keys():
                summary["platform_assets"] = platform_assets
        artifact_sha256 = {}
        for artifact, expected_size in publication_file_sizes(summary).items():
            path = out / VERSION_FILES[artifact]
            info = path.stat()
            if info.st_size != expected_size:
                raise ValueError("Yayın dosyası kalite kaydını hazırlarken değişti.")
            artifact_sha256[artifact] = file_digest(path, file_identity(info), info.st_ctime_ns)
        receipt = {"manifest": manifest, "checks": checks, "summary": summary, "video_sha256": video_sha256,
                   "artifact_sha256": artifact_sha256,
                   "quality_findings": sorted(self.quality_findings)}
        if self.measure_duration is not None:
            receipt["timing"] = self.measure_duration()
            if (os.environ.get("CUETOCUT_FINISH_ONLY") == "1" or
                    receipt["timing"]["elapsed_seconds"] >= receipt["timing"]["limit_seconds"]):
                receipt["review_only"] = True
            if sample := style_sample(self.job, manifest, summary, receipt["timing"]):
                summary["style_sample"] = sample
        save(out / "receipt.json", receipt)
        out.rename(final)


@contextmanager
def writer_service():
    """Use a job-scoped loopback server only when the default service missed the installed model."""
    if os.environ.get("CUETOCUT_USE_INSTALLED_WRITER") != "1":
        yield
        return
    from cuetocut import config
    from cuetocut.readiness import installed_writer, read_json as fetch

    installed = installed_writer()
    if not installed:
        raise ValueError("Kurulu yazım modeli bulunamadı. Üretim hazırlığını tekrar denetle.")
    executable, folder, digests, _ = installed
    previous = config.OLLAMA_URL
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"127.0.0.1:{listener.getsockname()[1]}"
    environment = dict(os.environ, OLLAMA_HOST=address, OLLAMA_MODELS=str(folder), OLLAMA_NO_CLOUD="1",
                       OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1")
    environment.pop("OLLAMA_ORIGINS", None)
    server = subprocess.Popen([executable, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=environment,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        url = "http://" + address
        deadline = time.monotonic() + 45
        while server.poll() is None and time.monotonic() < deadline:
            try:
                models = fetch(url + "/api/tags", timeout=2)["models"]
            except (OSError, ValueError, TypeError, KeyError):
                time.sleep(.3)
                continue
            if server.poll() is None and any(m.get("name") == "qwen3.5:4b" and m.get("digest") in digests for m in models):
                config.OLLAMA_URL = url
                yield
                return
            break
        raise ValueError("Kurulu yazım modeli açılamadı. Ollama model klasörünü ve Üretim hazırlığını kontrol et.")
    finally:
        config.OLLAMA_URL = previous
        if server.poll() is None:
            stop_child_process(server)


def check_writer_memory(*, speech=False):
    """Delay a cold model load when Windows cannot absorb its transient allocation."""
    from cuetocut import config
    from cuetocut.readiness import read_json as fetch

    for attempt in range(11):
        memory = memory_status()
        if not memory or (memory.available >= 3840 * 2**20 and memory.commit_free >= 6 * 2**30):
            return
        if speech:
            # EMA loads in a separate process. A resident text model cannot share its allocation.
            if memory.available >= 3 * 2**30 and memory.commit_free >= 4 * 2**30:
                return
            if (os.environ.get("CUETOCUT_EXTERNAL_EDITOR") == "codex"
                    and memory.available >= 2 * 2**30 and memory.commit_free >= 5632 * 2**20):
                return
        elif memory.available >= 1536 * 2**20 and memory.commit_free >= 2 * 2**30:
            try:
                loaded = fetch(config.OLLAMA_URL + "/api/ps", timeout=1)["models"]
                if any(m["name"] == os.getenv("STUDIO_OLLAMA_MODEL", "qwen3.5:4b") for m in loaded):
                    return
            except (OSError, KeyError, TypeError, ValueError):
                pass
        if attempt < 10:
            time.sleep(2)
    raise DeviceBusy("Yerel model için boş bellek bekleniyor. Üretim son kayıtlı aşamadan devam edecek.")


def configure_review_device():
    # Windows GPU allocations also count against the system commit limit. A vision model
    # loaded after diffusion can exhaust a 16 GiB machine even with free VRAM.
    memory = physical_memory()
    if not memory or memory[0] > 16 * 1024**3:
        return
    os.environ["CUETOCUT_TILED_VIDEO"] = "1"
    if "STUDIO_OLLAMA_CPU" not in os.environ and os.environ.get("STUDIO_OLLAMA_MODEL", "qwen3.5:4b") == "qwen3.5:4b":
        os.environ["CUETOCUT_SPLIT_REVIEW"] = "1"


def run(path):
    recovery_key = None
    os.environ["CUETOCUT_DEVICE_RUNTIME"] = "1"
    from cuetocut.engine import director, providers, remote, vox_assets, voxcpm
    voice_session = os.environ.pop(vox_assets.SESSION, None)
    remote.take_worker_keys()
    previous_guard = providers.before_inference
    providers.before_inference = check_writer_memory
    status = path.with_name("status.json")
    try:
        from cuetocut import config
        from cuetocut.readiness import COMFY_CPU_DETAIL, comfy_device, local_endpoint

        details = json.loads(path.read_text(encoding="utf-8"))
        job = details["job"]
        if job["kind"] == "ideas":
            if not local_endpoint(config.OLLAMA_URL):
                raise ValueError("Fikir modeli bu bilgisayarda çalışmalı.")
            from cuetocut.engine.editorial import propose, propose_connection

            config.DATA.mkdir(parents=True, exist_ok=True)
            related = job.get("related_topics")
            stage = "Konular arasındaki bağlantı aranıyor" if related else "Fikirler hazırlanıyor"
            save(status, {"state": "running", "stage": stage, "progress": 25})
            profile = {**{key: job[key] for key in ("concept", "language")}, "name": job["channel_name"]}
            mode = job.get("idea_mode")
            if mode in ("fiction", "factual"):
                profile["required_genre"] = mode
            excerpts = job.get("post_examples", [])
            if excerpts and not related:
                profile["post_examples"] = excerpts
            history = job.get("history", [])
            performance = json.loads(os.environ.pop("CUETOCUT_IDEA_PERFORMANCE", "null"))
            with device_slot(config.DATA, compute=True), writer_service():
                if related:
                    suggestions = propose_connection("ollama", profile, related, history, performance)
                else:
                    suggestions = propose("ollama", profile, job["topic"], 3, history, performance)
            limits = {"title": 100, "hook": 220, "angle": 260, "reason": 220}
            ideas = []
            for index, item in enumerate(suggestions, 1):
                result = {key: concise(item[key], size) for key, size in limits.items()}
                if mode in ("auto", "fiction", "factual"):
                    from cuetocut.engine.research import idea_availability

                    save(status, {"state": "running", "stage": f"Kaynak ve görsel taraması · {index}/{len(suggestions)}",
                                  "progress": 40 + 15 * index})
                    genre = item.get("genre")
                    if genre not in ("fiction", "factual"):
                        genre = mode if mode != "auto" else "factual"
                    result["availability"] = idea_availability({**result, "topics": item.get("topics")},
                                                              job["language"], genre)
                if related:
                    connection = item["connection"]
                    result["connection"] = {"topics": connection["topics"],
                                            "explanation": concise(connection["explanation"], 220)}
                elif excerpts and isinstance(guidance := item.get("example_guidance"), dict):
                    example, preference = guidance.get("example"), guidance.get("preference")
                    if type(example) is int and 1 <= example <= len(excerpts) and isinstance(preference, str):
                        preference = concise(preference, 300)
                        if len(preference) >= 3:
                            result["example_guidance"] = {"example": example, "preference": preference}
                ideas.append(result)
            stage = "Ortak fikir bulunamadı" if related and not ideas else "Fikirler hazır"
            save(status, {"state": "done", "stage": stage, "progress": 100, "ideas": ideas})
            return
        existing_only = presentation_edit(job) or (job["kind"] == "produce" and details.get("existing_only") is True)
        from cuetocut.engine.scene_route import supports_sources
        sources_only = not existing_only and details.get("sources_only") is True and supports_sources(job)
        external = os.environ.get("CUETOCUT_EXTERNAL_EDITOR")
        finish_only = os.environ.get("CUETOCUT_FINISH_ONLY") == "1"
        if not external and job.get("mode") in ("hybrid","cloud"):
            raise ValueError("Bu iş için masaüstünde seçilmiş sağlayıcıyla yeniden başlat.")
        if external:
            if not (sources_only and external in remote.LABELS and job.get("provider") == external
                    and job.get("mode") in ("hybrid", "cloud") and not job.get("base")):
                raise ValueError("Dış sağlayıcı izni bu üretimle eşleşmiyor.")
            if external == "codex":
                if director.codex_model() != details.get("codex_model", ""):
                    raise ValueError("Codex modeli bu işin kaydıyla eşleşmiyor.")
                director.model_receipt = path.with_name("codex-calls.jsonl")
            if not finish_only and not job.get("scene_guide"):
                from cuetocut.engine import channel_studio, scene_route, storytelling
                if not (external == "codex" and job["mode"] == "hybrid" and scene_route.hybrid_topic(job)
                        and job["id"] != job["project"]):
                    raise ValueError("Bu iş için geçerli bir çekim planı gerekli.")
                options = job["options"]
                save(status, {"state":"running", "stage":"Codex Hybrid · Anlatım ve sahneler planlanıyor", "progress":3})
                args = [job["topic"], options["target_seconds"], options["genre"], job["language"], options["style"]]
                guide = path.with_name("guide.json")
                resume = None
                with channel_studio.session(job):
                    direction = channel_studio.COMEDY if channel_studio.playful() else ""
                    if (channel_studio.FULL_3D.get() and job["kind"] == "produce"
                            and options.get("genre") == "factual" and not job.get("base")):
                        from cuetocut.engine import mechanical_retry
                        recovery_key = mechanical_retry.identity(job, director.codex_model(), storytelling.EDITION,
                                                                 channel_studio.revision())
                        workspace = disk_key(details["scope"])
                        work = config.project_dir(workspace, disk_key(job["project"])) / "work"
                        resume = mechanical_retry.load(work, recovery_key)
                key = hashlib.sha256(json.dumps([storytelling.EDITION, job["id"], director.codex_model(), direction, *args]).encode()).hexdigest()
                try:
                    saved = (dict(key=key, shots=resume.get("guide")) if resume
                             else json.loads(guide.read_text(encoding="utf-8")))
                    if not isinstance(saved, dict) or saved.get("key") != key:
                        raise ValueError()
                    job["scene_guide"] = director.validate({"shots": saved.get("shots")}, args[1])
                    if resume:
                        save(guide, saved)
                except (OSError, ValueError):
                    # The installed runner lives in engine/client, beside the cuetocut package.
                    with channel_studio.session(job):
                        job["scene_guide"] = director.plan(Path(director.__file__).resolve().parents[2], *args)
                    save(guide, {"key": key, "shots": job["scene_guide"]})
                job["generated_guide"] = True
            remote.check_worker_keys(job["mode"],external)
        elif existing_only or sources_only:
            if not local_endpoint(config.OLLAMA_URL):
                raise ValueError("Kurgu için Ollama bu bilgisayarda çalışmalı.")
        elif not finish_only and not local_services(config):
            raise ValueError("Ollama ve ComfyUI bu bilgisayarda çalışmalı.")
        elif os.name == "nt":
            configure_review_device()
        config.DATA.mkdir(parents=True, exist_ok=True)
        from cuetocut import storage
        from cuetocut.engine.comfy import CleanupPending, release
        from cuetocut.engine.production import produce

        workspace = disk_key(details["scope"])
        project_id, job_id = disk_key(job["project"]), disk_key(job["id"])
        project_dir = config.project_dir(workspace, project_id)
        final = project_dir / "versions" / job_id
        if (final / "receipt.json").is_file() and (final / "video.mp4").is_file():
            return
        storage.require_space()
        storage.require_space(path=tempfile.gettempdir())
        if not (existing_only or sources_only or finish_only) and os.name == "nt" and (device := comfy_device()) and device["type"] == "cpu":
            raise ValueError(COMFY_CPU_DETAIL)
        if any(shutil.which(bin_name) is None for bin_name in ("ffmpeg", "ffprobe")):
            raise ValueError("Bu bilgisayarda FFmpeg ve FFprobe kurulmalı.")
        started = float(details["started"])
        paused = float(details.get("paused_seconds", 0))

        def elapsed():
            return time.time() - started - paused

        local = LocalProduction(job, project_dir, status, existing_only=existing_only,
                                measure_duration=lambda: measure_job_duration(elapsed(), config.JOB_LIMIT))
        local.sources_only = sources_only
        engine_job = {
            "workspace": workspace, "project_id": project_id, "id": job_id, "kind": job["kind"],
            "provider": external or "ollama", "created": started, "started": time.time(),
            "elapsed": max(0, elapsed()),
        }
        from cuetocut.engine.metrics import Measurements
        if recovery_key:
            engine_job["mechanical_recovery"] = recovery_key
        from cuetocut.engine import channel_studio
        if external and job["mode"] == "cloud":
            engine_job["cloud_voice"] = True
        with (device_slot(config.DATA, compute=True), voxcpm.session(voice_session, protect),
              channel_studio.session(job if external == "codex" else {}),
              (nullcontext() if external else writer_service())):
            local.metrics = Measurements(path.parent, physical_memory, save)
            if existing_only or sources_only or finish_only:
                # Do not claim, interrupt or flush ComfyUI for a job that only edits existing media.
                previous_mode = os.environ.get("CUETOCUT_EXISTING_ONLY")
                os.environ["CUETOCUT_EXISTING_ONLY"] = "1"
                try:
                    with local.metrics.track():
                        produce(engine_job, local=local)
                finally:
                    if previous_mode is None:
                        os.environ.pop("CUETOCUT_EXISTING_ONLY", None)
                    else:
                        os.environ["CUETOCUT_EXISTING_ONLY"] = previous_mode
                return
            marker = path.with_name(VISUAL_CLEANUP_PENDING)
            endpoint = visual_cleanup_endpoint(config.COMFY_URL)
            previous = read_json(marker)
            if previous is not None:
                previous_endpoint = visual_cleanup_endpoint(previous.get("endpoint")) if isinstance(previous, dict) else None
                if not previous_endpoint:
                    raise ValueError("Önceki görsel işlemin temizlik kaydı okunamadı. Projeyi yeni bir denemede başlat.")
                if previous_endpoint != endpoint:
                    raise ValueError("ComfyUI bağlantısı değişti. Önceki bağlantıyı aç veya projeyi yeni bir denemede başlat.")
            try:
                release(engine_job, interrupt=True)
            except CleanupPending as error:
                raise DeviceBusy(str(error)) from None
            if endpoint:
                save(marker, {"endpoint": endpoint})
            complete = False
            try:
                with local.metrics.track():
                    produce(engine_job, local=local)
                complete = True
            finally:
                cleanup_gpu(path, engine_job, interrupt=not complete)
    except DeviceBusy as error:
        current = read_json(status) or {}
        save(status, {**current, "state": "running", "progress": current.get("progress", 0),
                      "stage": str(error) or "Bilgisayardaki etkin üretim bekleniyor."})
        raise SystemExit(75) from None
    except Exception as error:
        from cuetocut.engine.quality import QualityFailure
        from cuetocut.engine.research import MissingOriginal

        if (isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) and
                os.environ.get("CUETOCUT_FINISH_ONLY") != "1" and job.get("project") and
                (config.project_dir(disk_key(details["scope"]), disk_key(job["project"])) /
                 "staging" / disk_key(job["id"]) / "finish.json").is_file()):
            # The parent can restart only the saved edit, without reporting a terminal failure.
            raise SystemExit(74) from None

        write_local(path.with_name("error.log"), traceback.format_exc(limit=18).encode())
        current = read_json(status) or {}
        if isinstance(error, (ValueError, RuntimeError)):
            useful = str(error)
        elif getattr(error, "winerror", None) in (5, 32, 33):
            useful = "Windows çalışma dosyasını kilitledi. Aynı klasörü kullanan uygulamayı kapatıp tekrar dene."
        elif getattr(error, "winerror", None) in (206, 267) or (
            getattr(error, "winerror", None) == 3 and any(
                len(str(item or "")) >= 260 for item in (error.filename, error.filename2)
            )
        ):
            useful = "Windows bu aşamada dosya yolunu açamadı. Çalışma klasörünü ve geçici disk alanını kontrol et."
        else:
            useful = "Bu aşamada yerel üretim durdu. Tekrar dene veya cihazdaki hata kaydını incele."
        findings = recorded_quality_findings([*current.get("quality_findings", []), getattr(error, "category", None)])
        previous_issue = current.get("error")
        if isinstance(error, QualityFailure) and (summary := summarize_quality_findings(useful)):
            useful, categories = summary
            findings.update(categories)
            previous_issue = None
        info = dict.fromkeys(part for part in (current.get("stage"), useful, previous_issue) if part)
        if useful.startswith("3B sahne denetimi geçemedi."):
            info = [useful]
        failure = {
            "state": "failed", "stage": "Bilgisayarda işlem gerekiyor", "progress": current.get("progress", 0),
            "error": concise(" · ".join(info), 1400),
            "quality_findings": sorted(findings),
            "recent_stages": current.get("recent_stages", []),
        }
        if isinstance(error, MissingOriginal):
            failure["source_report"] = error.source_report
        save(status, failure)
    finally:
        director.model_receipt = None
        providers.before_inference = previous_guard
        remote.clear_worker_keys()


def transcription_tool_available():
    if shutil.which("whisper-cli"):
        return True
    try:
        result = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, timeout=5,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and bool(re.search(rb"\bwhisper\b", result.stdout))


def prepare_draft_audio():
    from cuetocut.engine.transcription import install_model

    if not transcription_tool_available():
        raise ValueError("Anlatım kaydını kullanmak için Üretim hazırlığı bölümünden video araçlarını kur.")
    install_model()


def preview_voice():
    import io
    import wave
    from cuetocut import config
    from cuetocut.engine import vox_assets, voxcpm
    from cuetocut.engine.voice import Voice
    config.DATA.mkdir(parents=True, exist_ok=True)
    with (device_slot(config.DATA, compute=True),
          voxcpm.session(os.environ.pop(vox_assets.SESSION), protect),
          tempfile.TemporaryDirectory() as work):
        narrator = Voice("tr", Path(work), vox_assets.NARRATOR)
        narrator.continuity = True
        if os.environ.get(vox_assets.FULL):
            from cuetocut.engine import whole_voice
            whole_voice.prepare(narrator, [
                dict(narration="Bu sesi daha önce duymuş muydun?", delivery="curious"),
                dict(narration="Şimdi sana bir hikâye anlatacağım.", delivery="warm", cadence="reflect"),
            ])
        sample = io.BytesIO()
        with wave.open(sample, "wb") as result:
            result.setparams((1, 2, 48000, 0, "NONE", "NONE"))
            for line, tone, cadence in (("Bu sesi daha önce duymuş muydun?", "curious", None),
                                        ("Şimdi sana bir hikâye anlatacağım.", "warm", "reflect")):
                path = (narrator.passages[2 if cadence else 1] if narrator.passages
                        else narrator.speak(line, delivery=tone, cadence=cadence))
                with wave.open(str(path), "rb") as take:
                    result.writeframes(take.readframes(take.getnframes()))
        return sample.getvalue()


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        print(json.dumps(check_setup()))
    elif sys.argv[1:] == ["--download-voice"]:
        download_voice_files()
    elif sys.argv[1:] == ["--preview-voice"]:
        try:
            sys.stdout.buffer.write(preview_voice())
        except (DeviceBusy, ValueError) as error:
            if isinstance(error, DeviceBusy):
                error = "Devam eden üretim bittikten sonra sesini deneyebilirsin."
            sys.stderr.buffer.write(("VOX:" + str(error)).encode())
            raise SystemExit(1) from None
    elif sys.argv[1:] == ["--prepare-draft-audio"]:
        from cuetocut.storage import LowSpace

        try:
            prepare_draft_audio()
            print(json.dumps({"ok": True}))
        except FileNotFoundError:
            print(json.dumps({"error": "Anlatım kaydını kullanmak için Üretim hazırlığı bölümünden video araçlarını kur."}))
        except (ValueError, LowSpace) as error:
            print(json.dumps({"error": str(error)}))
    elif len(sys.argv) == 3 and sys.argv[1] == "--cleanup":
        cleanup_stopped_job(Path(sys.argv[2]).resolve())
    else:
        run(Path(sys.argv[1]).resolve())
