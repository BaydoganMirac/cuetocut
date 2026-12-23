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


def layout(shot, cues, observation, *, locked=False, title=False, cutaway=False):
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
            first = y-height
            if cutaway:
                # Worst case two centered lines, including the entry motion.
                center = y-76 if band == "lower" else round(1280*.195)
                first, y = center-66, center+74
            if first < math.ceil(1280*top/100):
                found.add("edge")
            for kind,(a,b) in focus.items():
                if y+gap > 1.28*a and first-gap < 1.28*b:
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


def compose(shot, cues, observation, chapter, *, title=False, locked=False):
    """Find one stable strip for the entire shot, shared by both platform exports."""
    position = shot.get("caption_position", "lower")
    regions_seen = regions(observation)
    focus = dict(regions_seen or {})
    for key in ("front", "rear"):
        item = ((observation or {}).get("focus") or {}).get(key, {})
        if isinstance(item, dict):
            a, b = item.get("top"), item.get("bottom")
            if type(a) is type(b) is int and 0 <= a < b <= 1000:
                focus[key] = (a,b)
    font = shot.get("caption_size", 37)
    lines = max((len(textwrap.wrap(text, 24, break_long_words=False, break_on_hyphens=False))
                 for _,_,text in cues), default=1)
    height = math.ceil(lines * font * 1.2) + 12
    extra = 65 if chapter else 0
    # Coordinates are in the 720x1280 ASS canvas. Respect both platforms' insets.
    lower = min(1280 - math.ceil(1280*b/100) for _,_,_,b in CAPTION_INSETS.values()) - 12
    upper = max(math.ceil(1280*t/100) for _,t,_,_ in CAPTION_INSETS.values()) + 12 + height + extra
    preferred = upper if position == "upper" else lower
    if title and not chapter:
        focus["title"] = (135, 305)
    def penalty(y):
        top = y-height-extra
        overlaps = [max(0, min(y+14, b*1.28) - max(top-14, a*1.28)) for a,b in focus.values()]
        return (sum(overlaps), abs(y-preferred))
    candidates = [preferred] if locked else [lower, upper, *range(upper, lower, 12)]
    if "title" in focus and not locked:
        # The baked title is a known text layer. Estimated regions must not push
        # a second line of text on top of it when the frame is crowded.
        below = [y for y in candidates if y-height-extra-14 >= focus["title"][1]*1.28]
        candidates = below or candidates
    # An explanatory curve, trail or moving marker can extend well beyond the
    # detected subject. Prefer a clear safe edge to hugging its bounding box.
    if not locked and shot.get("visual_need") in {"flow", "graphic", "spatial"}:
        edges = [y for y in (lower, upper) if y in candidates and not penalty(y)[0]]
        candidates = edges or candidates
    y = min(candidates, key=penalty)
    actual = "upper" if y < 570 else "lower"
    # Cloud's position enum distinguishes only the two bands. A small displacement
    # within the same band stays in caption_band, not a cross-band move.
    status = ("review" if penalty(y)[0] else "unknown" if regions_seen is None else
              "moved" if actual != position else "clear" if focus else "none_detected")
    decision = dict(position=actual, status=status)
    if status in ("review", "moved"):
        where = y if status == "review" else preferred
        aliases = {"front":"part", "rear":"part", "title":"graphic"}
        decision["subjects"] = sorted({aliases.get(key,key) for key,(a,b) in focus.items()
                                       if where+14 > a*1.28 and where-height-extra-14 < b*1.28})
    if status == "moved":
        decision["prior"] = position
    return decision, dict(bottom=y, top=y-height-extra, chapter=chapter)


def report(scenes):
    return {str(s["number"]):s["caption_focus"] for s in scenes if "caption_focus" in s}
