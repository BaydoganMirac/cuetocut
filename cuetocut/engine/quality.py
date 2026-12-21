import base64
import hashlib
import json
import logging
import math
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .. import storage
from .captions import caption_contrast, fast_caption_starts
from .media import FPS, digest, extract_frame, extract_frames, ff, probe
from .metrics import measure


DURATION_LIMITS = {15: (12, 20), 30: (24, 36)}


class QualityFailure(ValueError):
    def __init__(self, message, *, category=None):
        super().__init__(message)
        self.category = category


class ShotRetake(QualityFailure):
    def __init__(self, scene, findings):
        self.scene = scene
        super().__init__(findings)


class MotionRetake(ShotRetake):
    pass


class DrawingRetake(ShotRetake):
    pass


class RetryProgress:
    """Bound failed passes that reword a finding or move it to another scene."""

    def __init__(self):
        self.best = -1
        self.blocked = None
        self.stalled = 0
        self.stage = ""
        self.current = -1

    def observe(self, stage, percent):
        if percent > self.current:
            self.current, self.current_stage = percent, stage

    def failed(self, message):
        try:
            findings = json.loads(message)
        except (TypeError, ValueError):
            findings = None
        blocked = None
        if isinstance(findings, list) and findings and all(
            isinstance(f, dict) and type(f.get("scene")) is int and f["scene"] > 0 for f in findings
        ):
            blocked = {f["scene"] for f in findings if f.get("severity") != "note"} or None
        improved = self.current > self.best or (
            self.current == self.best and self.blocked and blocked and blocked < self.blocked
        )
        if improved:
            self.best, self.stage = self.current, self.current_stage
            self.blocked, self.stalled = blocked, 0
        else:
            self.stalled += 1
        self.current = -1
        if self.stalled >= 4:
            return (f"{self.stage} · Dört düzeltme denemesinde ilerleme olmadı. "
                    "Son kalite bulguları ve varsa inceleme görüntüsü saklandı.")


def retry_stop_reason(failures, remaining, measured):
    """Stop a local retry when it is repeating a blocker or cannot fit its measured work."""
    if len(failures) >= 3:
        def blockers(entry):
            try:
                items = json.loads(entry)
            except (ValueError, TypeError):
                items = None
            if not isinstance(items, list):
                return {(0, "", entry.strip())} if isinstance(entry, str) and entry.strip() else set()
            return {(item["scene"], str(item.get("category", "")), " ".join(item["detail"].split()))
                    for item in items if isinstance(item, dict) and type(item.get("scene")) is int
                    and isinstance(item.get("detail"), str) and item["detail"].strip()
                    and item.get("severity") in (None, "blocking")}
        same = set.intersection(*(blockers(entry) for entry in failures[-3:]))
        if same:
            scene, _, _ = min(same)
            where = f"Sahne {scene}" if scene else "Kalite denetimi"
            return f"{where} · Aynı sorun üç denemede de sürdü. Yeni deneme öncesinde son bulguyu incele."
    if measured and measured > remaining:
        return (f"Son benzer deneme {math.ceil(measured)} sn sürdü. Kalan süre {max(0, int(remaining))} sn. "
                "Bir sonraki deneme için süre yetersiz göründüğünden işlem durdu.")
    return None


def keep_review_frame(jpeg, destination, finding):
    """Keep the picture and its own rejection together across replanning and interruptions."""
    try:
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            record = Path(temp) / "frame.json"
            record.write_text(json.dumps({
                "scene": finding["scene"], "detail": finding["detail"],
                "jpeg": base64.b64encode(jpeg.read_bytes()).decode("ascii"),
            }, ensure_ascii=False), encoding="utf-8")
            record.replace(destination)
    except OSError as exc:
        logging.getLogger(__name__).warning("Elenen kare saklanamadı: %s", exc)


def keep_review_copy(video, destination, scenes=(), issues=()):
    """Keep a playable copy and the matching findings when the worker replans."""
    try:
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            copy = Path(temp) / "review.mp4"
            shutil.copyfile(video, copy)
            starts = {scene["number"]: scene["start"] for scene in scenes}
            points = [
                {"scene": issue["scene"], "start": starts[issue["scene"]], "detail": issue["detail"]}
                for issue in issues
                if issue.get("scene") in starts and issue.get("detail")
            ]
            info = copy.stat()
            notes = Path(temp) / "markers.json"
            notes.write_text(
                json.dumps(
                    {"size": info.st_size, "mtime": info.st_mtime_ns, "points": points}, ensure_ascii=False
                ),
                encoding="utf-8",
            )
            copy.replace(destination)
            notes.replace(destination.with_suffix(".json"))
    except OSError as exc:
        logging.getLogger(__name__).warning("İnceleme kopyası saklanamadı: %s", exc)


def review_markers(video):
    """Older previews and interrupted copies can still be watched without mismatched timecodes."""
    try:
        raw = json.loads(video.with_suffix(".json").read_text(encoding="utf-8"))
        info = video.stat()
        if raw["size"] == info.st_size and raw["mtime"] == info.st_mtime_ns:
            return raw["points"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return []


def rejected_cut_key(video, story):
    """Match the encoded picture and soundtrack plus the editorial text that can change independently."""
    publication = [story.get(k) for k in ("title", "subject", "instagram", "tiktok", "tags")]
    citations = [(s.get("narration"), s.get("references", [])) for s in story["shots"]]
    return hashlib.sha256(json.dumps([digest(video), publication, citations], sort_keys=True).encode()).hexdigest()


def retain_visual_findings(history, review, scenes, inspected):
    """A new opinion cannot clear a documented defect in the same rendered shot."""
    pictures = [scene["review_sha256"] for scene in scenes]
    for index, picture in enumerate(pictures, 1):
        for category, context in (("visual", picture), ("continuity", pictures)):
            signature = json.dumps([index, category, context])
            key = hashlib.sha256(signature.encode()).hexdigest()
            current = [i for i in review["issues"] if i["scene"] == index and i["category"] == category]
            if current and index in inspected and key not in history:
                history[key] = [i.copy() for i in current]
            for finding in history.get(key, ()):
                if finding not in review["issues"]:
                    review["issues"].append(finding.copy())
                    review["passed"] = False


def observation_frames(scene, index):
    count = round((scene["end"] - scene["start"]) * FPS)
    last = count - 1
    if count < 5:
        raise QualityFailure(f"Sahne {index} · Görüntü denetimi için çok kısa.", category="technical")
    at = (scene.get("action") or {}).get("target_seconds")
    middle = last // 2 if at is None else max(2, min(last - 2, round(at * FPS)))
    delta = max(1, min(last // 4 if at is None else round(.18 * FPS), middle - 1, last - middle - 1))
    return (0, middle - delta, middle, middle + delta, last)


def opening_samples(scenes):
    """Return shot number and local frame at five instants strictly inside [0, 2 seconds)."""
    result = []
    for frame in (0, FPS // 2, FPS, 3 * FPS // 2, 2 * FPS - 1):
        for index, scene in enumerate(scenes, 1):
            start = round(scene["start"] * FPS)
            if start <= frame < round(scene["end"] * FPS):
                result.append((index, frame-start))
                break
        else:
            raise QualityFailure("Açılışın ilk iki saniyesinde görüntü eksik.", category="technical")
    return result


def opening_strip(videos, scenes, folder, *, detail=False):
    groups = {}
    for number, frame in opening_samples(scenes):
        groups.setdefault(number, []).append(frame)
    inputs, filters = [], []
    for index, (number, frames) in enumerate(groups.items()):
        inputs.extend(["-i", videos[number-1]])
        selection = "+".join(f"eq(n,{n})" for n in frames)
        framing = "crop=560:364:48:338,scale=336:218" if detail else "scale=224:398"
        filters.append(f"[{index}:v]select='{selection}',{framing},tile={len(frames)}x1,setpts=PTS-STARTPTS[s{index}]")
    if len(groups) > 1:
        streams = "".join(f"[s{i}]" for i in range(len(groups)))
        filters.append(f"{streams}hstack=inputs={len(groups)}[opening]")
    path = folder / ("opening-detail.jpg" if detail else "opening.jpg")
    ff("-abort_on", "empty_output", *inputs, "-filter_complex", ";".join(filters),
       "-map", "[opening]" if len(groups) > 1 else "[s0]", "-frames:v", 1, "-q:v", "2", path)
    return path


def observation_sheets(videos, scenes, folder):
    """Five uncaptioned frames per shot. Keep the endpoints and bracket the timed action."""
    for index, (video, scene) in enumerate(zip(videos, scenes, strict=True), 1):
        frames = observation_frames(scene, index)
        selection = "+".join(f"eq(n,{n})" for n in frames)
        ff("-abort_on", "empty_output", "-i", video, "-vf",
           f"select='{selection}',scale=224:-2,tile=5x1", "-frames:v", 1, folder / f"shot-{index}.jpg")


def isolated_motion_retake(issues, media):
    """Only retry an isolated generated movement, never replace a real source or another shot."""
    if len(issues) != 1:
        return None
    number = issues[0]["scene"]
    source = media[number - 1]
    if ((source.get("camera") or {}).get("action")=="constructed" and issues[0].get("category")=="pacing"
            and not source.get("reference_scene") and not issues[0].get("identical_edit")):
        return MotionRetake(number, json.dumps([{**issues[0], "retake_motion": True}], ensure_ascii=False))
    if (source.get("source_method") in ("blender", "web", "three") and issues[0].get("category") == "visual"
            and (not issues[0].get("opening_check") or (source.get("camera") or {}).get("action") == "constructed")
            and not source.get("reference_scene")):
        return MotionRetake(number, json.dumps([{**issues[0], "retake_motion": True}], ensure_ascii=False))
    if (issues[0].get("focus_frame") and source.get("can_retake_motion")
            and source.get("source_method") == "generated_video"):
        return MotionRetake(number, json.dumps([{**issues[0], "retake_motion": True}], ensure_ascii=False))


def scene_grid(video, scene, folder, issues=()):
    """Use nine adjacent frames for an isolated disappearance, otherwise cover the whole shot."""
    sheet = folder / f"scene-{scene['number']}-detail.jpg"
    span = scene["end"] - scene["start"]
    first = scene["start"] + min(1 / FPS, span / 4)
    last = scene["end"] - min(2 / FPS, span / 4)
    local = [item for item in issues if item["scene"] == scene["number"]]
    if len(local) == 1 and local[0].get("missing_sample") and round(span * FPS) >= 9:
        issue = local[0]
        samples = observation_frames(scene, scene["number"])
        missing = samples[issue["missing_sample"] - 1]
        offset = max(0, min(missing - 4, samples[-1] - 8))
        first = scene["start"] + offset / FPS
        last = first + 8 / FPS
        issue["focus_frame"] = missing - offset + 1
        issue["detail"] = f"{first:.2f}–{last:.2f} sn · " + issue["detail"]
    times = [first + (last - first) * n / 8 for n in range(9)]
    endpoint = next((i for i in local if i.get("end_check")), None)
    if endpoint and round(span * FPS) >= 9:
        # Spend six of eight intervals on the disputed side of the middle observation.
        # Keep the endpoints and seek just before each frame boundary to avoid rounding into the next shot.
        _, _, middle, _, end = observation_frames(scene, scene["number"])
        intervals = {"early":6, "late":2}.get(endpoint.get("interval"), 4) if len(local) == 1 else 4
        intervals = max(8 - (end - middle), min(middle, intervals))
        indices = [round(middle * n / intervals) for n in range(intervals)]
        indices.extend(middle + round((end - middle) * n / (8 - intervals)) for n in range(9 - intervals))
        times = [scene["start"] + max(0, frame - .25) / FPS for frame in indices]
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        frames = Path(scratch)
        extract_frames(video, times, [frames / f"{n + 1}.jpg" for n in range(len(times))], 248)
        ff("-i", frames / "%d.jpg", "-vf", "tile=3x3", "-frames:v", "1", sheet)
    return sheet


def review_sheet(out, scenes, *, ignition=()):
    """Inspect final encoded pictures and captions before, during and after an aligned action."""
    times = []
    for index, scene in enumerate(scenes):
        span = scene["end"] - scene["start"]
        at = (scene.get("action") or {}).get("target_seconds")
        # A reveal or reassembly can finish in the last fraction of a second. Keep that
        # pose in the overview. Allow the incoming fade or dissolve to clear on later shots.
        first = min(1 / FPS, span / 4) if index == 0 else min(.4, .15 * span)
        if scene["number"] in ignition:
            # The spark is confined to 6.5–17% of a full cycle section. A fixed
            # 400 ms seek can miss it. Explicit speech anchors below take priority.
            first = span * .115
        last = span - min(2 / FPS, span / 4)
        moments = (first, .55 * span, last)
        if at is not None:
            moments = (
                min(0.15 * span, max(0, at - 0.3)),
                min(span - 0.05, at + 0.12),
                max(0.85 * span, min(at + 0.35, span - 0.04)),
            )
        if "voice_tail_ms" in scene and index == len(scenes)-1:
            moments = moments[0], moments[1], span - 1/FPS
        times.extend(scene["start"] + offset for offset in moments)
    extract_frames(out / "video.mp4", times, [out / f"check-{n + 1}.jpg" for n in range(len(times))], 288)
    sheet = out / "contact.jpg"
    ff(
        "-framerate",
        "1",
        "-i",
        out / "check-%d.jpg",
        "-vf",
        f"tile=3x{len(scenes)}",
        "-frames:v",
        "1",
        sheet,
    )
    return sheet


def picture_motion(video, duration):
    """Measure picture changes within the edited shot, before titles and transitions."""
    try:
        scan = subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info", "-xerror",
            "-i", str(video), "-map", "0:v:0", "-an",
            "-vf", "setpts=PTS-STARTPTS,scale=360:640:flags=area,mpdecimate=hi=512,showinfo", "-f", "null", "-",
        ], capture_output=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Altyazı öncesi görüntü çözülemedi.") from exc
    diagnostics = scan.stderr.decode("utf-8", "replace")
    times = [float(stamp) for stamp in re.findall(r"Parsed_showinfo[^\r\n]*\bpts_time:\s*([\d.]+)", diagnostics)]
    if not times:
        raise ValueError("Altyazı öncesi görüntüde kare okunamadı.")
    anchors = [0, *times, duration]
    measurement = {"changed_frames": len(times) - 1,
                   "initial_hold": round(times[1] if len(times) > 1 else duration, 2),
                   "longest_hold": round(max(end - start for start, end in zip(anchors, anchors[1:])), 2),
                   "tail_hold": round(max(0, duration - times[-1]), 2)}
    # A shot can hold before its first action without freezing during the action.
    hold = max(zip(times[1:], times[2:]), key=lambda span: span[1] - span[0], default=None)
    if hold:
        measurement["internal_hold"] = hold
    return measurement


def excessive_hold(seconds, duration):
    return seconds > max(2.0, 0.65 * duration)


def check_edited_motion(shot, source, video, number, start, duration):
    required = shot.get("required_media") == "video"
    if required and not source["video"]:
        raise QualityFailure(f"Sahne {number} · Hareketli çekim yerine fotoğraf seçildi.", category="motion")
    if not required and (not source["video"] or not shot.get("motion_value", 1) or source.get("reused_source")):
        return None
    try:
        measurement = picture_motion(video, duration)
    except ValueError as exc:
        raise QualityFailure(f"Sahne {number} · {exc}", category="technical") from exc
    end = start + duration
    # Allow explanatory diagrams to hold a pose. Opening action and timed events need tighter cuts.
    active = shot.get("kind") != "diagram" and (number == 1 or shot.get("action_cue"))

    def frozen(seconds):
        return excessive_hold(seconds, duration) or (active and seconds > max(1.25, min(2.0, duration * .45)))

    if not measurement["changed_frames"]:
        detail = (f"{start:.1f}–{end:.1f} sn aralığında hareket bekleniyordu. "
                  "Altyazı ve geçiş eklenmeden önce sahnenin görüntüsü sabit kaldı.")
    elif active and number == 1 and measurement.get("initial_hold", 0) > 1.5:
        detail = (f"İlk sahnede hareket {measurement['initial_hold']:.1f} saniye gecikiyor. "
                  "Girişteki beklemeyi kısalt veya eylemi daha erken göster.")
    elif frozen(measurement["tail_hold"]):
        freeze_start = end - measurement["tail_hold"]
        detail = (f"{freeze_start:.1f}–{end:.1f} sn aralığında görüntü son karede sabit kaldı. "
                  "Sahnenin büyük bölümünde beklenen hareket görünmüyor.")
    elif (hold := measurement.get("internal_hold")) and frozen(hold[1] - hold[0]):
        detail = (f"{start + hold[0]:.1f}–{start + hold[1]:.1f} sn aralığında görüntü sabit kaldı. "
                  "Hareket yeniden başlamadan önce sahnenin büyük bölümü durağan kaldı.")
    else:
        return measurement
    retake = source.get("can_retake_motion", False)
    finding = {"scene": number, "category": "motion", "severity": "blocking", "detail": detail,
               "retake_motion": retake}
    message = json.dumps([finding], ensure_ascii=False)
    if retake:
        raise MotionRetake(number, message)
    raise QualityFailure(message, category="motion")


def technical(video, srt, scenes, expected_text=None, target_seconds=None, check_caption_speed=False):
    try:
        meta = probe(video)
        duration = float(meta["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid video duration")
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        return [{"name": "Medya bütünlüğü", "passed": False, "detail": "Video açılamadı veya süresi okunamadı."}], 0.0
    streams = meta["streams"]
    v = next((x for x in streams if x["codec_type"] == "video"), {})
    a = next((x for x in streams if x["codec_type"] == "audio"), {})
    results = []

    def check(name, ok, detail):
        results.append({"name": name, "passed": bool(ok), "detail": detail})

    if target_seconds:
        lower, upper = DURATION_LIMITS[target_seconds]
        check("Hedef video süresi", lower <= duration <= upper,
              f"Çıktı {duration:.1f} sn. Hedef {target_seconds} sn, kabul aralığı {lower}–{upper} sn.")

    check(
        "Dikey yayın formatı",
        (v.get("width"), v.get("height")) in ((720,1280),(1080,1920)) and v.get("codec_name") == "h264",
        f"{v.get('width')} × {v.get('height')} · {v.get('codec_name', '?')}",
    )
    try:
        audio_seconds, video_seconds = (float(stream["duration"]) for stream in (a, v))
        duration_match = abs(audio_seconds - video_seconds) < 0.15
        timing = f"Ses {audio_seconds:.2f} sn · Görüntü {video_seconds:.2f} sn"
    except (KeyError, TypeError, ValueError):
        duration_match = False
        timing = "Ses kanalı bulunamadı." if not a else "Ses veya görüntü süresi okunamadı."
    check("Ses ve görüntü süresi", a.get("codec_name") == "aac" and duration_match, timing)
    if scenes and all("mix_offset_ms" in scene for scene in scenes):
        lag = max(abs(scene["mix_offset_ms"]) for scene in scenes)
        check("Sahne ses eşlemesi", lag <= 1000/FPS,
              f"{len(scenes)} sahne · Kaynak anlatım ile son görüntü arasındaki en büyük fark {lag:.1f} ms.")
    try:
        entries = read_srt(srt)
    except (OSError, ValueError):
        entries = []
    check(
        "Altyazı zamanlaması",
        bool(entries)
        and all(
            0 <= x["start"] < x["end"] <= duration + 0.1
            and (i == 0 or entries[i - 1]["end"] <= x["start"] + 0.002)
            for i, x in enumerate(entries)
        ),
        f"{len(entries)} parça" if entries else "Altyazı kaydı okunamadı.",
    )
    if check_caption_speed and entries:
        fast = fast_caption_starts(entries)
        check("Altyazı okuma hızı", not fast,
              f"İlk hızlı altyazı {fast[0]:.1f}. saniyede." if fast else "Altyazıların ekranda kalma süresi ölçüldü.")
    if expected_text and entries:
        check(
            "Anlatım ve altyazı",
            " ".join(x["text"] for x in entries).split() == expected_text.split(),
            "Anlatım metniyle karşılaştırıldı",
        )
    check(
        "Sahne zaman çizelgesi",
        bool(scenes)
        and abs(scenes[-1]["end"] - duration) < 0.2
        and all(
            x["end"] > x["start"] and (i == 0 or abs(x["start"] - scenes[i - 1]["end"]) < 0.05)
            for i, x in enumerate(scenes)
        ),
        f"{len(scenes)} sahne",
    )
    legacy_animated = [s for s in scenes if s.get("animated") and "picture_motion" not in s]
    filters = "scale=180:320,blackdetect=d=1.0:pix_th=0.06"
    if expected_text and legacy_animated:
        filters += ",freezedetect=n=-55dB:d=1.5"
    try:
        scan = subprocess.run([
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-xerror",
            "-i",
            str(video),
            "-vf",
            filters,
            "-map",
            "0:v:0",
            *(["-map", "0:a:0", "-af", "ebur128=peak=true:framelog=verbose"] if a else []),
            "-f",
            "null",
            "-",
        ], capture_output=True, timeout=180, check=True)
    except (OSError, subprocess.SubprocessError):
        check("Medya bütünlüğü", False, "Video baştan sona çözülemedi.")
        return results, duration
    diagnostics = scan.stderr.decode("utf-8", "replace")
    level = re.findall(r"I:\s+(-?[\d.]+) LUFS", diagnostics)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", diagnostics)
    loudness = float(level[-1]) if level else -100
    top = float(peak[-1]) if peak else -100
    if a:
        check("Anlatım ses düzeyi", -27 <= loudness <= -12 and -40 < top < 0,
              f"{loudness:.1f} LUFS · {top:.1f} dBTP")
    black = re.findall(r"black_duration:([\d.]+)", diagnostics)
    check("Siyah kare denetimi", not black, f"Bir saniyeyi aşan kararma: {len(black)}")
    if expected_text:
        starts = [float(t) for t in re.findall(r"freeze_start: ([\d.]+)", diagnostics)]
        ends = [float(t) for t in re.findall(r"freeze_end: ([\d.]+)", diagnostics)]
        while len(ends) < len(starts):
            ends.append(duration)
        animated = [s for s in scenes if s.get("animated")]
        frozen = [
            s["number"]
            for s in legacy_animated
            if any(
                excessive_hold(min(s["end"], b) - max(s["start"], a), s["end"] - s["start"])
                for a, b in zip(starts, ends)
            )
        ]
        stills = len(scenes) - len(animated)
        sources = f"{len(animated)} video klip · {stills} sabit görsel"
        detail = "Donma görüldü (sahne " + ", ".join(map(str, frozen)) + ")" if frozen else "Uzun donma saptanmadı"
        check("Görüntü kaynakları", not frozen, sources + (" · " + detail if legacy_animated else ""))
        measured = [s for s in scenes if s.get("picture_motion") is not None]
        if measured:
            holds = " · ".join(f"{s['number']}. sahne {s['picture_motion']['longest_hold']:g} sn" for s in measured)
            check("Altyazı öncesi hareket", all(s["picture_motion"]["changed_frames"] for s in measured),
                  "En uzun sabit aralıklar · " + holds)
        if entries:
            check("Altyazı satırları", all(x["lines"] <= 2 and x["width"] <= 29 for x in entries),
                  f"En çok {max(x['lines'] for x in entries)} satır")
    check("Medya bütünlüğü", True, "Baştan sona çözüldü")
    return results, duration


def read_srt(path):
    def timestamp(h, m, s, ms):
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

    blocks = path.read_text(encoding="utf-8-sig").strip().split("\n\n")
    cues = []
    for b in blocks:
        lines = b.splitlines()
        if len(lines) < 3:
            raise ValueError("SRT bloğu eksik.")
        stamps = re.fullmatch(
            r"(\d+):(\d{2}):(\d{2}),(\d{3}) --> (\d+):(\d{2}):(\d{2}),(\d{3})", lines[1]
        )
        if not stamps:
            raise ValueError("SRT zamanı okunamadı.")
        t = stamps.groups()
        cues.append(
            {
                "start": timestamp(*t[:4]),
                "end": timestamp(*t[4:]),
                "text": " ".join(lines[2:]),
                "lines": len(lines) - 2,
                "width": max(map(len, lines[2:])),
            }
        )
    return cues


def write_publication_zip(folder):
    names = ("video.mp4", "cover.jpg", "captions.srt", "instagram.txt", "tiktok.txt", "sources.json", "credits.txt")
    size = sum((folder / name).stat().st_size for name in names)
    # Compression can slightly expand already encoded data. Leave space for headers and deflate blocks.
    storage.require_space(size + size // 1000 + 65536, path=folder)
    with measure("archive_write"), zipfile.ZipFile(
        folder / "publish.zip", "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
    ) as z:
        for name in names:
            z.write(folder / name, name)


def package(folder, story, credits, *, expect_platforms=False, caption_checks=None, caption_report=None):
    tags = " ".join("#" + t.strip("# ").replace(" ", "") for t in story.get("tags", []) if t.strip())
    attributions = [
        " · ".join(
            str(c[k])
            for k in ("title", "artist", "license", "license_url", "changes", "source")
            if c.get(k)
        )
        for c in credits
        if c.get("license")
    ]
    attribution = "\n".join(dict.fromkeys(attributions))
    (folder / "credits.txt").write_text(attribution + "\n", encoding="utf-8")
    for platform in ["instagram", "tiktok"]:
        (folder / f"{platform}.txt").write_text(
            story[platform] + "\n\n" + tags + "\n" + ("\n" + attribution + "\n" if attribution else ""),
            encoding="utf-8",
        )
    public = [
        {k: v for k, v in c.items() if k not in ("excerpt", "download", "fallback_download", "description")}
        for c in credits
    ]
    (folder / "sources.json").write_text(
        json.dumps(public, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_publication_zip(folder)
    if (folder / "platform-render").is_dir():
        return platform_exports(folder, caption_checks=caption_checks, caption_report=caption_report)
    return "preparation" if expect_platforms else None


def platform_exports(folder, *, caption_checks=None, caption_report=None):
    work = folder / "platform-render"
    source = folder / "video.mp4"
    video = work / "tiktok-video.mp4"
    cover = work / "tiktok-cover.jpg"
    profile_cover = work / "reels-cover.jpg"
    problem = "render"
    contrast = None
    try:
        ff("-i", "picture.mp4", "-i", source, "-map", "0:v:0", "-map", "1:a:0", "-vf", "ass=tiktok.ass",
           "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "copy",
           "-movflags", "+faststart", video, cwd=work)
        problem = "media"
        info = probe(video)
        picture = next((stream for stream in info["streams"] if stream["codec_type"] == "video"), {})
        audio = next((stream for stream in info["streams"] if stream["codec_type"] == "audio"), {})
        elapsed = float(info["format"]["duration"])
        original = float(probe(source)["format"]["duration"])
        if (picture.get("codec_name") != "h264" or (picture.get("width"), picture.get("height")) not in ((720,1280),(1080,1920))
                or audio.get("codec_name") != "aac"
                or not (math.isfinite(elapsed) and math.isfinite(original) and elapsed > 0 and original > 0)
                or abs(elapsed - original) > 2 / FPS):
            raise ValueError("TikTok çıktısının görüntü, ses veya süre denetimi başarısız.")
        ff("-xerror", "-abort_on", "empty_output_stream", "-i", video, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
        if caption_checks is not None:
            cues = [(round(cue["start"] * FPS), round(cue["end"] * FPS)) for cue in read_srt(folder / "captions.srt")]
            contrast = caption_contrast(video, work / "tiktok.ass", cues, name="TikTok altyazı kontrastı", platform="tiktok")
            if not contrast["passed"]:
                if caption_report is not None and "measurement" in contrast:
                    caption_report["tiktok"] = contrast["measurement"]
                raise ValueError(contrast["detail"])
        problem = "covers"
        extract_frame(video, cover, min(1, elapsed / 2))
        ff("-i", folder / "cover.jpg", "-vf", "crop=iw:iw*4/3", "-frames:v", "1", profile_cover)
        for asset, ratio in ((cover, (9, 16)), (profile_cover, (3, 4))):
            picture = probe(asset)["streams"][0]
            if (picture["codec_name"] != "mjpeg" or picture["width"] <= 0
                    or picture["width"] * ratio[1] != picture["height"] * ratio[0]):
                raise ValueError("Yayın kapağının ölçüleri doğrulanamadı.")
        for asset in (video, cover, profile_cover):
            asset.replace(folder / asset.name)
        if contrast:
            caption_checks.append(contrast)
            if caption_report is not None and "measurement" in contrast:
                caption_report["tiktok"] = contrast["measurement"]
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as error:
        logging.getLogger(__name__).warning("Platform dosyaları hazırlanamadı: %s", error)
        return problem
    finally:
        for name in ("picture.mp4", "tiktok.ass", video.name, cover.name, profile_cover.name):
            (work / name).unlink(missing_ok=True)
        work.rmdir()
