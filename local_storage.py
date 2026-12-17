"""Measure managed projects and remove only abandoned render staging data."""

import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from uuid import UUID, uuid4


PRODUCTION_LOCATION = "production-location.json"
PRODUCTION_MARKER = ".cuetocut-storage"
PRODUCTION_DISCONNECTED = "Üretim klasörü erişilemiyor. Seçtiğin diski yeniden bağla."
PRODUCTION_UNREADABLE = "Üretim klasörü ayarı okunamadı. CueToCut destek raporunu aç."


def disk_key(value):
    # The renderer and Windows media tools create nested files from these IDs.
    return base64.urlsafe_b64encode(UUID(value).bytes).decode().rstrip("=")


def device_path(path):
    if os.name != "nt":
        return Path(path)
    absolute = os.path.abspath(path)
    if absolute.startswith("\\\\?\\"):
        return Path(absolute)
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                ("commit_limit", ctypes.c_uint64), ("commit_free", ctypes.c_uint64),
                ("other", ctypes.c_uint64 * 3)]


def memory_status():
    if os.name != "nt":
        return None
    memory = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        return memory
    return None


def physical_memory():
    if memory := memory_status():
        return memory.total, memory.available


class LastInputInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def windows_idle_seconds():
    if os.name != "nt":
        return None
    event = LastInputInfo(size=ctypes.sizeof(LastInputInfo))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(event)):
        return None
    elapsed = (ctypes.windll.kernel32.GetTickCount() - event.tick) & 0xFFFFFFFF
    # A future event timestamp would otherwise look like 49 days of inactivity.
    return elapsed / 1000 if elapsed < 2**31 else None


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, encrypt):
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    method = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    method.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    method.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, output = Blob(len(data), buffer), Blob()
    if not method(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel.LocalFree(output.data)


def write_local(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
        # Windows may hold the previous file open while the panel reads it.
        for delay in (0.02, 0.04, 0.08, 0.16, 0.25, 0.35, None):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as error:
                if delay is None or getattr(error, "winerror", None) not in (5, 32, 33):
                    raise
                time.sleep(delay)
    finally:
        Path(temporary).unlink(missing_ok=True)


class DeviceBusy(RuntimeError):
    pass


@contextmanager
def device_slot(root, *, compute=False):
    # A different library or working disk still shares the same Windows GPU and RAM.
    if compute and os.name == "nt" and os.getenv("LOCALAPPDATA"):
        shared = device_path(Path(os.environ["LOCALAPPDATA"]) / "CueToCut")
        shared.mkdir(parents=True, exist_ok=True)
        with _worker_lock(shared / "compute.lock"), _worker_lock(root / "worker.lock"):
            yield
    else:
        with _worker_lock(root / "worker.lock"):
            yield


@contextmanager
def _worker_lock(path):
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DeviceBusy from None
        yield


def file_stat(path):
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return None
    return info


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class FileBasicInfo(ctypes.Structure):
    _fields_ = [("created", ctypes.c_int64), ("accessed", ctypes.c_int64), ("written", ctypes.c_int64),
                ("changed", ctypes.c_int64), ("attributes", wintypes.DWORD)]


def file_change_stamp(stream):
    if os.name != "nt":
        return os.fstat(stream.fileno()).st_ctime_ns
    import msvcrt

    info = FileBasicInfo()
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
    if ctypes.windll.kernel32.GetFileInformationByHandleEx(handle, 0, ctypes.byref(info), ctypes.sizeof(info)):
        return info.changed or None
    return None


@lru_cache(maxsize=32)
def file_digest(path, identity, changed_at, stamp=None):
    return verify_file_digest(path, identity, changed_at, stamp)


def verify_file_digest(path, identity, changed_at, stamp=None):
    with path.open("rb") as stream:
        if (file_identity(os.fstat(stream.fileno())) != identity
                or (stamp is not None and file_change_stamp(stream) != stamp)):
            raise OSError("File changed before verification")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        current = path.stat()
        if (file_identity(os.fstat(stream.fileno())) != identity or file_identity(current) != identity
                or current.st_ctime_ns != changed_at or (stamp is not None and file_change_stamp(stream) != stamp)):
            raise OSError("File changed during verification")
    return digest


def production_location(profile):
    try:
        location = json.loads((profile / PRODUCTION_LOCATION).read_bytes())
        if not isinstance(location, list):
            raise ValueError
        path, marker = location
        if not Path(path).is_absolute() or not re.fullmatch(r"[a-f0-9]{32}", marker):
            raise ValueError
    except FileNotFoundError:
        return device_path(profile / "production"), None
    except (OSError, ValueError, TypeError):
        raise ValueError(PRODUCTION_UNREADABLE) from None
    return device_path(path), marker


def production_available(root, marker):
    if marker is None:
        return True
    path = root / PRODUCTION_MARKER
    info = file_stat(path) if file_stat(root) else None
    if not info or not stat.S_ISREG(info.st_mode) or info.st_size != 32:
        return False
    try:
        with path.open("rb") as file:
            return file.read(33) == marker.encode("ascii")
    except OSError:
        return False


def production_has_files(root):
    try:
        root.lstat()
    except FileNotFoundError:
        return False
    if not file_stat(root):
        return True
    for entry in root.iterdir():
        info = file_stat(entry)
        if entry.name in ("worker.lock", PRODUCTION_MARKER) and info and stat.S_ISREG(info.st_mode):
            continue
        if entry.name != "workspaces" or not info or not stat.S_ISDIR(info.st_mode):
            return True
        for workspace in entry.iterdir():
            info = file_stat(workspace)
            if not info or not stat.S_ISDIR(info.st_mode) or any(
                child.name != "channels.json" or not (child_info := file_stat(child)) or not stat.S_ISREG(child_info.st_mode)
                for child in workspace.iterdir()
            ):
                return True
    return False


def select_production_location(profile, folder):
    previous, marker = production_location(profile)
    if not production_available(previous, marker):
        raise ValueError(PRODUCTION_DISCONNECTED)
    root = device_path(folder.resolve(strict=True) / "CueToCut Projects")
    if root == previous:
        return root
    if production_has_files(previous):
        raise ValueError("Bu çalışma klasöründe kayıtlı üretim dosyaları var. Dosyaların mevcut klasörde saklanıyor.")
    if root.is_relative_to(previous):
        raise ValueError("Mevcut üretim klasörünün dışında bir klasör seç.")
    if marker and production_available(root, marker) and not production_has_files(root):
        write_local(profile / PRODUCTION_LOCATION, json.dumps([str(root), marker]).encode())
        return root
    try:
        root.mkdir()
    except FileExistsError:
        raise ValueError("Bu konumda zaten bir CueToCut Projects klasörü var. Başka bir konum seç.") from None
    marker = marker or uuid4().hex
    try:
        write_local(root / PRODUCTION_MARKER, marker.encode("ascii"))
        write_local(profile / PRODUCTION_LOCATION, json.dumps([str(root), marker]).encode())
    except OSError:
        (root / PRODUCTION_MARKER).unlink(missing_ok=True)
        root.rmdir()
        raise
    return root


def directories(parent):
    if (info := file_stat(parent)) and stat.S_ISDIR(info.st_mode):
        for path in parent.iterdir():
            if (info := file_stat(path)) and stat.S_ISDIR(info.st_mode):
                yield path


def measure(root, seen, *, strict=False, links=None):
    pending = [root]
    size = 0
    while pending:
        path = pending.pop()
        info = file_stat(path)
        if not info:
            if strict:
                return None
        elif stat.S_ISDIR(info.st_mode):
            try:
                pending.extend(path.iterdir())
            except OSError:
                if strict:
                    return None
        elif stat.S_ISREG(info.st_mode):
            if info.st_nlink > 1 and info.st_ino:
                key = (info.st_dev, info.st_ino)
                if links is not None:
                    linked_size, inside, total = links.get(key, (info.st_size, 0, 0))
                    links[key] = (linked_size, inside + 1, max(total, info.st_nlink))
                if key in seen:
                    continue
                seen.add(key)
            size += info.st_size
        elif strict:
            return None
    return size


def estimated_archive_space(project):
    links = {}
    total_bytes = measure(project, set(), strict=True, links=links)
    if total_bytes is None:
        return None
    return total_bytes - sum(size for size, inside, total in links.values() if inside < total)


def temporary_folders(project):
    for folder in directories(project / "staging"):
        # The renderer creates each scratch directory with tempfile.TemporaryDirectory.
        if re.fullmatch(r"tmp[a-z0-9_]{8}", folder.name) and (size := measure(folder, set(), strict=True)) is not None:
            yield folder, size


def job_titles(workspace, project_key):
    titles = {}
    for folder in directories(workspace / "jobs"):
        path = folder / "job.json"
        info = file_stat(path)
        if not info or not stat.S_ISREG(info.st_mode) or info.st_size > 512 * 1024:
            continue
        try:
            job = json.loads(path.read_bytes())["job"]
            if job.get("project") and isinstance(job.get("title"), str) and job["title"].strip():
                titles[project_key(job["project"])] = job["title"][:120]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return titles


def storage_report(workspace, volume, project_key, *, archive_titles=None):
    projects = []
    if not file_stat(workspace) or not file_stat(workspace.parent):
        return {"free": shutil.disk_usage(volume).free, "projects": projects}
    titles = {**(archive_titles or {}), **job_titles(workspace, project_key)}
    active = {folder.name: folder for folder in directories(workspace / "projects")}
    retained = {}
    for directory, pattern in (("recovery", r"([A-Za-z0-9_-]{22})"), ("reclaim", r"([A-Za-z0-9_-]{22})-[a-f0-9]{64}")):
        for folder in directories(workspace / directory):
            if match := re.fullmatch(pattern, folder.name):
                retained.setdefault(match[1], []).append(folder)
    for key in active.keys() | retained.keys():
        seen = set()
        active_links = {}
        size = cache = temporary = 0
        if project := active.get(key):
            versions = measure(project / "versions", seen, links=active_links)
            cache = measure(project / "work", seen, links=active_links)
            staging = measure(project / "staging", seen, links=active_links)
            other = sum(measure(path, seen, links=active_links) for path in project.iterdir()
                        if path.name not in {"work", "staging", "versions"})
            size = versions + cache + staging + other
            temporary = sum(amount for _, amount in temporary_folders(project))
        protected_seen = set()
        protected = sum(measure(folder, protected_seen) for folder in retained.get(key, ()))
        shared = sum(active_links[key][0] for key in seen & protected_seen)
        projects.append({"key": key, "name": titles.get(key, "Yerel proje"), "bytes": size + protected - shared,
                         "cache": cache, "temporary": temporary, "protected": protected})
    return {"free": shutil.disk_usage(volume).free,
            "projects": sorted(projects, key=lambda row: (-row["bytes"], row["name"].casefold(), row["key"]))}


def clean_staging(root, workspace):
    removed, failed = 0, 0
    if not file_stat(workspace) or not file_stat(workspace.parent):
        return removed, failed
    with device_slot(root):
        root = root.resolve()
        projects = (workspace / "projects").resolve()
        if projects != root / "workspaces" / workspace.name / "projects":
            raise ValueError("Project storage is outside the CueToCut data directory.")
        for project in directories(workspace / "projects"):
            staging = project / "staging"
            for folder, size in temporary_folders(project):
                try:
                    target = folder.resolve(strict=True)
                    if target != projects / project.name / staging.name / folder.name:
                        failed += 1
                        continue
                    shutil.rmtree(folder)
                    removed += size
                except OSError:
                    failed += 1
    return removed, failed
