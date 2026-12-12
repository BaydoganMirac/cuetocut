"""Keep a single readable caption position for the shot across both platform exports."""
import math
import re
import textwrap

from .captions import CAPTION_INSETS


def requested_position(brief):
    return bool(re.search(r"\b(?:altyazı\w*|alt yazı\w*|subtitles?|captions?)\b", brief, re.I)
                and re.search(r"\b(?:üst\w*|alt(?:ta|tan|a|taki)?|yukarı\w*|aşağı\w*|top|above|bottom|upper|lower)\b", brief, re.I))


def regions(observation):
    result = {}
    for kind in ("part","graphic","face"):
        detail = (observation or {}).get("focus")
        item = detail.get(kind) if isinstance(detail,dict) else None
        if not isinstance(item,dict) or not isinstance(item.get("label"),str):
            return None
        label = item["label"].casefold().strip()
        a,b = item.get("top"),item.get("bottom")
        if type(a) is not int or type(b) is not int:
            return None
        if a == b == 0 and label in {"none","yok"}:
            continue
        if not 0 <= a < b <= 1000 or label in {"none","yok","belirsiz","unknown",""}:
            return None
        result[kind] = [a,b]
    if "face" not in result and any(edge["face"] in ("small", "large", "unclear")
                                    for edge in observation.get("endpoints", {}).values()):
        # A face can be visible in isolation but missing from the five-panel coordinates.
        return None
    return result


def layout(shot, cues, observation, *, locked=False, title=False):
    """Conservative line envelope. The encoded contrast and platform checks still run."""
    current = shot.get("caption_position","lower")
    if not cues:
        return {"position":current, "status":"none_detected"}
    focus = regions(observation)
    result = {"position":current,"status":"unknown"}
    if focus is None:
        return result
    if not focus:
        return {**result,"status":"none_detected"}
    lines = max(len(textwrap.wrap(text,24,break_long_words=False,break_on_hyphens=False)) for _,_,text in cues)
    height = math.ceil(lines*shot.get("caption_size",37)*1.18)+10

    def hits(band, gap):
        found = set()
        for _,top,_,bottom in CAPTION_INSETS.values():
            y = 1280 - math.ceil(1280*bottom/100)-8 if band == "lower" else round(1280*.26)
            if y-height < math.ceil(1280*top/100):
                found.add("edge")
            for kind,(a,b) in focus.items():
                if y+gap > 1.28*a and y-height-gap < 1.28*b:
                    found.add(kind)
        return sorted(found)

    conflict = hits(current,0)
    if not conflict:
        return {**result,"status":"clear"}
    other = "upper" if current == "lower" else "lower"
    # Do not displace the title, change an explicit placement or cover fitted artwork.
    if (not locked and not title and current != "above_artwork" and shot.get("kind") != "documentary"
            and not hits(other,32)):
        return {"status":"moved","position":other,"prior":current,"subjects":conflict}
    return {**result,"status":"review","subjects":conflict}


def report(scenes):
    return {str(s["number"]):s["caption_focus"] for s in scenes if "caption_focus" in s}
