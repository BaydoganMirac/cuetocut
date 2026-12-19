"""Choose a visual source before committing work to the image or video model."""
import re


def wants_3d(topic):
    return bool(re.search(r"\b(?:3\s*[db]|(?:3|üç)\s*boyutlu|three[ -]dimensional)\b"
                          r"(?!\s+(?:yazıcı\w*|baskı\w*|print\w*|istemiyorum|olmasın|değil))", topic, re.I))


def wants_web(topic):
    return bool(re.search(r"\b(?:html5?|css3?|javascript|gsap|web animasyon\w*|web animation)\b"
                          r"(?!\s+(?:istemiyorum|olmasın|değil))", topic, re.I))


def mixed_3d(topic):
    """A bare 3D request retains the original full-film contract."""
    if not wants_3d(topic) or re.search(
            r"\b(?:tamamı\w*|tamamen|tümü\w*|her sahne\w*|baştan sona|entirely|all shots|fully|only 3d)\b",
            topic, re.I):
        return False
    return wants_web(topic) or bool(re.search(
        r"\b(?:karma|karışık|hibrit|hybrid|mixed media|mix with|2[db]|iki boyutlu|gerçek görüntü\w*|"
        r"real footage|hareketli grafik\w*|motion graphics|sadece (?:\w+ ){1,4}3[bd]|yalnızca (?:\w+ ){1,4}3[bd])\b",
        topic, re.I))


def configure(project, provider, graphics):
    """Only called for new, sourced factual jobs. Never upgrade provider permissions."""
    topic = project["brief"]
    if project.get("style") not in ("auto", "technical"):
        return
    if wants_3d(topic) and provider in ("claude", "gemini") and mixed_3d(topic):
        raise ValueError("Özgün 3B ve karma çekim için Hybrid menüsünden Codex’i seç.")
    if provider == "codex" and wants_3d(topic):
        if not mixed_3d(topic):
            project.update(style="technical", construct_scene=True)
            return
        project["mixed_scene"] = True
    if provider in ("codex", "claude", "gemini"):
        if wants_web(topic) and not graphics and (project.get("mixed_scene") or
                re.search(r"animasyon|animation|hareketli grafik|motion graphics", topic, re.I)):
            raise ValueError("Özel web animasyonu için Üretim hazırlığı ekranından Grafikler’i aç.")
        if graphics:
            project["web_scenes"] = True


def check_routes(project, routes):
    is_3d = [route in ("constructed", "blender") for route in routes]
    if project.get("mixed_scene") and (not any(is_3d) or all(is_3d)):
        raise ValueError("Karma plan en az bir 3B çekim ve başka bir yöntem içermeli.")
    if project.get("web_scenes") and wants_web(project["brief"]) and "web" not in routes:
        raise ValueError("İstenen HTML animasyonu için en az bir hareketli web çekimi gerekli.")


def check_delivery(project, story, media):
    routes = []
    for i, (shot, source) in enumerate(zip(story["shots"], media, strict=True), 1):
        method = source["source_method"]
        custom = method == "blender" and (source.get("camera") or {}).get("action") == "constructed"
        expected = "constructed" if project.get("construct_scene") else shot.get("render_method")
        if project.get("mixed_scene") and shot.get("spatial_view") and method != "blender":
            raise ValueError(f"{i}. sahne için 3B mekanizma bulunamadı.")
        if expected and (not source.get("video") or (expected == "constructed" and not custom)
                         or (expected == "web" and method != "web")):
            raise ValueError(f"{i}. sahne için istenen görüntü yöntemi doğrulanamadı.")
        routes.append("constructed" if custom else method)
    check_routes(project, routes)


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
        method = shot.get("render_method")
        if shot["kind"] == "diagram" and method in ("constructed", "web"):
            if method == "constructed" and project.get("mixed_scene"):
                return method
            if method == "web" and project.get("web_scenes"):
                return method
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
        (native if route in ("measured", "schematic", "mechanism","constructed","web") else generation).append(i)
    return set(native + generation[:limit]) if limit else set()
