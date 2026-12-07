"""Turn a local episode JSON into an MP4 and Turkish subtitles."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import wave
from pathlib import Path

from wan import LocalComfy, wan_workflow


FPS = 24
FORMATS = {
    "yatay": ((960, 540), (832, 480)),
    "dikey": ((720, 1280), (480, 832)),
}
ROOT = Path(__file__).resolve().parent


def ffmpeg(*args: str, directory: Path) -> None:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args],
        cwd=directory, capture_output=True, text=True, errors="replace", check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "FFmpeg çalışırken hata oluştu.")


def load_scenes(episode: Path) -> list[dict]:
    data = json.loads(episode.read_text(encoding="utf-8-sig"))
    scenes = data["scenes"]
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("scenes alanına en az bir sahne ekle.")
    for index, scene in enumerate(scenes, 1):
        image = episode.parent / scene["image"]
        if not image.is_file():
            raise ValueError(f"Sahne {index} görseli bulunamadı: {image}")
        narration = scene["narration"]
        duration = float(scene["seconds"])
        if not isinstance(narration, str) or not narration.strip() or not 1 <= duration <= 60:
            raise ValueError(f"Sahne {index} için anlatım ve 1–60 saniye arası süre gir.")
        if not isinstance(scene.get("motion", ""), str):
            raise ValueError(f"Sahne {index} için motion metin olmalı.")
        scene["image"] = image.resolve()
        scene["seconds"] = duration
    return scenes


def action_timing(source_seconds, target_seconds, anchor, fit_full_clip=False):
    """Place an observed event at its spoken cue without excessive speed changes."""
    if not source_seconds or not anchor:
        return None
    source_at, target_at = anchor
    if not 0 < source_at < source_seconds or not 0 <= target_at < target_seconds:
        return None
    # Give a sentence-opening action a short visible lead-in while the first word is spoken.
    target_at = max(target_at, min(0.20, target_seconds * 0.1))
    if fit_full_clip:
        # Keep both the setup and the result. A sentence may name the outcome before the viewer sees it.
        before_source = source_at
        after_source = source_seconds - source_at
        natural_speed = source_seconds / target_seconds
        fastest, slowest = max(1.35, natural_speed), min(0.70, natural_speed)
        earliest = max(before_source / fastest, target_seconds - after_source / slowest)
        latest = min(before_source / slowest, target_seconds - after_source / fastest)
        target_at = max(earliest, min(latest, target_at))
    else:
        max_speed = 1 if source_seconds > target_seconds else 2.5
        before_source = min(source_at, target_at * max_speed)
        after_source = min(source_seconds - source_at, (target_seconds - target_at) * max_speed)
    after = target_seconds - target_at
    if before_source < max(1 / FPS, target_at / 5) or after_source < max(1 / FPS, after / 5):
        return None
    start = source_at - before_source
    span = before_source + after_source
    pts = (f"trim=start={start:.8f}:duration={span:.8f},settb=AVTB,setpts=PTS-STARTPTS,"
           f"setpts='if(lt(T,{before_source:.8f}),T*{target_at / before_source:.8f},"
           f"{target_at:.8f}+(T-{before_source:.8f})*{after / after_source:.8f})/TB',")
    return pts, target_at


def render_video(source: Path, frames: int, animated: bool, target: str, directory: Path,
                 size: tuple[int, int], reverse_zoom: bool, source_seconds: float | None = None,
                 focus: tuple[float, float] = (0.5, 0.5), action_anchor=None,
                 fit_full_clip: bool = False, hold_still: bool = False, allow_setup_hold: bool = False) -> float | None:
    width, height = size
    crop = "force_original_aspect_ratio=increase:force_divisible_by=2"
    synced_at = None
    if animated:
        # The studio fits short action clips to narration. Original CLI timelines retain their holds.
        timing = ""
        aligned = action_timing(source_seconds, frames / FPS, action_anchor, fit_full_clip)
        if aligned:
            timing, synced_at = aligned
            if allow_setup_hold and fit_full_clip and action_anchor[1] - synced_at > 0.25:
                # A teaching diagram can show the closed valves during their spoken explanation.
                # Preserve the complete stroke, then start ignition on the measured spoken cue.
                source_at, spoken_at = action_anchor
                lead_frames = max(0, round((spoken_at - source_at / 0.70) * FPS))
                lead = lead_frames / FPS
                shifted = action_timing(source_seconds, frames / FPS - lead, (source_at, spoken_at - lead), True)
                if lead_frames and shifted and abs(shifted[1] + lead - spoken_at) <= 1.5 / FPS:
                    timing = shifted[0] + f"fps={FPS},tpad=start={lead_frames}:start_mode=clone,"
                    synced_at = shifted[1] + lead
        elif source_seconds and (fit_full_clip or source_seconds < frames / FPS):
            timing = f"setpts={frames / FPS / source_seconds:.8f}*(PTS-STARTPTS),"
        filters = (
            f"{timing}fps={FPS},scale={width}:{height}:{crop},crop={width}:{height},setsar=1,"
            f"tpad=stop_mode=clone:stop_duration={frames / FPS:.6f}"
        )
    else:
        progress = f"on/{max(1, frames - 1)}"
        zoom = f"1.09-0.09*{progress}" if reverse_zoom else f"1+0.09*{progress}"
        if hold_still:
            zoom = "1"
        x, y = (max(0.0, min(1.0, value)) for value in focus)
        filters = (
            f"scale={width * 2}:{height * 2}:{crop},crop={width * 2}:{height * 2}:(iw-ow)*{x}:(ih-oh)*{y},"
            f"zoompan=z='{zoom}':x='iw/2-iw/zoom/2':"
            f"y='ih/2-ih/zoom/2':d={frames}:s={width}x{height}:fps={FPS},setsar=1"
        )
    ffmpeg("-i", str(source), "-an", "-vf", filters, "-frames:v", str(frames),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "20", target,
           directory=directory)
    return synced_at


def format_time(frame: int) -> str:
    milliseconds = round(frame * 1000 / FPS)
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def spoken_lines(narration: str, keep_together=None) -> list[str]:
    text = " ".join(narration.split())
    if keep_together:
        text = keep_together(text)
    return [line.replace("\u00a0", " ") for line in re.split(r"(?<=[.!?…]) +(?=[A-ZÇĞİÖŞÜ])", text)]


def speech_cues(narration: str, index: int, directory: Path, tts, save_wav, voice: str) -> tuple[Path, list[tuple[int, int, str]]]:
    parts = []
    cues = []
    cursor = 0
    for sentence_index, text in enumerate(spoken_lines(narration), 1):
        audio = tts.generate(text, voice=voice, emotion="sakin")
        raw = directory / "konusma.wav"
        save_wav(str(raw), audio, tts.sample_rate)
        part = f"konusma_{index}_{sentence_index}.wav"
        ffmpeg("-i", str(raw), "-af", "apad=pad_dur=0.12", "-ar", "48000", "-ac", "1",
               "-c:a", "pcm_s16le", part, directory=directory)
        with wave.open(str(directory / part), "rb") as wav:
            frames = round(wav.getnframes() * FPS / wav.getframerate())
        cues.append((cursor, cursor + max(1, frames), text))
        cursor += frames
        parts.append(f"file '{part}'")

    (directory / "konusma.txt").write_text("\n".join(parts), encoding="utf-8")
    merged = f"anlatim_{index}.wav"
    ffmpeg("-f", "concat", "-safe", "1", "-i", "konusma.txt", "-c:a", "copy", merged, directory=directory)
    return directory / merged, cues


def write_captions(work: Path, cues: list[tuple[int, int, str]], title: str, size: tuple[int, int],
                   columns: int | None = None, *, styles: list[tuple[int, str]] | None = None,
                   margins: tuple[int, int, int] | None = None, social: bool | str = False) -> None:
    def ass_time(frame: int) -> str:
        base, fraction = format_time(frame).split(",")
        return f"{base}.{fraction[:2]}"

    def ass_text(text: str) -> str:
        return text.replace("\\", "／").replace("{", "(").replace("}", ")").replace("\n", r"\N")

    width, height = size
    margin = round(height * 0.085)
    left, right, bottom = margins or (26, 26, margin)
    title_left = title_right = 34
    caption_box = "&H10251D19,&H70251D19,-1,0,0,0,100,100,0,0,1,2.5,1"
    if social:
        top_ratio, bottom_ratio = (.12, .32) if social == "tiktok" else (.14, .35)
        left, right, bottom = (math.ceil(width * .08) + 6, math.ceil(width * .18) + 6, math.ceil(height * bottom_ratio) + 8)
        title_left, title_right, margin = left, right, math.ceil(height * top_ratio) + 8
        caption_box = "&H00251D19,&H00251D19,-1,0,0,0,100,100,0,0,3,4,0"
    if styles is not None and len(styles) != len(cues):
        raise ValueError("Altyazı düzeni ile zamanlanmış parçaların sayısı eşleşmiyor.")
    columns = columns or (45 if width > height else 33)
    srt = []
    events = []
    for index, (start, end, text) in enumerate(cues, 1):
        text = textwrap.fill(text, width=columns, break_long_words=False, break_on_hyphens=False)
        srt.append(f"{index}\n{format_time(start)} --> {format_time(end)}\n{text}\n")
        override = ""
        if styles is not None:
            font, band = styles[index - 1]
            placement = ""
            if band in ("upper", "above_artwork"):
                placement = rf"\an2\pos({(left + width - right) // 2},{round(height * 0.26)})"
                if social and start < 3 * FPS:
                    title = ""
            override = r"{\fs" + str(font) + placement + "}"
        events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Altyazı,,0,0,0,,{override}{ass_text(text)}")
    (work / "masal.srt").write_text("\n".join(srt), encoding="utf-8")

    if title:
        title_lines = textwrap.wrap(" ".join(title.split()), width=columns - 3)
        if len(title_lines) > 1 and len(title_lines[-1].split()) == 1:
            previous = title_lines[-2].split()
            if len(previous) >= 3 and len(previous[-1]) + 1 + len(title_lines[-1]) <= columns - 3:
                title_lines[-2] = " ".join(previous[:-1])
                title_lines[-1] = previous[-1] + " " + title_lines[-1]
        title = "\n".join(title_lines)
        events.append(f"Dialogue: 1,0:00:00.24,0:00:03.00,Başlık,,0,0,0,,{{\\fad(300,300)}}{ass_text(title)}")
    font_size = 25 if width > height else 37
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Altyazı,Arial,{font_size},&H00F7FCFF,&H00FFFFFF,{caption_box},2,{left},{right},{bottom},1
Style: Başlık,Georgia,{font_size+13},&H00DEEEFF,&H00FFFFFF,&H1030231A,&H7030231A,-1,0,0,0,100,100,0,0,1,3,1,8,{title_left},{title_right},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    (work / "baslik-ve-altyazi.ass").write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render(scenes: list[dict], out: Path, silent: bool, wan: LocalComfy | None, voice: str,
           *, profile: str = "yatay", title: str = "", burn_captions: bool = False) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg PATH üzerinde bulunamadı. README'deki kurulumu kontrol et.")
    if not silent:
        try:
            from pocket_tts_turkish import TurkishTTS, save_wav
        except ImportError as error:
            raise RuntimeError("Ses için pocket-tts-turkish kur veya ilk test için --sessiz kullan.") from error
        tts = TurkishTTS.from_pretrained()

    output_size, model_size = FORMATS[profile]

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="calisma-", dir=out) as temporary:
        work = Path(temporary)
        video_list = []
        audio_list = []
        subtitles = []
        cursor = 0
        for index, scene in enumerate(scenes, 1):
            print(f"Sahne {index}/{len(scenes)} hazırlanıyor", flush=True)
            narration = scene["narration"].strip()
            duration = scene["seconds"]
            if not silent:
                narration_file, cues = speech_cues(narration, index, work, tts, save_wav, voice)
                with wave.open(str(narration_file), "rb") as wav:
                    duration = max(duration, wav.getnframes() / wav.getframerate() + 0.16)

            frames = math.ceil(duration * FPS)
            source = scene["image"]
            motion = scene.get("motion", "").strip()
            animated = wan is not None and bool(motion)
            motion_cache = None
            if animated:
                seed = int(scene.get("seed", 1000 + index))
                graph = json.dumps(wan_workflow("", motion, seed, "", model_size), sort_keys=True).encode()
                fingerprint = hashlib.sha256(source.read_bytes() + graph).hexdigest()[:24]
                motion_cache = out / "wan-klipleri" / f"{fingerprint}.mp4"
                source = motion_cache
                if not motion_cache.is_file():
                    print("  Wan 2.2 render kuyruğuna gönderiliyor", flush=True)
                    source = work / f"wan_{index}.mp4"
                    wan.animate(scene["image"], motion, seed, source, model_size)

            video_name = f"video_{index}.mp4"
            render_video(source, frames, animated, video_name, work, output_size, index % 2 == 0)
            if motion_cache is not None and source != motion_cache:
                motion_cache.parent.mkdir(exist_ok=True)
                os.replace(source, motion_cache)
            video_list.append(f"file '{video_name}'")

            if not silent:
                audio_name = f"ses_{index}.wav"
                ffmpeg("-i", str(narration_file), "-af", "apad", "-t", f"{frames / FPS:.6f}",
                       "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", audio_name, directory=work)
                audio_list.append(f"file '{audio_name}'")

                subtitles.extend((cursor + start, cursor + min(end, frames), text) for start, end, text in cues)
            else:
                subtitles.append((cursor, cursor + frames, narration))
            cursor += frames

        (work / "video.txt").write_text("\n".join(video_list), encoding="utf-8")
        args = ["-f", "concat", "-safe", "1", "-i", "video.txt", "-map", "0:v:0"]
        if audio_list:
            (work / "audio.txt").write_text("\n".join(audio_list), encoding="utf-8")
            audio_samples = round(cursor * 48000 / FPS)
            audio_filter = f"loudnorm=I=-18:TP=-1.5:LRA=7,aresample=48000,apad,atrim=end_sample={audio_samples}"
            args = ["-f", "concat", "-safe", "1", "-i", "video.txt", "-f", "concat", "-safe", "1",
                    "-i", "audio.txt", "-map", "0:v:0", "-map", "1:a:0",
                    "-af", audio_filter, "-c:a", "aac", "-b:a", "96k"]
        write_captions(work, subtitles, title, output_size)
        if burn_captions:
            args += ["-vf", "ass=baslik-ve-altyazi.ass", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-preset", "fast", "-crf", "20"]
        else:
            args += ["-c:v", "copy"]
        ffmpeg(*args, "-movflags", "+faststart", "masal.mp4", directory=work)
        os.replace(work / "masal.srt", out / "masal.srt")
        os.replace(work / "masal.mp4", out / "masal.mp4")
    print(f"MP4: {out / 'masal.mp4'}\nAltyazı: {out / 'masal.srt'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bolum", nargs="?", type=Path, default=ROOT / "ornek" / "bolum.json")
    parser.add_argument("--cikti", type=Path, default=Path("cikti"))
    parser.add_argument("--sessiz", action="store_true", help="Türkçe TTS olmadan video üret.")
    parser.add_argument("--wan", action="store_true", help="Motion alanı olan sahneleri yerel ComfyUI ile canlandır.")
    parser.add_argument("--comfy-port", type=int, default=8188)
    parser.add_argument("--ses", default="female_1", help="Pocket TTS Turkish yerleşik ses adı.")
    args = parser.parse_args()
    try:
        render(load_scenes(args.bolum), args.cikti.resolve(), args.sessiz,
               LocalComfy(args.comfy_port) if args.wan else None, args.ses)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        print(f"Render durdu: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
