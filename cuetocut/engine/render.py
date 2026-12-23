"""Video timing, frame composition and subtitle layout for CueToCut."""

import math
import re
import subprocess
import textwrap
from pathlib import Path

FPS = 24


def ffmpeg(*args: str, directory: Path) -> None:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args],
        cwd=directory, capture_output=True, text=True, errors="replace", check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "FFmpeg çalışırken hata oluştu.")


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
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "14" if width == 1080 else "20", target,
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


def balance_caption(text, columns):
    """Keep the same two-line footprint without stranding one word on the lower line."""
    if text.count("\n") != 1:
        return text
    first, second = text.split("\n")
    if len(second.split()) > 1 and len(second)*2 >= len(first):
        return text
    words = text.split()
    candidates = []
    for cut in range(1, len(words)-1):
        top, bottom = " ".join(words[:cut]), " ".join(words[cut:])
        if cut == 1 and len(top) < 7:
            continue
        if max(len(top), len(bottom)) <= columns:
            cost = abs(len(top)-len(bottom))
            if top.endswith((",", ".", "?", "!")):
                cost -= 12
            if (words[cut-1].casefold() in ("ve", "bir", "ile", "and", "of", "the", "a",
                    "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan", "yüz", "bin")
                    or words[cut].casefold() in ("de", "da", "mi", "mı", "mu", "mü")):
                cost += columns
            candidates.append((cost, top + "\n" + bottom))
    return min(candidates)[1] if candidates else text


def write_captions(work: Path, cues: list[tuple[int, int, str]], title: str, size: tuple[int, int],
                   columns: int | None = None, *, styles: list[tuple[int, str]] | None = None,
                   margins: tuple[int, int, int] | None = None, social: bool | str = False, colors=None,
                   bands=(), balanced=False, diagrams=(), mechanical_scenes=()) -> None:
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
    kinetic = bool(mechanical_scenes and social and width < height and not bands)
    if kinetic:
        # Center on the picture, allowing extra space for the TikTok action rail.
        caption_box = "&H00170F09,&H60100905,-1,0,0,0,100,100,0,0,1,3.6,2"
        from .finishing import mechanical_lines
        anchor = round(width * (.47 if social == "tiktok" else .5))
        safe = round(width * (.65 if social == "tiktok" else .80))
    columns = columns or (45 if width > height else 33)
    srt = []
    events = []
    center = (left + width - right)//2
    for band in bands:
        def panel(text, layer=0):
            events.append(f"Dialogue: {layer},{ass_time(band['start'])},{ass_time(band['end'])},Bant,,0,0,0,,{text}")
        def rect(x,y,w,h,color,alpha):
            panel(rf"{{\an7\pos({x},{y})\p1\bord0\shad0\1c&H{color}&\1a&H{alpha:02X}&}}m 0 0 l {w} 0 {w} {h} 0 {h}")
        def ink(key):
            rgb = colors[key]
            return rgb[4:] + rgb[2:4] + rgb[:2]
        top, bottom = band["top"], band["bottom"]
        # Social captions have an opaque box on each line. Leave the rest of the frame
        # unobscured, especially when the last cue has cleared and the scene is still playing.
        if colors and not (social and band.get("compact") and not band.get("chapter")):
            # Older edits and numbered chapters use a full-width panel.
            rect(0,top,width,bottom-top+6,ink("ink"),36)
            for j in range(12):
                rect(0,top-5*(j+1),width,5,ink("ink"),45+18*j)
                rect(0,bottom+6+5*j,width,5,ink("ink"),45+18*j)
        if colors and (item := band.get("chapter")):
            number, total = item["index"], item["total"]
            step = 480 // total
            for j in range(total):
                color = "orange" if j+1 == number else "mint" if j < number else "pale"
                rect(center-240+j*step,top+4,step-6,4,ink(color),0 if j < number else 146)
            label = ass_text(item["label"])
            count = f"{number:02} / {total:02}" if number else f"{total:02}"
            panel(rf"{{\an5\pos({center},{top+36})\fad(95,85)\fs28\1c&H{ink('orange')}&}}"
                  + count + r"   {\1c&HFFFFFF&}" + label, 1)
    for index, (start, end, text) in enumerate(cues, 1):
        if kinetic:
            font, band = styles[index-1] if styles else (37, "lower")
            transcript = text
            # Between the two banks the fins enter from both edges of the frame.
            joint = any(s.get("assembly") == "twin_joint" and round(s["start"]*FPS) < end
                        and start < round(s["end"]*FPS) for s in mechanical_scenes)
            available = min(safe, round(width*.53)) if joint else safe
            text, font = mechanical_lines(text, available, min(60, round(font * 1.56)))
        else:
            text = textwrap.fill(text, width=columns, break_long_words=False, break_on_hyphens=False)
            if balanced:
                text = balance_caption(text, columns)
        plain = transcript if kinetic and "—\n" in text else text
        srt.append(f"{index}\n{format_time(start)} --> {format_time(end)}\n{plain}\n")
        override = ""
        if kinetic:
            upper = band in ("upper", "above_artwork")
            if upper and start < 3 * FPS:
                title = ""
            y = round(height * .195) if upper else height-bottom-76
            rise = max(1, min(150, round((end-start)*250/FPS)))
            # Fade around actual pauses only. A cut between two phrases must
            # never produce an empty frame or a double exposure.
            fade_in = 45 if index == 1 or start > cues[index-2][1] else 0
            fade_out = 55 if index == len(cues) or end < cues[index][0] else 0
            override = (rf"{{\an5\fs{font}\move({anchor},{y+8},{anchor},{y},0,{rise})"
                        rf"\fscx96\fscy96\t(0,{rise},0.65,\fscx100\fscy100)\fad({fade_in},{fade_out})}}")
        elif styles is not None:
            font, band = styles[index - 1]
            placement = ""
            if band in ("upper", "above_artwork"):
                placement = rf"\an2\pos({(left + width - right) // 2},{round(height * 0.26)})"
                if social and start < 3 * FPS:
                    title = ""
            box = next((b for b in bands if b["start"] <= start < b["end"]), None)
            if box:
                placement = rf"\an2\pos({center},{box['bottom']})"
            override = r"{\fs" + str(font) + placement + "}"
        shown = ass_text(text)
        if diagrams or kinetic:
            from .finishing import mechanical_emphasis
            shown = r"\N".join(mechanical_emphasis(line) for line in shown.split(r"\N"))
        elif colors:
            from .finishing import emphasis
            shown = r"\N".join(emphasis(line, colors) for line in shown.split(r"\N"))
        layer = 2 if bands else 0
        events.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},Altyazı,,0,0,0,,{override}{shown}")
    (work / "captions.srt").write_text("\n".join(srt), encoding="utf-8")

    if diagrams and width < height and not bands and not any(band != "lower" for _, band in styles or ()):
        labels = {"turbine": "TURBINE", "shaft": "SHARED SHAFT", "compressor": "COMPRESSOR",
                  "intake": "INTAKE", "compression": "COMPRESSION", "power": "POWER STROKE",
                  "lag": "TURBO LAG", "combustion": "COMBUSTION"}
        for shot in diagrams:
            label = labels.get(shot.get("assembly"))
            start = max(round(shot["start"] * FPS) + 5, 3 * FPS if title else 0)
            end = min(round(shot["end"] * FPS) - 5, start + 2 * FPS)
            if label and end - start >= FPS:
                pos = rf"{{\an8\pos({(left+width-right)//2},{round(.16*height)})\fs29\bord5\1c&H99DCFF&\fad(100,180)}}"
                events.append(f"Dialogue: 1,{ass_time(start)},{ass_time(end)},Altyazı,,0,0,0,,{pos}{label}")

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
    if kinetic:
        header = header.replace("Altyazı,Arial,", "Altyazı,Segoe UI Black,")
    if colors or diagrams or kinetic:
        header = header.replace("Altyazı,Arial,", "Altyazı,Segoe UI,").replace("Başlık,Georgia,", "Başlık,Segoe UI,")
    if bands:
        header = header.replace("[Events]", "Style: Bant,Segoe UI,28,&H00FFFFFF,&H00FFFFFF,&H00121212,"
                                "&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n[Events]")
    (work / "baslik-ve-altyazi.ass").write_text(header + "\n".join(events) + "\n", encoding="utf-8")
