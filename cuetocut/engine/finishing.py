"""Editing rules for newly directed, voice-led films. All cue boundaries are frame numbers."""
import json
import math
import re

from .captions import READING_SPEED
from .render import FPS
from .voice import caption_starts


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


def release_frames(cadence, files, frames, room):
    """Reserve only the missing part of the last breath, inside film and renderer budgets."""
    tail = {"reflect": 1.05, "resolve": .83, "open": .90, "impact": .48}.get(cadence)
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
                if (j-i == 1 or words[j-1].lower() in ("ve","bir","ile","the","and","of","mavi","kızıl","kırmızı")
                        or (j<len(words) and words[j].lower() in ("için","gibi","de","da"))):
                    score += 4
                if score < best.get(j, (math.inf,))[0]:
                    best[j] = score, best[i][1]+[(edges[i], edges[j], text)]
        if len(words) not in best:
            return None
        result.extend(best[len(words)][1])
    return result


def mix_graph(inputs, samples):
    # Process speech separately. Compensate limiter delay before the sample-accurate trim.
    combine = f"amix=inputs={len(inputs)}:duration=first:normalize=0"
    return (inputs[0] + "highpass=f=80,equalizer=f=280:t=q:w=1:g=-1.3,"
            "equalizer=f=3200:t=q:w=1.1:g=1.2,acompressor=threshold=0.13:ratio=2:attack=10:release=110,"
            "aformat=channel_layouts=stereo[voice];[voice]" + "".join(inputs[1:]) + combine +
            ",loudnorm=I=-16:TP=-1.8:LRA=7,aresample=48000,apad,"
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
