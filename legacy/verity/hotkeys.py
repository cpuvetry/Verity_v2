# -*- coding: utf-8 -*-
"""Глобальні гарячі клавіші через опитування GetAsyncKeyState (без залежностей). Працює лише на Windows;
у тестах стан клавіш підставляється функцією."""
import time

MODS = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B}
KEYS = {**{chr(c): c for c in range(0x41, 0x5B)}, **{str(d): 0x30 + d for d in range(10)},
        **{f"F{i}": 0x6F + i for i in range(1, 13)}, "Space": 0x20, "Enter": 0x0D, "Tab": 0x09, "`": 0xC0}

SUMMON_CHOICES = [("Ctrl+Alt+A", "Ctrl+Alt+A"), ("Ctrl+Alt+V", "Ctrl+Alt+V"), ("Ctrl+Space", "Ctrl+Space"),
                  ("Alt+Space", "Alt+Space"), ("F8", "F8"), ("Вимкнено", "")]
DEFAULT_SUMMON = "Ctrl+Alt+A"
RESERVED = {"Ctrl+Alt+Shift+V"}          # аварійна зупинка


def parse_combo(text):
    """'Ctrl+Alt+A' -> (vk, ...) або None, якщо незрозуміло. Потрібна рівно одна звичайна клавіша й хоча б одна з Ctrl/Alt/Shift/Win (крім F-клавіш)."""
    parts = [p.strip() for p in str(text or "").replace(" ", "").split("+") if p.strip()]
    if not parts:
        return None
    vks, plain = [], 0
    for p in parts:
        low = p.lower()
        if low in MODS:
            vks.append(MODS[low])
            continue
        key = p.upper() if len(p) == 1 or p.upper().startswith("F") and p[1:].isdigit() else p.capitalize()
        if key not in KEYS:
            return None
        vks.append(KEYS[key])
        plain += 1
    if plain != 1:
        return None
    if len(vks) == 1 and not (0x70 <= vks[0] <= 0x7B):
        return None                       # одна літера без модифікатора зламала б набір тексту
    return tuple(vks)


def normalize_combo(text):
    vks = parse_combo(text)
    if not vks:
        return ""
    inv = {v: k for k, v in MODS.items()}
    mods = [inv[v].capitalize() for v in vks if v in inv]
    rest = [k for k, v in KEYS.items() if v in vks and v not in inv]
    return "+".join(sorted(mods, key=["Ctrl", "Alt", "Shift", "Win"].index) + rest[:1])


class Hotkeys:
    def __init__(self, orb, getter=None):
        self.orb = orb
        self.getter = getter
        self.binds = {}                       # vks -> callback
        self._down = set()
        self._last = {}
        self.reload()

    def _get(self):
        if self.getter:
            return self.getter
        try:
            import ctypes
            g = ctypes.windll.user32.GetAsyncKeyState
            return lambda vk: bool(g(vk) & 0x8000)
        except Exception:
            return None

    def reload(self):
        self.binds = {}
        summon = self.orb.settings.get("summon_key", DEFAULT_SUMMON)
        vk = parse_combo(summon)
        if vk and normalize_combo(summon) not in RESERVED:
            self.binds[vk] = self.orb.summon
        eng = getattr(self.orb, "commands", None)
        for c in (eng.commands if eng else []):
            vk = parse_combo(c.get("hotkey", ""))
            if vk and vk not in self.binds and normalize_combo(c["hotkey"]) not in RESERVED:
                self.binds[vk] = (lambda cmd=c: eng.run(cmd))
        self._down.clear()

    def poll(self):
        g = self._get()
        if g is None:
            return
        for vks, cb in self.binds.items():
            now = all(g(k) for k in vks)
            if now and vks not in self._down:
                self._down.add(vks)
                if time.time() - self._last.get(vks, 0) > 0.6:
                    self._last[vks] = time.time()
                    try:
                        cb()
                    except Exception as e:
                        print("hotkey:", e)
            elif not now:
                self._down.discard(vks)
