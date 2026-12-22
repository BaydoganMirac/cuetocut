"""Shared art direction and explicit state at every cut."""
from . import storytelling
from .providers import STRING, obj

# Slots also match the technical drawing engine. Preserve contrast in diagrams.
PALETTES = {
    "copper": dict(ink="101C2A", outline="617C96", steel="9BAEC3", paper="FFF5E6",
                   teal="247673", mint="76E7D3", orange="F29952", pale="DFEBF3"),
    "ocean": dict(ink="081F32", outline="537F99", steel="86ACC7", paper="F4FAFF",
                  teal="14638A", mint="60DDF0", orange="FFB55B", pale="DCEEF9"),
    "forest": dict(ink="102C27", outline="5C8070", steel="A8C2AD", paper="F9F6E5",
                   teal="256941", mint="A6E59B", orange="FFAA61", pale="E4F0DA"),
    "plum": dict(ink="241932", outline="78638D", steel="BAA6CF", paper="FFF4F5",
                 teal="61538F", mint="ACB9FF", orange="FF946D", pale="EEE6FA")
}
DETAIL = dict(STRING, maxLength=180)
LOOK = obj(palette={"type":"string", "enum":list(PALETTES)}, identity=DETAIL, screen_direction=DETAIL)
NEEDS = ("evidence", "measurement", "flow", "spatial", "graphic", "continuity", "return", "other")
GUIDANCE = """
Name the hardest thing to show in visual_need before selecting footage. Use evidence for an
actual recording, measurement for a checked scale, flow for light or a changing field, spatial for
solid geometry and parallax, graphic for a diagrammatic interface or timed label, continuity
only to extend the same physical take. Choose return when the conclusion comes back to the opening
setting or subject after a cutaway. This uses the opening technique for a fresh view. Use other for
the rest. Never invent footage or measurements.
Optionally set accent to ONE short, exact, contiguous phrase copied from narration in the original
language at the reveal or turning point (up to three words, no punctuation). Use an empty string
on the opening, on most shots, and whenever a callout would distract or repeat a visible label.
Reserve the upper title strip y=190..306 on the 720x1280 canvas for this or the opening title.
Choose the most informative available footage for EACH claim. Repetition is fine when it maintains
continuity. Do not cycle techniques for variety. In purpose briefly explain why this medium makes the
claim visible. Set one film_look for the entire film: palette (copper for metal, ocean for clarity,
forest for nature, plum for abstraction, or the closest to the brief), identity (one subject, silhouette,
proportions, materials and color roles), screen_direction (world axis and motion, never lock the lens).
Keep those roles across
media. For identity and screen_direction use one complete English sentence each under 22 words.
Keep the starting landmark recognizable on a return, even at a new scale. Use the opening technique
again for the return when it can show the result well. Set join to continue only to finish an action
without cutting. Use match for a new camera setup on the same subject, a return, new subject, different
parts or a change of medium. Use match on the first shot. Use the same physical state on either side of a cut. For every shot describe the visible
end_state, and start the next visual there or explicitly match that shape or motion in the new view.
Preserve source footage and exact measurements. Never put planning notes in narration or labels.
Build a cinematic arc: open tight on a tangible detail, reveal its context, move closer to show
cause and end on the transformed opening image. Lead with a short, natural question or observation.
Use one short speakable clause per beat. Choose drift for a quiet continuous original score under
discovery or nature stories unless the brief calls for silence. Prefer clean cuts on action, no black fades.
Choose cut for continuous motion, dissolve only for a real change of place or time.
Give each scene the strongest available method. For different needs in one film, combine
procedural light and materials, 3D spatial demonstrations and precise timed vector overlays.
Keep essential action in the central half, away from the edges and the caption band.
Keep relative distances and screen direction consistent. Do not stage dangerous near misses.
""" + storytelling.MEASUREMENTS


def extend(schema, shot_schema):
    schema["properties"]["film_look"] = LOOK
    schema["required"].append("film_look")
    shot_schema["properties"]["join"] = {"type":"string","enum":["continue","match"]}
    shot_schema["required"].append("join")
    shot_schema["properties"]["visual_need"] = dict(STRING, enum=list(NEEDS))
    shot_schema["properties"]["accent"] = dict(STRING, maxLength=26)
    shot_schema["required"].extend(("visual_need", "accent"))
    for field in ("purpose", "end_state"):
        shot_schema["properties"][field] = DETAIL
        shot_schema["required"].append(field)


def validate(story):
    look = story.get("film_look")
    if not isinstance(look, dict) or not isinstance(look.get("palette"), str) or look["palette"] not in PALETTES:
        raise ValueError("Film için tek bir renk paleti seç.")
    fields = [look.get("identity"), look.get("screen_direction")]
    fields.extend(s.get(k) for s in story["shots"] for k in ("purpose", "end_state"))
    if not all(isinstance(x, str) and 1 <= len(x.strip()) <= 180 for x in fields):
        raise ValueError("Konu, yön, sahne amacı ve bitiş durumu için kısa görsel tarifler gerekli.")


def direction(story, index):
    look = story["film_look"]
    shots = story["shots"]
    result = dict(look=dict(look, colors=PALETTES[look["palette"]]),
                join=shots[index].get("join", "continue" if index else "match"),
                purpose=shots[index]["purpose"], end_state=shots[index]["end_state"],
                incoming=shots[index-1]["end_state"] if index else "",
                next_opening=shots[index+1]["visual"][:220] if index+1 < len(shots) else "")
    if story.get("chapters"):
        result["caption_area"] = "Keep all key silhouettes and labels above 50% height throughout. Extend the background to all edges."
    return result
