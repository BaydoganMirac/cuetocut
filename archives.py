"""Create independently verified backups of Windows production projects."""

import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

if not __package__ and not getattr(sys, "frozen", False):
    source = Path(__file__).resolve().parent
    if source.name == "client" and (source.parent / "cuetocut" / "archive_stream.py").is_file():
        sys.path.insert(0, str(source.parent))

from cuetocut import archive_stream

if __package__:
    from .local_storage import device_path, device_slot, directories, disk_key, file_identity, file_stat, protect, verify_file_digest, write_local
else:
    from local_storage import device_path, device_slot, directories, disk_key, file_identity, file_stat, protect, verify_file_digest, write_local


RECORD_LIMIT = 32 * 1024**2
RECEIPT_LIMIT = 64 * 1024
DEFAULT_FOLDER = "CueToCut"
MANAGED_DRIVE = "Google Drive (CueToCut)"
RCLONE_PACKAGE = "rclone-v1.76.0-windows-amd64"
RCLONE_URL = f"https://downloads.rclone.org/v1.76.0/{RCLONE_PACKAGE}.zip"
RCLONE_ZIP_SIZE = 32193987
RCLONE_ZIP_HASH = "8b4fd2737ade4e70c057ef4a49deb7cffe94b0fb9d7587c189d149823f21a1dc"
VERSION_ARTIFACTS = {"cover_size": "cover.jpg", "package_size": "publish.zip", "captions_size": "captions.srt",
                     "production_size": "production.json"}
PLATFORM_FILES = {"reels_cover": "reels-cover.jpg", "tiktok_video": "tiktok-video.mp4", "tiktok_cover": "tiktok-cover.jpg"}
VERSION_FILES = {**{field.removesuffix("_size"): name for field, name in VERSION_ARTIFACTS.items()}, **PLATFORM_FILES}
WINDOWS_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", re.I)
REMOTE_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,63}")
DIGEST = re.compile(r"[0-9a-f]{64}")
VIDEO_MISMATCH = "Bir sürümün videosu kaydedilen dosyayla eşleşmiyor."
PUBLICATION_MISMATCH = "Bir yayın dosyası eksik veya kalite kaydıyla eşleşmiyor."


class ArchiveError(RuntimeError):
    def __init__(self, message, *, code="transfer"):
        super().__init__(message)
        self.code = code


class PublicationVerificationError(ValueError):
    pass


def publication_file_sizes(summary):
    return {**{field.removesuffix("_size"): summary[field] for field in VERSION_ARTIFACTS if field in summary},
            **summary.get("platform_assets", {})}


def production_integrity(saved):
    summary = saved["summary"]
    digest = saved.get("video_sha256")
    if (not isinstance(summary, dict) or summary.get("quality_passed") is not True
            or ("video_sha256" in saved and not (isinstance(digest, str) and DIGEST.fullmatch(digest)))):
        raise ValueError("Invalid production receipt")
    if "artifact_sha256" not in saved:
        return summary, digest, None
    digests = saved["artifact_sha256"]
    sizes = publication_file_sizes(summary)
    if (not isinstance(digests, dict) or digests.keys() != sizes.keys() or any(
        asset not in VERSION_FILES or type(size) is not int or size <= 0
        or not isinstance(digests[asset], str) or not DIGEST.fullmatch(digests[asset])
        for asset, size in sizes.items()
    )):
        raise PublicationVerificationError(PUBLICATION_MISMATCH)
    return summary, digest, {asset: (size, digests[asset]) for asset, size in sizes.items()}


def read_production_receipt(path):
    if not os.path.lexists(path):
        return None, None
    info = file_stat(path)
    if not info or not stat.S_ISREG(info.st_mode):
        raise ValueError("Invalid production receipt")
    with path.open("rb") as source:
        data = source.read(RECORD_LIMIT + 1)
    if len(data) > RECORD_LIMIT:
        raise ValueError("Production receipt is too large")
    saved = json.loads(data)
    if not isinstance(saved, dict):
        raise ValueError("Invalid production receipt")
    return saved, data


class RcloneTarget:
    def __init__(self, executable, target, config_path=None, *, address=None, env=None):
        alias, separator, folder = target.strip().partition(":")
        if not separator or not REMOTE_ALIAS.fullmatch(alias) or alias.endswith(" ") or not folder:
            raise ArchiveError("Arşiv için bağlı bir depolama hesabı ve klasör seç.")
        if not all(safe_component(part) for part in folder.split("/")):
            raise ArchiveError("Arşiv klasörü adı geçersiz.")
        self.executable = executable
        self.target = f"{alias}:{folder}"
        self.address = address or self.target
        self.config_path = config_path
        self.env = env

    def command(self, *args):
        config = ["--config", str(self.config_path)] if self.config_path else []
        return [self.executable, *map(str, args), *config, "--retries", "2", "--contimeout", "15s", "--timeout", "2m"]

    def run(self, *args):
        try:
            return subprocess.run(
                self.command(*args),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=1800, env=self.env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            raise ArchiveError("Depolamaya erişilemedi. Bağlantıyı ve boş alanı kontrol et.") from error

    @contextmanager
    def download(self, key, size):
        try:
            process = subprocess.Popen(
                self.command("cat", key, "--count", size + 1), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=self.env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as error:
            raise ArchiveError("Arşiv indirme işlemi başlatılamadı.") from error
        with process:
            deadline = Timer(1800, process.kill)
            deadline.daemon = True
            deadline.start()
            try:
                yield process.stdout
                if process.wait():
                    raise ArchiveError("Arşiv indirilemedi. Bağlantıyı kontrol edip yeniden dene.")
            finally:
                deadline.cancel()
                if process.poll() is None:
                    process.kill()

    def matches(self, key, digest):
        rows = self.run("hashsum", "sha256", key, "--download").splitlines()
        return len(rows) == 1 and rows[0].split()[:1] == [digest.encode("ascii")]

    def upload(self, key, expected, base, files, records):
        try:
            archive_stream.upload(self.executable, key, expected, base, files, records, config_path=self.config_path, env=self.env)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            raise ArchiveError("Arşiv aktarımı tamamlanamadı. Yerel dosyalar korundu.") from error


class RemoteArchive:
    """Read ZIP metadata by range, then extract in archive order from a verified stream."""

    def __init__(self, target, key, size):
        self.target = target
        self.key = key
        self.size = size
        self.position = 0
        self.stream = None
        self.read_bytes = 0
        self.digest = hashlib.sha256()
        self.index_reads = []

    def tell(self):
        return self.position

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        position = offset + {0: 0, 1: self.position, 2: self.size}[whence]
        if position < 0:
            raise OSError("Archive position is negative")
        self.position = position
        return position

    def read(self, length=-1):
        remaining = max(0, self.size - self.position)
        length = remaining if length < 0 else min(length, remaining)
        if not length:
            return b""
        if self.stream is None:
            data = self.target.run("cat", self.key, "--offset", self.position, "--count", length)
            self.index_reads.append((self.position, data))
            if len(data) != length:
                raise ArchiveError("Uzak arşiv dosyası beklenen boyutla eşleşmedi.", code="integrity")
        else:
            self.advance(self.position)
            data = self.consume(length)
        self.position += length
        return data

    def advance(self, position):
        if position < self.read_bytes:
            raise ArchiveError("Arşiv dosya sırası doğrulanamadı.", code="integrity")
        while self.read_bytes < position:
            self.consume(min(1024**2, position - self.read_bytes))

    def consume(self, length):
        data = self.stream.read(length)
        if len(data) != length:
            raise ArchiveError("Uzak arşiv dosyası eksik veya değişmiş.", code="integrity")
        start, end = self.read_bytes, self.read_bytes + length
        for offset, expected in self.index_reads:
            left, right = max(start, offset), min(end, offset + len(expected))
            if left < right and data[left - start:right - start] != expected[left - offset:right - offset]:
                raise ArchiveError("Arşiv aktarım sırasında değişti.", code="integrity")
        self.digest.update(data)
        self.read_bytes = end
        return data

    def verify(self, digest):
        self.advance(self.size)
        if self.stream.read(1) or self.digest.hexdigest() != digest:
            raise ArchiveError("Uzak arşiv dosyası beklenen özetle eşleşmedi.", code="integrity")


def drive_accounts(executable):
    try:
        result = subprocess.run([executable, "listremotes", "--long"], capture_output=True, check=True, timeout=20,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as error:
        raise ArchiveError("Google Drive bağlantıları okunamadı.") from error
    accounts = []
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        parts = line.rsplit(None, 1)
        if len(parts) == 2 and parts[1] == "drive" and parts[0].endswith(":"):
            alias = parts[0][:-1]
            if REMOTE_ALIAS.fullmatch(alias) and not alias.endswith(" "):
                accounts.append(alias)
    return sorted(set(accounts), key=str.casefold)


def drive_files(workspace):
    folder = workspace / "drive"
    return folder / "archive.conf", folder / "key.dpapi"


def drive_connected(workspace):
    return all((info := file_stat(path)) and stat.S_ISREG(info.st_mode) for path in drive_files(workspace))


def helper_path(root):
    return root / "tools" / RCLONE_PACKAGE / "rclone.exe"


def archive_helper(root):
    path = helper_path(root)
    return str(path) if file_stat(path) else shutil.which("rclone")


def download_helper(root, cancelled):
    executable = helper_path(root)
    if file_stat(executable):
        return str(executable)
    executable.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=executable.parent) as temporary:
            stage = Path(temporary)
            package = stage / "rclone.zip"
            digest = hashlib.sha256()
            remaining = RCLONE_ZIP_SIZE
            request = Request(RCLONE_URL, headers={"User-Agent": "CueToCut/0.2 Windows archive helper"})
            with urlopen(request, timeout=25) as response, package.open("xb") as sink:
                while chunk := response.read(min(remaining + 1, 1024 * 1024)):
                    if cancelled():
                        raise ArchiveError("Google Drive bağlantısı iptal edildi.", code="setup")
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError("Unexpected download size")
                    digest.update(chunk)
                    sink.write(chunk)
            if remaining or digest.hexdigest() != RCLONE_ZIP_HASH:
                raise ValueError("Unexpected download digest")
            candidate = stage / "rclone.exe"
            with zipfile.ZipFile(package) as bundle, bundle.open(f"{RCLONE_PACKAGE}/rclone.exe") as source:
                with candidate.open("xb") as output:
                    shutil.copyfileobj(source, output)
            os.replace(candidate, executable)
    except (OSError, ValueError, zipfile.BadZipFile, KeyError) as error:
        raise ArchiveError("Drive bağlantısı için gereken yardımcı indirilemedi. İnternet bağlantısını kontrol et.", code="setup") from error
    return str(executable)


def drive_environment(password):
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith(("RCLONE_", "_RCLONE_"))}
    return {**environment, "RCLONE_CONFIG_PASS": password}


def archive_target(executable, workspace, address):
    alias, _, folder = address.strip().partition(":")
    if alias != MANAGED_DRIVE:
        return RcloneTarget(executable, address)
    if not drive_connected(workspace):
        raise ArchiveError("Windows’ta Google Drive hesabını yeniden bağla.", code="setup")
    config, key = drive_files(workspace)
    password = protect(key.read_bytes(), False).decode("ascii")
    return RcloneTarget(executable, f"cuetocut:{folder}", config, address=f"{alias}:{folder}", env=drive_environment(password))


def connect_drive(root, workspace, client_id, client_secret, cancelled):
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client_id) or not re.fullmatch(r"[A-Za-z0-9_-]+", client_secret):
        raise ArchiveError("Google Drive bağlantısı henüz etkinleştirilmedi.", code="setup")
    with device_slot(root):
        config, key = drive_files(workspace)
        if drive_connected(workspace):
            return
        executable = download_helper(root, cancelled)
        config.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=config.parent) as directory:
            temporary = Path(directory) / config.name
            password = secrets.token_urlsafe(32)
            env = drive_environment(password)
            command = [executable, "--config", str(temporary), "--ask-password=false"]
            options = {"env": env, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "check": True,
                       "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
            try:
                subprocess.run([*command, "config", "encryption", "set"], input=((password + "\n") * 2).encode(),
                               timeout=20, **options)
                authorize = [*command, "config", "create", "cuetocut", "drive", f"client_id={client_id}",
                             f"client_secret={client_secret}", "scope=drive.file", "--no-output"]
                launch = {name: value for name, value in options.items() if name != "check"}
                deadline = time.monotonic() + 220
                with subprocess.Popen(authorize, stdin=subprocess.DEVNULL, **launch) as flow:
                    try:
                        while flow.poll() is None and not cancelled() and time.monotonic() < deadline:
                            time.sleep(.2)
                        if cancelled():
                            raise ArchiveError("Google Drive bağlantısı iptal edildi.", code="setup")
                        if flow.returncode is None:
                            raise subprocess.TimeoutExpired(authorize, 220)
                        if flow.returncode:
                            raise subprocess.CalledProcessError(flow.returncode, authorize)
                    finally:
                        if flow.poll() is None:
                            flow.kill()
                subprocess.run([*command, "config", "encryption", "check"], stdin=subprocess.DEVNULL, timeout=20, **options)
                subprocess.run([*command, "lsf", "cuetocut:", "--dirs-only", "--max-depth", "1", "--retries", "1"],
                               stdin=subprocess.DEVNULL, timeout=25, **options)
            except subprocess.TimeoutExpired as error:
                raise ArchiveError("Google onayı zamanında tamamlanmadı. Bağlanmayı yeniden dene.", code="setup") from error
            except (OSError, subprocess.SubprocessError) as error:
                raise ArchiveError("Google Drive bağlanamadı. Tarayıcıdaki Google onayını kontrol et ve tekrar dene.", code="setup") from error
            if cancelled():
                raise ArchiveError("Google Drive bağlantısı iptal edildi.", code="setup")
            write_local(key, protect(password.encode("ascii"), True))
            os.replace(temporary, config)


def disconnect_drive(root, workspace):
    with device_slot(root):
        config, key = drive_files(workspace)
        config.unlink(missing_ok=True)
        key.unlink(missing_ok=True)
        if saved_restore_target(workspace).partition(":")[0] == MANAGED_DRIVE:
            (workspace / "archive-target.txt").unlink(missing_ok=True)


def safe_component(name):
    return (bool(name) and name == name.strip() and not name.endswith(".") and not WINDOWS_RESERVED.fullmatch(name)
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name))


def project_location(root, workspace, identifier):
    projects = workspace / "projects"
    canonical = root.resolve() / "workspaces" / workspace.name / "projects"
    path = projects / disk_key(str(UUID(identifier)))
    if projects.resolve() != canonical or path.resolve() != canonical / path.name:
        raise ArchiveError("Proje klasörünün konumu doğrulanamadı.")
    return path


def read_receipt(path):
    info = file_stat(path)
    if not info or not stat.S_ISREG(info.st_mode) or info.st_size > RECEIPT_LIMIT:
        return None
    try:
        record = json.loads(path.read_bytes())
        identifier = record["project"]
        if (identifier == str(UUID(identifier))
                and all(isinstance(record[key], str) and record[key].strip() for key in ("title", "target", "sha256"))
                and DIGEST.fullmatch(record["sha256"]) and type(record["size"]) is int and record["size"] > 0):
            return record
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def project_receipts(workspace):
    folder = workspace / "archives"
    if not (info := file_stat(folder)) or not stat.S_ISDIR(info.st_mode):
        return {}
    receipts = {}
    for path in folder.glob("*.json"):
        record = read_receipt(path)
        if record and path.stem == disk_key(record["project"]):
            receipts[record["project"]] = record
    return receipts


def receipt_for_restore(workspace, identifier, digest):
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return None
    folder = workspace / "archives"
    if not (info := file_stat(folder)) or not stat.S_ISDIR(info.st_mode):
        return None
    key = disk_key(identifier)
    for path in (folder / f"{key}.json", folder / f"{key}-{digest}.receipt"):
        if record := read_receipt(path):
            if (record["project"], record["sha256"]) == (identifier, digest):
                return record
    return None


def saved_restore_target(workspace):
    path = workspace / "archive-target.txt"
    info = file_stat(path)
    if info and stat.S_ISREG(info.st_mode) and info.st_size <= 4096:
        return path.read_text(encoding="utf-8").strip()
    return ""


def transfer_target(workspace, executable):
    target = saved_restore_target(workspace)
    if target:
        return archive_target(executable, workspace, target)
    if drive_connected(workspace):
        return archive_target(executable, workspace, f"{MANAGED_DRIVE}:{DEFAULT_FOLDER}")
    drives = drive_accounts(executable)
    if len(drives) == 1:
        return RcloneTarget(executable, f"{drives[0]}:{DEFAULT_FOLDER}")
    if not drives:
        raise ArchiveError("Bu bilgisayarda Google Drive bağlantısını hazırla.", code="setup")
    raise ArchiveError("Windows’ta arşivin bulunduğu Drive hesabını ve klasörü kaydet.", code="location")


def save_receipt(workspace, receipt):
    folder = workspace / "archives"
    if os.path.lexists(folder) and not file_stat(folder):
        raise ArchiveError("Arşiv kayıtlarının konumu doğrulanamadı.", code="receipt")
    key, digest = disk_key(receipt["project"]), receipt["sha256"]
    path = folder / f"{key}.json"
    previous = read_receipt(path)
    if previous and previous["project"] == receipt["project"] and previous["sha256"] != digest:
        # A queued Cloud restore may still refer to this exact archive.
        write_local(folder / f"{key}-{previous['sha256']}.receipt", json.dumps(previous).encode())
    write_local(path, json.dumps(receipt).encode())


def mismatch_message(relative):
    if relative.endswith("/video.mp4"):
        return VIDEO_MISMATCH
    if relative.startswith("work/voice/") or Path(relative).name.startswith(("source-", "layer-")):
        return "Bir sahne kaynağı veya ses kaydı değişmiş. Özgün dosyayı geri yükle."
    return PUBLICATION_MISMATCH


def check_feedback(snapshot, scenes, problem):
    # Earlier archives lack the job's list of selected comments.
    try:
        notes = {}
        for note in snapshot.get("comments", []):
            numbers = scenes[note["version"]]
            if note["id"] in notes or note.get("scene") is not None and note["scene"] not in numbers:
                raise ValueError
            notes[note["id"]] = note["version"]
        for version in snapshot["versions"]:
            origin = version.get("base")
            if origin is not None and (origin == version["id"] or origin not in scenes):
                raise ValueError
            if "feedback" not in version:
                continue
            feedback = version["feedback"]
            selected, locks = feedback["comments"], feedback["locks"]
            if (origin is None or not isinstance(selected, list) or len(selected) != len(set(selected))
                    or any(notes[n] != origin for n in selected)
                    or not isinstance(locks, dict) or locks != (version.get("details") or {}).get("preserved", {})
                    or any(k not in {str(n) for n in scenes[origin]} or v not in ("visual", "sound", "both")
                           for k, v in locks.items())):
                raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise ArchiveError("Bir yorum, koruma veya sürüm doğru sahneye bağlanamadı.", code=problem) from error


def check_sources(base, folder, saved, details, expected, problem, cleanup, voices):
    recorded = (saved or {}).get("manifest", {}).get("scenes", [])
    numbers = {s["number"] for s in recorded}
    cloud = {s["number"] for s in details.get("scenes", [])}
    if len(numbers) != len(recorded) or cloud and numbers != cloud and (numbers or cleanup):
        raise ArchiveError("Sürümdeki sahneler üretim kaydıyla eşleşmiyor.", code=problem)

    def require(path, sha):
        relative = path.relative_to(base).as_posix()
        info = file_stat(path)
        if (not info or not stat.S_ISREG(info.st_mode) or not isinstance(sha, str)
                or not DIGEST.fullmatch(sha) or expected.setdefault(relative, sha) != sha):
            raise ArchiveError("Bir sahne kaynağı veya ses kaydı eksik ya da değişmiş.", code=problem)

    for scene in recorded:
        name, sha = scene.get("source_file"), scene.get("source_sha256")
        if sha or cleanup:
            if not isinstance(name, str) or not safe_component(name):
                raise ArchiveError("Sahnenin görüntü kaynağı doğrulanamadı.", code=problem)
            require(folder / name, sha)
        for layer in scene.get("layers", {}).values():
            if not isinstance(layer, str) or not re.fullmatch(r"layer-[0-9a-f]{32}\.png", layer):
                raise ValueError("Invalid layer")
            path = folder / layer
            info = file_stat(path)
            if not info or not stat.S_ISREG(info.st_mode):
                raise ValueError("Missing layer")
            digest = verify_file_digest(path, file_identity(info), info.st_ctime_ns)
            if digest[:32] != layer[6:-4]:
                raise ValueError("Changed layer")
            require(path, digest)
        if "voice_files" not in scene:
            # Legacy recordings have no per-scene index. Retain the project's speech cache.
            voices.add(None)
        for voice, digest in scene.get("voice_files", {}).items():
            if (not archive_stream.VOICE_NAME.fullmatch(voice)
                    or not file_stat(base / "work") or not file_stat(base / "work" / "voice")):
                raise ValueError("Invalid voice file")
            voices.add(voice)
            require(base / "work" / "voice" / voice, digest)
    return numbers or cloud


def check_versions(base, snapshot, *, problem="integrity", hashes=None, for_archive=False, cleanup=False, voices=None):
    versions = snapshot["versions"]
    expected = {disk_key(version["id"]): version for version in versions}
    found = {folder.name for folder in directories(base / "versions")}
    if not expected or len(expected) != len(versions) or found != expected.keys():
        raise ArchiveError("Projenin tüm sürümleri bu bilgisayarda bulunamadı.", code=problem)
    expected_hashes, scenes = {}, {}
    if voices is None:
        voices = set()
    for key, version in expected.items():
        folder = base / "versions" / key
        details = version.get("details") or {}
        required = {"video.mp4": version["size"], **{name: details[field] for field, name in VERSION_ARTIFACTS.items()
                                                       if details.get(field)}}
        platform_assets = details.get("platform_assets") or {}
        required.update({name: platform_assets[key] for key, name in PLATFORM_FILES.items() if key in platform_assets})
        digest = details.get("video_sha256")
        proof = folder / "receipt.json"
        try:
            saved, data = read_production_receipt(proof)
            scenes[version["id"]] = check_sources(base, folder, saved, details, expected_hashes, problem, cleanup, voices)
            if saved is not None:
                approved_digest = saved.get("video_sha256")
                if "artifact_sha256" in saved:
                    _, approved_digest, artifacts = production_integrity(saved)
                    for asset, (size, artifact_digest) in artifacts.items():
                        name = VERSION_FILES[asset]
                        if required.setdefault(name, size) != size:
                            raise ArchiveError(PUBLICATION_MISMATCH, code=problem)
                        expected_hashes[(folder / name).relative_to(base).as_posix()] = artifact_digest
                if digest is not None and approved_digest is not None and digest != approved_digest:
                    raise ArchiveError(VIDEO_MISMATCH, code=problem)
                if digest is None:
                    digest = approved_digest
                expected_hashes[proof.relative_to(base).as_posix()] = hashlib.sha256(data).hexdigest()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ArchiveError("Bir sürümün doğrulama kaydı okunamadı.", code=problem) from error
        for name, size in required.items():
            info = file_stat(folder / name)
            if not info or not stat.S_ISREG(info.st_mode) or info.st_size != size:
                raise ArchiveError("Bir sürümün video veya yayın dosyası eksik ya da değişmiş.", code=problem)
        if digest is not None:
            if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
                raise ArchiveError(VIDEO_MISMATCH, code=problem)
            expected_hashes[(folder / "video.mp4").relative_to(base).as_posix()] = digest
    check_feedback(snapshot, scenes, problem)
    if for_archive:
        return expected_hashes
    for relative, digest in expected_hashes.items():
        mismatch = mismatch_message(relative)
        try:
            if hashes is not None:
                actual = hashes.get(relative)
            else:
                path = base / relative
                info = path.stat()
                actual = verify_file_digest(path, file_identity(info), info.st_ctime_ns)
        except OSError as error:
            raise ArchiveError(mismatch, code=problem) from error
        if actual != digest:
            raise ArchiveError(mismatch, code=problem)


def remote_key(target, identifier, digest):
    return f"{target.target}/{UUID(identifier)}/{digest}.zip"


def archive_project(root, workspace, snapshot, target, *, free_local=None, schedule=None):
    identifier = snapshot["project"]["id"]
    base = project_location(root, workspace, identifier)
    records = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
    if len(records) > RECORD_LIMIT:
        raise ArchiveError("Proje kayıtları arşiv için çok büyük.")
    with device_slot(root):
        folder = workspace / "archives"
        if os.path.lexists(folder) and not file_stat(folder):
            raise ArchiveError("Arşiv kayıtlarının konumu doğrulanamadı.", code="receipt")
        if schedule and not base.exists():
            previous = read_receipt(folder / (base.name + ".json"))
            if previous and previous["project"] == identifier and previous.get("schedule") == schedule and previous.get("full_project") is True:
                staged = reclaim_path(base, previous["sha256"])
                if (info := file_stat(staged)) and stat.S_ISDIR(info.st_mode):
                    staged.rename(base)
        voices = set()
        expected_hashes = check_versions(base, snapshot, problem="files", for_archive=True,
                                         cleanup=free_local is not None, voices=voices)
        files = archive_stream.media_files(base, complete=free_local is not None,
                                           voices=None if None in voices else voices)
        try:
            digest, size = archive_stream.write_bundle(base, files, records, expected_hashes=expected_hashes)
        except archive_stream.MemberDigestMismatch as error:
            message = mismatch_message(str(error))
            raise ArchiveError(message, code="files") from error
        key = remote_key(target, identifier, digest)
        parent, name = key.rsplit("/", 1)
        target.run("mkdir", parent)
        exists = name.encode() in target.run("lsf", parent, "--files-only", "--max-depth", "1", "--include", name).splitlines()
        if not (exists and target.matches(key, digest)):
            pending = f"{parent}/.upload-{digest}.part"
            target.upload(pending, (digest, size), base, files, records)
            target.run("moveto", pending, key, "--ignore-times")
            if not target.matches(key, digest):
                raise ArchiveError("Uzak arşivin doğrulaması başarısız. Yerel dosyalar korundu.", code="integrity")
        receipt = {"project": identifier, "title": snapshot["project"]["title"], "sha256": digest, "size": size,
                   "target": target.address, "versions": [version["id"] for version in snapshot["versions"]]}
        if isinstance(records_sha256 := snapshot.get("records_sha256"), str) and DIGEST.fullmatch(records_sha256):
            receipt["records_sha256"] = records_sha256
        if free_local is not None:
            receipt["full_project"] = True
        if schedule:
            receipt["schedule"] = schedule
        save_receipt(workspace, receipt)
        if free_local is not None:
            release_local_copy(base, snapshot, records, receipt, target, free_local)
        return receipt


def reclaim_path(base, digest):
    parent = base.parent.parent / "reclaim"
    staged = parent / f"{base.name}-{digest}"
    if staged.resolve() != base.parent.parent.resolve() / "reclaim" / staged.name:
        raise ArchiveError("Yer açma klasörünün konumu doğrulanamadı.")
    return staged


def recovery_folder(base):
    workspace = base.parent.parent
    folder = workspace / "recovery" / base.name
    if folder.resolve() != workspace.resolve() / "recovery" / base.name:
        raise ArchiveError("Korunan yerel dosyaların konumu doğrulanamadı.")
    return folder


def preserved_local_folder(base, receipt):
    folder = recovery_folder(base)
    if (info := file_stat(folder)) and stat.S_ISDIR(info.st_mode) and any(directories(folder)):
        return folder
    if receipt.get("full_project") is True and base.is_dir():
        staged = reclaim_path(base, receipt["sha256"])
        if (info := file_stat(staged)) and stat.S_ISDIR(info.st_mode):
            return staged
    return None


def preserve_staged_copy(base, receipt):
    if receipt.get("full_project") is not True:
        return
    try:
        staged = reclaim_path(base, receipt["sha256"])
        if (info := file_stat(staged)) and stat.S_ISDIR(info.st_mode):
            folder = recovery_folder(base)
            folder.mkdir(parents=True, exist_ok=True)
            staged.rename(folder / uuid4().hex)
    except (ArchiveError, OSError):
        # An open file can prevent the move. The restored project and the staged files both remain usable.
        pass


def remove_verified_local_copy(base, staged, receipt, records):
    try:
        # The Cloud acknowledgement can wait on the network while other programs still have file handles open.
        current = archive_stream.write_bundle(staged, archive_stream.media_files(staged, complete=True), records)
        unchanged = current == (receipt["sha256"], receipt["size"])
    except (OSError, ValueError):
        unchanged = False
    if not unchanged:
        preserve_staged_copy(base, receipt)
        raise ArchiveError("Yerel dosyalar arşiv onayı sırasında değişti veya okunamadı. Kopya bu bilgisayarda korundu.",
                           code="cleanup")
    try:
        shutil.rmtree(staged)
    except OSError as error:
        raise ArchiveError("Arşiv doğrulandı. Yerel temizliği tamamlamak için açık proje dosyalarını kapat ve projeyi geri yükle.",
                           code="cleanup") from error


def release_local_copy(base, snapshot, records, receipt, target, confirm):
    digest = receipt["sha256"]
    staged = reclaim_path(base, digest)
    if staged.exists():
        raise ArchiveError("Önce yarım kalan temizliği tamamlamak için projeyi geri yükle.")
    staged.parent.mkdir(parents=True, exist_ok=True)
    base.rename(staged)
    try:
        if not target.matches(remote_key(target, receipt["project"], digest), digest):
            raise ArchiveError("Uzak yedek doğrulanamadı. Yerel kopya korundu.", code="integrity")
        current = archive_stream.write_bundle(staged, archive_stream.media_files(staged, complete=True), records)
        if current != (digest, receipt["size"]):
            raise ArchiveError("Proje dosyaları arşivleme sırasında değişti. Yerel kopya korundu.")
        write_local(staged / ".restore-verified", json.dumps(
            {"sha256": digest, "snapshot": snapshot, "staged": True}, ensure_ascii=False,
        ).encode())
        confirm(receipt)
    except Exception:
        if not base.exists():
            staged.rename(base)
        raise
    remove_verified_local_copy(base, staged, receipt, records)


def finish_scheduled_cleanup(root, workspace, receipt, target, confirm):
    identifier, digest, size = receipt["project"], receipt["sha256"], receipt["size"]
    base = project_location(root, workspace, identifier)
    with device_slot(root):
        staged = reclaim_path(base, digest)
        if not base.exists() and not staged.exists():
            return
        if base.exists() and staged.exists():
            raise ArchiveError("Birden fazla yerel kopya bulundu. Yer açma durduruldu.", code="cleanup")
        source = staged if staged.exists() else base
        proof = source / ".restore-verified"
        try:
            info = file_stat(proof)
            if not info or not stat.S_ISREG(info.st_mode) or info.st_size > RECORD_LIMIT + 4096:
                raise ValueError("Missing cleanup proof")
            saved = json.loads(proof.read_bytes())
            snapshot = saved["snapshot"]
            if not saved.get("staged") or saved["sha256"] != digest or snapshot["project"]["id"] != identifier:
                raise ValueError("Cleanup proof does not match")
            check_versions(source, snapshot, problem="cleanup", cleanup=True)
            records = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
            if archive_stream.write_bundle(source, archive_stream.media_files(source, complete=True), records) != (digest, size):
                raise ValueError("Local files do not match the verified archive")
            if source == base:
                release_local_copy(base, snapshot, records, receipt, target, confirm)
                return
            if not target.matches(remote_key(target, identifier, digest), digest):
                raise ValueError("Remote archive no longer matches")
            confirm(receipt)
            remove_verified_local_copy(base, staged, receipt, records)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ArchiveError("Yer açma tamamlanamadı. Dosyaları korumak için projeyi geri yükle.", code="cleanup") from error


def restored_content_digest(hashes):
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def restore_files(archive, directory, identifier):
    info = archive.getinfo("studio-records.json")
    if info.file_size > RECORD_LIMIT:
        raise ArchiveError("Arşivdeki proje kayıtları okunamadı.")
    items = sorted(archive.infolist(), key=lambda item: item.header_offset)
    snapshot = None
    hashes = {}
    for item in items:
        if item is info:
            snapshot = json.loads(archive.read(info))
            if snapshot.get("schema_version") != 1 or snapshot["project"]["id"] != identifier:
                raise ArchiveError("Arşiv seçilen projeye ait değil.")
        else:
            parts = item.filename.split("/")
            if (len(parts) < 2 or parts[0] != "media" or not all(safe_component(part) for part in parts[1:])
                    or stat.S_ISLNK(item.external_attr >> 16)):
                raise ArchiveError("Arşivde geçersiz bir dosya yolu var.")
            destination = directory.joinpath(*parts[1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, destination.open("xb") as output:
                stream = archive_stream.ArchiveStream(output)
                shutil.copyfileobj(source, stream)
                hashes[destination.relative_to(directory).as_posix()] = stream.hash.hexdigest()
    check_versions(directory, snapshot, hashes=hashes)
    return snapshot, restored_content_digest(hashes)


def verified_local_receipt(base, receipt):
    marker = base / ".restore-verified"
    info = file_stat(marker)
    if not info or not stat.S_ISREG(info.st_mode) or info.st_size > RECORD_LIMIT + 4096:
        raise ArchiveError("Bu bilgisayarda proje zaten var. Mevcut dosyalar korundu.", code="existing")
    recovered = json.loads(marker.read_bytes())
    if recovered["sha256"] != receipt["sha256"] or recovered["snapshot"]["project"]["id"] != receipt["project"]:
        raise ArchiveError("Bu bilgisayarda projenin başka bir kopyası var.", code="existing")
    try:
        if recovered.get("staged"):
            records = json.dumps(recovered["snapshot"], ensure_ascii=False, sort_keys=True).encode()
            unchanged = archive_stream.write_bundle(base, archive_stream.media_files(base, complete=True), records) == (
                receipt["sha256"], receipt["size"],
            )
        elif "content_sha256" in recovered:
            hashes = {}
            for path in archive_stream.media_files(base, complete=True):
                info = file_stat(path)
                if not info or not stat.S_ISREG(info.st_mode):
                    raise OSError("Restored file is no longer readable")
                hashes[path.relative_to(base).as_posix()] = verify_file_digest(path, file_identity(info), info.st_ctime_ns)
            unchanged = restored_content_digest(hashes) == recovered["content_sha256"]
        else:
            # Older restore records contain only the source archive digest.
            unchanged = True
    except (OSError, ValueError):
        unchanged = False
    if not unchanged:
        raise ArchiveError("Bu bilgisayardaki proje dosyaları arşivle eşleşmiyor. Mevcut dosyalar korundu.", code="existing")
    return recovered


def restore_staged_copy(base, receipt):
    if receipt.get("full_project") is not True:
        return None
    local_copy = reclaim_path(base, receipt["sha256"])
    if not local_copy.is_dir():
        return None
    try:
        recovered = verified_local_receipt(local_copy, receipt)
        if not recovered.get("staged"):
            return None
        check_versions(local_copy, recovered["snapshot"])
        local_copy.rename(base)
        return recovered["snapshot"]
    except (ArchiveError, OSError, KeyError, ValueError, TypeError):
        return None


def restore_project(root, workspace, receipt, target=None):
    identifier, digest, size = receipt["project"], receipt["sha256"], receipt["size"]
    if (not isinstance(digest, str) or not DIGEST.fullmatch(digest) or type(size) is not int or size < 1
            or (target is not None and receipt["target"] != target.address)):
        raise ArchiveError("Doğrulanmış proje arşivi bulunamadı.", code="receipt")
    base = project_location(root, workspace, identifier)
    with device_slot(root):
        if base.exists():
            recovered = verified_local_receipt(base, receipt)
            check_versions(base, recovered["snapshot"], problem="existing")
            preserve_staged_copy(base, receipt)
            return recovered["snapshot"]
        if snapshot := restore_staged_copy(base, receipt):
            return snapshot
        if target is None:
            return None
        base.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base.parent) as folder:
            staging = device_path(Path(folder))
            key = remote_key(target, identifier, digest)
            remote = json.loads(target.run("lsjson", "--stat", key))
            if remote.get("IsDir") or remote.get("Size") != size:
                raise ArchiveError("Uzak arşiv dosyası beklenen boyutla eşleşmedi.", code="integrity")
            directory = staging / "project"
            directory.mkdir()
            bundle = RemoteArchive(target, key, size)
            try:
                with zipfile.ZipFile(bundle) as archive:
                    if shutil.disk_usage(directory).free < sum(item.file_size for item in archive.infolist()):
                        raise ArchiveError("Proje dosyalarını açmak için diskte yer aç.", code="space")
                    with target.download(key, size) as stream:
                        bundle.stream = stream
                        snapshot, content_sha256 = restore_files(archive, directory, identifier)
                        bundle.verify(digest)
                write_local(directory / ".restore-verified",
                            json.dumps({"sha256": digest, "content_sha256": content_sha256, "snapshot": snapshot},
                                       ensure_ascii=False).encode())
            except (zipfile.BadZipFile, KeyError, ValueError, TypeError, AttributeError, NotImplementedError) as error:
                raise ArchiveError("Arşivdeki proje dosyaları okunamadı.", code="integrity") from error
            except OSError as error:
                if error.errno == errno.ENOSPC:
                    raise ArchiveError("Proje dosyalarını açmak için diskte yer aç.", code="space") from error
                raise
            directory.rename(base)
            preserve_staged_copy(base, receipt)
        return snapshot
