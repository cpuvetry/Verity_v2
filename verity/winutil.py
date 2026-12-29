"""Запуск програм (білий список), допоміжні функції, стан системи Windows."""
import os
import json
import random
import subprocess
import webbrowser
from .config import DATA_DIR, IS_WIN


from PySide6.QtGui import QColor


# ============================================================
#  Безпечний запуск програм (тільки білий список!)
# ============================================================
APP_COMMANDS = {
    "notepad": ["notepad.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "taskmgr": ["taskmgr.exe"],
}
APP_URLS = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "github": "https://github.com",
}
ALIASES = {
    "notepad": "notepad", "блокнот": "notepad",
    "calc": "calc", "calculator": "calc", "калькулятор": "calc",
    "paint": "paint", "mspaint": "paint", "пейнт": "paint",
    "explorer": "explorer", "провідник": "explorer", "files": "explorer",
    "taskmgr": "taskmgr", "диспетчер": "taskmgr",
    "settings": "settings", "параметри": "settings", "налаштування": "settings",
    "chrome": "chrome", "browser": "chrome", "браузер": "chrome",
    "youtube": "youtube", "ютуб": "youtube",
    "google": "google", "гугл": "google",
    "github": "github", "гітхаб": "github",
}


def open_app(name):
    key = ALIASES.get(name.strip().lower().replace(".exe", ""))
    if not key:
        return False
    try:
        if key in APP_URLS:
            return webbrowser.open(APP_URLS[key])
        if key == "chrome":
            if IS_WIN:
                subprocess.Popen(["cmd", "/c", "start", "", "chrome"])
                return True
            return webbrowser.open("https://www.google.com")
        if key == "settings":
            if IS_WIN:
                os.startfile("ms-settings:")  # type: ignore
                return True
            return False
        if key in APP_COMMANDS and IS_WIN:
            subprocess.Popen(APP_COMMANDS[key])
            return True
    except Exception as e:
        print(f"Не вдалося відкрити {name}: {e}")
    return False


# ============================================================
#  Допоміжне
# ============================================================
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return default
    # зіпсований файл іншого типу (наприклад, словник замість списку) не має валити програму
    if isinstance(default, (list, dict)) and not isinstance(data, type(default)):
        return default
    return data


def save_json(path, data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Не вдалося зберегти {path}: {e}")


def rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def weighted_choice(items):
    """items: [(weight, value), ...]"""
    total = sum(w for w, _ in items)
    r = random.uniform(0, total)
    acc = 0
    for w, v in items:
        acc += w
        if r <= acc:
            return v
    return items[-1][1]


# ============================================================
#  Система: простій користувача, активне вікно (лише Windows, лише геометрія)
# ============================================================
def sys_idle_seconds():
    # скільки секунд користувач не торкався ні миші, ні клавіатури
    if not IS_WIN:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            millis = (ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF
            return millis / 1000.0
    except Exception:
        pass
    return None


def foreground_window_rect():
    # (left, top, right, bottom) активного вікна. Заголовок вікна НЕ читається.
    if not IS_WIN:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return None
        r = wintypes.RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        if r.right - r.left < 200 or r.bottom - r.top < 120:
            return None
        return (r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


