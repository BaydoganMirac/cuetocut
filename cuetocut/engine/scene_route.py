"""Choose a visual source before committing work to the image or video model."""
import re


def wants_3d(topic):
    return bool(re.search(r"\b(?:3\s*[db]|(?:3|üç)\s*boyutlu|three[ -]dimensional)\b"
                          r"(?!\s+(?:yazıcı\w*|baskı\w*|print\w*|istemiyorum|olmasın|değil))", topic, re.I))


def hybrid_topic(job):
    options = job.get("options", {})
    return (job.get("kind") == "produce" and not job.get("base") and not job.get("media")
            and not options.get("script") and options.get("genre") == "factual"
            and options.get("target_seconds") in (15, 30)
            and supports_sources(job))

def supports_sources(job):
    options = job.get("options", {})
    return (job.get("kind") == "produce" and options.get("genre") == "factual"
            and options.get("style", "auto") in ("auto", "technical", "documentary"))


def choose(project, story, shot):
    from . import measured_diagram, piston

    if shot.get("asset_number"):
        return "upload"
    if shot["kind"] == "documentary":
        return "catalog"
    if project["genre"] == "factual":
        if shot.get("original_constraints") or shot.get("required_media"):
            return "catalog"
        if shot.get("spatial_view"):
            return "mechanism"
        if shot.get("piston_view") in piston.VIEWS:
            return "mechanism"
        if measured_diagram.mode(shot) and shot.get("references"):
            return "measured"
        if shot["kind"] == "diagram" and (story["style"] == "technical" or project.get("sources_only")):
            return "schematic"
        if project.get("sources_only"):
            return "catalog"
    return "layers" if shot.get("cutout") else "illustration"


def moving(story, routes, limit, visuals):
    # Already moving footage costs no generation slot. A still explicitly requested stays still.
    ranked = sorted((i for i, s in enumerate(story["shots"]) if s.get("motion_value", 1) > 0),
                    key=lambda i: -story["shots"][i].get("motion_value", 1))
    native, generation = [], []
    for i in ranked:
        route = routes[i]
        if route == "catalog":
            continue
        if route == "upload":
            index = story["shots"][i]["asset_number"] - 1
            if 0 <= index < len(visuals) and visuals[index]["kind"] == "video":
                continue
        (native if route in ("measured", "schematic", "mechanism","constructed") else generation).append(i)
    return set(native + generation[:limit]) if limit else set()
