"""Choose a visual source before committing work to the image or video model."""
import re

from . import art_direction
from .duration import SHOT_COUNTS


def wants_3d(topic):
    return bool(re.search(r"\b(?:3\s*[db]|(?:3|üç)\s*boyutlu|three[ -]dimensional)\b"
                          r"(?!\s+(?:yazıcı\w*|baskı\w*|print\w*|istemiyorum|olmasın|değil))", topic, re.I))


def wants_three(topic):
    return bool(re.search(r"\bthree[. -]?js\b(?!\s+(?:istemiyorum|olmasın|değil))", topic, re.I))


def wants_webgl(topic):
    return bool(re.search(r"\b(?:webgl(?:\s*2)?|glsl)\b(?!\s+(?:istemiyorum|olmasın|değil))",topic,re.I))


def wants_three_code(topic):
    return wants_three(topic) and bool(re.search(
        r"\bthree[. -]?js\s+(?:kodu\w*|kodla\w*|code)\b", topic, re.I))


def needs_blender(topic):
    return wants_3d(topic) and (not (wants_three(topic) or wants_webgl(topic))
                                or bool(re.search(r"\bblender\b", topic, re.I)))


def wants_web(topic):
    return bool(re.search(r"\b(?:html5?|css3?|javascript|gsap|web animasyon\w*|web animation)\b"
                          r"(?!\s+(?:istemiyorum|olmasın|değil))", topic, re.I))


def mixed_3d(topic):
    """A bare 3D request retains the original full-film contract."""
    if not wants_3d(topic) or re.search(
            r"\b(?:tamamı\w*|tamamen|tümü\w*|her sahne\w*|baştan sona|entirely|all shots|fully|only 3d)\b",
            topic, re.I):
        return False
    return wants_web(topic) or wants_three(topic) or wants_webgl(topic) or bool(re.search(
        r"\b(?:karma|karışık|hibrit|hybrid|mixed media|mix with|2[db]|iki boyutlu|gerçek görüntü\w*|"
        r"real footage|hareketli grafik\w*|motion graphics|sadece (?:\w+ ){1,4}3[bd]|yalnızca (?:\w+ ){1,4}3[bd])\b",
        topic, re.I))


def configure(project, provider, graphics, *, three=False, webgl=False, blender=None):
    """Only called for new, sourced factual jobs. Never upgrade provider permissions."""
    topic = project["brief"]
    if project.get("style") not in art_direction.DIRECTED_STYLES:
        return
    if needs_blender(topic) and provider in ("claude", "gemini") and mixed_3d(topic):
        raise ValueError("Özgün 3B ve karma çekim için Hybrid menüsünden Codex’i seç.")
    if provider == "codex" and needs_blender(topic):
        if not mixed_3d(topic):
            project.update(style="technical", construct_scene=True)
            return
        project["mixed_scene"] = True
    if provider in ("codex", "claude", "gemini"):
        if wants_web(topic) and not graphics and (project.get("mixed_scene") or
                re.search(r"animasyon|animation|hareketli grafik|motion graphics", topic, re.I)):
            raise ValueError("Özel web animasyonu için Üretim hazırlığı ekranından Grafikler’i aç.")
        if wants_three(topic) and not (graphics and three):
            raise ValueError("Three.js için Grafikler’i açıp Three.js’i etkinleştir. WebGL 2 gerekli.")
        if wants_webgl(topic) and not (graphics and (webgl or three)):
            raise ValueError("WebGL çekimi için Grafikler’i aç. Tarayıcıda WebGL 2 gerekli.")
        if not project.get("motion", 1):
            if wants_three(topic) or wants_web(topic) or wants_webgl(topic):
                raise ValueError("Özel animasyon için hareketli video seç.")
            return
        project["auto_direct"] = True
        if graphics:
            project["web_scenes"] = True
            if webgl or three:
                project["webgl_scenes"] = True
            if three:
                project["three_scenes"] = True
        if provider == "codex" and (blender if blender is not None else project.get("mixed_scene")):
            project["blender_scenes"] = True
        if project.get("mixed_scene") and not project.get("blender_scenes"):
            raise ValueError("İstenen karma Blender çekimi için Blender gerekli.")


def check_routes(project, routes, shots=()):
    if project.get("webgl_scenes") and wants_webgl(project["brief"]) and not any(
            s.get("program_kind") == "webgl" for s in shots):
        raise ValueError("En az bir özgün WebGL çekimi gerekli.")
    if project.get("three_scenes") and wants_three(project["brief"]) and "three" not in routes:
        raise ValueError("En az bir Three.js çekimi gerekli.")
    if project.get("three_scenes") and wants_three_code(project["brief"]) and not any(
            s.get("program_kind") == "three_code" for s in shots):
        raise ValueError("En az bir özgün Three.js kodu gerekli.")
    is_3d = [route in ("constructed", "blender", "three") for route in routes]
    if project.get("mixed_scene") and not any(route in ("constructed", "blender") for route in routes):
        raise ValueError("İstenen Blender çekimi eksik.")
    if project.get("mixed_scene") and all(is_3d) and not wants_three(project["brief"]):
        raise ValueError("Karma plan en az bir 3B çekim ve başka bir yöntem içermeli.")
    if project.get("web_scenes") and wants_web(project["brief"]) and not any(
            route == "web" and (not shots or not shots[i].get("program_kind"))
            for i, route in enumerate(routes)):
        raise ValueError("İstenen HTML animasyonu için en az bir hareketli web çekimi gerekli.")


def check_delivery(project, story, media):
    routes = []
    for i, (shot, source) in enumerate(zip(story["shots"], media, strict=True), 1):
        method = source["source_method"]
        custom = method == "blender" and (source.get("camera") or {}).get("action") == "constructed"
        expected = "constructed" if project.get("construct_scene") else shot.get("render_method")
        if (project.get("mixed_scene") or project.get("auto_direct")) and shot.get("spatial_view") and method != "blender":
            raise ValueError(f"{i}. sahne için 3B mekanizma bulunamadı.")
        if shot.get("program_kind") and source.get("program_kind") != shot["program_kind"]:
            raise ValueError(f"{i}. sahnede istenen grafik programı bulunamadı.")
        if expected and (not source.get("video") or (expected == "constructed" and not custom)
                         or (expected in ("web", "three") and method != expected)):
            raise ValueError(f"{i}. sahne için istenen görüntü yöntemi doğrulanamadı.")
        routes.append("constructed" if custom else method)
    check_routes(project, routes, story["shots"])


def hybrid_topic(job):
    options = job.get("options", {})
    return (job.get("kind") == "produce" and not job.get("base") and not job.get("media")
            and not options.get("script") and options.get("genre") == "factual"
            and options.get("target_seconds") in SHOT_COUNTS
            and supports_sources(job))

def supports_sources(job):
    options = job.get("options", {})
    return (job.get("kind") == "produce" and options.get("genre") == "factual"
            and options.get("style", "auto") in art_direction.SOURCE_STYLES)


def direct_shots(project, shots):
    """Reconcile intent with local capabilities before ordering a single frame."""
    from . import film_look, measured_diagram
    explicit = any(test(project["brief"]) for test in (wants_three, wants_web, wants_webgl, needs_blender))
    for index, shot in enumerate(shots):
        fit_timing(project, shot)
        need = shot.get("visual_need", "other")
        if need not in film_look.NEEDS:
            raise ValueError(f"{index+1}. sahnenin görsel amacı geçersiz.")
        text = shot.get("accent", "")
        if text:
            text = " ".join(text.split()) if isinstance(text, str) else ""
            # Only repeat existing words. Never use a generated caption as a new factual claim.
            if (not index or len(text) > 26 or len(text.split()) > 3 or
                    not re.fullmatch(r"[\w ’'-]+", text) or
                    len(re.findall(r"(?<!\w)" + re.escape(text) + r"(?!\w)", shot["narration"])) != 1):
                text = ""
            shot["accent"] = text
        protected = (not project.get("auto_direct") or project.get("genre") != "factual"
                     or shot.get("kind") != "diagram" or not shot.get("references")
                     or not shot.get("motion_value") or shot.get("render_method") == "constructed"
                     or any(shot.get(k) for k in ("asset_number", "spatial_view", "piston_view",
                                                  "original_constraints", "required_media", "orbit_take")))
        if protected or explicit:
            continue
        # Quantitative evidence wins over a decorative medium, even when the planner chose code.
        choice = None
        if measured_diagram.mode(shot):
            choice = ("measured", None, None)
        elif need in ("evidence", "measurement") or not project.get("web_scenes"):
            continue
        elif project.get("style") in art_direction.LOOKS:
            # The material determines which surfaces the author can actually draw.
            # The explicit renderer, evidence and exact measurement guards above still win.
            if project["style"] == "isometric" and project.get("three_scenes"):
                choice = ("material", "three", "three_code" if project.get("webgl_scenes") else None)
            elif project.get("webgl_scenes"):
                choice = ("material", "web", "webgl")
            elif project["style"] != "isometric":
                choice = ("material", "web", None)
            if need == "return":
                shot["join"] = "match"
            elif need == "continuity" and index:
                shot["join"] = "continue"
        elif index and (need in ("continuity", "return") or (
                shot.get("join") == "continue" and shot.get("program_kind")
                and shot["program_kind"] == shots[index-1].get("routing", {}).get("requested"))):
            before = shots[0] if need == "return" else shots[index-1]
            method = before.get("render_method")
            if (method in ("web", "three") and not before.get("orbit_take")
                    and (method != "three" or project.get("three_scenes"))
                    and (not before.get("program_kind") or project.get("webgl_scenes"))):
                # A routed opening can change technique. Carry an uninterrupted pair together.
                choice = ("return" if need == "return" else "continuity", method, before.get("program_kind"))
                shot["join"] = "match" if need == "return" else "continue"
        elif shot.get("join") != "continue" or not index:
            if need == "flow" and project.get("webgl_scenes"):
                choice = ("flow", "web", "webgl")
            elif need == "spatial" and project.get("three_scenes"):
                choice = ("spatial", "three", "three_code" if project.get("webgl_scenes") else None)
            elif need == "graphic" and not shot.get("render_method"):
                choice = ("graphic", "web", None)
        if choice:
            reason, method, program = choice
            prior = shot.get("program_kind") or shot.get("render_method") or "diagram"
            shot.pop("render_method", None)
            shot.pop("program_kind", None)
            if method:
                shot["render_method"] = method
            if program:
                shot["program_kind"] = program
            shot["routing"] = dict(requested=prior, selected=program or method or "measured", reason=reason)


def fit_timing(project, shot):
    """A live counter needs frame-dependent text, which static drawing layers cannot supply."""
    from . import measured_diagram
    if (project.get("auto_direct") and project.get("web_scenes") and shot.get("kind") == "diagram"
            and shot.get("references") and shot.get("motion_value")
            and not any(shot.get(k) for k in ("render_method","spatial_view","piston_view","asset_number",
                                             "original_constraints","required_media"))
            and measured_diagram.timed_event(shot)):
        animated = dict(shot, render_method="web")
        if not measured_diagram.mode(animated):
            shot["render_method"] = "web"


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
        if project.get("auto_direct") and method and shot.get("references") and measured_diagram.mode(shot):
            return "measured"
        if shot["kind"] == "diagram" and method in ("constructed", "web", "three"):
            if method == "three" and project.get("three_scenes"):
                return method
            if method == "constructed" and (project.get("blender_scenes") or project.get("mixed_scene")):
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
        (native if route in ("measured", "schematic", "mechanism","constructed","web","three") else generation).append(i)
    return set(native + generation[:limit]) if limit else set()
