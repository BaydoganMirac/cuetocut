"""The ComfyUI weights used by the built-in image and motion workflows."""

import hashlib
import json
import os
import shutil
import stat
from contextlib import closing, contextmanager
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Model:
    path: str
    source: str
    size: int
    sha256: str


FLUX = "Comfy-Org/Flux-2-Klein-4B/resolve/5b3abca5c0dc1ecd4eaf3340868d09063fc1c965/split_files/"
WAN = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/5df3a4a3ed0628002308022198249dbbbd045d09/split_files/"
WAN_ENCODER = "Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/d6258323e18f14c60d37899da97ca555f3118259/split_files/"
MODEL_ORIGIN = "https://huggingface.co/"
MODELS = (
    Model("diffusion_models/flux-2-klein-4b-fp8.safetensors",
          "black-forest-labs/FLUX.2-klein-4b-fp8/resolve/5b4408e59397a4a37ccb46afe426d8ed86379441/flux-2-klein-4b-fp8.safetensors",
          4070624520, "97ed34fe0567e436200f2faee3939b88f2b5d99f8af2a4dc16532c4245c0ccb6"),
    Model("text_encoders/qwen_3_4b.safetensors", FLUX + "text_encoders/qwen_3_4b.safetensors",
          8044982048, "6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a"),
    Model("vae/flux2-vae.safetensors", FLUX + "vae/flux2-vae.safetensors",
          336211292, "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"),
    Model("diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", WAN + "diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
          9999658848, "456f901338bd9eadbded3828b819109a9b68e8a525ca5cf8d0049a69fcfeca1e"),
    Model("text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
          WAN_ENCODER + "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
          6735906897, "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68"),
    Model("vae/wan2.2_vae.safetensors", WAN + "vae/wan2.2_vae.safetensors",
          1409400960, "e40321bd36b9709991dae2530eb4ac303dd168276980d3e9bc4b6e2b75fed156"),
)
FOLDERS = {model.path.split("/", 1)[0] for model in MODELS}
PACKAGES = {"image": MODELS[:3], "motion": MODELS[3:], "full": MODELS}
PACKAGE_NAMES = {"auto": "Cihaza göre", "image": "Görsel", "motion": "Hareket", "full": "İkisi birlikte"}


def device_plan(device, memory=None):
    """Choose the first download, never infer a working GPU from a card name alone."""
    kind = (device or {}).get("type")
    total = (device or {}).get("vram_total", 0)
    gib = 1024**3
    if kind == "cpu" or (kind == "cuda" and total and total < 7.5*gib):
        return "edit", "Bu cihazda önce mevcut görüntülerle kurgu önerilir. Görsel modeli gerekmez."
    if kind != "cuda" or not total:
        return "edit", "Hızlandırıcı doğrulanana kadar mevcut görüntülerle başlayabilirsin."
    if memory and memory[0] < 12*gib:
        return "edit", "Sistem belleği sınırlı. Önce mevcut görüntülerle çalış."
    if total < 11.5*gib or (memory and memory[0] < 16*gib):
        return "image", "Önce görselleri hazırla. Hareket paketini ihtiyaç olduğunda ayrıca ekleyebilirsin."
    return "full", "Bu cihaz için görsel ve hareket paketlerini birlikte öneriyoruz."


def package_selection(graphics, choice):
    recommended = graphics.get("recommended", "full")
    package = recommended if choice == "auto" else choice
    if package == "edit":
        return package, []
    names = {"models/" + m.path for m in PACKAGES[package]}
    missing = graphics.get("missing", ())
    if package == "image" and choice == "auto" and missing and not names.intersection(missing):
        return "motion", list(dict.fromkeys(missing))
    return package, list(dict.fromkeys(p for p in missing if p in names))


class ModelSetupError(ValueError):
    pass


def missing_models(paths):
    known = {f"models/{model.path}": model for model in MODELS}
    if not paths or any(path not in known for path in paths):
        raise ModelSetupError("Bu ComfyUI yapılandırması için kurulum kılavuzundaki model yollarını kontrol et.")
    return tuple(known[path] for path in dict.fromkeys(paths))


def models_directory(folder):
    root = Path(folder).resolve(strict=True)
    if (root / "models").is_dir():
        root = (root / "models").resolve(strict=True)
    if not root.is_dir() or (root.name.lower() != "models" and not any((root / name).is_dir() for name in FOLDERS)):
        raise ModelSetupError("ComfyUI’nin kullandığı models klasörünü seç.")
    return root


def configured_model_directories(address, *, folders=FOLDERS):
    # shortcut: use the optional ComfyUI route as a picker hint. Manual selection also works without it.
    try:
        url = urlsplit(address)
        if url.hostname not in ("127.0.0.1", "localhost", "::1") or url.scheme not in ("http", "https"):
            return []
        transport = HTTPSConnection if url.scheme == "https" else HTTPConnection
        with closing(transport(url.hostname, url.port, timeout=1)) as connection:
            connection.request("GET", url.path.rstrip("/") + "/internal/folder_paths")
            response = connection.getresponse()
            if response.status != 200:
                return []
            payload = response.read(65_537)
        locations = json.loads(payload) if len(payload) <= 65_536 else None
    except (OSError, ValueError, HTTPException):
        return []
    if not isinstance(locations, dict):
        return []

    common = None
    for name in sorted(folders):
        entries = locations.get(name)
        if not isinstance(entries, list):
            return []
        roots = []
        for entry in entries:
            if not isinstance(entry, str):
                continue
            folder = Path(entry)
            if (folder.is_absolute() and folder.parent != folder.parent.parent and folder.name.lower() == name
                    and (os.name != "nt" or len(folder.drive) == 2)):
                roots.append(folder.parent)
        common = roots if common is None else [root for root in common if root in roots]
        if not common:
            return []

    available = []
    for root in common:
        try:
            directory = models_directory(root)
        except (OSError, ValueError):
            continue
        if directory == root and str(directory) not in available:
            available.append(str(directory))
    return available


def model_paths(root, model):
    target = root / model.path
    part = target.with_name(f".{target.name}.cuetocut-{model.sha256[:12]}.part")
    if target.parent.resolve() != target.parent:
        raise ModelSetupError("Model klasörü başka bir konuma yönlendiriliyor. ComfyUI’nin asıl model klasörünü seç.")
    return target, part


def model_files(root, model):
    target, part = model_paths(root, model)
    if os.path.lexists(target):
        existing = target.lstat()
        if stat.S_ISREG(existing.st_mode) and existing.st_size == model.size:
            return target, None, model.size
        if (stat.S_ISREG(existing.st_mode) and model.path == "vae/flux2-vae.safetensors"
                and existing.st_size == 336213556):
            with target.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() == "d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5":
                    raise ModelSetupError("Bu klasörde eski FLUX.2 dev sürümü var. Dosya korundu. "
                                          "Klein paketi için ayrı bir ComfyUI model klasörü seç.")
        raise ModelSetupError(f"{target.name} seçilen klasörde zaten var. ComfyUI’nin bu klasörü kullandığını kontrol et.")
    try:
        current = part.lstat()
    except FileNotFoundError:
        return target, part, 0
    if not stat.S_ISREG(current.st_mode) or current.st_size > model.size:
        raise ModelSetupError(f"{target.name} için yarım indirme dosyası okunamıyor. Klasörü kontrol et.")
    return target, part, current.st_size


def download_size(root, models, *, reserve=0):
    remaining = sum(model.size - model_files(root, model)[2] for model in models)
    free = shutil.disk_usage(root).free
    if remaining and remaining + reserve > free:
        unit, label = (10**9, "GB") if remaining >= 10**9 else (10**6, "MB")
        detail = f"Bu diskte {free / unit:.1f} {label} boş. İndirme için {remaining / unit:.1f} {label} gerekiyor."
        if reserve:
            detail += f" Ayrıca {reserve / 2**20:.0f} MiB boş alan korunmalı."
        raise ModelSetupError(detail)
    return remaining


def lock_directory(lock):
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        raise ModelSetupError("Bu klasörde bir model indirmesi sürüyor.") from error


@contextmanager
def model_download_lock(root):
    path = root / ".cuetocut-download.lock"
    if path.resolve() != path:
        raise ModelSetupError("Model klasörünün kilit dosyası başka bir konuma yönlendiriliyor.")
    with path.open("a+b") as lock:
        lock.seek(0)
        lock_directory(lock)
        yield


def partial_identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve(strict=True) != path:
        return None
    return (info.st_size, info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)


def model_partials(root):
    partials = {}
    for model in MODELS:
        try:
            _, path = model_paths(root, model)
            if identity := partial_identity(path):
                partials[path] = identity
        except (FileNotFoundError, ModelSetupError):
            continue
    return partials


def clean_model_partials(root, expected):
    with model_download_lock(root):
        if model_partials(root) != expected:
            raise ModelSetupError("Yarım indirmeler değişti. Model klasörünü yeniden denetle.")
        removed, failed = 0, 0
        for path, identity in expected.items():
            try:
                if partial_identity(path) != identity:
                    failed += 1
                    continue
                path.unlink()
                removed += identity[0]
            except OSError:
                failed += 1
    return removed, failed


def check_stopped(stopped):
    if stopped():
        raise ModelSetupError("İndirme durduruldu. Aynı klasörü seçerek kaldığın yerden devam edebilirsin.")


def transfer(model, part, offset, report, stopped):
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    request = Request(MODEL_ORIGIN + model.source, headers=headers)
    with urlopen(request, timeout=25) as response:
        if response.status == 200:
            offset = 0
        elif (not offset or response.status != 206 or
              response.headers.get("Content-Range") != f"bytes {offset}-{model.size - 1}/{model.size}"):
            raise ModelSetupError(f"{Path(model.path).name} için indirme sunucusu beklenmeyen bir yanıt verdi. Yeniden dene.")
        check_stopped(stopped)
        report(offset)
        with part.open("ab" if offset else "wb") as output:
            while offset < model.size:
                check_stopped(stopped)
                data = response.read(min(1024**2, model.size - offset))
                if not data:
                    raise OSError("Download ended before reaching the expected size")
                output.write(data)
                offset += len(data)
                report(offset)


def install_models(root, models, progress, stopped, *, reserve=0):
    total = sum(model.size for model in models)
    completed = 0
    try:
        with model_download_lock(root):
            download_size(root, models, reserve=reserve)
            for model in models:
                check_stopped(stopped)
                target, part, offset = model_files(root, model)
                target.parent.mkdir(exist_ok=True)
                if offset < model.size:
                    transfer(model, part, offset, lambda done: progress(completed + done, total, False), stopped)
                progress(completed + model.size, total, True)
                checksum = hashlib.sha256()
                with (part or target).open("rb") as source:
                    while True:
                        check_stopped(stopped)
                        block = source.read(4 * 1024**2)
                        if not block:
                            break
                        checksum.update(block)
                if checksum.hexdigest() != model.sha256:
                    if part is None:
                        raise ModelSetupError(f"{target.name} doğrulanamadı. Mevcut dosyayı kontrol et veya başka bir model klasörü seç.")
                    part.unlink()
                    raise ModelSetupError(f"{target.name} doğrulanamadı. Bu dosyayı yeniden indir.")
                check_stopped(stopped)
                if part is not None:
                    if os.name == "nt":
                        part.rename(target)
                    else:
                        os.link(part, target)
                        part.unlink()
                completed += model.size
    except (OSError, HTTPException) as error:
        raise ModelSetupError("İndirme tamamlanamadı. İnterneti ve disk alanını kontrol et, aynı klasörü seçerek yeniden dene.") from error
