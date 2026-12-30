"""Small JSON files. One Store per file, shared by everyone who reads or writes it."""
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
        raise ValueError("not an object")
    except FileNotFoundError:
        pass
    except ValueError:
        # Kept aside, so the next save does not silently destroy what the user had.
        log.exception("Settings broken: %s", path)
        try:
            path.replace(path.with_suffix(".corrupt"))
        except OSError:
            log.exception("Cannot set the broken file aside: %s", path)
    except OSError:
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


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.data = load(path)

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, **values):
        self.data.update(values)
        save(self.path, self.data)
