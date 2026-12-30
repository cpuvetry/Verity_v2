import os
from pathlib import Path


def settings_file() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "Verity" / "settings.json"


def state_file() -> Path:
    return settings_file().with_name("state.json")


def log_dir() -> Path:
    # LOCALAPPDATA is always set on Windows; the fallback is for running on a dev machine without it.
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "Verity" / "logs"
