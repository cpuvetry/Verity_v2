# -*- coding: utf-8 -*-
"""Власні команди користувача: фраза (голосом чи текстом) та/або гаряча клавіша → список кроків.
Кроки виконуються через ті самі інструменти, що й агент, тож діє той самий дозвіл керування, а небезпечне питає підтвердження."""
import json
import os
import re
import uuid
from difflib import SequenceMatcher

from PySide6.QtCore import QTimer

from .config import DATA_DIR
from .voice.text import norm

FILE = DATA_DIR / "commands.json"
MAX_STEPS = 12
MAX_WAIT = 30

# ключ -> (підпис у редакторі, підказка до значення, інструмент і назва його параметра)
STEP_TYPES = {
    "open_app": ("Відкрити програму", "блокнот, калькулятор, chrome, youtube…", ("open_app", "name")),
    "open_url": ("Відкрити сайт", "https://…", ("open_url", "url")),
    "web_search": ("Пошук у Google", "що шукати", ("web_search", "query")),
    "open_folder": ("Відкрити папку", "desktop, documents, downloads…", ("open_folder", "name")),
    "set_volume": ("Гучність, %", "0–100", ("set_volume", "level")),
    "media": ("Музика/відео", "play_pause, next, previous, mute", ("media_control", "action")),
    "copy": ("Скопіювати текст", "текст", ("copy_to_clipboard", "text")),
    "launch": ("Запустити файл чи програму", r"C:\шлях\до\файлу", None),
    "say": ("Сказати", "що відповісти", None),
    "wait": ("Пауза, с", "секунд", None),
}


def _text(x, n=300):
    return str(x or "").strip()[:n]


def clean(cmd):
    """Приводить команду до коректного вигляду. ValueError з поясненням, якщо щось не так."""
    name = _text(cmd.get("name"), 60)
    if not name:
        raise ValueError("У команди немає назви.")
    phrases = [_text(p, 80) for p in (cmd.get("phrases") or []) if _text(p, 80)]
    hotkey = _text(cmd.get("hotkey"), 30)
    if hotkey:
        from .hotkeys import normalize_combo, RESERVED
        norm_hk = normalize_combo(hotkey)
        if not norm_hk:
            raise ValueError(f"Не розумію клавіші «{hotkey}». Приклад: Ctrl+Alt+N або F8.")
        if norm_hk in RESERVED:
            raise ValueError("Ця комбінація зарезервована під аварійну зупинку.")
        hotkey = norm_hk
    if not phrases and not hotkey:
        raise ValueError("Додай хоча б одну фразу або гарячу клавішу.")
    steps = []
    for s in cmd.get("steps") or []:
        t, v = s.get("type"), _text(s.get("value"))
        if t not in STEP_TYPES:
            raise ValueError(f"Невідомий крок «{t}».")
        if not v:
            raise ValueError(f"У кроці «{STEP_TYPES[t][0]}» порожнє значення.")
        if t == "open_url" and not re.match(r"^https?://\S+$", v, re.I):
            raise ValueError("Адреса сайту має починатись з http:// або https://")
        if t == "set_volume" and not v.isdigit():
            raise ValueError("Гучність: число від 0 до 100.")
        if t == "wait":
            try:
                v = str(max(1, min(MAX_WAIT, int(float(v)))))
            except ValueError:
                raise ValueError("Пауза: число секунд.")
        steps.append({"type": t, "value": v})
    if not steps:
        raise ValueError("Додай хоча б один крок.")
    if len(steps) > MAX_STEPS:
        raise ValueError(f"Забагато кроків (максимум {MAX_STEPS}).")
    return {"id": cmd.get("id") or uuid.uuid4().hex[:8], "name": name, "phrases": phrases, "hotkey": hotkey,
            "steps": steps, "confirm": bool(cmd.get("confirm"))}


def load(path=None):
    try:
        data = json.loads((path or FILE).read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for c in data if isinstance(data, list) else []:
        try:
            out.append(clean(c))
        except Exception:
            continue
    return out


def save(cmds, path=None):
    p = path or FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cmds, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


_FILLER = re.compile(r"^(будь\s+ласка|please|а ну|ну)\s+|\s+(будь\s+ласка|please)$")


def match(text, cmds):
    """Знаходить команду за фразою: точний збіг, дуже схожий (розпізнавання помиляється) або фраза з 2+ слів усередині речення."""
    t = _FILLER.sub("", norm(text))
    if not t:
        return None
    best, best_r = None, 0.0
    for c in cmds:
        for p in c["phrases"]:
            q = norm(p)
            if not q:
                continue
            if t == q:
                return c
            r = SequenceMatcher(None, t, q).ratio()
            if len(q.split()) >= 2 and re.search(rf"(^|\s){re.escape(q)}(\s|$)", t):
                r = max(r, 0.95)
            if r > best_r:
                best, best_r = c, r
    return best if best_r >= 0.88 else None


class CommandEngine:
    def __init__(self, orb, path=None):
        self.orb, self.path = orb, path
        self.commands = load(path)
        self._gen = 0

    def reload(self):
        self.commands = load(self.path)
        hk = getattr(self.orb, "hotkeys", None)
        if hk:
            hk.reload()

    def replace(self, cmds):
        """Зберігає новий список (вже перевірений clean) і перечитує."""
        save(cmds, self.path)
        self.reload()

    def try_run(self, text):
        """Для _try_local: повертає (відповідь, емоція) або None."""
        c = match(text, self.commands)
        if not c:
            return None
        return self.run(c)

    def cancel(self):
        self._gen += 1

    def run(self, cmd):
        o = self.orb
        if not o.control_ok() and any(s["type"] not in ("say", "wait") for s in cmd["steps"]):
            return "Керування комп'ютером вимкнено. Увімкни його в ⚙ Налаштування → Керування ПК.", "displeased"
        if cmd.get("confirm") and not o.runner.confirm(f"Виконати команду «{cmd['name']}»?"):
            return "Добре, не виконую.", "neutral"
        self._gen += 1
        self._step(cmd, list(cmd["steps"]), self._gen)
        return f"Виконую: {cmd['name']}.", "happy"

    def _step(self, cmd, steps, gen):
        o = self.orb
        while steps:
            if gen != self._gen or not o.control_ok() and steps[0]["type"] not in ("say", "wait"):
                return
            s = steps.pop(0)
            t, v = s["type"], s["value"]
            if t == "wait":
                QTimer.singleShot(int(v) * 1000, lambda: self._step(cmd, steps, gen))
                return
            if t == "say":
                o.post("Веріті", v)
                continue
            res = self._do(t, v)
            if res.startswith("Помилка"):
                o.post("Веріті", f"Команда «{cmd['name']}» зупинилась: {res[8:].strip() or 'помилка'}")
                return

    def _do(self, t, v):
        o = self.orb
        if t == "launch":
            return self._launch(v)
        tool, arg = STEP_TYPES[t][2]
        val = int(v) if t == "set_volume" and v.isdigit() else v
        return o.runner.run(tool, {arg: val})

    def _launch(self, path):
        import subprocess
        import sys
        p = os.path.expandvars(os.path.expanduser(path))
        if not os.path.exists(p):
            return f"Помилка: файл не знайдено: {path}"
        try:
            if sys.platform.startswith("win"):
                os.startfile(p)  # type: ignore
            else:
                subprocess.Popen(["xdg-open", p])
            return "Запущено."
        except Exception as e:
            return f"Помилка: {type(e).__name__}"
