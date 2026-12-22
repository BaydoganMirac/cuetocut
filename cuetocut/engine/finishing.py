"""Editing rules for newly directed, voice-led films. All cue boundaries are frame numbers."""
import json
import math
import re

from .captions import READING_SPEED
from .render import FPS
from .voice import caption_starts


def edit_plan(story, index, frames, continuous, cue, accent_time, title, *, captions=()):
    """Keep picture and speech clocks intact. Transitions consume only safe lead-in frames."""
    shots = story["shots"]
    shot = shots[index]
    transition = "cut"
    length = 0
    if index and not continuous and shot.get("transition") in ("dissolve", "fade"):
        beat = 8 if shot.get("delivery") in ("excited", "tense") else 11
        length = min(beat, frames // 5)
        if cue is not None:
            length = min(length, max(0, int(cue*FPS)-2))
        if length >= 5:
            transition = "wipe" if shot.get("visual_need") in ("graphic","measurement") else "dissolve"
        else:
            length = 0
    plan = dict(transition=transition, frames=length)
    if cue is not None and .18 < cue < frames/FPS-.25:
        plan["beat"] = round(cue, 4)
    if not story.get("chapters") and shot.get("caption_position", "lower") == "lower":
        label, start = "", 0
        if index == 0 and title and len(title) <= 36:
            label = " ".join(title.split())
        elif accent_time is not None and not continuous:
            label = shot.get("accent", "")
            start = max(0, round(accent_time*FPS) - 4)
        duration = min(frames-start, 3*FPS if not index else 2*FPS)
        if label and duration >= max(20, math.ceil(len(label)*FPS/READING_SPEED)+7):
            # Captions are relative to this shot. Keep the sound cue even when the same
            # phrase would be printed twice. A title is a separate editorial decision.
            def words(text):
                return re.findall(r"\w+", text.casefold().replace("i\u0307", "i").replace("ı", "i"))
            # A spoken accent can be inside a longer caption or span two adjacent cues.
            active = [word for left, right, text in captions if left < start + duration and right > start
                      for word in words(text)]
            phrase = words(label)
            repeated = bool(phrase) and any(active[i:i+len(phrase)] == phrase
                                            for i in range(len(active)-len(phrase)+1))
            if not index or not repeated:
                plan.update(label=label, start=start, duration=duration)
            if index and accent_time is not None and .18 < accent_time < frames/FPS-.25:
                plan["beat"] = round(accent_time, 4)
    return plan


def transition_filter(plan):
    """Short dissolve or eased diagonal wipe. N in FFmpeg blend starts at one."""
    length = plan["frames"]
    if plan["transition"] == "wipe":
        t = f"min(1,(N-1)/{length-1})"
        boundary = f"(-110+940*({t})*({t})*(3-2*({t})))/720"
        blend = f"if(lt(X/W+0.1243*Y/H,{boundary}),A,B)"
    else:
        blend = f"A*min(1,N/{length})+B*(1-min(1,N/{length}))"
    return (f"[1:v]format=yuv420p[old];[0:v][old]blend=all_expr='{blend}':"
            f"enable='lt(n,{length})':shortest=1[v]")


def speech_levels(path):
    """Ten millisecond levels on the clean PCM, before music and effects."""
    from .voice_review import energy
    return [10*math.log10(1e-12 + power / 32768**2) for power in energy(path, 100)]


def speech_end(path):
    levels = speech_levels(path)
    if not levels:
        return None
    threshold = max(-46, max(levels) - 32)
    return next(((i+1)/100 for i in reversed(range(len(levels))) if levels[i] >= threshold), None)


def release_frames(cadence, files, frames, room, *, narrative=False):
    """Reserve only the missing part of the last breath, inside film and renderer budgets."""
    tail = {"reflect": 1.05, "resolve": .83, "open": .90, "impact": .48}.get(cadence)
    if narrative and cadence in ("reflect", "resolve"):
        tail = 1.42 if cadence == "reflect" else 1.15
    if not tail or not files or room <= 0:
        return 0
    last = max(files)
    at = speech_end(files[last])
    if at is None:
        return 0
    desired = last - min(files) + math.ceil((at + tail)*FPS)
    return max(0, min(desired - frames, int(room), 240 - frames))


def align_pauses(cards, files):
    """Snap a shared boundary inside one utterance only to a nearby, clear pause."""
    from .captions import character_count

    result = list(cards)
    pauses = {}
    for i in range(1, len(result)):
        left, cut, first = result[i-1]
        start, right, second = result[i]
        if cut != start or cut in files:
            continue
        origin = max((k for k in files if k <= left), default=None)
        if origin is None or any(left < k < right for k in files):
            continue
        if origin not in pauses:
            levels = speech_levels(files[origin])
            gaps, begin = [], None
            for j, db in enumerate(levels):
                if db < -44:
                    if begin is None:
                        begin = j
                elif begin is not None:
                    if j - begin >= 7 and begin >= 20 and j <= len(levels)-15:
                        gaps.append(origin + round((begin+j)*FPS/200))
                    begin = None
            pauses[origin] = gaps
        boundary = min(pauses[origin], key=lambda x: abs(x-cut), default=cut)
        if (2 <= abs(boundary-cut) <= .28*FPS and
                boundary-left >= max(.66, character_count(first)/READING_SPEED)*FPS and
                right-boundary >= max(.66, character_count(second)/READING_SPEED)*FPS):
            result[i-1] = left, boundary, first
            result[i] = boundary, right, second
    return result


def phrase_cues(spoken, files, pronunciations):
    """Fit two to four words to actual speech. Keep the original cards if timing is uncertain."""
    result = []
    for start, end, line in spoken:
        atoms = pronunciations.keep_together(line).split(" ")
        words = [w.replace("\u00a0", " ") for w in atoms if w]
        if len(words) < 2:
            result.append((start, end, line))
            continue
        times = caption_starts(files[start], words, pronunciations)
        if not times:
            return None
        edges = [start, *(start+round(t*FPS) for t in times[1:]), end]
        if any(a >= b for a,b in zip(edges, edges[1:])):
            return None
        # Minimise reading pressure and dangling connectors. Never move the next spoken onset.
        best = {0: (0, [])}
        for j in range(1, len(words)+1):
            for i in range(max(0,j-6), j):
                if i not in best:
                    continue
                text = " ".join(words[i:j])
                duration = (edges[j]-edges[i])/FPS
                if len(text) > 34 or duration < max(.66, len(text)/READING_SPEED):
                    continue
                score = best[i][0] + (len(text)-19)**2/100 + (duration-1.24)**2
                # Prefer a complete thought when the measured next onset gives enough reading time.
                if any(w.rstrip('”"’»)').endswith((".", "!", "?", "…")) for w in words[i:j-1]):
                    score += 9
                if (j-i == 1 or words[j-1].lower() in ("ve","bir","ile","the","and","of","mavi","kızıl","kırmızı")
                        or (j<len(words) and words[j].lower() in ("için","gibi","de","da"))):
                    score += 4
                if score < best.get(j, (math.inf,))[0]:
                    best[j] = score, best[i][1]+[(edges[i], edges[j], text)]
        if len(words) not in best:
            return None
        result.extend(best[len(words)][1])
    return result


def mix_graph(inputs, samples, *, duck=False, extra_headroom=False):
    # Process speech separately. Compensate limiter delay before the sample-accurate trim.
    combine = f"amix=inputs={len(inputs)}:duration=first:normalize=0"
    bed = "[voice]" + "".join(inputs[1:])
    if duck and len(inputs) == 3:
        # Keep contact sounds in place. Only music tracks the dry narrator's envelope.
        bed = ("[voice]asplit=2[spoken][key];" + inputs[2] +
               "[key]sidechaincompress=threshold=0.037:ratio=2.2:attack=12:release=310[bed];"
               "[spoken]" + inputs[1] + "[bed]")
    # A sharp voice transient can overshoot the PCM ceiling in the AAC round trip.
    guard = "alimiter=limit=0.66:attack=5:release=80:level=0:latency=1," if extra_headroom else ""
    return (inputs[0] + "highpass=f=80,equalizer=f=280:t=q:w=1:g=-1.3,"
            "equalizer=f=3200:t=q:w=1.1:g=1.2,acompressor=threshold=0.13:ratio=2:attack=10:release=110,"
            "aformat=channel_layouts=stereo[voice];" + bed + combine +
            f",loudnorm=I=-16:TP=-1.8:LRA=7,{guard}aresample=48000,apad,"
            f"atrim=end_sample={samples},asetpts=N/SR/TB[mix]")


def voice_offset(reference, mixed, rate):
    """Find the offset of a clean voice in the AAC mix, even with music under it."""
    import numpy as np

    radius = round(.25*rate)
    length = min(len(reference),len(mixed))
    if length < 4*radius:
        return None
    template = reference[radius:length-radius]
    matches = np.correlate(mixed[:length],template,mode="valid")
    peak = int(np.argmax(matches))
    window = mixed[peak:peak+len(template)]
    power = float(np.linalg.norm(template)*np.linalg.norm(window))
    if not power or matches[peak]/power < .35:
        return None
    return round((peak-radius)*1000/rate,1)


def check_sync(video, speech, scenes):
    """Measure the actual encoded audio against the clean edit, independently at every cut."""
    import numpy as np
    from .media import command, ff

    rate = 8000
    def decode(path):
        pcm = ff("-i", path, "-vn", "-ar", rate, "-ac", 1, "-f", "f32le", "pipe:1")
        return np.frombuffer(pcm, dtype="<f4")

    mixed = decode(video)
    # With edit lists disabled, MP4 shifts the picture after frame zero by the AAC
    # priming time. Compare with actual presentation timestamps, not nominal FPS.
    packets = json.loads(command(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                                  "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                                  "-of", "json", video], timeout=25))["packets"]
    pts = sorted(float(packet["pts_time"]) for packet in packets)
    if len(pts) != round(scenes[-1]["end"]*FPS):
        raise RuntimeError("Son görüntünün kare sayısı kurgu ile uyuşmuyor.")
    for scene, wav in zip(scenes, speech, strict=True):
        start, end = (round(scene[k]*rate) for k in ("start","end"))
        delay = voice_offset(decode(wav), mixed[start:end], rate)
        mid = round((scene["start"]+scene["end"])*FPS/2)
        if delay is not None:
            delay = round(delay - 1000*(pts[mid]-mid/FPS), 1)
        scene["mix_offset_ms"] = delay
        if delay is None or abs(delay) > 1000/FPS:
            raise RuntimeError(f"{scene['number']}. sahnenin anlatımı son ses kanalında doğrulanamadı.")


def mechanical_emphasis(line):
    """One meaningful accent per line. Keep the transcript and line breaks intact."""
    def accent(match):
        color = "FFE382" if match[1] else "77BBFF"
        return r"{\1c&H" + color + "&}" + match[0] + r"{\1c&HF7FCFF&}"
    return re.sub(r"\b(?:(air|compressor|intake|cool|boost)|turbine|exhaust|hot|spark|turbo|lag|power|fuel|tire|tyre)\b",
                  accent, line, count=1, flags=re.I)


def emphasis(line, colors):
    """Accent a color word or a long term. Text has already been ASS-escaped."""
    def accent(match):
        term = match[0].casefold()
        if re.search(r"mavi|blue|soğuk|cold", term):
            color = "75D2FF"
        elif re.search(r"kırmızı|kızıl|kızar|^red$|ateş|fire", term):
            color = "FF995F"
        else:
            color = colors["mint"]
        bgr = color[4:] + color[2:4] + color[:2]
        return r"{\1c&H" + bgr + "&}" + match[0] + r"{\1c&HFAFAFA&}"
    terms = list(re.finditer(r"(?<!\w)[\w’']{3,}", line))
    if not terms:
        return line
    word = max(terms, key=lambda m: (bool(re.search("mavi|kızıl|kızar|kırmızı|blue|^red$", m[0], re.I)), len(m[0])))
    return line[:word.start()] + accent(word) + line[word.end():]
