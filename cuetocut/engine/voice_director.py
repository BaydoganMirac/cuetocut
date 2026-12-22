"""Chatterbox performance plan. The actor gets only the approved spoken words."""
import math

EDITION = "director-2"
BRIGHT = {"curious", "excited", "joyful", "awed"}
QUIET = {"sad", "serious"}


def plan(line, focus, number, total, turn=None):
    if "?" in line["text"]:
        beat = "question"
    elif line["end"] or number == total:
        beat = "closing"
    elif number == turn:
        beat = "reveal"
    elif number == 1:
        beat = "opening"
    else:
        beat = "explain"
    return dict(line, beat=beat, focus=focus, edition=EDITION)


def groups(lines):
    """Keep a response in context, but let turning points start a new take."""
    block = []
    for i, line in enumerate(lines):
        if block:
            first = lines[block[0]]
            if (line is None or len(block) == 2 or first["end"] or line["beat"] == "reveal"
                    or len(first["text"]) + len(line["text"]) > 210
                    or len(first["text"].split()) + len(line["text"].split()) > 30):
                yield block
                block = []
        if line is not None:
            block.append(i)
    if block:
        yield block


def requests(lines, language):
    script = " ".join(row["text"] for row in lines)
    tones = {row["tone"] for row in lines}
    beats = {row["beat"] for row in lines}
    ending = lines[-1]["end"]
    if ending == "reflect" or tones <= QUIET:
        energy = .4
    elif "question" in beats or ending == "impact" or tones & {"excited", "joyful"}:
        energy = .67
    elif "reveal" in beats or ending == "resolve":
        energy = .60
    elif tones & BRIGHT or "opening" in beats:
        energy = .58
    else:
        energy = .5
    for mode, seed, emphasis, cfg, temp in (
        ("expressive", 1301, min(energy, .61), .38, .74),
        ("clear", 871, .48, .40, .69),
        ("gentle", 17, .52, .38, .72),
    ):
        yield dict(text=script, language=language, mode=mode, seed=seed,
                   exaggeration=emphasis, cfg_weight=cfg, temperature=temp)


def distance(a, b):
    if not a.colour or not b.colour:
        return None
    return round(math.sqrt(sum((x-y)**2 for x, y in zip(a.colour, b.colour, strict=True))/len(a.colour)), 3)


def continuity(takes, reference, previous):
    """A good average cannot mask a different speaker in the second sentence."""
    costs = []
    for take in takes:
        same = float(take.vector @ reference.vector)
        adjacent = float(take.vector @ previous.vector) if previous is not None else same
        short = take.seconds < 1.6
        if same < (.32 if short else .52):
            return None
        if previous is not None and adjacent < (.25 if short or previous.seconds < 1.6 else .46):
            return None
        cost = .9*(1-same) + .65*(1-adjacent)
        cost += .055*(distance(take, reference) or 0)
        if previous is not None:
            cost += .055*(distance(take, previous) or 0)
        costs.append(cost)
        previous = take
    return round((max(costs)+sum(costs)/len(costs))/2, 4)


def match_colour(samples, take, reference, rate):
    """Gentle zero-phase EQ. No time stretching, pitch shifting or recursive matching."""
    import numpy as np
    gap = distance(take, reference)
    if gap is None or gap < .8 or take.seconds < 1.35:
        return samples, []
    delta = np.array(reference.colour)-np.array(take.colour)
    # Short dialogue is phoneme-dependent. Avoid chasing individual formants.
    correction = np.clip(.56*delta, -2., 2.)
    n = 513
    freq = np.fft.rfftfreq(n, 1/rate)
    db = np.interp(freq, [0, 240, 625, 1270, 2500, 4800, 7500, rate/2],
                   [0, *correction, 0, 0])
    kernel = np.fft.fftshift(np.fft.irfft(10**(db/20), n=n))*np.hanning(n)
    filtered = np.convolve(samples, kernel, mode="same")
    peak = max(1., float(np.max(np.abs(filtered))))
    return filtered * min(1., 30000/peak), [round(float(v), 2) for v in correction]


def focus_level(samples, marks, focus, rate):
    """A soft cue, not a claim that the actor stressed a particular syllable."""
    import numpy as np
    if not focus:
        return None
    words = [word for word, _ in marks]
    for i in range(len(words)-len(focus)+1):
        if words[i:i+len(focus)] != focus:
            continue
        a = round(marks[i][1]*rate)
        j = i + len(focus)
        b = round(marks[j][1]*rate) if j < len(words) else len(samples)
        power = samples.astype(float)**2
        if b-a >= rate*.06 and power.mean() > 0:
            return round(10*math.log10(max(1., power[a:b].mean())/power.mean()), 2)
    return None


def quiet_edges(samples, rate):
    """Count quiet 10 ms intervals next to a proposed edit."""
    import numpy as np
    n = rate // 100
    if len(samples) < n:
        return 0, 0
    x = samples.astype(float)
    limit = max(90**2, (np.abs(x).max() * .01)**2)
    def edge(x):
        power = (x[:len(x)//n*n].reshape(-1, n)**2).mean(axis=1)
        active = np.flatnonzero(power > limit)
        return int(active[0])*10 if len(active) else 0
    return edge(x), edge(x[::-1])


def review(lines, pieces, takes, rate, step):
    """Compare measured inflection and focus. Add room only inside verified quiet gaps."""
    import numpy as np
    cost, notes, clips = 0., [], []
    edges = [quiet_edges(samples, rate) for samples, _ in pieces]
    for i, (line, (samples, marks), take) in enumerate(zip(lines, pieces, takes, strict=True)):
        bright = line["beat"] in ("question", "reveal") or line["tone"] in BRIGHT
        target = 5.0 if bright else 3.4
        if line["end"] == "reflect" or line["tone"] in QUIET:
            target = 2.4
        if take.span_st is not None:
            cost += .06*max(0., target-take.span_st) + .025*max(0., take.span_st-8)
        focus = focus_level(samples, marks, line["focus"], rate)
        if focus is not None:
            cost += .018*min(6, max(0., .5-focus, focus-5))
        note = dict(beat=line["beat"], delivery=line["tone"], focus_db=focus, padding_ms=0)
        if i+1 < len(lines):
            tail, lead = edges[i][1], edges[i+1][0]
            gap = tail+lead
            goal = 320 if line["beat"] == "question" else 220 if lines[i+1]["beat"] == "closing" else 145
            if tail >= 10 and lead >= 10 and gap < goal:
                pad = round((goal-gap)*rate/1000/step)*step
                samples = np.pad(samples, (0, pad))
                note["padding_ms"] = round(pad*1000/rate)
            note["gap_ms"] = gap+note["padding_ms"]
            cost += .0005*max(0, abs(note["gap_ms"]-goal)-75)
        notes.append(note)
        clips.append((samples, marks))
    return clips, notes, round(cost/len(lines), 4)
