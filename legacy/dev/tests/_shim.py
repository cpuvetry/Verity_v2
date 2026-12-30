"""Об'єднує модулі пакета в один простір імен, щоб тести могли звертатися до v.Назва."""
import os
import sys
from pathlib import Path

# ЗАХИСТ: тести пишуть і видаляють файли в ~/.verity. Працюють лише з тимчасовою домашньою папкою.
if os.environ.get("VERITY_SANDBOX") != "1":
    raise SystemExit("Тест запущено без пісочниці: він міг би зіпсувати твій справжній ~/.verity. Запускай через qa/run.py "
                     "або встанови HOME, USERPROFILE і VERITY_SANDBOX=1 на тимчасову папку.")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from verity import config, lines, winutil, chat_ui, orb, app  # noqa: E402

_MODS = (config, lines, winutil, chat_ui, orb, app)


class _NS:
    def __getattr__(self, name):
        for m in _MODS:
            if hasattr(m, name):
                return getattr(m, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        hit = False
        for m in _MODS:
            if name in m.__dict__:
                setattr(m, name, value)
                hit = True
        if not hit:
            setattr(orb, name, value)


v = _NS()
