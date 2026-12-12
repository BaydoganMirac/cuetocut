"""Compare the scene settings in two local video versions."""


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
