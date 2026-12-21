"""Revision constraints and fingerprints of the edit before titles and loudness normalization."""

import hashlib
import json
import wave
from copy import deepcopy


SOUND = {"narration", "sound", "music", "pace", "delivery", "cadence", "closing_frames"}
CAPTIONS = {"caption_position", "caption_size", "caption_phrases"}


def includes(locks, number, part):
    return locks.get(str(number)) in (part, "both")


def resolve(locks, previous, notes):
    if not isinstance(locks, dict) or (locks and not previous):
        raise ValueError("Sahne koruması için önceki sürüm gerekli.")
    presentation = notes and all(note["channel"] in ("captions", "sound") for note in notes)
    if not previous or not locks and not presentation:
        return {}
    available = {str(scene["number"]) for scene in previous["scenes"]}
    if not locks.keys() <= available or any(v not in ("visual", "sound", "both") for v in locks.values()):
        raise ValueError("Korunan sahne bulunamadı. Önceki sürümü yeniden aç.")
    for note in notes if locks else ():
        for n in note["scenes"]:
            kind = note["channel"]
            if (kind == "visual" and includes(locks, n, "visual")
                    or kind in ("sound", "narration") and includes(locks, n, "sound")
                    or kind == "scene" and locks.get(str(n)) == "both"):
                raise ValueError(f"Sahne {n} için yorum ve koruma çakışıyor. Seçimleri gözden geçir.")
    if presentation:
        # Sound edits can affect a continuous score on adjacent shots.
        captions_only = all(note["channel"] == "captions" for note in notes)
        return {n: "both" if captions_only or includes(locks, n, "sound") else "visual" for n in available}
    return locks.copy()


def enforce(story, original, locks):
    if not locks:
        return
    if len(story["shots"]) != len(original["shots"]):
        raise RuntimeError("Sahne sayısı değiştiği için koruma uygulanamadı. Sahneleri ayrı ayrı düzenle.")
    for key, lock in locks.items():
        i = int(key) - 1
        shot, old = story["shots"][i], original["shots"][i]
        if lock in ("visual", "both"):
            # Unknown visual fields default to the original, including nested layer settings.
            keep = CAPTIONS | SOUND
            shot = story["shots"][i] = {**deepcopy({k:v for k,v in old.items() if k not in keep}),
                                        **{k:v for k,v in shot.items() if k in keep}}
        if lock in ("sound", "both"):
            for k in SOUND:
                if k in old:
                    shot[k] = old[k]
                else:
                    shot.pop(k, None)


def samples(path, scene):
    with wave.open(str(path), "rb") as track:
        rate = track.getframerate()
        start, end = (round(scene[k] * rate) for k in ("start", "end"))
        if end <= start or end > track.getnframes():
            raise RuntimeError("Ses kaydı sahnenin tamamını kapsamıyor.")
        track.setpos(start)
        data = track.readframes(end - start)
        if len(data) != (end - start) * track.getnchannels() * track.getsampwidth():
            raise RuntimeError("Ses kaydı eksik okundu.")
        # No music and a silent interval inside another scene’s score are equivalent.
        return hashlib.sha256(data).hexdigest() if data.count(0) != len(data) else None


def stamp_audio(scenes, speech, recording, effects, music):
    """Read sources already in the edit workspace. Never retain a second soundtrack."""
    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    recorded = digest(recording) if recording else None
    for i, scene in enumerate(scenes):
        voice = [recorded, scene["start"], scene["end"]] if recorded else digest(speech[i])
        parts = [voice, samples(effects, scene), samples(music, scene) if music else None]
        scene["audio_sha256"] = hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def caption_revision(previous, scenes, notes):
    """Reuse the accepted cut only when the requested captions are the entire difference."""
    if not previous or not notes or any(n["channel"] != "captions" for n in notes):
        return False
    requested = {i for n in notes for i in n["scenes"]}
    old = previous.get("scenes", [])
    if not requested or len(old) != len(scenes) or not requested <= set(range(1, len(scenes)+1)):
        return False
    for i, (before, after) in enumerate(zip(old, scenes), 1):
        for field in ("picture_sha256", "audio_sha256", "caption_sha256", "review_sha256"):
            if not before.get(field) or not after.get(field):
                return False
        for field in ("picture_sha256", "audio_sha256", "start", "end", "narration"):
            if field not in before or before[field] != after.get(field):
                return False
        for field in ("caption_sha256", "review_sha256"):
            if (before[field] != after[field]) != (i in requested):
                return False
    return True


def verify(locks, old, new, *, sources=False):
    if not locks:
        return
    if len(old) != len(new):
        raise RuntimeError("Korunan sahne sayısı değiştiği için yeni sürüm durduruldu.")
    for key, lock in locks.items():
        i = int(key) - 1
        if i < 0 or i >= len(new) or old[i]["number"] != i+1 or new[i]["number"] != i+1:
            raise RuntimeError("Korunan sahne yeni kurguda bulunamadı.")
        fields = {}
        if lock in ("visual", "both"):
            fields["picture_sha256"] = "altyazısız görüntü"
            if sources:
                fields["source_sha256"] = "görüntü kaynağı"
        if lock in ("sound", "both"):
            fields["audio_sha256"] = "ses"
        for field, name in fields.items():
            if old[i].get(field) and old[i][field] != new[i].get(field):
                raise RuntimeError(f"Sahne {key} için korunan {name} değişti. Önceki sürüm saklandı. "
                                   "Yorumu daralt veya ilgili korumayı kaldır.")
