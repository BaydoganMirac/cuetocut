"""Project-local recovery of measured mechanical films. Never turn a rejection into approval."""
from hashlib import sha256
import json
import re


def identity(job, model, edition, profile):
    # Only the transport job ID changes when the cloud retries an unchanged project.
    fields = {key: value for key, value in job.items() if key != "id"}
    return sha256(json.dumps([fields, model, edition, profile], sort_keys=True).encode()).hexdigest()


def load(cache, key):
    """Resume only a complete snapshot in this exact project and request."""
    if not key:
        return None
    try:
        saved = json.loads((cache / "mechanical-recovery.json").read_text(encoding="utf8"))
        prior = saved["id"]
        if (saved["key"] != key or not saved.get("guide") or not isinstance(prior, str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", prior)):
            return None
        for kind in ("plan", "sources"):
            path = cache / f"{prior}-{kind}.json"
            if path.resolve().parent != cache.resolve() or sha256(path.read_bytes()).hexdigest() != saved[kind]:
                return None
        return saved
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remember(cache, key, jid, guide):
    from .construction import save
    if not key or not guide:
        return
    files = {name: cache / f"{jid}-{name}.json" for name in ("plan", "sources")}
    if all(path.is_file() for path in files.values()):
        save(cache / "mechanical-recovery.json", dict(
            key=key, id=jid, guide=guide,
            **{name: sha256(path.read_bytes()).hexdigest() for name, path in files.items()}))


def clear(cache, key):
    if key and load(cache, key):
        (cache / "mechanical-recovery.json").unlink(missing_ok=True)


def requested(media, issues):
    """All blocking findings must be localized to a proper subset of the same assembly."""
    if not media or not issues:
        return None
    cameras = [row.get("camera") or {} for row in media]
    model = cameras[0].get("scene_id")
    if not isinstance(model, str) or not re.fullmatch("[0-9a-f]{24}", model):
        return None
    if any(c.get("scene_id") != model or not c.get("assembly") or c.get("index") != i
           for i, c in enumerate(cameras)):
        return None
    scenes = set()
    for issue in issues:
        if not isinstance(issue, dict):
            return None
        if issue.get("severity") == "note":
            continue
        n = issue.get("scene")
        if (type(n) is not int or not 1 <= n <= len(media) or issue.get("category") not in ("visual", "motion")):
            return None
        scenes.add(n)
    if not 0 < len(scenes) < len(media):
        return None
    return dict(model=model, scenes=sorted(scenes))


def lock_selection(original, candidate, scenes):
    """Keep validated takes outside the affected range byte-for-byte identical."""
    import copy
    if not isinstance(candidate, dict) or candidate.get("use") is not True or not isinstance(candidate.get("takes"), list):
        raise ValueError("Düzeltme mekanik çekimle eşleşmedi.")
    result = copy.deepcopy(original)
    previous = result["takes"]
    proposed = candidate["takes"]
    if len(previous) != len(proposed):
        raise ValueError("Çekim sayısı korunmalı.")
    for n in scenes:
        if type(n) is not int or not 1 <= n <= len(previous) or proposed[n-1] == previous[n-1]:
            raise ValueError("İtiraz edilen her sahneye yeni bir kadraj veya hareket gerekli.")
        previous[n-1] = proposed[n-1]
    return result


def observation(cache, number, sheet, prompt, schema):
    """Only reuse measured layout data for this exact sheet and inspection, never an approval."""
    from .director import codex_model
    from .providers import matches_schema

    record = cache / f"mechanical-layout-{number}.json"
    request = json.dumps([codex_model(), prompt, schema], sort_keys=True).encode()
    key = sha256(request + sheet.read_bytes()).hexdigest()
    try:
        saved = json.loads(record.read_text(encoding="utf8"))
        row = saved["observation"]
        if (saved["key"] == key and matches_schema(row, schema)
                and saved["digest"] == observation_digest(key, row)):
            return record, key, row
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return record, key, None


def observation_digest(key, row):
    return sha256(json.dumps([key, row], sort_keys=True).encode()).hexdigest()
