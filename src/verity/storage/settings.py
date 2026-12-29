import json
import logging
from pathlib import Path

VERSION = 1
log = logging.getLogger("verity")


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        log.warning("Settings ignored, not an object: %s", path)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log.exception("Settings unreadable: %s", path)
    return {}


def save(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({**data, "version": VERSION}), encoding="utf-8")
        tmp.replace(path)  # atomic, a crash never leaves half a file
    except OSError:
        log.exception("Cannot save settings: %s", path)
