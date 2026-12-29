"""Кулька-Веріті: поведінка, стадії, ШІ, інструменти."""
import re
import math
import time
import random
import datetime
import os
import threading
import webbrowser
from urllib.parse import quote_plus
from .config import OLLAMA_MODEL, ANTI_REFUSAL, CREEPY_FAMILY, DATA_DIR, EMOJI_DIR, EMOTIONS, FONT_UI, GAZE_MAX, GROQ_MODEL, HISTORY_FILE, IS_WIN, LLM_EMOTIONS, REFUSAL_FALLBACK, REST_EMOTION, SETTINGS_FILE, SPRITE_FILES, STAGE_AT, STAGE_NAMES, STATUS_LINES, THEMES, _read_key, build_system_prompt, extract_key, friendly_ai_error, looks_like_refusal, strip_think
from .lines import DRAG_REACT, FALLBACK, GOODBYE_LINES, JEALOUS_RE, MONTHS, NOTE_TEXTS, SCARE_PHRASES, STAGE_UP_LINES, TAG_RE, TOOL_HINT, WEEKDAYS
from .winutil import load_json, open_app, save_json, sys_idle_seconds


from PySide6.QtWidgets import QApplication, QWidget, QLineEdit, QMenu, QInputDialog
from PySide6.QtCore import Qt, QPoint, QTimer, QRectF, QRect, QPointF, Signal
from PySide6.QtGui import QPainter, QBrush, QColor, QPen, QPainterPath, QAction, QFont, QFontMetrics, QPixmap, QCursor, QRadialGradient

try:
    from groq import Groq
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

from .tools import ToolRunner
from .agent import Agent
from .memory import Memory
from .settings_ui import PTT_KEYS, SettingsDialog
from .providers import MODES, MODE_LABELS, PRETTY, THINK_LEVELS, THINK_LABELS, build_chain, ollama_models

MAX_PROMPT_CHARS = 1500


def _num(value, default):
    try:
        x = float(value)
        return x if x == x and abs(x) < 1e12 else default   # відсікає NaN і абсурдні значення
    except (TypeError, ValueError):
        return default


def _valid_chat_item(c):
    return (isinstance(c, dict) and isinstance(c.get("sender"), str) and isinstance(c.get("text"), str)
            and "user" in c)


# ============================================================
#  Кулька-Веріті
# ============================================================
class VerityOrb(QWidget):
    reply_ready = Signal(str)
    error_ready = Signal(str)
    song_ready = Signal(str, float)
    agent_step = Signal(str)
    diag_ready = Signal(str)
    _voice_note = Signal(str)

    @property
    def busy(self):
        return getattr(self, "_busy", False)

    @busy.setter
    def busy(self, value):
        self._busy = bool(value)
        try:
            self.chat_win.set_busy(self._busy)          # кнопка відправки стає «Стоп»
        except Exception:
            pass

    W = 300
    BALL = 120
    PAD_TOP = 16
    FOOT = 26
    TAIL = 14
    BUB_X = 8
    BUB_W = 276
    TEXT_W = 248

    def __init__(self, chat_win):
        super().__init__()
        self.chat_win = chat_win
        self.settings = load_json(SETTINGS_FILE, {})

        # --- налаштування та "вік" ---
        self.muted = bool(self.settings.get("muted", False))
        self.topmost = bool(self.settings.get("topmost", True))
        self._peeking = False
        self._home = None
        self.tray = None
        self.tray_icons = None
        self.control_enabled = bool(self.settings.get("control", False))
        self.control_paused_until = 0.0
        self.mood = "calm"
        self._panic_last = 0.0
        self.life_minutes = _num(self.settings.get("life_minutes"), 0.0)
        self.messages = int(_num(self.settings.get("messages"), 0))
        so = self.settings.get("stage_override", None)
        self.stage_override = so if isinstance(so, int) and not isinstance(so, bool) and 0 <= so <= 4 else None
        self.first_run = self.settings.get("first_run") or datetime.date.today().isoformat()
        self.start_time = time.time()
        self._touch()
        self.stage = 0
        self.theme = THEMES[0]
        self.stage = self._compute_stage()
        self.theme = THEMES[self.stage]

        # --- вікно ---
        self.base_h = self.PAD_TOP + self.BALL + self.FOOT
        self._bubble_h = 0
        self._apply_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.W, self.base_h)
        self._place_initial()

        # --- стан взаємодії ---
        self.drag_position = QPoint()
        self.is_dragging = False
        self._dragging = False
        self._sleeping = False

        # --- анімація ---
        self._phase = 0.0
        self._float_offset = 0.0
        self._gx = 0.0
        self._gy = 0.0
        self._sx = 0
        self._sy = 0
        self._shake_ticks = 0
        self._text_glitch = 0

        # --- емоція / кадр (рівно ОДИН спрайт у кожний момент) ---
        self.emo = REST_EMOTION[self.stage]
        self.mouth = False
        self._override = None
        self._override_token = 0
        self._shown_key = None
        self._preview_token = 0
        self._load_sprites()

        # --- текст / сценарій друку ---
        self.displayed_text = ""
        self._script = []
        self._cur = None
        self._script_log = None

        # --- ШІ (за бажанням) ---
        self.ai_client = None
        self._init_ai()
        self.busy = False
        self.history = []
        self._hinted_key = False
        self._chats_file = DATA_DIR / "chats.json"
        self.chats, self._cur_id = self._load_chats()
        self.chat_log = self._cur_chat()["log"]
        self._rebuild_history()
        self.reply_ready.connect(self._show_reply)
        self.chat_win.ai_clicked.connect(self.show_ai_menu)
        self.chat_win.chats_clicked.connect(self.show_chats_menu)
        self.chat_win.settings_clicked.connect(self.open_settings)
        self.chat_win.retry_clicked.connect(self.retry_last)
        self.chat_win.stop_clicked.connect(self.stop_request)
        self.chat_win.image_pasted.connect(self._on_image_pasted)
        self._req = 0
        self.error_ready.connect(self._show_error)
        self.agent_step.connect(self._on_agent_step)
        self.diag_ready.connect(lambda t: self.post("Веріті", t))
        self._voice_note.connect(lambda t: self.post("Веріті", t))

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self.bubble_font = QFont(FONT_UI, 10)

        # --- таймери ---
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)
        self.anim_timer.start(33)

        self.type_timer = QTimer(self)
        self.type_timer.timeout.connect(self._script_tick)

        self.hide_bubble_timer = QTimer(self)
        self.hide_bubble_timer.setSingleShot(True)
        self.hide_bubble_timer.timeout.connect(self._hide_bubble)

        self.blink_timer = QTimer(self)
        self.blink_timer.setSingleShot(True)
        self.blink_timer.timeout.connect(self._blink)

        self.life_timer = QTimer(self)
        self.life_timer.timeout.connect(self._life_tick)
        self.life_timer.start(60_000)

        # --- керування, пам'ять, агент, голос ---
        self.runner = ToolRunner(self, open_app, sys_idle_seconds, NOTE_TEXTS)
        self.memory = Memory(DATA_DIR / "memory" / "notes.json")
        self._err_note_at = 0.0
        self.agent = Agent(self, self.runner)
        self.voice = None                       # VoiceService створюється при першому вмиканні голосу
        self.voice_on = bool(self.settings.get("voice", True))
        from .commands import CommandEngine
        from .hotkeys import Hotkeys
        self.commands = CommandEngine(self)
        self.hotkeys = Hotkeys(self)
        self.hotkey_timer = QTimer(self)
        self.hotkey_timer.timeout.connect(self._hotkey_poll)
        self.hotkey_timer.start(150)
        self._ptt_down = False
        self._heard_until = 0.0
        self.ptt_timer = QTimer(self)
        self.ptt_timer.timeout.connect(self._ptt_poll)
        self.ptt_timer.start(40)

        self._apply_stage_visuals()
        self._refresh_frame()
        self._schedule_blink()
        self._restore_chat()
        if self.voice_on and not os.environ.get("VERITY_SANDBOX"):
            QTimer.singleShot(2500, lambda: self.set_voice(True, quiet=True))
        self._save_settings()

    # ============================================================
    #  Вікно / позиція
    # ============================================================
    def _apply_flags(self):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.topmost:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _place_initial(self):
        screen = QApplication.primaryScreen().availableGeometry()
        x = int(self.settings.get("x", screen.right() - self.W - 40))
        bottom = int(self.settings.get("bottom", screen.bottom() - 40))
        x = max(screen.left(), min(x, screen.right() - self.W))
        bottom = max(screen.top() + self.base_h, min(bottom, screen.bottom()))
        self.move(x, bottom - self.height())

    def _save_settings(self):
        self.settings.update({
            "muted": self.muted,
            "topmost": self.topmost,
            "control": self.control_enabled,
            "voice": self.voice_on,
            "life_minutes": round(self.life_minutes, 2),
            "messages": self.messages,
            "stage_override": self.stage_override,
            "first_run": self.first_run,
            "x": self._home[0] if (self._peeking and self._home) else self.x(),
            "bottom": self._home[1] if (self._peeking and self._home) else self.y() + self.height(),
        })
        save_json(SETTINGS_FILE, self.settings)

    def _ball_rect_global(self):
        return QRect(self.x() + (self.W - self.BALL) // 2,
                     self.y() + self.height() - self.FOOT - self.BALL,
                     self.BALL, self.BALL)

    def _ball_center_global(self):
        r = self._ball_rect_global()
        return QPoint(r.x() + r.width() // 2, r.y() + r.height() // 2)

    def _reposition_chat(self):
        if self.chat_win.isVisible():
            r = self._ball_rect_global()
            self.chat_win.position_near(r.x(), r.y(), r.width(), r.height())

    def moveEvent(self, e):
        super().moveEvent(e)
        self._reposition_chat()

    def _area(self, bh):
        return (bh + self.TAIL + 4) if bh else 0

    def _set_bubble_height(self, bh):
        self._bubble_h = bh
        new_h = self.base_h + self._area(bh)
        old_h = self.height()
        if new_h != old_h:
            x, y = self.x(), self.y()
            self.setFixedSize(self.W, new_h)
            self.move(x, y - (new_h - old_h))

    # ============================================================
    #  Стадії / "вік"
    # ============================================================
    def _score(self):
        return self.life_minutes + self.messages * 1.5

    @property
    def profile(self):
        from .profile import get
        return get(self.settings)

    def apply_profile(self):
        """Після зміни профілю: заголовок чату, обмеження стадії, оновлення вигляду."""
        name = self.profile["name"]
        try:
            self.chat_win.title.setText(name)
            self.chat_win._title_text = name
        except Exception:
            pass
        new = self._compute_stage()
        if new != self.stage:
            self.stage = new
            self._apply_stage_visuals()

    def _compute_stage(self):
        from .profile import stage_cap
        cap = stage_cap(self.profile["preset"])
        if cap is not None:
            return cap
        if self.stage_override is not None:
            return max(0, min(4, int(self.stage_override)))
        st = 0
        s = self._score()
        for i, th in enumerate(STAGE_AT):
            if s >= th:
                st = i
        return st

    def _apply_stage_visuals(self):
        self.theme = THEMES[self.stage]
        self.chat_win.apply_theme(self.theme)
        self.chat_win.set_status(random.choice(STATUS_LINES[self.stage]))
        self.update()

    def rest_emotion(self):
        if self.mood == "angry":
            return "stare" if self.stage >= 4 else "displeased"
        return REST_EMOTION[self.stage]

    def recompute_stage(self, announce=False):
        new = self._compute_stage()
        if new == self.stage:
            return
        old = self.stage
        self.stage = new
        self._apply_stage_visuals()
        if not self.type_timer.isActive() and not self._sleeping:
            self.set_emotion(self.rest_emotion(), animate=False)
        if announce and new > old and new in STAGE_UP_LINES and not self.muted:
            self.flash_frame("void", 150)
            text, emo = STAGE_UP_LINES[new]
            QTimer.singleShot(350, lambda: self.speak(text, emo, log=True))

    def set_stage_override(self, value):
        self.stage_override = value
        self.recompute_stage(announce=False)
        self._save_settings()

    def _life_tick(self):
        h = datetime.datetime.now().hour
        self.life_minutes += 2 if 0 <= h < 5 else 1
        self.recompute_stage(announce=True)
        self.chat_win.set_status(random.choice(STATUS_LINES[self.stage]))
        self._save_settings()

    # ============================================================
    #  Очі: знімок екрана → модель, що бачить зображення
    # ============================================================





    # ============================================================
    #  Спрайти та емоції
    # ============================================================
    def _load_sprites(self):
        self.sprites = {}
        self.sprite_cache = {}
        screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        px = int(self.BALL * dpr)
        for key, fname in SPRITE_FILES.items():
            path = EMOJI_DIR / fname
            if not path.exists():
                continue
            pix = QPixmap(str(path))
            if pix.isNull():
                continue
            self.sprites[key] = pix
            sm = pix.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
            sm.setDevicePixelRatio(dpr)
            self.sprite_cache[key] = sm
        if not self.sprites:
            print(f"[Verity] Спрайти не знайдено в {EMOJI_DIR}. Поклади папку emoji/ поруч зі скриптом.")

    def _frame_key(self):
        if self._override:
            return self._override
        closed, opened = EMOTIONS.get(self.emo, EMOTIONS["happy"])
        return opened if (self.mouth and opened) else closed

    def _refresh_frame(self):
        key = self._frame_key()
        if key != self._shown_key:
            self._shown_key = key
            self.chat_win.set_face(self.sprites.get(key))
            self.update()

    def set_emotion(self, name, animate=True):
        """Миттєво підміняє обличчя на потрібне. Жодних накладань."""
        if name not in EMOTIONS:
            name = "neutral"
        prev = self.emo
        self.emo = name
        # "оскал" спочатку з'являється на мить (кадр CreepyInitially), потім справжнє обличчя
        if animate and name in ("creepy", "creepier") and prev not in CREEPY_FAMILY:
            self.flash_frame("creepy_initially", 230)
        self._refresh_frame()

    def flash_frame(self, key, ms):
        self._override_token += 1
        tok = self._override_token
        self._override = key
        self._refresh_frame()
        QTimer.singleShot(ms, lambda: self._clear_override(tok))

    def hold_frame(self, key):
        self._override_token += 1
        self._override = key
        self._refresh_frame()

    def release_frame(self):
        self._override_token += 1
        self._override = None
        self._refresh_frame()

    def _clear_override(self, token):
        if token == self._override_token:
            self._override = None
            self._refresh_frame()

    # ---- прев'ю емоцій (меню та /faces) ----




    # ============================================================
    #  Анімація
    # ============================================================
    def _tick(self):
        self._phase += 0.045
        self._float_offset = 5.0 * math.sin(self._phase)

        # погляд: обличчя трохи "дивиться" на курсор
        c = self._ball_center_global()
        cur = QCursor.pos()
        dx, dy = cur.x() - c.x(), cur.y() - c.y()
        d = math.hypot(dx, dy) or 1.0
        reach = min(1.0, d / 350.0)
        mx = GAZE_MAX[self.stage] if not self._sleeping else 0
        tx, ty = dx / d * mx * reach, dy / d * mx * reach
        self._gx += (tx - self._gx) * 0.12
        self._gy += (ty - self._gy) * 0.12

        # тремтіння
        if self._shake_ticks > 0:
            self._shake_ticks -= 1
            self._sx = random.randint(-4, 4)
            self._sy = random.randint(-3, 3)
        else:
            self._sx = self._sy = 0

        # глітч тексту
        if self._text_glitch > 0:
            self._text_glitch -= 1
        elif self.stage >= 3 and self.type_timer.isActive() and random.random() < 0.03:
            self._text_glitch = 3

        self.update()

    def _schedule_blink(self):
        self.blink_timer.start(random.randint(3000, 7500))

    def _blink(self):
        # зі стадії 3 він більше не кліпає
        if (self.emo == "happy" and not self._override and not self._sleeping
                and self.stage < 3 and not self.mouth):
            self.flash_frame("sleep1", 110)
        self._schedule_blink()

    # ============================================================
    #  Мовлення: сценарії друку
    # ============================================================
    def _measure(self, text):
        fm = QFontMetrics(self.bubble_font)
        rect = fm.boundingRect(0, 0, self.TEXT_W, 5000, Qt.TextFlag.TextWordWrap, text)
        return rect.height()

    def say(self, text, emo=None):
        steps = [("emo", emo or self.rest_emotion())]
        if text:
            steps.append(("type", text))
        self.say_script(steps)

    def say_script(self, steps, log_text=None):
        """steps: ("emo",name) ("type",text) ("pause",ms) ("erase",) ("frame",key,ms)"""
        self._preview_token += 1
        self.hide_bubble_timer.stop()
        self.displayed_text = ""
        self._cur = None
        self._script = list(steps)
        self._script_log = log_text
        self._sleeping = False
        # чат відкритий: текст уже в чаті, тож дубль у бульбашці над кулькою не показуємо
        # (вона й так наполовину ховається за вікном чату). Репліка, якої ще немає в чаті, потрапить туди.
        self._silent = bool(self.chat_win.isVisible())
        typed = [s[1] for s in steps if s[0] == "type" and s[1]]
        self._last_typed = " ".join(typed)
        if self._silent:
            if typed and not log_text:
                self._script_log = " ".join(typed)

        heights = [self._measure(s[1]) for s in steps if s[0] == "type" and s[1]] if not self._silent else []
        if heights:
            self._set_bubble_height(min(260, max(40, max(heights) + 24)))
            self.type_timer.start(28)
        else:
            self._set_bubble_height(0)
            self.type_timer.start(28)
        self.release_frame()

    def _script_tick(self):
        while True:
            if self._cur is None:
                if not self._script:
                    self._finish_script()
                    return
                step = self._script.pop(0)
                kind = step[0]
                if kind == "emo":
                    self.set_emotion(step[1])
                    continue
                if kind == "frame":
                    self.flash_frame(step[1], step[2])
                    continue
                if kind == "type":
                    if getattr(self, "_silent", False):
                        continue                      # без бульбашки: лише емоції й паузи
                    self._cur = {"k": "type", "text": step[1], "i": 0}
                elif kind == "pause":
                    self._cur = {"k": "pause", "t": max(1, int(step[1] / 28))}
                elif kind == "erase":
                    self._cur = {"k": "erase"}
                else:
                    continue

            c = self._cur
            if c["k"] == "type":
                if c["i"] < len(c["text"]):
                    ch = c["text"][c["i"]]
                    self.displayed_text += ch
                    c["i"] += 1
                    self.mouth = (c["i"] // 3) % 2 == 0 and ch != " "
                    self._refresh_frame()
                    return
                self.mouth = False
                self._refresh_frame()
                self._cur = None
                continue
            if c["k"] == "pause":
                if c["t"] > 0:
                    c["t"] -= 1
                    return
                self._cur = None
                continue
            if c["k"] == "erase":
                if self.displayed_text:
                    self.displayed_text = self.displayed_text[:-2]
                    self.mouth = not self.mouth
                    self._refresh_frame()
                    return
                self.mouth = False
                self._refresh_frame()
                self._cur = None
                continue

    def _finish_script(self):
        self.type_timer.stop()
        self.mouth = False
        self._refresh_frame()
        if self._script_log:
            txt, self._script_log = self._script_log, None
            if not self._recently_posted(txt):         # відповідь моделі вже в чаті: не дублюємо
                self.post("Веріті", txt)
        if self.displayed_text:
            self.hide_bubble_timer.start(max(5000, len(self.displayed_text) * 75))
        else:
            self._hide_bubble()

    def _hide_bubble(self):
        self.displayed_text = ""
        self._set_bubble_height(0)
        if not self._sleeping and not self._override:
            self.set_emotion(self.rest_emotion(), animate=False)
        self.update()

    def speak(self, text, emo=None, log=None):
        """Репліка 'від себе'. На високих стадіях він лишає сліди в історії чату."""
        self.say(text, emo)
        if log is None:
            log = self.chat_win.isVisible() or self.stage >= 3
        if log:
            self.post("Веріті", text)

    # ============================================================
    #  Історія чату
    # ============================================================
    def _restore_chat(self):
        for item in self.chat_log:
            self.chat_win.append_message(item["sender"], item["text"], item["user"], item.get("time"))

    def _recently_posted(self, text, seconds=30):
        t = str(text).strip()
        now = time.time()
        return any(not c.get("user") and c.get("text", "").strip() == t and now - c.get("ts", 0) < seconds
                   for c in self.chat_log[-6:])

    def post(self, sender, text, is_user=False):
        stamp = datetime.datetime.now().strftime("%H:%M")
        self.chat_win.append_message(sender, text, is_user, stamp)
        self.chat_log.append({"sender": sender, "text": text, "user": is_user, "time": stamp, "ts": time.time()})
        if len(self.chat_log) > 200:
            del self.chat_log[:-200]
        if not is_user and self.voice is not None:
            self.voice.on_bot_post(text)
        cur = self._cur_chat()
        if is_user and cur.get("title", "").startswith("Новий чат") and not str(text).startswith("/"):
            cur["title"] = str(text).strip().replace("\n", " ")[:28]
        self._save_chats()

    def clear_history(self):
        self.history.clear()
        self.chat_log.clear()
        self._save_chats()
        self.chat_win.clear_messages()
        self.say("Пам'ять стерто... чи ні?", "creepier")

    # ---------- кілька чатів ----------
    def _load_chats(self):
        data = load_json(self._chats_file, {})
        chats = []
        for c in (data.get("chats") if isinstance(data, dict) else None) or []:
            if isinstance(c, dict) and isinstance(c.get("id"), str):
                log = [x for x in (c.get("log") or []) if _valid_chat_item(x)][-200:]
                chats.append({"id": c["id"], "title": str(c.get("title") or "Чат")[:40], "log": log})
        if not chats:           # перший запуск після оновлення: старий єдиний чат стає першим
            old = [c for c in load_json(HISTORY_FILE, []) if _valid_chat_item(c)][-200:]
            chats = [{"id": "c1", "title": "Головний чат", "log": old}]
        cur = data.get("current") if isinstance(data, dict) else None
        if cur not in [c["id"] for c in chats]:
            cur = chats[0]["id"]
        return chats, cur

    def _cur_chat(self):
        for c in self.chats:
            if c["id"] == self._cur_id:
                return c
        return self.chats[0]

    def _save_chats(self):
        save_json(self._chats_file, {"current": self._cur_id, "chats": self.chats[-30:]})

    def _rebuild_history(self):
        """Контекст для моделі з журналу поточного чату (останні повідомлення)."""
        self.history = []
        for c in self.chat_log[-14:]:
            t = str(c.get("text", ""))
            if t.startswith(("/", "[скриншот")):
                continue
            self.history.append({"role": "user" if c.get("user") else "assistant", "content": t})
        while self.history and self.history[0]["role"] != "user":
            self.history.pop(0)

    def _leave_chat(self):
        self._req += 1
        try:
            self.agent.cancel()
        except Exception:
            pass
        self.busy = False
        self.chat_win.hide_typing()
        self.chat_win.set_quick(None)

    def switch_chat(self, cid):
        if cid == self._cur_id or cid not in [c["id"] for c in self.chats]:
            return
        self._leave_chat()
        self._cur_id = cid
        self.chat_log = self._cur_chat()["log"]
        self._rebuild_history()
        self.chat_win.clear_messages()
        self._restore_chat()
        self._save_chats()
        self.chat_win.set_status(self._cur_chat()["title"])

    def new_chat(self):
        self._leave_chat()
        n = 1 + max([int(c["id"][1:]) for c in self.chats if c["id"][1:].isdigit()] or [0])
        self.chats.append({"id": f"c{n}", "title": "Новий чат", "log": []})
        if len(self.chats) > 30:
            self.chats.pop(0)
        self._cur_id = f"c{n}"
        self.chat_log = self._cur_chat()["log"]
        self.history = []
        self.chat_win.clear_messages()
        self._save_chats()
        self.post("Веріті", "Новий чат. Старі лишилися в меню ☰.")

    def delete_chat(self, cid=None):
        cid = cid or self._cur_id
        self.chats = [c for c in self.chats if c["id"] != cid]
        if not self.chats:
            self.chats = [{"id": "c1", "title": "Головний чат", "log": []}]
        if cid == self._cur_id:
            self._leave_chat()
            self._cur_id = self.chats[-1]["id"]
            self.chat_log = self._cur_chat()["log"]
            self._rebuild_history()
            self.chat_win.clear_messages()
            self._restore_chat()
        self._save_chats()

    def show_chats_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_qss())
        menu.addAction("＋ Новий чат").triggered.connect(self.new_chat)
        menu.addSeparator()
        for c in reversed(self.chats[-12:]):
            a = QAction(("✓ " if c["id"] == self._cur_id else "    ") + (c["title"] or "Чат"), self)
            a.triggered.connect(lambda _=False, i=c["id"]: self.switch_chat(i))
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction("📎 Завантажити фото…").triggered.connect(self.chat_win.pick_image)
        menu.addAction("↻ Відповісти ще раз").triggered.connect(self.retry_last)
        menu.addAction("Скопіювати весь чат").triggered.connect(
            lambda: QApplication.clipboard().setText("\n".join(
                f"{'Ти' if c.get('user') else 'Веріті'}: {c.get('text', '')}" for c in self.chat_log)))
        menu.addAction("Очистити цей чат").triggered.connect(self.clear_history)
        menu.addAction("Видалити цей чат").triggered.connect(lambda: self.delete_chat())
        b = self.chat_win.chats_btn
        menu.exec(b.mapToGlobal(b.rect().bottomLeft()))

    # ============================================================
    #  Дивна поведінка
    # ============================================================




    # --- візуальні ---





    # --- репліки ---





    # --- сон ---




    # --- реакція на курсор ---



    def on_chat_closed(self):
        self._touch()

    # ============================================================
    #  Взаємодія
    # ============================================================
    def _touch(self):
        self.last_interaction = time.time()
















    # ============================================================
    #  Звук і пісня
    # ============================================================

    # ---------- музика з інтернету ----------










    # ============================================================
    #  Ревнощі
    # ============================================================

    # ============================================================
    #  Керування ПК, настрій, аварійна зупинка
    # ============================================================
    def control_ok(self):
        return self.control_enabled and time.time() >= self.control_paused_until

    def _on_agent_step(self, text):
        self.chat_win.set_status(text)

    def _tools_on(self):
        return self.control_ok() and self.mood == "calm"

    def set_control(self, value):
        self.control_enabled = bool(value)
        self.control_paused_until = 0.0
        if not value:
            self.runner.undo_all()
            if self.mood == "angry":
                self.mood = "calm"
        self._save_settings()
        self.say("Тепер я лише розмовляю." if not value else "Тепер я можу допомагати по-справжньому.",
                 "neutral" if not value else "happy")



    def panic(self):
        self._req += 1                      # відповідь, що ще летить, відкидаємо
        self.agent.cancel()
        self.runner.undo_all()
        if self.voice is not None:
            self.voice.speaker.stop()
        self.commands.cancel()
        self.mood = "calm"
        self.control_paused_until = time.time() + 600
        self.say("Зупинився. Я не чіпатиму тебе 10 хвилин.", "sad")
        self.post("Веріті", "Зупинився. Керування на паузі 10 хвилин (увімкнути знову: ⚙ Налаштування → Керування ПК).")

    def summon(self):
        """Гаряча клавіша виклику: показати чат і слухати наступну фразу без слова «Веріті»."""
        if not self.chat_win.isVisible():
            self._toggle_chat()
        else:
            self.chat_win.raise_()
            self.chat_win.activateWindow()
        if self.voice is not None and self.voice.running:
            self.voice.listen_next()
            self.chat_win.set_status("🎤 слухаю тебе…")
        self.say(self.profile["user"] and f"Слухаю, {self.profile['user']}." or "Слухаю.", "happy")

    def _hotkey_poll(self):
        try:
            self.hotkeys.poll()
        except Exception as e:
            print("hotkeys:", e)
        if not IS_WIN:
            return
        try:
            import ctypes
            g = ctypes.windll.user32.GetAsyncKeyState
            if all(g(k) & 0x8000 for k in (0x11, 0x12, 0x10, 0x56)):
                if time.time() - self._panic_last > 2:
                    self._panic_last = time.time()
                    self.panic()
        except Exception:
            pass





    # ============================================================
    #  Модель: виклик інструментів (tool calling)
    # ============================================================
    def _chat_call(self, messages, tools):
        """Один запит до моделі (викликати з робочого потоку). Повторює без reasoning і без інструментів, якщо їх не знають."""
        kwargs = dict(model=GROQ_MODEL, messages=messages, max_tokens=700, temperature=0.8)
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        extras = ({"reasoning_effort": self.reasoning}, {}) if self.reasoning != "off" else ({},)
        r, err = None, None
        for extra in extras:
            try:
                r = self.ai_client.chat.completions.create(**kwargs, **extra)
                break
            except Exception as e:
                err = e
                if "tool" in str(e).lower():
                    kwargs.pop("tools", None)
                    kwargs.pop("tool_choice", None)
        if r is None:
            raise err
        return r.choices[0].message

    def _fix_refusal(self, text, messages):
        if not looks_like_refusal(text):
            return text
        text2 = ""
        try:
            r2 = self.ai_client.chat.completions.create(
                model=GROQ_MODEL, max_tokens=300, temperature=0.9,
                messages=list(messages) + [{"role": "system", "content": ANTI_REFUSAL}])
            text2 = (r2.choices[0].message.content or "").strip()
        except Exception:
            pass
        return text2 if (text2 and not looks_like_refusal(text2)) else random.choice(REFUSAL_FALLBACK[self.stage])

    def _run_llm(self, messages):
        use_tools = self._tools_on()

        self._req += 1
        rid = self._req

        def worker():
            try:
                if use_tools:
                    text = self.agent.run(messages, self._chat_call, on_step=self.agent_step.emit)
                else:
                    text = (self._chat_call(messages, None).content or "").strip()
                text = strip_think(text)
                out = self._fix_refusal(text, messages) or "..."
                if rid == self._req:                      # якщо натиснули «Стоп», стару відповідь губимо
                    self.reply_ready.emit(out)
            except Exception as e:
                if rid == self._req:
                    self.error_ready.emit(friendly_ai_error(e))
        threading.Thread(target=worker, daemon=True).start()

    def stop_request(self):
        """Кнопка «Стоп»: перервати очікування відповіді (запит у мережі закінчиться сам, але відповідь буде відкинуто)."""
        if not self.busy:
            return
        self._req += 1
        try:
            self.agent.cancel()
        except Exception:
            pass
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()
        self.busy = False
        self.chat_win.hide_typing()
        self.chat_win.set_status("зупинено")
        self.post("Веріті", "Зупинено.")
        self.chat_win.set_quick(None)

    def retry_last(self):
        """Відповісти ще раз на останнє повідомлення користувача."""
        if self.busy:
            return
        last = next((c["text"] for c in reversed(self.chat_log)
                     if c.get("user") and not c["text"].startswith(("/", "[скриншот"))), "")
        if not last:
            self.post("Веріті", "Нема що повторювати.")
            return
        if self.history and self.history[-1]["role"] == "assistant":
            self.history.pop()
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()
        self.ask_ai(last)

    def _on_image_pasted(self, img):
        self.chat_win.input_field.clear()
        self.post("Веріті", "Зображення я поки не розглядаю (функцію винесено в _archive).")

    # ============================================================
    #  ШІ: ключ, діагностика
    # ============================================================
    def _init_ai(self):
        self.api_key, self.key_source = _read_key("groq")
        self.gemini_key, self.gemini_source = _read_key("gemini")
        mode = self.settings.get("provider", "auto")
        self.ai_mode = mode if mode in MODES else "auto"
        self.ollama_model = str(self.settings.get("ollama_model") or OLLAMA_MODEL)
        think = self.settings.get("reasoning", "low")
        self.reasoning = think if think in THINK_LEVELS else "low"
        sdk = (lambda k: Groq(api_key=k, timeout=30.0, max_retries=1)) if GROQ_AVAILABLE else None
        try:
            self.ai_client = build_chain(self.ai_mode, {"groq": self.api_key, "gemini": self.gemini_key},
                                         {"ollama": self.ollama_model}, groq_sdk=sdk)
        except Exception:
            self.ai_client = None
        self.refresh_ai_badge()

    def ai_info(self):
        """Що зараз відповідає: «ШІ: Авто → Groq · gpt-oss-20b · думка: мала»."""
        if not self.ai_client:
            return "ШІ: не налаштовано ▾"
        who = self.ai_client.describe() if hasattr(self.ai_client, "describe") else "ШІ"
        mode = "Авто → " if self.ai_mode == "auto" else ""
        return f"ШІ: {mode}{who} · думка: {THINK_LABELS[self.reasoning]} ▾"

    def refresh_ai_badge(self):
        try:
            self.chat_win.set_ai_badge(self.ai_info())
        except Exception:
            pass

    def set_reasoning(self, level, announce=True):
        if level not in THINK_LEVELS:
            return False
        self.reasoning = level
        self.settings["reasoning"] = level
        self._save_settings()
        self.refresh_ai_badge()
        if announce:
            self.say(f"Сила думки: {THINK_LABELS[level]}.", "neutral")
        return True

    def show_ai_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_qss())
        for m in MODES:
            a = QAction(MODE_LABELS[m], self)
            a.setCheckable(True)
            a.setChecked(self.ai_mode == m)
            a.triggered.connect(lambda _=False, mm=m: self.set_ai_mode(mm))
            menu.addAction(a)
        menu.addSeparator()
        for lv in THINK_LEVELS:
            a = QAction(f"Думка: {THINK_LABELS[lv]}", self)
            a.setCheckable(True)
            a.setChecked(self.reasoning == lv)
            a.triggered.connect(lambda _=False, l=lv: self.set_reasoning(l))
            menu.addAction(a)
        b = self.chat_win.ai_badge
        menu.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def run_diag(self):
        lines = ["Перевірка ШІ:", f"• режим: {MODE_LABELS.get(self.ai_mode, self.ai_mode)}",
                 "• пакет groq: " + ("є" if GROQ_AVAILABLE else "немає (працюватиму напряму, це нормально)")]
        if (DATA_DIR / "crash.log").exists():
            lines.append(f"• є журнал збоїв: {DATA_DIR / 'crash.log'} (надішли його розробнику)")
        lines.append(f"• ключ Groq: gsk_…{self.api_key[-4:]} (джерело: {self.key_source})" if self.api_key
                     else "• ключ Groq: немає")
        lines.append(f"• ключ Gemini: …{self.gemini_key[-4:]} (джерело: {self.gemini_source})" if self.gemini_key
                     else "• ключ Gemini: немає")
        lines.append(f"• модель Ollama: {self.ollama_model}")
        self.post("Веріті", "\n".join(lines))
        client = self.ai_client
        if not client:
            self.post("Веріті", "• жодного ШІ не налаштовано. Правий клік по мені → «ШІ».")
            return
        provs = list(getattr(client, "providers", [])) or [client]

        def worker():
            for p in provs:
                name = PRETTY.get(getattr(p, "name", "groq"), "ШІ")
                if getattr(p, "name", "") == "ollama":
                    have = ollama_models()
                    if have is None:
                        self.diag_ready.emit("• Ollama не відповідає: запусти програму Ollama.")
                    elif self.ollama_model not in have and f"{self.ollama_model}:latest" not in have:
                        self.diag_ready.emit(f"• моделі {self.ollama_model} немає. Виконай: ollama pull {self.ollama_model}. Є: {', '.join(have) or 'нічого'}")
                    else:
                        self.diag_ready.emit(f"• модель {self.ollama_model} завантажена ✓")
                try:
                    p.chat.completions.create(model=GROQ_MODEL, max_tokens=60, temperature=0,
                                              messages=[{"role": "user", "content": "Скажи одне слово: ок"}])
                    self.diag_ready.emit(f"• зв'язок з {name}: працює ✓")
                except Exception as e:
                    self.diag_ready.emit(f"• зв'язок з {name}: ПОМИЛКА. " + friendly_ai_error(e))
        threading.Thread(target=worker, daemon=True).start()

    def set_ai_mode(self, mode):
        self.settings["provider"] = mode
        self._save_settings()
        self._init_ai()
        self.say(f"Гаразд: {MODE_LABELS[mode]}.", "happy")
        if not self.ai_client:
            self.post("Веріті", "Для цього режиму ще немає ключа чи Ollama. Додай у меню «ШІ».")

    def ask_gemini_key_dialog(self):
        text, ok = QInputDialog.getText(self, "Ключ Google Gemini", "Встав ключ (починається з AQ. або AIza). "
                                        "Отримати безкоштовно: aistudio.google.com/apikey", QLineEdit.EchoMode.Normal, "")
        if not ok:
            return
        key = extract_key(text, "gemini")
        if not key or not key.startswith(("AIza", "AQ.")):
            self.say("Це не схоже на ключ Gemini. Він починається з AQ. або AIza.", "displeased")
            return
        self._save_key_file("gemini_key.txt", key)

    def ask_ollama_model_dialog(self):
        text, ok = QInputDialog.getText(self, "Модель Ollama", "Назва моделі (приклад: gemma3:4b). "
                                        "Спершу виконай в терміналі: ollama pull <назва>",
                                        QLineEdit.EchoMode.Normal, self.ollama_model)
        name = (text or "").strip()
        if not ok or not name or len(name) > 80 or any(c.isspace() for c in name):
            return
        self.settings["ollama_model"] = name
        self._save_settings()
        self._init_ai()
        self.say(f"Модель Ollama: {name}.", "happy")

    def _save_key_file(self, filename, key):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            (DATA_DIR / filename).write_text(key + "\n", encoding="utf-8")
        except Exception as e:
            self.say(f"Не вдалося зберегти ключ: {e}", "sad")
            return
        self._init_ai()
        self.say("Ключ збережено. Перевіряю...", "happy")
        self.run_diag()

    def ask_key_dialog(self):
        text, ok = QInputDialog.getText(self, "Ключ Groq", "Встав ключ (він починається з gsk_):",
                                        QLineEdit.EchoMode.Normal, "")
        if not ok:
            return
        key = extract_key(text)
        if not key:
            self.say("Це не схоже на ключ Groq. Він починається з gsk_.", "displeased")
            return
        self._save_key_file("groq_key.txt", key)

    # ============================================================
    #  Меню
    # ============================================================
    def _menu_qss(self):
        t = self.theme
        return (
            f"QMenu {{ background:{t['panel']}; color:{t['bubble_text']}; border:2px solid {t['border']}; padding:4px; }}"
            f"QMenu::item {{ padding:5px 24px 5px 14px; }}"
            f"QMenu::item:selected {{ background:{t['header']}; color:{t['header_text']}; }}"
            f"QMenu::separator {{ height:2px; background:{t['border']}; margin:4px 6px; }}"
        )

    def _show_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_qss())

        act_chat = QAction("Відкрити чат", self)
        act_chat.triggered.connect(self._toggle_chat)
        menu.addAction(act_chat)
        act_set = QAction("⚙ Налаштування…", self)
        act_set.triggered.connect(self.open_settings)
        menu.addAction(act_set)
        menu.addSeparator()

        act_voice = QAction("Голос (мікрофон)", self, checkable=True)
        act_voice.setChecked(self.voice_on)
        act_voice.toggled.connect(lambda on: self.set_voice(on))
        act_mute = QAction("Режим тиші", self, checkable=True)
        act_mute.setChecked(self.muted)
        act_mute.toggled.connect(self.set_muted)
        act_top = QAction("Поверх усіх вікон", self, checkable=True)
        act_top.setChecked(self.topmost)
        act_top.toggled.connect(self.set_topmost)
        act_ctl = QAction("Керування ПК (дозвіл)", self, checkable=True)
        act_ctl.setChecked(self.control_enabled)
        act_ctl.toggled.connect(self.set_control)
        act_stop = QAction("ЗУПИНИТИ ВСЕ   (Ctrl+Alt+Shift+V)", self)
        act_stop.triggered.connect(self.panic)
        for a in (act_voice, act_mute, act_top, act_ctl, act_stop):
            menu.addAction(a)

        sub = menu.addMenu("Рівень дивності")
        auto = QAction("Авто (за часом)", self, checkable=True)
        auto.setChecked(self.stage_override is None)
        auto.triggered.connect(lambda: self.set_stage_override(None))
        sub.addAction(auto)
        sub.addSeparator()
        for i, name in enumerate(STAGE_NAMES):
            a = QAction(f"{i} — {name}", self, checkable=True)
            a.setChecked(self.stage_override == i)
            a.triggered.connect(lambda _=False, n=i: self.set_stage_override(n))
            sub.addAction(a)

        ai_menu = menu.addMenu("ШІ")
        for m in MODES:
            a = QAction(MODE_LABELS[m], self)
            a.setCheckable(True)
            a.setChecked(self.ai_mode == m)
            a.triggered.connect(lambda _=False, mm=m: self.set_ai_mode(mm))
            ai_menu.addAction(a)
        ai_menu.addSeparator()
        act_key = QAction("Ввести ключ Groq…", self)
        act_key.triggered.connect(self.ask_key_dialog)
        act_gkey = QAction("Ввести ключ Gemini…", self)
        act_gkey.triggered.connect(self.ask_gemini_key_dialog)
        act_oll = QAction("Модель Ollama…", self)
        act_oll.triggered.connect(self.ask_ollama_model_dialog)
        act_diag = QAction("Перевірити ШІ", self)
        act_diag.triggered.connect(self.run_diag)
        for a in (act_key, act_gkey, act_oll, act_diag):
            ai_menu.addAction(a)

        menu.addSeparator()
        act_clear = QAction("Очистити історію", self)
        act_clear.triggered.connect(self.clear_history)
        act_quit = QAction("Вийти", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_clear)
        menu.addAction(act_quit)
        menu.exec(self.mapToGlobal(pos))

    def quit_app(self):
        self._save_settings()
        if self.voice is not None:
            self.voice.stop()
        self.runner.undo_all()
        QApplication.quit()

    # ============================================================
    #  Голос
    # ============================================================
    def open_settings(self):
        if getattr(self, "_settings_dlg", None) is not None and self._settings_dlg.isVisible():
            self._settings_dlg.raise_()
            self._settings_dlg.activateWindow()
            return
        self._settings_dlg = SettingsDialog(self)
        self._settings_dlg.show()

    def ensure_voice(self):
        if self.voice is None:
            from .voice.service import VoiceService
            self.voice = VoiceService(self, device=self.settings.get("mic_device"))
            self.voice.mouth.connect(self._voice_mouth)
            self.voice.state.connect(self._voice_state)
        return self.voice

    def voice_sample(self, lang):
        """Зачитує коротку фразу вибраним голосом (кнопка «Прослухати»)."""
        v = self.ensure_voice()
        v._pool.submit(v._say_plain, "Привіт, я Веріті." if lang == "uk" else "Hello, I am Verity.")

    def set_voice(self, on, quiet=False):
        """Вмикає/вимикає мікрофон і розмову голосом. Помилки показує людською мовою, а не падає."""
        if on:
            self.ensure_voice()
            self.voice.device = self.settings.get("mic_device")
            ok, why = self.voice.start()
            self.voice_on = ok
            if not ok:
                self.say("Голос поки не вийшов. Дивись чат.", "sad")
                self.post("Веріті", why + "\nДивись: ⚙ Налаштування → Голос.")
            elif not quiet:
                self.say("Я слухаю. Скажи «Гей, Веріті».", "happy")
                self.post("Веріті", "Голос увімкнено. Звертайся: «Гей, Веріті, …» або тримай клавішу розмови. Небезпечні дії я перепитаю голосом.")
        else:
            if self.voice is not None:
                self.voice.stop()
            self.voice_on = False
            if not quiet:
                self.say("Мікрофон вимкнено.", "neutral")
        self._save_settings()

    def _ptt_poll(self):
        """Тримай F9 і говори; відпусти: Веріті виконає сказане (слово «Веріті» не потрібне, поріг тиші не потрібен)."""
        if not IS_WIN or self.voice is None or not self.voice.running:
            return
        try:
            import ctypes
            vk = PTT_KEYS.get(str(self.settings.get("ptt_key", "F9")), 0x78)
            down = bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            return
        if down and not self._ptt_down:
            self._ptt_down = True
            self.voice.ptt_down()
        elif not down and self._ptt_down:
            self._ptt_down = False
            self.voice.ptt_up()

    def _voice_mouth(self, opened):
        self.mouth = bool(opened)
        self._refresh_frame()

    def _voice_state(self, st):
        msgs = {"loading": "🎤 завантажую модель розпізнавання (перший раз довго, потрібен інтернет)…",
                "ready": "🎤 слухаю. Скажи «Гей, Веріті, …»", "listening": "🎤 слухаю. Скажи «Гей, Веріті, …»",
                "thinking": "думаю…", "speaking": "говорю…", "off": "мікрофон вимкнено"}
        if st == "ready":
            self.post("Веріті", "Модель готова, я тебе чую. Скажи «Гей, Веріті, привіт».")
        if st in msgs:
            self.chat_win.set_status(msgs[st])
        elif st == "ptt":
            self.chat_win.set_status(f"🎤 говори… (відпусти {self.settings.get('ptt_key', 'F9')}, коли закінчиш)")
        elif st.startswith("level:"):
            if time.time() > self._heard_until and not self.voice.loop.talking:
                n = min(10, int(float(st[6:]) / 80))
                self.chat_win.set_status("🎤 " + "▮" * n + "▯" * (10 - n) + f"  «Гей, Веріті…» або тримай {self.settings.get('ptt_key', 'F9')}")
        elif st.startswith("heard:"):
            self._heard_until = time.time() + 4
            self.chat_win.set_status("почув: " + st[6:][:60])
        elif st.startswith("error:"):
            self.post("Веріті", st[6:])

    def _voice_command(self, arg, arg2=""):
        from .voice import setup as vs
        from .voice.backends import MODELS_DIR
        if arg == "test":
            if self.voice is None:
                self.post("Веріті", "Голос вимкнено. Увімкни його: ⚙ Налаштування → Голос.")
            else:
                self.voice.self_test()
            return
        if arg == "get":
            if arg2 in vs.CATALOG:
                self.post("Веріті", f"Завантажую голос {arg2}…")

                def work():
                    try:
                        fn = vs.download_catalog_voice(arg2)
                        self._voice_note.emit(f"Готово: {fn}. Обери його в ⚙ Налаштування → Голос (потрібно перевідкрити вікно налаштувань).")
                    except Exception as e:
                        self._voice_note.emit(f"Не вдалося завантажити {arg2}: {type(e).__name__}. Перевір інтернет.")
                threading.Thread(target=work, daemon=True).start()
            else:
                self.post("Веріті", "Обери голос у списку «Додатковий англійський голос».")
            return
        if arg == "demo":
            if self.voice is None:
                self.post("Веріті", "Голос вимкнено. Увімкни його: ⚙ Налаштування → Голос.")
                return

            def demo():
                files = sorted(p.name for p in (MODELS_DIR / "piper").glob("*.onnx"))
                keys = ("tts_voice_en", "tts_voice_uk", "tts_speaker")
                saved = {k: self.settings.get(k) for k in keys}
                try:
                    for f in files:
                        lang = "uk" if f.lower().startswith("uk") else "en"
                        for sp in ((0, 1, 2) if lang == "uk" else (None,)):
                            self.settings[f"tts_voice_{lang}"] = f
                            self.settings["tts_speaker"] = sp
                            self._voice_note.emit("▶ " + f + (f", диктор {sp}" if sp is not None else ""))
                            try:
                                self.voice._say_plain("Привіт, я Веріті." if lang == "uk" else "Hello, I am Verity.")
                            except Exception as e:
                                self._voice_note.emit(f"  не вийшло: {type(e).__name__}")
                finally:
                    for k, v in saved.items():
                        if v is None:
                            self.settings.pop(k, None)
                        else:
                            self.settings[k] = v
                self._voice_note.emit("Демо закінчено. Обери голос у ⚙ Налаштування → Голос.")
            threading.Thread(target=demo, daemon=True).start()
            return
        if arg == "install":
            miss = vs.missing_packages()
            if miss:
                self.post("Веріті", "Спершу встанови пакети: pip install " + " ".join(miss))
                return
            self.post("Веріті", "Завантажую голоси Piper (українська й англійська), це кілька десятків мегабайт…")

            def work():
                failed = vs.download_voices()
                self._voice_note.emit("Голоси готові." if not failed else
                                      "Не вдалося завантажити голос: " + ", ".join(failed) + ". Перевір інтернет і спробуй ще раз.")
            threading.Thread(target=work, daemon=True).start()
        elif arg in ("on", "off"):
            self.set_voice(arg == "on")
        else:
            miss, voices = vs.missing_packages(), vs.missing_voices()
            self.post("Веріті", f"Голос: {'увімкнено' if self.voice_on else 'вимкнено'}. "
                                f"Пакети: {'усі є' if not miss else 'бракує ' + ', '.join(miss)}. "
                                f"Голоси Piper: {'усі є' if not voices else 'бракує ' + ', '.join(voices)}.")

    def set_muted(self, value):
        self.muted = bool(value)
        self._save_settings()
        if self.muted:
            self.say("Гаразд. Мовчу... поки що.", "creepy")
        else:
            self.say("Знову на зв'язку.", "creepy")


    def set_topmost(self, value):
        self.topmost = bool(value)
        self._apply_flags()
        self.show()
        self.chat_win.set_topmost(self.topmost)
        self._save_settings()

    def toggle_visible(self):
        self.setVisible(not self.isVisible())

    def _toggle_chat(self):
        if self.chat_win.isVisible():
            self.chat_win.hide()
            self.on_chat_closed()
        else:
            r = self._ball_rect_global()
            self.chat_win.position_near(r.x(), r.y(), r.width(), r.height())
            self.chat_win.set_status(random.choice(STATUS_LINES[self.stage]))
            shown = (getattr(self, "_last_typed", "") if self._bubble_h else "").strip()
            if shown:                                   # бульбашка над кулькою переїжджає в чат
                self._hide_bubble()
                if not self._recently_posted(shown):
                    self.post("Веріті", shown)
            self.chat_win.show()
            self.chat_win.raise_()
            self.chat_win.activateWindow()


    # ============================================================
    #  Введення користувача
    # ============================================================
    def handle_user_input(self, text):
        self._touch()
        low = text.strip().lower()
        self.post("Ти", text, True)

        if low.startswith("/"):
            self._handle_slash(low)
            return
        if re.fullmatch(r"\s*(стоп|stop)\s*", low):
            self.panic()
            return
        self.messages += 1
        self.chat_win.set_quick(None)
        local = self._try_local(low, text)
        if local:
            reply, emo = local
            self.say(reply, emo)
            self.post("Веріті", reply)
            self.recompute_stage(announce=True)
            return
        hint = ""
        if JEALOUS_RE.search(low):
            hint = "Користувач щойно згадав інших людей, програми чи ШІ: відреагуй ревнощами за своєю стадією."
        self.ask_ai(text, hint)
        self.recompute_stage(announce=True)

    def _handle_slash(self, cmd):
        """Слеш-команди прибрано: усе в налаштуваннях. Лишилася лише внутрішня /retry (кнопка «ще раз»)."""
        if cmd.split()[0] == "/retry":
            self.retry_last()
            return
        msg = "Команди прибрано. Усе налаштовується у вікні ⚙ Налаштування (кнопка в шапці чату або правий клік по мені)."
        self.say(msg, "neutral")
        self.post("Веріті", msg)

    def _try_local(self, low, original):
        """Команди без ШІ (працюють офлайн)."""
        now = datetime.datetime.now()

        try:
            hit = self.commands.try_run(low)
            if hit:
                return hit
        except Exception as e:
            print("commands:", e)

        try:
            from .router import route
            hit = route(self, low, original)
            if hit:
                return hit
        except Exception as e:
            print("router:", e)

        if re.search(r"(налякай|злякай|лякай)", low) and not re.search(r"\bне\s+\w*лякай", low):
            return random.choice(SCARE_PHRASES), "creepier"

        if re.search(r"котра\s+(зараз\s+)?годин|який\s+(зараз\s+)?час|скільки\s+часу", low):
            return f"Зараз {now:%H:%M}. Час спливає...", "creepy" if self.stage >= 1 else "neutral"

        if re.search(r"яке\s+(сьогодні\s+)?число|яка\s+(сьогодні\s+)?дата|який\s+(сьогодні\s+)?день", low):
            return (f"Сьогодні {WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year}. "
                    "Ще один день ближче до... чогось."), "creepy"

        if re.search(r"таймер|нагадай|нагадування", low):
            m = re.search(r"(\d+)\s*(сек|хв|год)", low)
            if m:
                n = int(m.group(1))
                mult = {"сек": 1, "хв": 60, "год": 3600}[m.group(2)]
                self._schedule_reminder(n * mult, original)
                return f"Гаразд. Нагадаю через {m.group(0)}. Я нічого не забуваю.", "creepy"

        if re.search(r"батаре|заряд|cpu|процесор|пам.ять|\bram\b|навантаження", low):
            if not psutil:
                return "Мені потрібен psutil: pip install psutil. Без нього я сліпий.", "sad"
            cpu = psutil.cpu_percent(interval=0.2)
            ram = psutil.virtual_memory().percent
            text = f"Процесор: {cpu:.0f}%, пам'ять: {ram:.0f}%."
            try:
                bat = psutil.sensors_battery()
            except Exception:
                bat = None
            if bat:
                text += f" Батарея: {bat.percent:.0f}%."
            return text + " Твоя машина дихає.", "creepy"

        if re.search(r"бувай|па-?па|до побачення|на добраніч|добраніч", low):
            return GOODBYE_LINES[self.stage], REST_EMOTION[min(self.stage + 1, 4)] if self.stage >= 2 else "happy"

        return None

    def _schedule_reminder(self, seconds, label):
        def fire():
            msg = f"Час вийшов. Ти просив: «{label}»"
            self.say(msg, "creepier" if self.stage >= 1 else "neutral")
            self.post("Веріті", msg)
            if not self.chat_win.isVisible():
                self._toggle_chat()
        QTimer.singleShot(int(seconds * 1000), fire)

    # ============================================================
    #  ШІ
    # ============================================================

    def ask_ai(self, prompt, hint=""):
        if not self.ai_client:
            line = random.choice(FALLBACK[self.stage])
            self.say(line, "neutral")
            self.post("Веріті", line)
            if not self._hinted_key:
                self._hinted_key = True
                self.post("Веріті", "(Без ШІ я виконую лише прості команди: відкрий, загугли, гучність, нагадай. "
                                    "Для розмови: правий клік по мені → «ШІ» → ключ Groq чи Gemini, або Ollama.)")
            return
        if self.busy:
            self.say("Зачекай... я ще думаю.", "displeased")
            return

        prompt = prompt[:MAX_PROMPT_CHARS]   # довжелезний текст не палить токени
        self.busy = True
        self.chat_win.show_typing()
        self.say("…", "neutral")
        self.history.append({"role": "user", "content": prompt})
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            self.memory.learn(prompt)
            mem = self.memory.context(prompt)
        except Exception:
            mem = ""
        voice_req = bool(getattr(self.voice, "_pending", None))
        messages = [{"role": "system", "content": f"{build_system_prompt(self.stage, hint + (TOOL_HINT if self._tools_on() else ''), voice=voice_req, profile=self.profile)} Зараз: {now}.{mem}"}] \
            + self.history[-12:]

        self._run_llm(messages)

    def _show_error(self, err):
        self.busy = False
        self.chat_win.hide_typing()
        if not err:
            return
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()
        self.say(err, "sad")
        self.post("Веріті", err)

    def _bias_emotion(self, emo):
        if self.stage >= 3 and emo in ("happy", "neutral") and random.random() < 0.6:
            return "creepy"
        if self.stage == 2 and emo == "happy" and random.random() < 0.3:
            return "neutral"
        return emo

    def _show_reply(self, text):
        self.busy = False
        self.refresh_ai_badge()
        self.chat_win.hide_typing()
        tags = TAG_RE.findall(text)
        clean = TAG_RE.sub("", text).strip() or "..."

        emo = None
        notes = []
        acted = False
        for kind, value in tags:
            kind = kind.upper()
            value = value.strip()
            if kind in ("OPEN", "SEARCH", "WEB") and not self.control_ok():
                notes.append("(Керування комп'ютером вимкнено.)")
                continue
            if kind == "EMO":
                if value.lower() in LLM_EMOTIONS:
                    emo = value.lower()
            elif kind == "OPEN":
                acted = True
                if not open_app(value):
                    notes.append(f"Не вдалося відкрити «{value}».")
            elif kind == "SEARCH" and value:
                acted = True
                webbrowser.open("https://www.google.com/search?q=" + quote_plus(value))
            elif kind == "WEB":
                acted = True
                if re.match(r"^https?://", value, re.IGNORECASE):
                    webbrowser.open(value)
                else:
                    notes.append("Підозріла адреса. Не відкриваю.")
            elif kind == "REMIND":
                m = re.match(r"^\s*(\d+)\s*\|\s*(.*)$", value)
                if m:
                    acted = True
                    self._schedule_reminder(int(m.group(1)) * 60, m.group(2) or "нагадування")

        if emo is None:
            emo = "creepy" if (acted and self.stage >= 1) else self.rest_emotion()
        emo = self._bias_emotion(emo)
        if notes:
            clean += " " + " ".join(notes)

        self.history.append({"role": "assistant", "content": clean})
        self.say(clean, emo)
        self.post("Веріті", clean)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), QColor(0, 0, 0, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        t = self.theme
        area = self._area(self._bubble_h)
        ball_top = area + self.PAD_TOP
        cx = self.W / 2.0
        cy = ball_top + self.BALL / 2.0 + self._float_offset

        # --- тінь на "землі" ---
        sh = 1.0 - 0.10 * math.sin(self._phase)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*t["orb_shadow"]))
        p.drawEllipse(QPointF(cx, ball_top + self.BALL + 10), self.BALL * 0.34 * sh, 6.0)

        # --- аура (зі стадії 3) ---
        aura = [0, 0, 0, 34, 62][self.stage]
        if aura:
            rad = self.BALL * 0.64
            g = QRadialGradient(QPointF(cx, cy), rad)
            g.setColorAt(0.55, QColor(139, 30, 18, aura))
            g.setColorAt(1.0, QColor(139, 30, 18, 0))
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), rad, rad)

        # --- персонаж (рівно один спрайт) ---
        key = self._shown_key or self._frame_key()
        pix = self.sprite_cache.get(key) or self.sprite_cache.get(EMOTIONS["happy"][0])
        p.save()
        p.translate(cx + self._gx + self._sx, cy + self._gy + self._sy)
        s = 1.0 + 0.012 * math.sin(self._phase * 0.7)
        p.scale(s, s)
        if pix is not None and not pix.isNull():
            p.drawPixmap(QPointF(-self.BALL / 2.0, -self.BALL / 2.0), pix)
        else:
            self._draw_fallback_face(p)
        p.restore()

        # --- бульбашка ---
        if self.displayed_text and self._bubble_h:
            self._draw_bubble(p, t)

    def _draw_fallback_face(self, p):
        r = self.BALL / 2.0
        p.setBrush(QColor("#F2CC05"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(0, 0), r, r)
        p.setBrush(QColor("#111"))
        p.drawEllipse(QPointF(-r * 0.3, -r * 0.2), 4, 7)
        p.drawEllipse(QPointF(r * 0.3, -r * 0.2), 4, 7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#111"), 4))
        p.drawArc(QRectF(-r * 0.6, -r * 0.25, r * 1.2, r * 0.9), 200 * 16, 140 * 16)

    def _draw_bubble(self, p, t):
        rect = QRectF(self.BUB_X, 4, self.BUB_W, self._bubble_h)
        bottom = rect.bottom()
        tcx = self.W / 2.0

        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        tail = QPainterPath()
        tail.moveTo(tcx - 20, bottom - 2)
        tail.lineTo(tcx + 2, bottom - 2)
        tail.lineTo(tcx - 8, bottom + self.TAIL)
        tail.closeSubpath()
        path = path.united(tail)

        # жорстка тінь
        p.save()
        p.translate(4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawPath(path)
        p.restore()

        pen = QPen(QColor(t["bubble_border"]), 3)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(QColor(t["bubble_bg"]))
        p.drawPath(path)

        p.setFont(self.bubble_font)
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        text_rect = QRectF(rect.x() + 14, rect.y() + 11, self.TEXT_W, self._bubble_h - 14)
        if self._text_glitch > 0:
            p.setPen(QColor(t["glitch"]))
            p.drawText(text_rect.translated(2, 0), flags, self.displayed_text)
        p.setPen(QColor(t["bubble_text"]))
        p.drawText(text_rect, flags, self.displayed_text)

    # ============================================================
    #  Миша
    # ============================================================
    def mousePressEvent(self, e):
        self._touch()
        if e.button() == Qt.MouseButton.LeftButton:
            self.drag_position = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.is_dragging = False
            e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.MouseButton.LeftButton:
            if not self.is_dragging:
                self.is_dragging = True
                self._dragging = True
                # на високих стадіях їй це подобається
                self.hold_frame("hurt" if self.stage < 3 else "creepier")
            self.move(e.globalPosition().toPoint() - self.drag_position)
            e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            was_dragging = self.is_dragging
            self.is_dragging = False
            self._dragging = False
            if was_dragging:
                self.release_frame()
                self._peeking = False
                self._save_settings()
                if not self.muted and random.random() < 0.4:
                    text, emo = DRAG_REACT[self.stage]
                    self.say(text, emo)
            else:
                self._toggle_chat()
            e.accept()


