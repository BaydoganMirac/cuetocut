"""Compare dry takes locally. Never synthesize from a generated voice or retune a waveform."""
import math
from dataclasses import dataclass


# Short, conversational cues keep the expression in the words, not a new character.
CUES = {
    "neutral": ("Natural everyday conversation, relaxed and clear", "Calm, clear explanation"),
    "curious": ("Relaxed and conversational, a small hint of curiosity in the last words", "Quietly curious"),
    "excited": ("Conversational, energized by a discovery, emphasize one word", "Quiet excitement"),
    "warm": ("Natural conversation with a friend, a little warmth", "Gentle warmth"),
    "tense": ("Measured conversational pace, slight suspense before the reveal", "Subtle anticipation"),
    "serious": ("Calm and serious, clear emphasis on the key words", "Quiet conviction"),
    "sad": ("Soft sadness, thoughtful and sincere, steady breath", "A trace of sadness"),
    "joyful": ("Natural conversation with a smile, genuine relief", "Restrained delight"),
    "awed": ("Quiet wonder, slight emphasis on the discovery", "A hint of wonder"),
}
FINISH = {
    "resolve": "Land the answer naturally", "reflect": "A soft unhurried finish",
    "impact": "A decisive last word", "open": "Finish the phrase thoughtfully",
    "loop": "Keep the rhythm flowing",
}
EDITION = "performance-1"


def readings(tone, cadence):
    main, gentle = CUES[tone]
    end = ". " + FINISH[cadence] if cadence else ""
    return (main + end, f"{gentle}, conversational, steady pace{end}",
            f"Natural everyday conversation, relaxed and clear. {gentle}{end}")


@dataclass(frozen=True)
class Take:
    vector: object
    pitch: float | None
    onset: float | None
    release: float | None
    level: float
    peak: float
    seconds: float
    span_st: float | None = None
    colour: tuple = ()


def voice_colour(frames):
    """Broad-band speech envelope relative to the middle register, independent of gain."""
    import numpy as np
    if len(frames) < 48:
        return ()
    # Overlapping 50 ms, 16 kHz windows. Reduce the influence of isolated plosives.
    spectrum = np.abs(np.fft.rfft(frames[::3] * np.hanning(800), axis=1))**2
    bands = (5, 20, 45, 90, 180, 330)
    power = np.stack([spectrum[:, a:b].sum(axis=1) for a, b in zip(bands, bands[1:])], axis=1)
    power = np.minimum(power, np.percentile(power, 95, axis=0)).mean(axis=0)
    db = 10*np.log10(np.maximum(power, 1e-12))
    return tuple(float(x) for x in db-db[:4].mean())


def measure(model, audio):
    from .voice_match import decode, vector_from_samples
    samples = decode(audio)
    return analyze(samples, vector_from_samples(model, samples))


def analyze(samples, vector):
    """Voiced frames only, 50 ms windows at 16 kHz. Silence and unvoiced speech have no F0."""
    import numpy as np
    x = samples.astype("d") / 32768
    frames = np.lib.stride_tricks.sliding_window_view(x, 800)[::160]
    frames = frames - frames.mean(axis=1, keepdims=True)
    levels = 10*np.log10(1e-12 + np.mean(frames**2, axis=1))
    active = levels > max(-55, float(levels.max())-28)
    pitches = []
    for frame in frames[active]:
        corr = np.correlate(frame, frame, "full")[799:1040]
        energy = np.r_[0., np.cumsum(frame**2)]
        lag = np.arange(len(corr))
        corr /= np.sqrt(energy[800-lag]*(energy[-1]-energy[lag]) + 1e-24)
        peaks = np.flatnonzero((corr[1:-1] >= corr[:-2]) & (corr[1:-1] > corr[2:])) + 1
        peaks = peaks[(peaks >= 35) & (corr[peaks] > .63)]
        if len(peaks):
            best = peaks[corr[peaks] >= .91*corr[peaks].max()][0]
            pitches.append(16000/best)
    def center(values):
        return float(np.median(values)) if len(values) >= 10 else None
    level = float(np.percentile(levels[active], 75)) if active.any() else float(levels.max())
    span = interval(*np.percentile(pitches, [10, 90])) if len(pitches) >= 24 else None
    return Take(vector, center(pitches), center(pitches[:24]), center(pitches[-24:]),
                level, 20*math.log10(max(1e-6, float(np.max(np.abs(x))))), len(x)/16000, span,
                voice_colour(frames[active]))


def interval(a, b):
    return abs(12*math.log2(a/b)) if a and b else None


def gain(take, previous):
    """One bounded gain for the entire line. Leave emphasis and internal dynamics intact."""
    target = -22 if previous is None else max(-25, min(-19, previous.level))
    gap = target-take.level
    correction = math.copysign(max(0, abs(gap)-1.2), gap)
    return min(max(-6, min(5, correction)), max(0, -2-take.peak))


def compare(take, reference, previous):
    evidence = dict(similarity=round(float(take.vector @ reference.vector), 4),
                    reference_st=interval(take.pitch, reference.pitch),
                    pitch_hz=take.pitch, level_db=take.level, span_st=take.span_st)
    if previous is not None:
        evidence.update(adjacent=round(float(take.vector @ previous.vector), 4),
                        step_st=interval(take.pitch, previous.pitch),
                        boundary_st=interval(take.onset, previous.release),
                        level_step_db=abs(take.level-previous.level))
    return {k: round(v, 4) if v is not None else None for k, v in evidence.items()}


def evaluate(take, reference, previous):
    """Return rank and whether a gentler reading is worth trying. Thresholds are edit heuristics."""
    e = compare(take, reference, previous)
    identity = e["similarity"]
    short = take.seconds < 1.6
    pair_short = short or (previous is not None and previous.seconds < 1.6)
    paired = e.get("adjacent", identity)
    drift = e["reference_st"] or 0
    step = e.get("step_st") or 0
    edge = e.get("boundary_st") or 0
    if (identity < (.32 if short else .45) or
            (previous is not None and paired < (.22 if pair_short else .36)) or
            drift > (7 if short else 5) or step > (7 if pair_short else 5)):
        return None
    level = abs((take.level + gain(take, previous)) - previous.level) if previous else 0
    cost = (max(0, drift-1.6) + 1.4*max(0, step-1.6) + .4*max(0, edge-4)
            + .5*max(0, level-2))
    rank = .7*identity + .3*paired - .055*cost
    retry = (identity < (.50 if short else .70) or paired < (.44 if pair_short else .60)
             or drift > 3 or step > 3 or edge > 6 or level > 4)
    return rank, retry
