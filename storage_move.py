"""Switch the Windows production folder only after a verified copy exists."""

import json
import os
import re
import shutil
import stat
from pathlib import Path
from uuid import uuid4

if __package__:
    from .local_storage import (PRODUCTION_LOCATION, PRODUCTION_MARKER, device_path, device_slot,
                                file_change_stamp, file_identity, file_stat, production_available, production_location,
                                select_production_location, verify_file_digest, write_local)
else:
    from local_storage import (PRODUCTION_LOCATION, PRODUCTION_MARKER, device_path, device_slot,
                               file_change_stamp, file_identity, file_stat, production_available, production_location,
                               select_production_location, verify_file_digest, write_local)


MOVE_RECORD = "production-move.json"


def inventory(root):
    entries = {}
    pending = [root]
    while pending:
        path = pending.pop()
        info = file_stat(path)
        if not info:
            raise ValueError("Üretim klasöründe taşınamayan bir bağlantı veya dosya var.")
        relative = path.relative_to(root)
        if relative.parts and relative.parts[0] in (PRODUCTION_MARKER, "worker.lock"):
            if len(relative.parts) != 1 or not stat.S_ISREG(info.st_mode):
                raise ValueError("Üretim klasörünün işaret dosyası doğrulanamadı.")
            continue
        if stat.S_ISDIR(info.st_mode):
            pending.extend(path.iterdir())
        elif not stat.S_ISREG(info.st_mode):
            raise ValueError("Üretim klasöründe taşınamayan bir dosya var.")
        entries[relative] = info
    return entries


def fingerprint(entries):
    return {path: (info.st_mode, file_identity(info), info.st_ctime_ns) for path, info in entries.items() if path.parts}


def save_json(path, value):
    write_local(path, json.dumps(value, ensure_ascii=False).encode())


def mapped_path(value, source, target):
    if not isinstance(value, str) or not Path(value).is_absolute():
        return None
    path = device_path(value)
    return target / path.relative_to(source) if path.is_relative_to(source) else None


def relocated_references(profile, source, target, *, staged=None):
    updates = {}
    for name in ("video-tools.json", "model-directory.json"):
        path = profile / name
        if path.is_file() and (current := mapped_path(json.loads(path.read_bytes()), source, target)):
            updates[path] = str(current)
    for path in profile.glob("video-*.json"):
        if not re.fullmatch(r"video-[0-9a-f]{64}\.json", path.name):
            continue
        library = json.loads(path.read_bytes())
        if not isinstance(library, dict):
            raise ValueError("Klip listesi okunamadığı için taşıma tamamlanamadı.")
        changed = False
        for entry in library.values():
            if not isinstance(entry, dict):
                continue
            for item in (entry, *(value for value in entry.values() if isinstance(value, dict))):
                new = mapped_path(item.get("path"), source, target)
                if new is None:
                    continue
                original_path = device_path(item["path"])
                copied_path = staged / new.relative_to(target) if staged else new
                original = file_stat(original_path)
                copied = file_stat(copied_path)
                if not original or not copied or original.st_size != item.get("size"):
                    continue
                expected = item.get("import_sha256")
                stamp = item.get("change_stamp")
                matches = (original.st_mtime_ns == item.get("modified")
                           and ("identity" not in item or list(file_identity(original)) == item["identity"]))
                if matches and stamp is not None:
                    with original_path.open("rb") as stream:
                        matches = file_change_stamp(stream) == stamp
                if not matches or (expected is not None and stamp is None):
                    if not expected or verify_file_digest(copied_path, file_identity(copied), copied.st_ctime_ns) != expected:
                        continue
                if stamp is not None or expected is not None:
                    with copied_path.open("rb") as stream:
                        stamp = file_change_stamp(stream)
                    if stamp is None:
                        item.pop("change_stamp")
                    else:
                        item["change_stamp"] = stamp
                item["path"] = str(new)
                item["modified"] = copied.st_mtime_ns
                if "identity" in item:
                    item["identity"] = list(file_identity(copied))
                changed = True
        if changed:
            updates[path] = library
    return updates


RUNTIME_CONFIG = Path("tools", "engine-runtime", "pyvenv.cfg")


def relocated_runtime(path, source, target):
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        label, _, value = line.partition(" = ")
        if label in ("home", "executable") and (updated := mapped_path(value, source, target)):
            lines[index] = f"{label} = {updated}"
    return ("\n".join(lines) + "\n").encode()


def verify_recovered_copy(source, copied, target):
    originals, recovered = inventory(source), inventory(copied)
    if originals.keys() != recovered.keys():
        raise ValueError("Taşınan klasörün içeriği değişmiş. Önceki dosyalar korundu.")
    for path, original in originals.items():
        if stat.S_ISDIR(original.st_mode) and stat.S_ISDIR(recovered[path].st_mode):
            continue
        if not stat.S_ISREG(original.st_mode) or not stat.S_ISREG(recovered[path].st_mode):
            raise ValueError("Taşınan klasörün içeriği doğrulanamadı.")
        if path == RUNTIME_CONFIG and (copied / path).read_bytes() == relocated_runtime(source / path, source, target):
            continue
        moved = recovered[path]
        if verify_file_digest(source / path, file_identity(original), original.st_ctime_ns) != verify_file_digest(
            copied / path, file_identity(moved), moved.st_ctime_ns
        ):
            raise ValueError("Taşınan dosyalar değişmiş. Önceki dosyalar korundu.")


def resume_production_move(profile, *, copy_checked=False):
    record_path = profile / MOVE_RECORD
    try:
        record = json.loads(record_path.read_bytes())
    except FileNotFoundError:
        return None
    current, current_marker = production_location(profile)
    source, target = (device_path(record[key]) for key in ("source", "target"))
    marker = record["marker"]
    if (not re.fullmatch(r"[0-9a-f]{32}", marker) or target.name != "CueToCut Projects"
            or source.is_relative_to(target) or target.is_relative_to(source)
            or (current, current_marker) not in ((source, record["old_marker"]), (target, marker))):
        raise ValueError("Tamamlanmamış üretim taşımasının konumu doğrulanamadı.")
    stage = target.with_name(".cuetocut-move-" + marker)
    if not record["verified"]:
        if production_available(stage, marker):
            if device_path(stage.resolve(strict=True)) != stage:
                raise ValueError("Yarım kalan taşıma klasörü doğrulanamadı.")
            shutil.rmtree(stage)
        elif file_stat(stage):
            stage.rmdir()
        elif not target.parent.is_dir():
            raise ValueError("Yarım kalan taşıma için yeni diski yeniden bağla.")
        record_path.unlink()
        return None
    renamed = production_available(target, marker)
    if current == source:
        if not source.is_dir() or not production_available(source, current_marker):
            raise ValueError("Klip bağlantılarını doğrulamak için eski üretim diskini yeniden bağla.")
        if not renamed and not production_available(stage, marker):
            raise ValueError("Taşımayı tamamlamak için yeni üretim diskini yeniden bağla.")
        if not copy_checked:
            verify_recovered_copy(source, target if renamed else stage, target)
        if not renamed:
            if os.path.lexists(target):
                raise ValueError("Hedef klasör değişmiş. CueToCut destek raporunu aç.")
            stage.rename(target)
        for path, value in relocated_references(profile, source, target).items():
            save_json(path, value)
        save_json(profile / PRODUCTION_LOCATION, [str(target), marker])
    elif not renamed:
        raise ValueError("Taşımayı tamamlamak için yeni üretim diskini yeniden bağla.")
    record_path.unlink()
    return source


def move_production(profile, folder, progress):
    if resume_production_move(profile) is not None:
        raise ValueError("Önceki taşıma tamamlandı. Yeni konumu kontrol edip tekrar dene.")
    source, previous_marker = production_location(profile)
    if not production_available(source, previous_marker):
        raise ValueError("Taşımak için eski üretim diskini yeniden bağla.")
    target = device_path(folder.resolve(strict=True) / "CueToCut Projects")
    if target == source:
        return target, False
    if target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("Mevcut üretim klasörünün dışında bir konum seç.")
    if os.path.lexists(target):
        raise ValueError("Bu konumda zaten bir CueToCut Projects klasörü var.")
    if not source.exists():
        return select_production_location(profile, folder), False
    if not (info := file_stat(source)) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("Mevcut üretim klasörü doğrulanamadı.")
    if device_path(source.resolve(strict=True)) != source:
        raise ValueError("Üretim klasörünün gerçek konumu doğrulanamadı.")
    record_path = profile / MOVE_RECORD
    marker = uuid4().hex
    stage = target.with_name(".cuetocut-move-" + marker)
    record = {"source": str(source), "target": str(target), "old_marker": previous_marker, "marker": marker, "verified": False}
    with device_slot(source):
        entries = inventory(source)
        total = sum(info.st_size for info in entries.values() if stat.S_ISREG(info.st_mode))
        if shutil.disk_usage(target.parent).free < total:
            raise ValueError("Seçilen diskte üretim dosyalarını taşımaya yetecek boş alan yok.")
        save_json(record_path, record)
        try:
            stage.mkdir()
            write_local(stage / PRODUCTION_MARKER, marker.encode("ascii"))
            done = 0
            linked = {}
            for relative, info in entries.items():
                new = stage / relative
                if not relative.parts:
                    continue
                if stat.S_ISDIR(info.st_mode):
                    new.mkdir()
                    continue
                key = (info.st_dev, info.st_ino) if info.st_ino and info.st_nlink > 1 else None
                if key in linked:
                    try:
                        os.link(linked[key], new)
                    except OSError:
                        shutil.copy2(source / relative, new, follow_symlinks=False)
                else:
                    shutil.copy2(source / relative, new, follow_symlinks=False)
                    if key:
                        linked[key] = new
                copied = file_stat(new)
                if (not copied or not stat.S_ISREG(copied.st_mode)
                        or verify_file_digest(source / relative, file_identity(info), info.st_ctime_ns)
                        != verify_file_digest(new, file_identity(copied), copied.st_ctime_ns)):
                    raise ValueError("Kopyalanan dosyalar doğrulanamadı. Eski klasör korundu.")
                done += info.st_size
                progress(done, total)
            if fingerprint(entries) != fingerprint(inventory(source)):
                raise ValueError("Dosyalar taşıma sırasında değişti. Kullanılan dosyaları kapatıp tekrar dene.")
            if (stage / RUNTIME_CONFIG).is_file():
                write_local(stage / RUNTIME_CONFIG, relocated_runtime(source / RUNTIME_CONFIG, source, target))
            relocated_references(profile, source, target, staged=stage)
            save_json(record_path, {**record, "verified": True})
        except (OSError, ValueError):
            resume_production_move(profile)
            raise
        resume_production_move(profile, copy_checked=True)
    try:
        if device_path(source.resolve(strict=True)) != source or fingerprint(entries) != fingerprint(inventory(source)):
            return target, True
        verify_recovered_copy(source, target, target)
        shutil.rmtree(source)
    except (OSError, ValueError):
        return target, True
    return target, False
