"""Runtime settings. Paths and service addresses can be moved without code changes."""

import os
from pathlib import Path
from .engine.art_direction import LOOKS

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CUETOCUT_PRODUCTION_DATA", ROOT / ".studio-data")).resolve()
if os.name == "nt" and len(str(DATA)) >= 80 and not str(DATA).startswith("\\\\?\\"):
    # Deep workspaces plus digest-based receipts can cross MAX_PATH even when the input fits.
    raw = str(DATA)
    DATA = Path("\\\\?\\UNC\\" + raw[2:] if raw.startswith("\\\\") else "\\\\?\\" + raw)
FRONTEND = ROOT / "frontend"
OLLAMA_PORT = int(os.environ.get("OLLAMA_PORT", "11434"))
COMFY_PORT = int(os.environ.get("COMFY_PORT", "8188"))
COMFY_URL = os.environ.get("STUDIO_COMFY_URL", f"http://127.0.0.1:{COMFY_PORT}").rstrip("/")
OLLAMA_URL = os.environ.get("STUDIO_OLLAMA_URL", f"http://127.0.0.1:{OLLAMA_PORT}").rstrip("/")
JOB_LIMIT = int(os.environ.get("STUDIO_JOB_SECONDS", "3450"))
DISK_RESERVE = max(0, int(os.environ.get("STUDIO_DISK_RESERVE_MIB", "1024"))) * 1024**2
STYLES = {
    "auto": "Hikâyeye göre",
    "gouache": "Guaj illüstrasyon",
    "cinema": "Sinematik gerçekçilik",
    "documentary": "Belgesel",
    "ink": "Mürekkep çizim",
    "clay": "Kil animasyonu",
    "technical": "Teknik şema",
    "collage": "Editoryal kolaj",
    "pastel": "Yumuşak pastel",
    "retro": "Retro baskı",
    "noir": "Siyah beyaz",
    **{key: look.title for key, look in LOOKS.items()},
}


def project_dir(workspace: str, project: str) -> Path:
    return DATA / "workspaces" / workspace / "projects" / project
