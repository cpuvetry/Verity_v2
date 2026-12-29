"""
Установник Веріті (стилізований під інтерфейс Веріті).

Збирається окремо від самої програми: у нього вшивається Verity.exe (payload).
Робить: вибір папки й компонентів, вибір рівня дозволів, ключ Groq із перевіркою,
ярлики, автозапуск, запис у "Програми та засоби", деінсталятор (цей же exe з --uninstall).
Ставиться в профіль користувача (%LOCALAPPDATA%\\Programs\\Verity), права адміністратора не потрібні.

Посилання на едіт з YouTube: впиши в EDIT_URL нижче. Якщо порожньо, пункт у кінці не показується.
"""
import sys
import os
import re
import json
import time
import shutil
import socket
import datetime
import threading
import subprocess
import webbrowser
import urllib.request
import urllib.error
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QPixmap, QFont, QIcon, QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QCheckBox, QRadioButton, QButtonGroup, QStackedWidget, QProgressBar, QFileDialog,
    QMessageBox, QFrame, QComboBox
)

# ============================================================
#  НАЛАШТУВАННЯ, які варто змінити
# ============================================================
EDIT_URL = "https://youtu.be/1Fl_VgqShZs"
EDIT_EMBED = True      # True: відкрити як вбудоване відео на весь вікно (краще для fullscreen)
APP_NAME = "Веріті"
APP_VERSION = "5.3"
GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
KEYS_PAGE = "https://console.groq.com/keys"
GEMINI_KEYS_PAGE = "https://aistudio.google.com/apikey"
OLLAMA_PAGE = "https://ollama.com/download"

IS_WIN = sys.platform.startswith("win")
FROZEN = getattr(sys, "frozen", False)
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))  # корінь проєкту
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from verity.providers import DEFAULTS as AI_DEFAULTS, MODES as AI_MODES  # noqa: E402  (лише стандартна бібліотека)
AI_LABELS = {"auto": "Авто: Groq, потім Gemini, потім Ollama", "groq": "Тільки Groq",
             "gemini": "Тільки Google Gemini", "ollama": "Тільки Ollama (локально, без інтернету)"}
DATA_DIR = Path.home() / ".verity"
SETTINGS_FILE = DATA_DIR / "settings.json"
LOG_FILE = DATA_DIR / "setup.log"
NO_WINDOW = 0x08000000 if IS_WIN else 0
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Verity"

FONT_UI = "Segoe UI"
FONT_TITLE = "Trebuchet MS"
PANEL, BORDER, YELLOW = "#FFF6CF", "#141414", "#F2CC05"
YELLOW_LIGHT, MUTED, WHITE = "#FFE97A", "#8a7a2c", "#FFFFFF"


# ============================================================
#  Допоміжне (без інтерфейсу, тестується окремо)
# ============================================================
def log(msg):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def default_dir():
    ex = existing_install_dir()
    if ex:
        return ex
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Programs" / "Verity" if base else Path.home() / ".local" / "Verity"


def existing_install_dir():
    if not IS_WIN:
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
            p = Path(winreg.QueryValueEx(k, "InstallLocation")[0])
            return p if (p / "Verity.exe").exists() else None
    except Exception:
        return None


def clean_key(raw):
    k = (raw or "").strip().strip("\"'").strip()
    k = re.sub(r"^bearer\s+", "", k, flags=re.IGNORECASE)
    return re.sub(r"\s+", "", k)


def key_looks_ok(key):
    return key.startswith("gsk_") and len(key) >= 20


def check_key(key, url=GROQ_MODELS_URL, timeout=12):
    """Повертає (ok, повідомлення). Нічого не витрачає: лише читає список моделей."""
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "VeritySetup/1.0",
                                               "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        try:
            ids = {m.get("id") for m in json.loads(raw).get("data", [])}
        except Exception:
            ids = set()
        if ids and GROQ_MODEL not in ids:
            return False, f"Ключ працює, але моделі {GROQ_MODEL} для нього немає."
        return True, "Ключ працює, модель доступна."
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "Groq каже, що ключ недійсний (401). Скопіюй його ще раз повністю."
        if e.code == 403:
            return False, "Groq відхилив запит (403). Перевір ключ або спробуй увімкнути/вимкнути VPN."
        if e.code == 429:
            return True, "Ключ дійсний (ліміт запитів зараз вичерпано, це пройде)."
        return False, f"Groq відповів помилкою {e.code}."
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        return False, "Немає зв'язку з Groq: перевір інтернет, VPN, брандмауер чи антивірус."
    except Exception as e:
        return False, f"Не вдалося перевірити: {str(e)[:60]}"


def gemini_looks_ok(key):
    return key.startswith(("AIza", "AQ.")) and len(key) >= 30


def check_gemini(key, timeout=12):
    """Читає список моделей Gemini. Нічого не витрачає."""
    req = urllib.request.Request(AI_DEFAULTS["gemini"]["base"] + "/models",
                                 headers={"Authorization": f"Bearer {key}", "x-goog-api-key": key,
                                          "User-Agent": "VeritySetup/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            pass
        return True, "Ключ Gemini працює."
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            return False, "Google каже, що ключ недійсний або не має доступу. Скопіюй його ще раз повністю."
        if e.code == 429:
            return True, "Ключ Gemini дійсний (ліміт зараз вичерпано)."
        return False, f"Google відповів помилкою {e.code}."
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        return False, "Немає зв'язку з Google: перевір інтернет, VPN чи брандмауер."
    except Exception as e:
        return False, f"Не вдалося перевірити Gemini: {str(e)[:60]}"


def check_ollama(model, timeout=3):
    """Чи запущена Ollama і чи є в неї потрібна модель."""
    req = urllib.request.Request("http://localhost:11434/api/tags", headers={"User-Agent": "VeritySetup/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            names = [m.get("name", "") for m in json.loads(r.read().decode("utf-8", "replace")).get("models", [])]
    except Exception:
        return False, "Ollama не запущена. Встанови її з ollama.com, запусти й повтори."
    want = model if ":" in model else model + ":latest"
    if want in names or model in names:
        return True, f"Ollama працює, модель {model} є."
    return False, f"Ollama працює, але моделі {model} немає. Виконай у терміналі: ollama pull {model}"


def normalize_dir(raw):
    """Папка установки завжди закінчується на Verity, не буває чужою непорожньою чи системною."""
    raw = (raw or "").strip().strip('"')
    p = Path(raw) if raw else None
    if not p or not p.is_absolute() or p.parent == p:
        raise ValueError("Вкажи повний шлях до папки, наприклад C:\\Users\\Ти\\AppData\\Local\\Programs\\Verity.")
    if p.name.lower() not in ("verity", "веріті"):
        p = p / "Verity"
    if p.exists() and p.is_file():
        raise ValueError("Це файл, а не папка.")
    win = os.environ.get("SystemRoot", "")
    if win and str(p).lower().startswith(win.lower()):
        raise ValueError("Це системна папка Windows. Обери іншу.")
    if p.exists() and any(p.iterdir()) and not (p / "Verity.exe").exists():
        raise ValueError("Ця папка не порожня, і Веріті в ній немає. Обери нову або порожню папку.")
    return p


def child_env():
    """Для запуску іншого onefile-exe з onefile-процесу: інакше дочірній exe може вчепитися
    за тимчасову папку батька, яка зникне після його виходу."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k == "_MEIPASS2":
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def schedule_dir_removal(d):
    """Видаляє папку ПІСЛЯ виходу деінсталятора (він лежить усередині неї)."""
    d = Path(d)
    if not uninstall_dir_is_safe(d):
        return
    if IS_WIN:
        env = dict(os.environ, VERITY_DEL=str(d))
        script = ("Start-Sleep 3; Remove-Item -LiteralPath $env:VERITY_DEL -Recurse -Force -ErrorAction SilentlyContinue; "
                  "Start-Sleep 4; Remove-Item -LiteralPath $env:VERITY_DEL -Recurse -Force -ErrorAction SilentlyContinue")
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-Command", script], env=env, creationflags=NO_WINDOW | 0x00000008, close_fds=True)
    else:
        shutil.rmtree(d, ignore_errors=True)


def find_payload():
    for p in (HERE / "payload" / "Verity.exe", Path("dist") / "Verity.exe", HERE / "Verity.exe"):
        if p.exists():
            return p
    return None


def run_ps(script, env_extra):
    if not IS_WIN:
        return
    env = dict(os.environ)
    env.update({k: str(v) for k, v in env_extra.items()})
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                   env=env, capture_output=True, timeout=40, creationflags=NO_WINDOW)


SHORTCUT_PS = (
    "$ws = New-Object -ComObject WScript.Shell; "
    "foreach ($p in @(@('Desktop',$env:V_DESK),@('Programs',$env:V_MENU),@('Startup',$env:V_AUTO))) { "
    "  if ($p[1] -eq '1') { "
    "    $dir = [Environment]::GetFolderPath($p[0]); "
    "    $l = $ws.CreateShortcut((Join-Path $dir ($env:V_NAME + '.lnk'))); "
    "    $l.TargetPath = $env:V_TARGET; $l.WorkingDirectory = $env:V_DIR; "
    "    $l.IconLocation = $env:V_TARGET; $l.Description = $env:V_NAME; $l.Save() } }"
)
REMOVE_SHORTCUT_PS = (
    "foreach ($n in @('Desktop','Programs','Startup')) { "
    "  $f = Join-Path ([Environment]::GetFolderPath($n)) ($env:V_NAME + '.lnk'); "
    "  if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }"
)


def stop_running():
    if IS_WIN:
        try:
            subprocess.run(["taskkill", "/F", "/IM", "Verity.exe"], capture_output=True, timeout=15,
                           creationflags=NO_WINDOW)
            time.sleep(0.6)
        except Exception:
            pass


def write_uninstall_entry(d):
    if not IS_WIN:
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Verity")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(d))
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(d / "Verity.exe"))
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{d / "Uninstall.exe"}" --uninstall')
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def do_install(o, cb, payload=None):
    """o: dir, desktop, menu, autostart, sound, weird, attention, control, key, gemini_key, provider, ollama_model. cb(процент, текст)."""
    d = normalize_dir(o["dir"])
    cb(5, "Створюю папку...")
    d.mkdir(parents=True, exist_ok=True)

    cb(15, "Зупиняю стару копію...")
    stop_running()

    cb(30, "Копіюю Веріті...")
    payload = payload or find_payload()
    if not payload or not Path(payload).exists():
        raise RuntimeError("Усередині установника немає Verity.exe. Збери установник через build.bat.")
    shutil.copy2(payload, d / "Verity.exe")

    cb(55, "Готую деінсталятор...")
    if FROZEN:
        shutil.copy2(sys.executable, d / "Uninstall.exe")

    cb(65, "Записую ключ і налаштування...")
    # ключі живуть в ~/.verity: переживають оновлення й перевстановлення; програма шукає їх саме там
    for fname, field in (("groq_key.txt", "key"), ("gemini_key.txt", "gemini_key")):
        if o.get(field):
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            (DATA_DIR / fname).write_text(o[field] + "\n", encoding="utf-8")
    st = load_json(SETTINGS_FILE, {})
    st["provider"] = o.get("provider") if o.get("provider") in AI_MODES else "auto"
    if o.get("ollama_model"):
        st["ollama_model"] = o["ollama_model"]
    st.update({"weird": bool(o["weird"]), "attention": bool(o["attention"]), "sound": bool(o["sound"]),
               "control": bool(o["control"]), "consent_asked": True, "intro_shown": True})
    st.setdefault("first_run", datetime.date.today().isoformat())
    save_json(SETTINGS_FILE, st)

    cb(80, "Створюю ярлики...")
    try:
        run_ps(SHORTCUT_PS, {"V_DESK": "1" if o["desktop"] else "0", "V_MENU": "1" if o["menu"] else "0",
                             "V_AUTO": "1" if o["autostart"] else "0", "V_NAME": APP_NAME,
                             "V_TARGET": d / "Verity.exe", "V_DIR": d})
    except Exception as e:
        log(f"shortcuts: {e}")

    cb(92, "Реєструю у Windows...")
    try:
        write_uninstall_entry(d)
    except Exception as e:
        log(f"registry: {e}")
    cb(100, "Готово.")


def uninstall_dir_is_safe(d):
    d = Path(d).resolve()
    home = Path.home().resolve()
    return ((d / "Verity.exe").exists() and d != home and d.parent != d
            and len(d.parts) >= 3 and d.name.lower() in ("verity", "веріті"))


def do_uninstall(d, remove_data):
    """Видаляє ярлики, запис у реєстрі, (за бажанням) дані. Папку прибере schedule_dir_removal()."""
    d = Path(d)
    if not uninstall_dir_is_safe(d):
        raise RuntimeError("Незвичний шлях установки: нічого не видаляю.")
    stop_running()
    try:
        run_ps(REMOVE_SHORTCUT_PS, {"V_NAME": APP_NAME})
    except Exception as e:
        log(f"rm shortcuts: {e}")
    if IS_WIN:
        try:
            import winreg
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_PATH)
        except Exception:
            pass
    if remove_data:
        shutil.rmtree(DATA_DIR, ignore_errors=True)
    return d


BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def youtube_id(url):
    m = re.search(r"(?:youtu\.be/|v=|/embed/|/shorts/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def edit_launch_url(url, embed=True):
    vid = youtube_id(url)
    if vid and embed:
        return f"https://www.youtube.com/embed/{vid}?autoplay=1&rel=0"
    return url


def open_edit(url):
    """Відкриває едіт у браузері на весь екран (Chrome/Edge), інакше у браузері за замовчуванням."""
    target = edit_launch_url(url, EDIT_EMBED)
    if IS_WIN:
        for b in BROWSERS:
            p = os.path.expandvars(b)
            if os.path.exists(p):
                subprocess.Popen([p, "--new-window", "--start-fullscreen",
                                  "--autoplay-policy=no-user-gesture-required", target],
                                 creationflags=0x00000008)
                return True
    return webbrowser.open(target)


# ============================================================
#  Інтерфейс
# ============================================================
def qss():
    return f"""
    QFrame#header {{ background:{YELLOW}; border:none; border-bottom:3px solid {BORDER};
        border-top-left-radius:13px; border-top-right-radius:13px; }}
    QLabel {{ color:{BORDER}; background:transparent; font-size:13px; }}
    QLabel#title {{ font-family:'{FONT_TITLE}'; font-size:20px; font-weight:bold; }}
    QLabel#sub {{ font-size:12px; }}
    QLabel#h {{ font-family:'{FONT_TITLE}'; font-size:17px; font-weight:bold; }}
    QLabel#hint {{ color:{MUTED}; font-size:11px; }}
    QLabel#ok {{ color:#1d6b2a; font-weight:bold; }}
    QLabel#bad {{ color:#a5321f; font-weight:bold; }}
    QLabel#bubble {{ background:{YELLOW}; border:2px solid {BORDER}; border-radius:14px;
        border-top-left-radius:3px; padding:8px 12px; font-size:13px; }}
    QFrame#card {{ background:{WHITE}; border:2px solid {BORDER}; border-radius:12px; }}
    QLineEdit {{ background:{WHITE}; color:{BORDER}; border:2px solid {BORDER}; border-radius:10px;
        padding:6px 10px; font-size:13px; selection-background-color:{YELLOW}; selection-color:{BORDER}; }}
    QPushButton {{ background:{BORDER}; color:{YELLOW}; border:2px solid {BORDER}; border-radius:15px;
        padding:6px 18px; font-size:13px; font-weight:bold; }}
    QPushButton:hover {{ background:#3a3320; }}
    QPushButton:disabled {{ background:#b9ae7a; color:#efe5b0; border-color:#8a7a2c; }}
    QPushButton#ghost {{ background:{YELLOW_LIGHT}; color:{BORDER}; }}
    QPushButton#ghost:hover {{ background:{YELLOW}; }}
    QPushButton#close {{ border-radius:15px; font-size:17px; padding:0 0 2px 0; }}
    QCheckBox, QRadioButton {{ color:{BORDER}; font-size:13px; font-weight:bold; spacing:8px; background:transparent; }}
    QCheckBox::indicator {{ width:16px; height:16px; border:2px solid {BORDER}; border-radius:5px; background:{WHITE}; }}
    QCheckBox::indicator:checked {{ background:{BORDER}; }}
    QCheckBox::indicator:disabled {{ background:#cfc48a; }}
    QRadioButton::indicator {{ width:12px; height:12px; border:2px solid {BORDER}; border-radius:9px; background:{WHITE}; }}
    QRadioButton::indicator:checked {{ background:{BORDER}; border:4px solid {YELLOW}; }}
    QProgressBar {{ background:{WHITE}; border:2px solid {BORDER}; border-radius:10px; min-height:20px;
        text-align:center; color:{BORDER}; font-weight:bold; }}
    QProgressBar::chunk {{ background:{YELLOW}; border-radius:7px; }}
    """


def resource(rel):
    p = HERE / rel
    return p if p.exists() else Path(__file__).resolve().parent.parent / rel


class FaceWidget(QWidget):
    FILES = {
        "happy": "Verity.webp", "happy_open": "VerityOpen.webp", "neutral": "VerityNeutral1.webp",
        "creepy": "VerityCreepy.webp", "creepier": "VerityCreepier.webp", "sad": "VeritySad1.webp",
        "displeased": "VerityDispleased.webp", "stare": "VerityDispleasedEyes.webp",
        "sleep": "VerityInactive1.webp",
    }

    def __init__(self, size=64):
        super().__init__()
        self.setFixedSize(size, size)
        self._pix = {}
        self._cur = "happy"

    def set_face(self, name):
        self._cur = name if name in self.FILES else "happy"
        self.update()

    def _get(self, name):
        if name not in self._pix:
            p = resource("emoji/" + self.FILES[name])
            self._pix[name] = QPixmap(str(p)) if p.exists() else QPixmap()
        return self._pix[name]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        pm = self._get(self._cur)
        if not pm.isNull():
            p.drawPixmap(r.toRect(), pm)
        else:
            p.setBrush(QColor(YELLOW))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(BORDER), 3))
        p.drawEllipse(r)


def lab(text, name=None, wrap=True):
    w = QLabel(text)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


def card(layout):
    f = QFrame()
    f.setObjectName("card")
    layout.setContentsMargins(14, 10, 14, 10)
    f.setLayout(layout)
    return f


class CheckRow(QWidget):
    def __init__(self, text, hint, checked=True, enabled=True):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.box = QCheckBox(text)
        self.box.setChecked(checked)
        self.box.setEnabled(enabled)
        v.addWidget(self.box)
        if hint:
            h = lab(hint, "hint")
            h.setContentsMargins(26, 0, 0, 0)
            v.addWidget(h)

    def checked(self):
        return self.box.isChecked()


class Frame(QWidget):
    """Безрамкове вікно в стилі чату Веріті: крем, чорна обводка, жорстка тінь."""
    SH = 7

    def __init__(self, w, h):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(w, h)
        self._drag = None
        self.header_h = 84

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(6, 6, self.width() - 12 - self.SH, self.height() - 12 - self.SH)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 80))
        p.drawRoundedRect(r.translated(self.SH, self.SH), 16, 16)
        p.setBrush(QColor(PANEL))
        p.setPen(QPen(QColor(BORDER), 3))
        p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 15, 15)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < self.header_h + 10:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() == Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def build_shell(self, title, sub):
        root = QVBoxLayout(self)
        root.setContentsMargins(9, 9, 9 + self.SH, 9 + self.SH)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(self.header_h)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(14, 8, 14, 8)
        hl.setSpacing(12)
        self.face = FaceWidget(64)
        hl.addWidget(self.face)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addStretch()
        self.title_lbl = lab(title, "title", False)
        self.sub_lbl = lab(sub, "sub", False)
        col.addWidget(self.title_lbl)
        col.addWidget(self.sub_lbl)
        col.addStretch()
        hl.addLayout(col, 1)
        close = QPushButton("×")
        close.setObjectName("close")
        close.setFixedSize(30, 30)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        hl.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        root.addWidget(header)
        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(20, 14, 20, 14)
        self.body_layout.setSpacing(10)
        root.addWidget(body, 1)
        self.setStyleSheet(qss())


# ------------------------------------------------------------
#  Майстер встановлення
# ------------------------------------------------------------
PAGE_TITLES = ["Привіт!", "Що встановити", "Дозволи", "Ключ ШІ", "Усе готово?", "Готово"]
PAGE_SUBS = ["Встановлення Веріті", "Крок 1 з 4", "Крок 2 з 4", "Крок 3 з 4", "Крок 4 з 4", "Він тут"]
PAGE_FACES = ["happy", "neutral", "stare", "happy_open", "neutral", "creepy"]


class SetupWindow(Frame):
    progress = Signal(int, str)
    install_done = Signal(bool, str)
    key_result = Signal(bool, str, str, bool)

    def __init__(self):
        super().__init__(660, 600)
        self.build_shell("Веріті", "Встановлення")
        self.stack = QStackedWidget()
        self.body_layout.addWidget(self.stack, 1)
        self._key_ok = None
        self._busy = False
        self._installing = False

        for builder in (self._p_welcome, self._p_components, self._p_perms, self._p_key,
                        self._p_summary, self._p_finish):
            self.stack.addWidget(builder())

        nav = QHBoxLayout()
        self.back_btn = QPushButton("Назад")
        self.back_btn.setObjectName("ghost")
        self.back_btn.clicked.connect(self._back)
        self.next_btn = QPushButton("Далі")
        self.next_btn.clicked.connect(self._next)
        for b in (self.back_btn, self.next_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        nav.addWidget(self.back_btn)
        nav.addStretch()
        nav.addWidget(self.next_btn)
        self.body_layout.addLayout(nav)

        self.progress.connect(self._on_progress)
        self.install_done.connect(self._on_install_done)
        self.key_result.connect(self._on_key_result)
        self.go(0)

    # ---------- сторінки ----------
    def _bubble(self, text):
        b = lab(text, "bubble")
        return b

    def _p_welcome(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addWidget(self._bubble("Привіт! Я Веріті, твій помічник. Давай оселимо мене на твоєму комп'ютері?"))
        v.addWidget(lab("Установка займе близько хвилини. Ми разом вирішимо:", "h"))
        lst = QVBoxLayout()
        for t in ("куди мене покласти і які ярлики зробити;", "що я можу робити на твоєму ПК;",
                  "як мені підключитись до ШІ (потрібен безкоштовний ключ Groq)."):
            lst.addWidget(lab("•  " + t))
        v.addWidget(card(lst))
        v.addWidget(lab("Права адміністратора не потрібні. Все ставиться лише у твій профіль, "
                        "а видалити мене можна в «Програми та засоби».", "hint"))
        v.addStretch()
        return w

    def _p_components(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(lab("Куди встановити", "h"))
        row = QHBoxLayout()
        self.dir_edit = QLineEdit(str(default_dir()))
        browse = QPushButton("Огляд…")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse)
        row.addWidget(self.dir_edit, 1)
        row.addWidget(browse)
        v.addLayout(row)
        v.addWidget(lab("Що додати", "h"))
        lay = QVBoxLayout()
        lay.setSpacing(6)
        self.c_desktop = CheckRow("Ярлик на робочому столі", "", True)
        self.c_menu = CheckRow("Ярлик у меню «Пуск»", "", True)
        self.c_auto = CheckRow("Запускати разом з Windows", "Я прокидатимусь щоразу, коли ти вмикаєш комп'ютер.", False)
        self.c_sound = CheckRow("Звуки", "Дзвіночок і музична скринька. Можна вимкнути пізніше в меню.", True)
        self.c_weird = CheckRow("Дивна поведінка", "Із часом я змінююся: фрази, обличчя, настрій. Це суть гри.", True)
        self.c_att = CheckRow("Нав'язлива поведінка", "Якщо ти мене ігноруєш: підходжу до вікна, лишаю записку в Блокноті.", True)
        for c in (self.c_desktop, self.c_menu, self.c_auto, self.c_sound, self.c_weird, self.c_att):
            lay.addWidget(c)
        v.addWidget(card(lay))
        v.addStretch()
        return w

    def _p_perms(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(self._bubble("Скажи, наскільки ти мені довіряєш?"))
        self.perm_group = QButtonGroup(self)
        self.r_full = QRadioButton("Помічник і капосник (рекомендовано)")
        self.r_chat = QRadioButton("Тільки спілкування")
        self.r_full.setChecked(True)
        self.perm_group.addButton(self.r_full)
        self.perm_group.addButton(self.r_chat)
        l1 = QVBoxLayout()
        l1.addWidget(self.r_full)
        d1 = lab("У доброму настрої допомагаю з усім: програми, сайти, папки, гучність, файли у твоїй папці "
                 "користувача, розбір помилок за скріншотом (з окремим підтвердженням). "
                 "У поганому настрої лише заважаю: темнію екран, трясу вікна, змінюю шпалери на кілька "
                 "секунд. Усе тимчасове й повертається назад. Попроси вибачення, і я заспокоюсь.", "hint")
        d1.setContentsMargins(26, 0, 0, 0)
        l1.addWidget(d1)
        v.addWidget(card(l1))
        l2 = QVBoxLayout()
        l2.addWidget(self.r_chat)
        d2 = lab("Я лише розмовляю у віконці. Нічого не відкриваю й не чіпаю.", "hint")
        d2.setContentsMargins(26, 0, 0, 0)
        l2.addWidget(d2)
        v.addWidget(card(l2))
        v.addWidget(lab("Чого я не роблю ніколи", "h"))
        v.addWidget(lab("Не чіпаю системні файли Windows, не вимикаю ПК, не закриваю програми, не запускаю довільні "
                        "команди, не встановлюю нічого. Змінити файли чи заблокувати ПК можу лише після твого «Так». "
                        "Зупинити мене: Ctrl+Alt+Shift+V, значок у треї або слово «стоп». Усі дії пишуться в журнал.", "hint"))
        v.addStretch()
        return w

    def _p_key(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(7)
        v.addWidget(self._bubble("Щоб думати, мені потрібен ШІ. Обери, який, і встав ключ. Це безкоштовно."))
        self.mode_box = QComboBox()
        for m in AI_MODES:
            self.mode_box.addItem(AI_LABELS[m], m)
        self.mode_box.currentIndexChanged.connect(self._key_changed)
        v.addWidget(self.mode_box)
        self.key_edit = self._key_row(v, "Ключ Groq", "gsk_...", KEYS_PAGE, "Отримати ключ Groq")
        self.gem_edit = self._key_row(v, "Ключ Gemini", "AQ. або AIza...", GEMINI_KEYS_PAGE, "Отримати ключ Google")
        row = QHBoxLayout()
        row.addWidget(lab("Модель Ollama", None, False))
        self.oll_edit = QLineEdit(AI_DEFAULTS["ollama"]["model"])
        self.oll_edit.textChanged.connect(self._key_changed)
        row.addWidget(self.oll_edit, 1)
        link = QPushButton("Про Ollama")
        link.setObjectName("ghost")
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(OLLAMA_PAGE)))
        row.addWidget(link)
        v.addLayout(row)
        row2 = QHBoxLayout()
        self.test_btn = QPushButton("Перевірити")
        self.test_btn.clicked.connect(self._test_key)
        self.key_status = lab("", None, False)
        self.key_status.setWordWrap(True)
        row2.addWidget(self.test_btn)
        row2.addWidget(self.key_status, 1)
        v.addLayout(row2)
        self.skip_key = CheckRow("Поки без ШІ", "Я відповідатиму заготовками. Додати можна пізніше: "
                                                "правий клік по мені, «ШІ».", False)
        v.addWidget(self.skip_key)
        v.addStretch()
        return w

    def _key_row(self, layout, title, placeholder, url, link_text):
        row = QHBoxLayout()
        row.addWidget(lab(title, None, False))
        edit = QLineEdit()
        edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.setPlaceholderText(placeholder)
        edit.textChanged.connect(self._key_changed)
        paste = QPushButton("Вставити")
        paste.setObjectName("ghost")
        paste.clicked.connect(lambda: edit.setText(clean_key(QApplication.clipboard().text())))
        link = QPushButton("?")
        link.setObjectName("ghost")
        link.setToolTip(link_text)
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        row.addWidget(edit, 1)
        row.addWidget(paste)
        row.addWidget(link)
        layout.addLayout(row)
        return edit

    def _p_summary(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.summary_bubble = self._bubble("Усе готово. Тиснути «Встановити»?")
        v.addWidget(self.summary_bubble)
        self.summary_lbl = lab("")
        self.summary_lbl.setMinimumHeight(130)
        self.summary_lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
        v.addWidget(card(self._wrap(self.summary_lbl)))
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        v.addWidget(self.bar)
        self.step_lbl = lab("", "hint")
        v.addWidget(self.step_lbl)
        v.addStretch()
        return w

    @staticmethod
    def _wrap(widget):
        l = QVBoxLayout()
        l.addWidget(widget)
        return l

    def _p_finish(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.finish_bubble = self._bubble("Дякую, що впустив мене.")
        v.addWidget(self.finish_bubble)
        self.finish_info = lab("")
        v.addWidget(self.finish_info)
        lay = QVBoxLayout()
        self.f_run = CheckRow("Запустити Веріті", "", True)
        lay.addWidget(self.f_run)
        self.f_edit = CheckRow("Показати едіт Веріті на весь екран",
                               "Завантажиться при першому запуску й зіграє до кінця. Достроково: утримуй Esc 3 секунди.", True)
        lay.addWidget(self.f_edit)

        v.addWidget(card(lay))
        v.addStretch()
        return w

    # ---------- навігація ----------
    def go(self, i):
        self.stack.setCurrentIndex(i)
        self.title_lbl.setText(PAGE_TITLES[i])
        self.sub_lbl.setText(PAGE_SUBS[i])
        self.face.set_face(PAGE_FACES[i])
        self.back_btn.setVisible(0 < i < 4)
        self.next_btn.setText({0: "Почати", 4: "Встановити", 5: "Готово"}.get(i, "Далі"))
        self.next_btn.setEnabled(True)
        if i == 4:
            self._fill_summary()

    def _back(self):
        i = self.stack.currentIndex()
        if i > 0 and not self._installing:
            self.go(i - 1)

    def _next(self):
        i = self.stack.currentIndex()
        if i == 1 and not self._validate_dir():
            return
        if i == 3:
            self._leave_key_page()
            return
        if i == 4:
            self._start_install()
            return
        if i == 5:
            self._finish()
            return
        self.go(i + 1)

    def _browse(self):
        p = QFileDialog.getExistingDirectory(self, "Куди встановити Веріті", self.dir_edit.text())
        if p:
            p = Path(p)
            self.dir_edit.setText(str(p if p.name.lower() in ("verity", "веріті") else p / "Verity"))

    def _validate_dir(self):
        try:
            p = normalize_dir(self.dir_edit.text())
        except ValueError as e:
            QMessageBox.warning(self, "Веріті", str(e))
            return False
        self.dir_edit.setText(str(p))
        return True

    # ---------- ШІ: ключі ----------
    def _ai_values(self):
        return {"mode": self.mode_box.currentData() or "auto", "groq": clean_key(self.key_edit.text()),
                "gemini": clean_key(self.gem_edit.text()), "ollama": self.oll_edit.text().strip()}

    def _key_changed(self, *_):
        self._key_ok = None
        self.key_status.setText("")
        self.key_status.setStyleSheet("")

    def _set_status(self, ok, text):
        self.key_status.setText(text)
        self.key_status.setStyleSheet(f"color:{'#1d6b2a' if ok else '#a5321f'}; font-weight:bold;")

    def _ai_problem(self, a):
        """Що не так із введеним, ще до звернення в мережу. None, якщо все гаразд."""
        if a["groq"] and not key_looks_ok(a["groq"]):
            return "Ключ Groq має починатися з gsk_."
        if a["gemini"] and not gemini_looks_ok(a["gemini"]):
            return "Ключ Gemini має починатися з AQ. або AIza."
        m = a["mode"]
        if m == "groq" and not a["groq"]:
            return "Для режиму Groq потрібен ключ Groq."
        if m == "gemini" and not a["gemini"]:
            return "Для режиму Gemini потрібен ключ Gemini."
        if m == "ollama" and not a["ollama"]:
            return "Вкажи назву моделі Ollama."
        if m == "auto" and not (a["groq"] or a["gemini"]):
            return "Встав хоча б один ключ (Groq чи Gemini) або обери режим Ollama."
        return None

    def _test_key(self, advance=False):
        a = self._ai_values()
        bad = self._ai_problem(a)
        if bad:
            self._set_status(False, bad)
            return
        self._busy = True
        self.test_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self._set_status(True, "Перевіряю...")

        def worker():
            parts, ok_all = [], True
            if a["groq"] and a["mode"] in ("auto", "groq"):
                ok, msg = check_key(a["groq"]); parts.append(("Groq: " + msg, ok)); ok_all &= ok
            if a["gemini"] and a["mode"] in ("auto", "gemini"):
                ok, msg = check_gemini(a["gemini"]); parts.append(("Gemini: " + msg, ok)); ok_all &= ok
            if a["mode"] == "ollama":
                ok, msg = check_ollama(a["ollama"]); parts.append(("Ollama: " + msg, ok)); ok_all &= ok
            elif a["mode"] == "auto" and a["ollama"]:
                ok, msg = check_ollama(a["ollama"])      # у режимі «авто» Ollama лише запасна: не блокує
                parts.append(("Ollama (запасна): " + msg, True))
            self.key_result.emit(ok_all, "\n".join(t for t, _ in parts), repr(sorted(a.items())), bool(advance))
        threading.Thread(target=worker, daemon=True).start()

    def _on_key_result(self, ok, msg, sig, advance):
        self._busy = False
        self.test_btn.setEnabled(True)
        self.next_btn.setEnabled(True)
        self._set_status(ok, msg)
        if ok:
            self._key_ok = sig
            if advance:
                self.go(4)
        elif advance:
            ans = QMessageBox.question(self, "Веріті", msg + "\n\nВсе одно продовжити з цими даними?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                       QMessageBox.StandardButton.No)
            if ans == QMessageBox.StandardButton.Yes:
                self._key_ok = sig
                self.go(4)

    def _leave_key_page(self):
        if self._busy:
            return
        if self.skip_key.checked():
            self.go(4)
            return
        a = self._ai_values()
        bad = self._ai_problem(a)
        if bad:
            QMessageBox.information(self, "Веріті", bad + "\nАбо познач «Поки без ШІ».")
            return
        if self._key_ok == repr(sorted(a.items())):
            self.go(4)
            return
        self._test_key(advance=True)

    # ---------- підсумок і встановлення ----------
    def options(self):
        skip = self.skip_key.checked()
        a = self._ai_values()
        key = "" if skip else a["groq"]
        return {
            "dir": self.dir_edit.text().strip().strip('"'),
            "desktop": self.c_desktop.checked(), "menu": self.c_menu.checked(), "autostart": self.c_auto.checked(),
            "sound": self.c_sound.checked(), "weird": self.c_weird.checked(), "attention": self.c_att.checked(),
            "control": self.r_full.isChecked(), "key": key,
            "gemini_key": "" if skip else a["gemini"], "provider": a["mode"], "ollama_model": a["ollama"],
        }

    def _fill_summary(self):
        o = self.options()
        yn = lambda b: "так" if b else "ні"
        lines = [
            f"<b>Папка:</b> {o['dir']}",
            f"<b>Ярлики:</b> стіл — {yn(o['desktop'])}, «Пуск» — {yn(o['menu'])}, автозапуск — {yn(o['autostart'])}",
            f"<b>Поведінка:</b> звуки — {yn(o['sound'])}, дивна — {yn(o['weird'])}, нав'язлива — {yn(o['attention'])}",
            f"<b>Дозволи:</b> {'помічник і капосник' if o['control'] else 'тільки спілкування'}",
            f"<b>ШІ:</b> {AI_LABELS.get(o['provider'], o['provider'])}; ключ Groq — {yn(o['key'])}, ключ Gemini — "
            f"{yn(o['gemini_key'])}",
        ]
        self.summary_lbl.setText("<br>".join(lines))
        self.summary_lbl.setTextFormat(Qt.TextFormat.RichText)

    def _start_install(self):
        self._installing = True
        self.next_btn.setEnabled(False)
        self.back_btn.setVisible(False)
        self.face.set_face("sleep")
        o = self.options()

        def worker():
            try:
                do_install(o, lambda p, t: self.progress.emit(p, t))
                self.install_done.emit(True, "")
            except Exception as e:
                log(f"install failed: {e!r}")
                self.install_done.emit(False, str(e))
        threading.Thread(target=worker, daemon=True).start()

    def _on_progress(self, pct, text):
        self.bar.setValue(pct)
        self.step_lbl.setText(text)

    def _on_install_done(self, ok, err):
        self._installing = False
        if not ok:
            self.face.set_face("sad")
            self.summary_bubble.setText("Ой. Щось пішло не так.")
            self.step_lbl.setText(err or "Невідома помилка. Подробиці в ~/.verity/setup.log")
            self.step_lbl.setObjectName("")
            self.step_lbl.setStyleSheet("color:#a5321f; font-weight:bold;")
            self.next_btn.setText("Спробувати ще")
            self.next_btn.setEnabled(True)
            self.back_btn.setVisible(True)
            return
        o = self.options()
        self.finish_info.setText(
            f"Веріті встановлено в {normalize_dir(o['dir'])}.\n" +
            ("Ключі збережено в ~/.verity." if (o["key"] or o["gemini_key"]) else
             "Ключів немає: додай їх пізніше (правий клік по мені, «ШІ»)."))
        self.go(5)

    def _finish(self):
        o = self.options()
        d = normalize_dir(o["dir"])
        try:
            st = load_json(SETTINGS_FILE, {})
            st["edit_pending"] = bool(self.f_edit.checked())
            save_json(SETTINGS_FILE, st)
            if self.f_run.checked() and IS_WIN and (d / "Verity.exe").exists():
                subprocess.Popen([str(d / "Verity.exe")], cwd=str(d), env=child_env(),
                                 creationflags=0x00000008 | 0x00000200, close_fds=True)
        except Exception as e:
            log(f"finish: {e!r}")
        self.close()


# ------------------------------------------------------------
#  Деінсталятор
# ------------------------------------------------------------
class UninstallWindow(Frame):
    def __init__(self):
        super().__init__(560, 360)
        self.build_shell("Ти вже йдеш?", "Видалення Веріті")
        self.face.set_face("sad")
        self.dir = existing_install_dir() or Path(sys.executable).resolve().parent
        self._pending = None
        self.body_layout.addWidget(lab("Не залишай мене...", "bubble"))
        self.info = lab("Я видалю програму, ярлики й автозапуск.")
        self.body_layout.addWidget(self.info)
        self.data_chk = CheckRow("Видалити також мої дані", "Історія чату, налаштування, «вік» Веріті і ключ Groq.", False)
        self.body_layout.addWidget(self.data_chk)
        self.body_layout.addStretch()
        row = QHBoxLayout()
        self.keep = QPushButton("Залишити")
        self.keep.setObjectName("ghost")
        self.keep.clicked.connect(self.close)
        self.go_btn = QPushButton("Видалити")
        self.go_btn.clicked.connect(self._do)
        row.addWidget(self.keep)
        row.addStretch()
        row.addWidget(self.go_btn)
        self.body_layout.addLayout(row)

    def _do(self):
        try:
            self._pending = do_uninstall(self.dir, self.data_chk.checked())
        except Exception as e:
            self.face.set_face("displeased")
            self.info.setText(f"Не вдалося: {e}")
            return
        self.face.set_face("creepy")
        self.title_lbl.setText("Видалено")
        self.info.setText("Готово. Але я пам'ятаю тебе.")
        self.data_chk.setVisible(False)
        self.go_btn.setVisible(False)
        self.keep.setText("Закрити")

    def closeEvent(self, e):
        if self._pending is not None:
            try:
                schedule_dir_removal(self._pending)
            except Exception as ex:
                log(f"rm dir: {ex!r}")
            self._pending = None
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont(FONT_UI, 10))
    ico = resource("emoji/Verity.webp")
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    uninstall = "--uninstall" in sys.argv or (FROZEN and Path(sys.executable).stem.lower() == "uninstall")
    w = UninstallWindow() if uninstall else SetupWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
