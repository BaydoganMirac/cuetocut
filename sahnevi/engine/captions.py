"""Fit timed captions within a scene without editing the spoken text."""

import math
import unicodedata


READING_SPEED = 20


def character_count(text):
    return len(unicodedata.normalize("NFC", " ".join(text.split())))


class CaptionTimingError(ValueError):
    category = "captions"

    def __init__(self, scene, second):
        minutes, seconds = divmod(int(second), 60)
        super().__init__(f"Sahne {scene}, {minutes:02}:{seconds:02} civarında altyazıyı okumak için yeterli süre yok.")


def fit_caption_cues(cues, scene_end, scene, fps):
    """Use quiet time or delay the next caption by at most a quarter second."""
    fitted = []
    previous_end = 0
    earliest_problem = None
    for start, end, text in cues:
        required = max(1, math.ceil(character_count(text) * fps / READING_SPEED))
        begin = max(start, previous_end)
        finish = max(end, begin + required)
        if not fitted or start >= previous_end:
            earliest_problem = start
        if begin - start > fps // 4 or finish > min(scene_end, end + fps):
            raise CaptionTimingError(scene, earliest_problem / fps)
        fitted.append((begin, finish, text))
        previous_end = finish
    return fitted


def fast_caption_starts(entries):
    return [cue["start"] for cue in entries
            if character_count(cue["text"]) * 1000 > READING_SPEED * round((cue["end"] - cue["start"]) * 1000)]
