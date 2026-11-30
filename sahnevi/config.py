"""Runtime settings. Paths and service addresses can be moved without code changes."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("SAHNEVI_DATA", ROOT / ".studio-data")).resolve()
FRONTEND = ROOT / "frontend"
PILOT = ROOT / "yerel-masal-pilot"
BRAND = os.environ.get("STUDIO_NAME", "CueToCut")
LOCAL = os.environ.get("STUDIO_MODE", "local") == "local"
DISABLE_CODEX = os.environ.get("STUDIO_DISABLE_CODEX") == "1"
PUBLIC_ORIGIN = os.environ.get("STUDIO_ORIGIN", "").rstrip("/")
PORT = int(os.environ.get("STUDIO_PORT", "8765"))
OLLAMA_PORT = int(os.environ.get("OLLAMA_PORT", "11434"))
COMFY_PORT = int(os.environ.get("COMFY_PORT", "8188"))
COMFY_URL = os.environ.get("STUDIO_COMFY_URL", f"http://127.0.0.1:{COMFY_PORT}").rstrip("/")
OLLAMA_URL = os.environ.get("STUDIO_OLLAMA_URL", f"http://127.0.0.1:{OLLAMA_PORT}").rstrip("/")
JOB_LIMIT = int(os.environ.get("STUDIO_JOB_SECONDS", "3450"))
MAX_UPLOAD = 200 * 1024 * 1024
MAX_ACTIVE = int(os.environ.get("STUDIO_MAX_ACTIVE_JOBS", "24"))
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
}


def codex_allowed() -> bool:
    return LOCAL and not DISABLE_CODEX


def default_provider() -> str:
    return "codex" if codex_allowed() else "ollama"


def project_dir(workspace: str, project: str) -> Path:
    return DATA / "workspaces" / workspace / "projects" / project
