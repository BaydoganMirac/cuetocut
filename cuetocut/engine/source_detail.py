"""Estimate available source pixels before scaling. This does not measure sharpness."""

import math


def dimensions(probe):
    for stream in probe.get("streams", ()):
        if stream.get("codec_type") != "video" or stream.get("disposition", {}).get("attached_pic"):
            continue
        w, h = stream.get("width"), stream.get("height")
        if not all(type(n) is int and n > 0 for n in (w, h)):
            return None
        if stream.get("sample_aspect_ratio") not in (None, "N/A", "0:1", "1:1"):
            return None
        rotation = next((side["rotation"] for side in stream.get("side_data_list", ()) if "rotation" in side),
                        stream.get("tags", {}).get("rotate", 0))
        try:
            degrees = float(rotation)
        except (TypeError, ValueError):
            return None
        if degrees % 90:
            return None
        return [h, w] if degrees % 180 else [w, h]


def vertical(size):
    w, h = size
    return min(w, h * 9 / 16), min(h, w * 16 / 9)


def measure(info, source, shot, dx=0, dy=0, *, output_width=720):
    current = dimensions(info)
    excerpt = source.get("excerpt")
    original = excerpt.get("source_size") if excerpt else current
    if not current or not isinstance(original, list) or len(original) != 2 or not all(
        type(n) is int and n > 0 for n in original
    ):
        return {"status": "unknown"}
    photo = not source["video"] and source.get("documentary")
    region = shot.get("detail_region") if shot.get("detail_crop") else None
    fitted = photo and (not shot.get("detail_crop") or region)
    if fitted:
        w, h = current
        if region:
            left, top, right, bottom = region
            w, h = max(2, w * (right-left)), max(2, h * (bottom-top))
        scale = min(680 / w, (810 if shot.get("caption_position") == "above_artwork" else 1000) / h)
    else:
        w, h = vertical(current)
        if excerpt:
            # A cached documentary cut is already 720p even when made from a smaller clip.
            ow, oh = vertical(original)
            if "center" in excerpt:
                ow, oh = max(2, ow // 2 * 2), max(2, oh // 2 * 2)
            w, h = min(w, ow), min(h, oh)
        scale = max(720 / w, 1280 / h)
    locked = shot.get("kind") == "diagram" and shot.get("motion_value") == 0
    zoom = 1 if source["video"] or locked else 1.09
    ratio = output_width / 720
    peak = scale * zoom * max(ratio + abs(dx) / 360, ratio + abs(dy) / 640)
    return {"status": "measured", "source_size": original, "input_size": current,
            "placement": "fit" if fitted else "cover", "used_pixels": [math.floor(w), math.floor(h)],
            "peak_scale": round(peak, 4), "upscaled": peak > 1.000001,
            "scale_at_1080": round(peak * 1.5 / ratio, 4)}


def report(scenes):
    """Only send measured dimensions. A missing key within this report means unknown."""
    rows = {}
    for scene in scenes:
        detail = scene.get("source_detail") or {}
        if detail.get("status") == "measured":
            width, height = detail["used_pixels"]
            rows[str(scene["number"])] = {"width": width, "height": height,
                                          "scale": detail["peak_scale"], "placement": detail["placement"]}
    return rows
