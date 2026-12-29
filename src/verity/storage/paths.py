import os
from pathlib import Path


def log_dir() -> Path:
    # LOCALAPPDATA is always set on Windows; the fallback is for running on a dev machine without it.
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "Verity" / "logs"
