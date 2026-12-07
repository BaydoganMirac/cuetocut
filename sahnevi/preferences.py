"""Profile-scoped evidence used by the writer and editorial reviewer."""

import json


def decisions(con, pid):
    from .db import rows

    return rows(
        con,
        """SELECT d.id,d.project_id,d.version_id,d.kind,d.note,d.moment,d.created,c.other_version AS compared_to FROM decisions d
        LEFT JOIN decision_comparisons c ON c.decision_id=d.id
        WHERE d.project_id=%s ORDER BY d.created DESC,d.decision_order DESC""",
        (pid,),
    )


def shot_settings(scene, shot):
    values = {
        "narration": shot.get("narration", scene.get("narration")),
        "animated": scene.get("animated"),
        "visual": shot.get("visual"),
        "motion": shot.get("motion"),
        "caption_size": shot.get("caption_size", 37),
        "caption_position": shot.get("caption_position", "lower"),
        "pace": shot.get("pace", 1),
        "sound": shot.get("sound", "none"),
        "music": shot.get("music", "none"),
        "transition": shot.get("transition", "cut"),
        "offset_x": shot.get("offset_x", 0),
        "offset_y": shot.get("offset_y", 0),
        "detail_region": shot.get("detail_region") if shot.get("detail_crop") else None,
        "action_seconds": (scene.get("action") or {}).get("target_seconds"),
    }
    if scene.get("layers"):
        path = shot.get("cutout") or {}
        for key in ("start_x", "start_y", "end_x", "end_y", "arc", "tilt", "width"):
            values[key] = path.get(key)
    return values


def scenes(manifest):
    shots = manifest.get("story", {}).get("shots", [])
    return {
        scene.get("number", i + 1): (scene, shots[i] if i < len(shots) else {})
        for i, scene in enumerate(manifest.get("scenes", []))
    }


def compare_manifests(preferred, other):
    selected, alternative = scenes(preferred), scenes(other)
    differences = []
    for number in sorted(selected.keys() | alternative.keys()):
        if number not in selected or number not in alternative:
            differences.append(
                {"scene": number, "included_in": "preferred" if number in selected else "other"}
            )
            continue
        a, b = shot_settings(*selected[number]), shot_settings(*alternative[number])
        keys = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))

        # Descriptive prompts can run to several paragraphs. Keep numeric settings exact.
        def excerpt(value):
            return value[:157] + "…" if isinstance(value, str) and len(value) > 160 else value

        change = {
            "scene": number,
            "preferred": {k: excerpt(a.get(k)) for k in keys},
            "other": {k: excerpt(b.get(k)) for k in keys},
        }
        old, new = alternative[number][0], selected[number][0]
        if (
            old.get("source_sha256")
            and new.get("source_sha256")
            and old["source_sha256"] != new["source_sha256"]
        ):
            change["different_footage"] = True
        if keys or change.get("different_footage"):
            differences.append(change)
    return differences


def recent_evidence(items, character_budget):
    """Keep complete JSON entries and leave room in the local model for the current film."""
    from .db import dump

    fits = []
    for item in items:
        for key in ("note", "text"):
            if len(item.get(key, "")) > 700:
                item[key] = item[key][:697] + "…"
        changes = item.get("observed_differences", [])
        while changes and len(dump(item)) > min(2400, character_budget):
            changes.pop()
            item["additional_changed_scenes"] = item.get("additional_changed_scenes", 0) + 1
        size = len(dump(item))
        if size <= character_budget:
            fits.append(item)
            character_budget -= size
    return fits


def preference_history(con, wid, profile_id):
    from .db import rows

    choices = rows(
        con,
        """WITH ranked AS (
        SELECT d.*,c.other_version, ROW_NUMBER() OVER (
            PARTITION BY
                CASE WHEN c.other_version IS NULL THEN d.id ELSE LEAST(c.other_version,d.version_id) END,
                CASE WHEN c.other_version IS NULL THEN d.id ELSE GREATEST(c.other_version,d.version_id) END
            ORDER BY d.created DESC,d.decision_order DESC) AS recency
        FROM decisions d JOIN projects p ON p.id=d.project_id
        LEFT JOIN decision_comparisons c ON c.decision_id=d.id
        WHERE p.workspace=%s AND p.profile_id=%s)
        SELECT r.kind,r.note,r.moment,v.title,v.number AS version,v.manifest,
            o.number AS alternative_version,o.manifest AS alternative_manifest
        FROM ranked r JOIN versions v ON r.version_id=v.id LEFT JOIN versions o ON o.id=r.other_version
        WHERE recency=1 ORDER BY r.created DESC LIMIT 20""",
        (wid, profile_id),
    )
    for choice in choices:
        selected = json.loads(choice.pop("manifest"))
        other = choice.pop("alternative_manifest")
        if other is not None:
            choice["observed_differences"] = compare_manifests(selected, json.loads(other))
        else:
            choice.pop("alternative_version")
        if choice["kind"] == "example" and choice["moment"] is not None:
            timeline = list(scenes(selected).values())
            for i, (scene, shot) in enumerate(timeline):
                t = choice["moment"]
                if scene["start"] <= t < scene["end"] or (i == len(timeline) - 1 and t == scene["end"]):
                    choice["example"] = {
                        k: shot[k] for k in ("visual", "narration", "motion") if k in shot
                    }
                    break
    corrections = rows(
        con,
        """SELECT c.text,c.channel,v.title,c.start,c.end FROM comments c
        JOIN versions v ON v.id=c.version_id JOIN projects p ON p.id=v.project_id
        WHERE p.workspace=%s AND p.profile_id=%s AND c.applied_job IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM sample_comments s WHERE s.comment_id=c.id)
        ORDER BY c.created DESC LIMIT 20""",
        (wid, profile_id),
    )
    return recent_evidence(choices, 5200) + recent_evidence(corrections, 2400)
