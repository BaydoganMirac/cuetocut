"""Shared studio looks and camera decisions. No graphics imports on the desktop."""
import re
from typing import NamedTuple


class Look(NamedTuple):
    title: str
    short: str
    use: str
    direction: str
    colors: str


LOOKS = {
    "isometric": Look("İzometrik maket", "Maket", "Ürünler, mimari ve mekanizmalar",
        "A finely built isometric miniature. Show real thickness, chamfered edges, a grounding surface, "
        "soft contact shadows and satin materials. Use elevated three-quarter views with near-parallel "
        "lines. Reveal the whole miniature as well as its working detail.",
        "162636 637D85 BDD2D0 FFF7DE 0D757B 61E4C9 FF844F E4EDDD"),
    "blueprint": Look("Teknik ozalit", "Ozalit", "Düzenekler, parçalar ve katmanlar",
        "Cyanotype drafting print on rich cobalt. Fine subordinate construction lines, a very subtle "
        "regular grid, precise ivory silhouette strokes, hidden edges and sectional hatching. Use one "
        "warm signal for the active part. Never invent measurements or labels.",
        "082756 3978B5 79BDE9 F1F7FF 246BA5 72F6FF FFBA59 CCE5FA"),
    "pixel": Look("Piksel sanatı", "Piksel", "Oyunlar ve dijital kültür",
        "Hand-placed pixel art. Design the whole scene on a consistent low-resolution grid with stair-step "
        "silhouettes, chunky pixel clusters, a limited dusk palette, stepped shadow ramps and selective "
        "ordered dithering. Separate parallax planes. No smoothing or game interface.",
        "16142F 595191 A99FDD FFF2BF 306D8F 59F2BB FF7763 D4C5FF"),
    "comic": Look("Çizgi roman", "Çizgi", "Aksiyon, mizah ve dramatik anlatı",
        "Bold original comic illustration. Heavy tapered midnight contours, cel-shaded shadow blocks, "
        "foreshortening and local halftone screens. Compose on diagonals. Use expressive speed lines "
        "only on impact. No panels, speech balloons or lettering.",
        "171827 433650 96A8C0 FFF0CE 186998 6CE9EF FF503B FFD554"),
    "watercolor": Look("Suluboya", "Sulu boya", "Doğa, anılar ve sakin öyküler",
        "Luminous transparent watercolor on warm cold-pressed paper. Overlapping translucent washes, "
        "pigment pools along edges, unpainted paper highlights, subtle granulation and atmospheric depth. "
        "Keep the focal contours distinct and the texture stationary.",
        "203D46 688D8E A7CBC2 FFF8E8 38847C AAE6B0 EF834D F4E3BA"),
    "papercut": Look("Kâğıt diorama", "Kâğıt", "Katmanlar, coğrafya ve masallar",
        "A cut-paper miniature theatre. Distinct overlapping paper silhouettes in three or more depth planes, "
        "visible cut edges, broad matte color shapes and consistent offset shadows. Move planes in parallax "
        "as the camera travels. Use folded planes for changes of depth.",
        "172F43 365671 88B8AD FFF0CA 17685C 93DAAD F37655 F4CD80"),
    "neon": Look("Neon kontur", "Neon", "Işık, dalgalar ve görünmeyen akışlar",
        "A nocturnal luminous line illustration. Deep indigo negative space, precise thin cyan rim lights "
        "and localized luminous trails. Use a warm pulse on the one changing element. Keep solid silhouettes "
        "legible, glow restricted to the light sources. No HUD or floating text.",
        "090C25 4A4387 9987E0 F6F5FF 255D8D 53F5EC FF776A D8CEFF"),
    "graphite": Look("Karakalem", "Kalem", "Portreler, tarih ve gözlem",
        "An observational graphite study on lightly toothed ivory stock. Broken contours, graphite smudges, "
        "directional hatching and layered pencil pressure wrapping the form. Stationary paper grain and "
        "coherent moving marks attached to the subject. Reserve bare paper for highlights.",
        "232329 52545B 95938E FAF5E6 595A56 CCCBC2 93654B E5E2D5"),
}
DIRECTED_STYLES = ("auto", "technical", *LOOKS)
SOURCE_STYLES = (*DIRECTED_STYLES, "documentary")
SLOTS = ("ink", "outline", "steel", "paper", "teal", "mint", "orange", "pale")
VIEWS = {
    "close": "Tight opening. Show the subject and the first change together. Fill about 78% of width.",
    "context": "Establishing view. Pull back to about 50% width and show the larger object in a real setting. "
               "Include its casing, support or surroundings and an elevated three-quarter angle where possible.",
    "detail": "Insert. Isolate the working part, its neighbor and a fixed landmark. Let the rest extend out of "
              "frame only if it is not needed to understand the result. Reveal the specific point of change.",
    "oblique": "Medium raking angle. Show the depth and connection between parts from the lit side. "
               "Keep the full result readable, no mirrored geometry.",
    "return": "Resolution. Return to the opening landmark in a clean, slightly wider hero shot. "
              "Let the final state settle with its surroundings in view.",
}
STORY_VIEWS = {
    "close": "Open close on the main character or object. Include the first gesture and its target.",
    "context": "Establish the setting in a wide view. Reveal where the subject is relative to the action.",
    "detail": "Show the key gesture, expression or clue in a close insert. Retain a familiar landmark.",
    "oblique": "Show the relationship of the subjects and setting from an offset three-quarter view.",
    "return": "Compose the outcome clearly. Echo a landmark from the opening in the changed situation.",
}
FIXED = re.compile(r"\b(?:tek (?:plan|çekim|açı\w*)|sabit (?:açı\w*|kamera\w*|kadraj\w*)|"
                   r"kesintisiz|aynı açıdan|(?:kamera|kadraj) sabit|açı değişmesin|hiç kesme|"
                   r"one take|single (?:take|shot|angle)|fixed (?:shot|angle|camera)|"
                   r"locked.off|no cuts?|continuous shot)\b", re.I)
PROTECTED = ("original_constraints", "asset_number", "required_media", "orbit_take", "piston_view", "spatial_view")
GUIDANCE = """
Plan coverage before writing the first frame. Keep object identity, left/right relations and physical
state. Camera placement is a separate decision. A new idea deserves a new composition: establish its
setting, isolate the working part, show the relationship from a different viewpoint, return to the
result. Vary what the viewer learns, not merely magnification. A cut on a matching state can change
angle even on the same subject. Reserve continue for genuinely uninterrupted motion. For a single
continuous shot or a locked camera respect the brief. Avoid obstructing evidence or inventing details.
"""


def style_note(style):
    look = LOOKS.get(style)
    return ("\nArt direction for all generated scenes: "+look.direction+
            " Preserve any evidence-critical colors, shapes and proportions.\n") if look else ""


ROLES = {
    "action": "Stay with the subject and its action. Ground the scale with an identifiable landmark.",
    "location": "Cut to a wider, motivated place. Build a foreground occluder, a midground action and a "
                "distant plane in perspective. Make the surrounding world explain why this happens.",
    "insert": "Cut away to the supporting subject. Show one cause or consequence there. Let the dominant "
              "shape, eyeline or motion bridge back. Give the insert its own composition.",
    "section": "Animate a cutaway. Open the near surface to expose the supported inner layers in register. "
               "Keep part of the exterior as a scale reference. Reveal the change inside, then hold. "
               "No invented components, quantitative ratios or impossible camera penetration.",
    "analogy": "Make a short, visibly illustrative comparison. Match a shape or motion with the real subject "
               "and return to it. Keep the analogy distinct from evidence. No implied new physical claim.",
    "resolve": "Return to a recognisable opening detail in the final situation. Show its changed relationship "
               "to the surroundings. Hold the consequence still long enough to read.",
}
MOVES = {
    "locked": "Lock the camera and let the action supply the motion.",
    "dolly": "Ease forward a short distance in depth, with genuine perspective and differential parallax.",
    "track": "Track the moving point laterally. Let nearer landmarks cross faster than distant scenery.",
    "arc": "Ease around the subject by a shallow arc, revealing previously occluded geometry. Keep the axis.",
    "crane": "Rise from a foreground landmark to a wider view, revealing depth and the larger setting.",
    "pullback": "Pull back from a detail to reveal its situation in depth. Avoid scaling a finished image.",
}


def design(schema, shot_schema, project):
    """Let the same live call that sees the evidence choose the medium and the staging."""
    from .providers import STRING, obj
    prompt = ""
    fiction = project.get("genre") == "fiction"
    if project.get("style") == "auto" and not fiction:
        choices = {"technical":"Measured diagrams, mixed techniques or mechanical demonstrations.",
                   "documentary":"Real licensed footage for actual places and identifiable subjects."}
        if project.get("web_scenes"):
            choices.update({k:v.direction.split(".")[0] for k,v in LOOKS.items()})
        schema["properties"]["style"] = dict(STRING, enum=list(choices))
        schema["properties"]["style_reason"] = dict(STRING, maxLength=170)
        schema["required"].append("style_reason")
        prompt += ("\nYou are the art director. Choose the single most expressive feasible style for the "
                   "actual subject and the hardest action. In style_reason give one concrete reason in "
                   "the narration language. Use that medium consistently in generated shots. Options:\n" +
                   "\n".join(k+" - "+v for k,v in choices.items()) + "\n")
    if FIXED.search(project.get("brief") or "") or not (fiction or project.get("web_scenes")):
        return prompt
    shot_schema["properties"]["staging"] = obj(
        role=dict(STRING, enum=list(ROLES)), setting=dict(STRING,maxLength=100),
        support=dict(STRING,maxLength=120), move=dict(STRING,enum=list(MOVES)))
    shot_schema["required"].append("staging")
    if fiction:
        return """
In staging give each illustration a location in setting, a meaningful prop or reaction in support,
and a restrained camera move, all in English. Use role action for a gesture, location for a new place,
insert for a reaction or clue, analogy for an unmistakable visual metaphor, section only for a motivated
inside view and resolve for the ending. Connect places by following the same character, prop or motion.
Describe the opening composition in visual. Show what the character wants or feels through the change in
motion. Keep reference-frame continuations and requested static views intact. No directions in narration.
"""
    return prompt + """
Plan the film as connected places and causes. Describe concrete locations in staging.setting and ONE
supporting object, secondary action or visual bridge in support, both in English. Use only elements the
evidence permits. Include them in visual and motion too. Give a new idea a meaningful change of scale,
setting or subject. Use the SAME world, time, materials and screen axis. Do not keep redrawing the hero
object centered against a different color. Choose staging.role by purpose:
action for the central gesture, location for the larger world, insert for a supporting subject,
section for an animated cutaway into a source-backed interior, analogy for a clearly figurative visual
rhyme, resolve for the consequence. Prefer a location and a supporting insert in a six-shot film.
If there is a hidden mechanism, reveal it in section. Use analogy only when it clarifies the explanation.
For an analogy specify a contrasting silhouette clear of the subject's own marks. In a crossing,
establish the whole object on its starting side before it reaches the landmark. Plan enough lead-in
for any incoming dissolve. Keep both sides readable even after following the object.
A change of location or a cutaway must use join=match. Stage a sequence of motivated camera moves.
Where the subject permits it, use two or three DISTINCT moves across the film: follow a trajectory,
reveal a setting in depth or approach the decisive detail. Compose real foreground, subject and distant
planes for parallax. Let comparisons settle. Use locked when movement would obscure the evidence.
For a directional process clearly specify its visible origin, travel and destination in motion.
Maintain a single axis through an uninterrupted action. On documentary,
measurement, supplied material and constrained demonstrations use action and locked, never invent a view.
Keep narration natural. Never speak a staging instruction. All creative choices remain subject to evidence.
"""


def staging(shot):
    data = shot.get("staging")
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k].strip()
                                           for k in ("role","move","setting","support")):
        return None
    if data["role"] not in ROLES or data["move"] not in MOVES:
        return None
    return dict(role=data["role"], move=data["move"], setting=data["setting"][:100], support=data["support"][:120])


def animation_motion(motion, beat):
    """Guide the image-to-video pass independently of the opening illustration."""
    camera = beat.get("camera_plan") or {}
    if beat.get("route") != "illustration" or camera.get("hold") or camera.get("move") not in MOVES:
        return motion
    return motion.rstrip() + " " + MOVES[camera["move"]] + " Settle into the final pose."


def plan(project, story, beats):
    """Preserve authored continuations, separate independent actions in long same-view runs."""
    style = story.get("style", project.get("style"))
    look = LOOKS.get(style)
    fixed = FIXED.search(project.get("brief") or "")
    last, run = None, 0
    for i, (shot, beat) in enumerate(zip(story["shots"], beats, strict=True)):
        if (beat["route"] not in ("three", "web", "illustration") or any(shot.get(k) for k in PROTECTED)
                or shot.get("visual_need") in ("evidence", "measurement")):
            last, run = None, 0
            continue
        if look and "look" in beat:
            beat["look"] = dict(beat["look"], medium=style, treatment=look.direction,
                                colors=dict(zip(SLOTS, look.colors.split(), strict=True)))
        illustration = beat["route"] == "illustration" and project.get("genre") == "fiction"
        if (fixed or len(beats) < 3 or (not illustration and
                (not project.get("auto_direct") or "look" not in beat))):
            continue
        if illustration and (shot.get("reference_moment") == "end" or shot.get("drawing_review")):
            continue
        design_plan = staging(shot)
        role = design_plan["role"] if design_plan else None
        continuation = (last is not None and beat.get("join") == "continue"
                        and beats[i-1]["route"] == beat["route"]
                        and beats[i-1].get("program_kind") == beat.get("program_kind"))
        connected = shot.get("visual_need") == "continuity" or shot.get("reference_moment") == "end"
        # A switch of renderer already introduces a cut. Keep the two halves of its first action together.
        starts_pair = (i == 1 or (i > 1 and (beats[i-2]["route"] != beat["route"]
                       or beats[i-2].get("program_kind") != beat.get("program_kind"))))
        if continuation and (connected or (starts_pair and not beat.get("turn") and role in (None, "action")
                                          and shot.get("visual_need") != "return")):
            beat["camera_plan"] = dict(last, hold=True)
            if connected and design_plan:
                # Same camera, second beat. A pullback can reveal context without a new cut.
                beat["camera_plan"].update(design_plan, instruction="Continue the preceding action without a cut. "
                                           + MOVES[design_plan["move"]])
            elif last.get("move"):
                beat["camera_plan"].update(move="locked", instruction="Hold the preceding camera's final position.")
            continue
        if i == 0:
            view = "close"
        elif i == len(beats)-1:
            view = "return"
        elif last is None or last["view"] == "close":
            view = "context"
        elif beat.get("turn") and last["view"] != "detail":
            view = "detail"
        else:
            view = {"context":"detail", "detail":"oblique", "oblique":"context"}[last["view"]]
        if last is not None and not illustration:
            beat["join"] = "match"
        run += 1
        instruction = (STORY_VIEWS if illustration else VIEWS)[view]
        if design_plan:
            view = {"location":"context", "insert":"detail", "section":"detail", "analogy":"oblique",
                    "resolve":"return"}.get(role, view)
            if role != "action":
                instruction = ""
            instruction = (instruction + " " + ROLES[role] + " Setting: " + design_plan["setting"] +
                           ". Supporting action or visual bridge: " + design_plan["support"] + ".").strip()
        elif style == "blueprint" and not illustration:
            instruction += {
                "close": " Show a crisp, hand-drafted elevation.",
                "context": " Reveal the wider drafting sheet and an exploded axonometric view of the visible parts.",
                "detail": " Use a circular detail drawing connected by a leader to the original assembly.",
                "oblique": " Use a raked engineering projection showing the stack of visible surfaces.",
                "return": " Resolve into the original front elevation with all separate details assembled.",
            }[view]
        last = dict(view=view, instruction=instruction, setup=run, hold=False)
        if design_plan:
            last.update(design_plan)
        beat["camera_plan"] = last


    plan_travel(beats)


# Lateral and vertical travel in half-frame heights at the focal plane,
# forward travel as a fraction of focus distance, orbit angle in radians.
TRAVEL = {
    "locked": (0, 0, 0, 0),
    "track": (.15, 0, 0, 0),
    "crane": (0, .14, -.04, 0),
    "arc": (0, 0, 0, .115),
    "dolly": (0, 0, .115, 0),
    "pullback": (0, 0, -.14, 0),
}


def plan_travel(beats):
    """Make sparse coverage purposeful without overriding fixed or evidentiary shots."""
    eligible = [b for b in beats if b.get("program_kind") in ("webgl", "three_code")
                and b.get("camera_plan", {}).get("move") in MOVES]
    setups = [b for b in eligible if not b["camera_plan"]["hold"]]
    # Keep a comparison in registration. Supply missing moves on independent
    # setups only when the initial plan has little variation.
    used = {b["camera_plan"]["move"] for b in eligible} - {"locked"}
    goal = min(3, len(setups)-1)
    seen = set()
    for i,b in enumerate(beats):
        plan = b.get("camera_plan") or {}
        if plan.get("hold") or "move" not in plan or b.get("program_kind") not in ("webgl","three_code"):
            continue
        if len(used) >= goal:
            break
        duplicate = plan["move"] in seen
        seen.add(plan["move"])
        if ((plan["move"] != "locked" and not duplicate) or plan["role"] == "analogy"
                or b.get("frames", 96) < 36 or b.get("closing", {}).get("ending") == "loop"
                or (i+1 < len(beats) and beats[i+1].get("join") == "continue"
                    and beats[i+1].get("camera_plan",{}).get("move") not in (None,"locked"))):
            continue
        choices = {"location": ("crane", "pullback"), "section": ("dolly", "track"),
                   "insert": ("dolly", "arc"), "resolve": ("pullback", "crane")}.get(
                       plan["role"], ("track","dolly") if b.get("visual_need")=="flow" else ("dolly","arc"))
        move = next((name for name in choices if name not in used), None)
        if move:
            plan["move"] = move
            used.add(move)
    for b in eligible:
        p = b["camera_plan"]
        if b.get("staging"):
            b["staging"] = dict(b["staging"], move=p["move"])
        gain = min(1., b.get("frames",96) / 75)
        p["travel"] = [round(v*gain, 5) for v in TRAVEL[p["move"]]]


def opening_end(score):
    """Last shot of the first uninterrupted action, before a change of setup."""
    end = 0
    for n,b in enumerate(score[1:],1):
        if (b.get("join") != "continue" or not b.get("camera_plan",{}).get("hold")
                or b.get("route") != score[0].get("route")):
            break
        end = n
    return end


def directional(beat):
    camera = beat.get("camera_plan") or {}
    return bool(camera.get("role") and (camera["role"] == "section" or beat.get("visual_need") == "flow"))


def can_reference(source):
    return (source.get("source_method") in ("web","three","schematic","blender")
            and source.get("video") and not source.get("reused_source"))


def render_note(beat):
    plan = beat.get("camera_plan")
    if not plan:
        return ""
    if plan["hold"]:
        return "\nContinue the previous camera setup and action with no discontinuity. " + MOVES.get(plan.get("move"), "") + "\n"
    if plan.get("role") in ROLES:
        move = MOVES[plan["move"]]
        return ("\nART DIRECTION. " + plan["instruction"] + " " + move +
                " For movement, ease in and out with phase, settle before the end and keep the key event "
                "visible. Animate depth layers independently for a graphic view. Never pan a flat still. "
                "Rebuild the scene in this setting and composition. At a cut to another setting or subject, "
                "match only the relevant motion, shape or identity from references. A comparison is never "
                "literal footage. Keep cause and consequence distinct and preserve evidence.\n")
    return ("\nCAMERA SETUP. "+plan["instruction"]+
            " This shot's camera_plan governs framing even when the draft visual or screen_direction "
            "describes an earlier camera. Preserve world geometry, action, identity, palette and screen "
            "direction, not screen coordinates. Recompose the scene in world space. Keep all parts needed "
            "to read the outcome visible. A new setup must differ visibly from the preceding shot. "
            "At the cut, match the physical state exactly. Avoid decorative zooms.\n")
