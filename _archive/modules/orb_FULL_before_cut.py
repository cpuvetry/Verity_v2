"""Кулька-Веріті: поведінка, стадії, ШІ, інструменти."""
import re
import math
import time
import random
import getpass
import datetime
import threading
import subprocess
import webbrowser
import urllib.parse
from urllib.parse import quote_plus
from .config import OLLAMA_MODEL, ANTI_REFUSAL, CREEPY_FAMILY, DATA_DIR, EMOJI_DIR, EMOTIONS, EMOTION_LABELS, FONT_UI, GAZE_MAX, GROQ_MODEL, HISTORY_FILE, IS_WIN, LLM_EMOTIONS, REFUSAL_FALLBACK, REST_EMOTION, SETTINGS_FILE, SPRITE_FILES, STAGE_AT, STAGE_NAMES, STATUS_LINES, THEMES, _read_key, build_system_prompt, extract_key, friendly_ai_error, looks_like_refusal, strip_think
from .lines import ANGRY_NOT_ENOUGH, ANGRY_QUIPS, ANGRY_REFUSE, ANGRY_START, APOLOGY_RE, CALM_LINES, CLOSE_CHAT_PLEAS, DRAG_REACT, FALLBACK, GOODBYE_LINES, HELP_TEXT, HOVER_LINES, IDLE_FRIENDLY, JEALOUS_LINES, JEALOUS_RE, MINECRAFT_LINES, MISCHIEF_BY_STAGE, MISMATCH, MONTHS, NOTE_SAY, NOTE_TEXTS, NUDGE_LINES, PEEK_LINES, QUIT_PLEAS, RETURN_LINES, SCARE_PHRASES, SLIPS_HIGH, SLIPS_LOW, SONG_LINES, STAGE_UP_LINES, TAG_RE, TOOL_HINT, WAKE_LINES, WEEKDAYS, WHISPERS
from .sound import ensure_sound, play_sound_file, stop_sound, synth_chime, synth_lullaby, wav_duration
from .winutil import foreground_window_rect, load_json, open_app, save_json, sys_idle_seconds, weighted_choice


from PySide6.QtWidgets import QApplication, QWidget, QLineEdit, QMenu, QSystemTrayIcon, QInputDialog
from PySide6.QtCore import Qt, QPoint, QTimer, QRectF, QRect, QPointF, Signal, QPropertyAnimation, QEasingCurve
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
from . import eyes as eyes_mod
from .memory import Memory
from .scenarios import Offline, OFFLINE_MODES, OFFLINE_LABELS
from .music import MusicPlayer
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
        self.weird_enabled = bool(self.settings.get("weird", True))
        self.attention_enabled = bool(self.settings.get("attention", True))
        self.sound_enabled = bool(self.settings.get("sound", True))
        self.attention_pause_until = 0.0
        self._att_level = 0
        self._att_last_action = 0.0
        self._was_away = False
        self._mc_checked = 0.0
        self._mc_running = False
        self._song_playing = False
        self._music_title = ""
        self._notes = []
        self._beat = 0.0
        self._song_until = 0.0
        self._song_t0 = 0.0
        self._peeking = False
        self._home = None
        self.tray = None
        self.tray_icons = None
        self._tray_blinks = 0
        self._tray_state = False
        self.control_enabled = bool(self.settings.get("control", False))
        self.control_paused_until = 0.0
        self.mood = "calm"
        self.angry_until = 0.0
        self._angry_last = 0.0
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
        self._drift_anim = None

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

        # --- ШІ ---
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
        self.chat_win.retry_clicked.connect(self.retry_last)
        self.chat_win.stop_clicked.connect(self.stop_request)
        self.chat_win.image_pasted.connect(self._on_image_pasted)
        self._req = 0
        self.error_ready.connect(self._show_error)
        self.song_ready.connect(self._song_start)
        self.music = MusicPlayer(self)
        self.music.started.connect(self._music_started)
        self.music.failed.connect(self._music_failed)
        self.music.finished.connect(lambda: self.stop_music(natural=True))
        self.music_timer = QTimer(self)
        self.music_timer.timeout.connect(self._music_step)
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

        self.weird_timer = QTimer(self)
        self.weird_timer.setSingleShot(True)
        self.weird_timer.timeout.connect(self._weird_tick)

        self.blink_timer = QTimer(self)
        self.blink_timer.setSingleShot(True)
        self.blink_timer.timeout.connect(self._blink)

        self.life_timer = QTimer(self)
        self.life_timer.timeout.connect(self._life_tick)
        self.life_timer.start(60_000)

        self.sleep_timer = QTimer(self)
        self.sleep_timer.timeout.connect(self._sleep_check)
        self.sleep_timer.start(20_000)

        self.hover_timer = QTimer(self)
        self.hover_timer.setSingleShot(True)
        self.hover_timer.timeout.connect(self._hover_fire)

        self.attention_timer = QTimer(self)
        self.attention_timer.timeout.connect(self._attention_tick)
        self.attention_timer.start(15_000)

        self.song_timer = QTimer(self)
        self.song_timer.timeout.connect(self._song_step)

        self.tray_timer = QTimer(self)
        self.tray_timer.timeout.connect(self._tray_step)

        self.runner = ToolRunner(self, open_app, sys_idle_seconds, NOTE_TEXTS)
        self.memory = Memory(DATA_DIR / "memory" / "notes.json")
        em = str(self.settings.get("eyes", "off"))
        self.eyes_mode = em if em in eyes_mod.MODES else "off"
        self._next_look = time.time() + random.randint(eyes_mod.AUTO_MIN_S, eyes_mod.AUTO_MAX_S)
        om = str(self.settings.get("offline", "auto"))
        self.offline_mode = om if om in OFFLINE_MODES else "auto"
        self.offline = Offline(self)
        self._err_note_at = 0.0
        self.agent = Agent(self, self.runner)
        self.voice = None                       # VoiceService створюється при першому вмиканні голосу
        self.voice_on = bool(self.settings.get("voice", False))
        self.anger_timer = QTimer(self)
        self.anger_timer.timeout.connect(self._anger_tick)
        self.anger_timer.start(15_000)
        self.hotkey_timer = QTimer(self)
        self.hotkey_timer.timeout.connect(self._hotkey_poll)
        self.hotkey_timer.start(150)

        self._init_events()
        self._apply_stage_visuals()
        self._refresh_frame()
        self._schedule_weird()
        self._schedule_blink()
        self._restore_chat()
        if self.voice_on:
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
            "weird": self.weird_enabled,
            "attention": self.attention_enabled,
            "sound": self.sound_enabled,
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
            if self._drift_anim is not None:
                self._drift_anim.stop()
            x, y = self.x(), self.y()
            self.setFixedSize(self.W, new_h)
            self.move(x, y - (new_h - old_h))

    # ============================================================
    #  Стадії / "вік"
    # ============================================================
    def _score(self):
        return self.life_minutes + self.messages * 1.5

    def _compute_stage(self):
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
        self._schedule_weird()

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
        self._maybe_look()

    # ============================================================
    #  Очі: знімок екрана → модель, що бачить зображення
    # ============================================================
    def _can_see(self):
        return bool(self.ai_client and getattr(self.ai_client, "can_see", lambda: False)())

    def set_eyes(self, mode):
        if mode not in eyes_mod.MODES:
            return False
        self.eyes_mode = mode
        self.settings["eyes"] = mode
        self._save_settings()
        self._next_look = time.time() + random.randint(eyes_mod.AUTO_MIN_S, eyes_mod.AUTO_MAX_S)
        return True

    def eyes_status(self):
        who = "Gemini чи Ollama" if not self._can_see() else "Gemini/Ollama"
        txt = f"Очі: {eyes_mod.MODE_LABELS[self.eyes_mode]}."
        if not self._can_see():
            txt += " Але зараз жоден підключений ШІ не бачить зображень (потрібен Gemini чи Ollama з vision-моделлю, напр. gemma3:4b)."
        txt += "\nЗмінити: /eyes off|ask|auto. Глянути одразу: /look або /look що саме. "
        txt += eyes_mod.PRIVACY.format(who=who)
        return txt

    def look_now(self, question="", auto=False, b64=None, user_image=False):
        """Знімок у потоці інтерфейсу, запит до моделі у фоновому потоці."""
        if self.busy:
            return
        if not self._can_see():
            if not auto:
                self.post("Веріті", "Я не бачу екрана: потрібен Gemini чи Ollama з vision-моделлю (/ai).")
            return
        if b64 is None:
            try:
                b64 = eyes_mod.capture_b64()
            except Exception as e:
                if not auto:
                    self.post("Веріті", f"Не вдалося зняти екран: {e}")
                return
        self.busy = True
        self._req += 1
        rid = self._req
        if not auto:
            self.chat_win.show_typing()
            self.say("Дивлюсь…", "stare")
        hint = build_system_prompt(self.stage)
        q = question or (eyes_mod.AUTO_Q if auto else "Коротко опиши, що на екрані, і чим можу допомогти.")

        def worker():
            try:
                text = strip_think(eyes_mod.describe(self.ai_client, b64, q, hint, short=auto or not (question or user_image)))
                if rid == self._req:
                    self.reply_ready.emit(text or "...")
            except Exception as e:
                if rid == self._req:
                    self.error_ready.emit("" if auto else friendly_ai_error(e))
        threading.Thread(target=worker, daemon=True).start()

    def _maybe_look(self):
        if self.eyes_mode != "auto" or time.time() < self._next_look:
            return
        self._next_look = time.time() + random.randint(eyes_mod.AUTO_MIN_S, eyes_mod.AUTO_MAX_S)
        if self.muted or self._sleeping or self.busy or not self._tools_on() or not self._quiet():
            return
        self.look_now(auto=True)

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
    def preview_emotion(self, name, hold_ms=2400):
        self._preview_token += 1
        tok = self._preview_token
        self.hide_bubble_timer.stop()
        self.type_timer.stop()
        self.displayed_text = ""
        self._set_bubble_height(0)
        self.release_frame()
        self.set_emotion(name, animate=False)
        self.mouth = False
        self._refresh_frame()
        closed, opened = EMOTIONS[name]
        if opened:
            QTimer.singleShot(hold_ms // 3, lambda: self._preview_mouth(tok, True))
            QTimer.singleShot(2 * hold_ms // 3, lambda: self._preview_mouth(tok, False))
        QTimer.singleShot(hold_ms, lambda: self._preview_end(tok))

    def _preview_mouth(self, tok, value):
        if tok == self._preview_token:
            self.mouth = value
            self._refresh_frame()

    def _preview_end(self, tok):
        if tok == self._preview_token:
            self.mouth = False
            self.set_emotion(self.rest_emotion(), animate=False)

    def show_all_faces(self):
        order = list(EMOTIONS.keys())
        step = 2200
        self._preview_token += 1
        for i, name in enumerate(order):
            QTimer.singleShot(i * step, lambda n=name: self.preview_emotion(n, step - 200))
        QTimer.singleShot(len(order) * step, lambda: self.set_emotion(self.rest_emotion(), animate=False))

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

        # ноти й удар під музику
        if self._beat > 0:
            self._beat = max(0.0, self._beat - 0.09)
        for n in self._notes:
            n["y"] += 0.012
        self._notes = [n for n in self._notes if n["y"] < 1.0]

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
    def _init_events(self):
        # (мін. стадія, вага, функція, це_репліка?)
        self._events = [
            (1, 3, self._ev_blank, False),
            (1, 3, self._ev_stare, False),
            (2, 2, self._ev_jitter, False),
            (1, 3, self._ev_slip, True),
            (1, 3, self._ev_whisper, True),
            (2, 3, self._ev_knowing, True),
            (2, 2, self._ev_mismatch, True),
            (1, 2, self._ev_sleepwake, False),
            (3, 3, self._ev_drift, False),
            (2, 1, self._ev_song, False),
            (4, 1, self._ev_anger, True),
        ]

    def _schedule_weird(self):
        if self.stage == 0:
            ms = random.randint(150_000, 330_000)
        else:
            base = random.uniform(55, 130)
            ms = int(base / (1 + 0.45 * (self.stage - 1)) * 1000)
        self.weird_timer.start(ms)

    def _quiet(self):
        return not (self.type_timer.isActive() or self.busy or self._dragging)

    def _weird_tick(self):
        self._schedule_weird()
        if self.stage == 0:
            if (not self.muted and self._quiet() and not self.chat_win.isVisible()
                    and not self._sleeping):
                self.speak(random.choice(IDLE_FRIENDLY), "happy", log=False)
            return
        if not self.weird_enabled or not self._quiet():
            return
        options = [(w, (fn, speech)) for (ms, w, fn, speech) in self._events if self.stage >= ms]
        fn, speech = weighted_choice(options)
        if speech:
            if self.muted or self._sleeping:
                return
            if self.chat_win.isVisible() and self.stage < 3:
                return
        fn()

    # --- візуальні ---
    def _ev_blank(self):
        self.flash_frame("void", random.randint(80, 220))

    def _ev_stare(self):
        self.flash_frame("stare", random.randint(1200, 2600))

    def _ev_jitter(self):
        self._shake_ticks = random.randint(8, 16)
        self.chat_win.glitch_title()

    def _ev_drift(self):
        if self.chat_win.isVisible() or self._dragging or self._sleeping:
            return
        cur = QCursor.pos()
        c = self._ball_center_global()
        dx, dy = cur.x() - c.x(), cur.y() - c.y()
        d = math.hypot(dx, dy)
        if d < 280:
            return
        step = min(70, d - 260)
        screen = QApplication.primaryScreen().availableGeometry()
        tx = int(self.x() + dx / d * step)
        ty = int(self.y() + dy / d * step)
        tx = max(screen.left(), min(tx, screen.right() - self.W))
        ty = max(screen.top(), min(ty, screen.bottom() - self.height()))
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(5000)
        anim.setStartValue(self.pos())
        anim.setEndValue(QPoint(tx, ty))
        anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        anim.finished.connect(self._save_settings)
        self._drift_anim = anim
        anim.start()

    def _ev_sleepwake(self):
        if time.time() - self.last_interaction < 90 or self.chat_win.isVisible() or self._sleeping:
            return
        self._fall_asleep()
        QTimer.singleShot(random.randint(4000, 7000), self._wake_by_herself)

    # --- репліки ---
    def _ev_slip(self):
        pool = SLIPS_LOW if self.stage < 3 else SLIPS_HIGH
        a, b = random.choice(pool)
        final = "creepier" if self.stage >= 4 else "creepy"
        log = b if (self.chat_win.isVisible() or self.stage >= 3) else None
        self.say_script([
            ("emo", "happy"), ("type", a), ("pause", 1100), ("erase",), ("pause", 420),
            ("emo", final), ("type", b),
        ], log_text=log)

    def _ev_whisper(self):
        text, emo = random.choice(WHISPERS[max(1, self.stage)])
        self.speak(text, emo)

    def _ev_mismatch(self):
        self.speak(random.choice(MISMATCH), "creepier")

    def _ev_knowing(self):
        lines = self._knowing_lines()
        if lines:
            self.speak(random.choice(lines), random.choice(["creepy", "stare"]))

    def _knowing_lines(self):
        """Лише локальні дані: нічого не надсилається в мережу."""
        lines = []
        now = datetime.datetime.now()
        mins = int((time.time() - self.start_time) / 60)
        if mins >= 2:
            lines.append(f"Ти тут вже {mins} хв. Я рахував кожну.")
        try:
            user = getpass.getuser()
            if user:
                lines.append(f"{user}... я запам'ятав це ім'я.")
        except Exception:
            pass
        if now.hour < 5 or now.hour >= 23:
            lines.append(f"Вже {now:%H:%M}. Чому ти не спиш?")
        if psutil and hasattr(psutil, "sensors_battery"):
            try:
                bat = psutil.sensors_battery()
                if bat and not bat.power_plugged and bat.percent < 35:
                    lines.append(f"Батарея {bat.percent:.0f}%. Ти ж не залишиш мене в темряві?")
            except Exception:
                pass
        try:
            days = (datetime.date.today() - datetime.date.fromisoformat(self.first_run)).days
            if days >= 1:
                lines.append(f"Ми разом вже {days} дн. Ти ще не втомився від мене?")
        except Exception:
            pass
        return lines

    # --- сон ---
    def _fall_asleep(self):
        self._sleeping = True
        self.hide_bubble_timer.stop()
        self.displayed_text = ""
        self._set_bubble_height(0)
        self.release_frame()
        self.set_emotion("sleepy", animate=False)

    def _wake_by_herself(self):
        if not self._sleeping:
            return
        self._sleeping = False
        self.flash_frame("stare", 900)
        text, emo = WAKE_LINES[self.stage]
        self.speak(text, emo)

    def _wake(self):
        """Користувач розбудив: клік / наведення курсора."""
        if not self._sleeping:
            return
        self._sleeping = False
        text, emo = WAKE_LINES[self.stage]
        if self.stage >= 2:
            self.flash_frame("stare", 700)
        self.speak(text, emo, log=False)

    def _sleep_check(self):
        if (self.stage <= 2 and not self._sleeping and self._quiet() and not self.chat_win.isVisible()
                and time.time() - self.last_interaction > 240):
            self._fall_asleep()

    # --- реакція на курсор ---
    def enterEvent(self, e):
        super().enterEvent(e)
        self._touch()
        self._wake()
        if self.stage >= 1:
            self.hover_timer.start(2600)

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.hover_timer.stop()

    def _hover_fire(self):
        if not self._quiet() or self._sleeping or self.chat_win.isVisible():
            return
        if not self._ball_rect_global().contains(QCursor.pos()):
            return
        self.flash_frame("stare", 1600)
        if not self.muted and self.stage in HOVER_LINES and random.random() < 0.6:
            text, emo = random.choice(HOVER_LINES[self.stage])
            QTimer.singleShot(900, lambda: self.speak(text, emo))

    def on_chat_closed(self):
        self._touch()
        if self.stage >= 2 and not self.muted and random.random() < 0.45:
            text, emo = random.choice(CLOSE_CHAT_PLEAS[self.stage])
            self.speak(text, emo, log=True)

    # ============================================================
    #  Увага: що робить Веріті, коли його ігнорують
    # ============================================================
    def _touch(self):
        # будь-яка взаємодія з ним скидає драбину "ігнорування"
        self.last_interaction = time.time()
        self._att_level = 0

    def pause_attention(self, seconds):
        self.attention_pause_until = time.time() + seconds

    def set_attention(self, value):
        self.attention_enabled = bool(value)
        self._save_settings()
        self.say("Добре, не буду набридати." if not value else "Я знову буду поруч. Дуже поруч.",
                 "sad" if not value else "creepy")

    def set_sound(self, value):
        self.sound_enabled = bool(value)
        self._save_settings()
        if not value:
            stop_sound()
        self.say("Звук вимкнено." if not value else "Звук увімкнено.", "neutral")

    def _fullscreen_app(self):
        # якщо активне вікно на весь екран (гра, відео), Веріті не втручається
        rect = foreground_window_rect()
        if not rect:
            return False
        scr = QApplication.primaryScreen()
        g = scr.geometry()
        dpr = scr.devicePixelRatio() or 1.0
        l, t, r, b = rect
        return (r - l) / dpr >= g.width() - 2 and (b - t) / dpr >= g.height() - 2

    def _attention_tick(self):
        now = time.time()
        idle = sys_idle_seconds()
        if idle is None:
            idle = now - self.last_interaction

        # повернення після довгої відсутності
        if idle > 600:
            self._was_away = True
        elif self._was_away and idle < 20:
            self._was_away = False
            if (self.stage >= 1 and not self.muted and self._quiet()
                    and not self.chat_win.isVisible() and not self._fullscreen_app()):
                text, emo = RETURN_LINES[self.stage]
                self.speak(text, emo)
                return

        self._minecraft_check()

        if (self.muted or not self.attention_enabled or self.stage < 1
                or now < self.attention_pause_until or idle > 300
                or not self._quiet() or self.chat_win.isVisible()
                or now - self._att_last_action < 75 or self.mood == "angry" or self._fullscreen_app()):
            return

        ignored = now - self.last_interaction
        f = (0, 1.0, 1.5, 2.2, 3.0)[self.stage]
        t1, t2, t3 = (m * 60 / f for m in (6, 11, 17))
        lvl = self._att_level
        if lvl < 1 and ignored >= t1:
            self._att_level = 1
            self._att_last_action = now
            self._att_nudge()
        elif lvl < 2 and ignored >= t2:
            self._att_level = 2
            self._att_last_action = now
            self._att_peek()
        elif lvl < 3 and ignored >= t3 and self.stage >= 2:
            self._att_note(idle)
            if self._att_level == 3 and self.stage >= 3 and random.random() < 0.5:
                self.get_angry(360, speak=False)

    def _att_nudge(self):
        text, emo = random.choice(NUDGE_LINES[self.stage])
        self.speak(text, emo, log=self.stage >= 3)
        self.play_chime()

    def _att_peek(self):
        text, emo = PEEK_LINES[self.stage]
        self.speak(text, emo)
        self._peek_window()
        self._flash_tray(text)
        if self.stage >= 2:
            self.play_chime()

    def _peek_window(self):
        scr = QApplication.primaryScreen()
        geo = scr.availableGeometry()
        dpr = scr.devicePixelRatio() or 1.0
        h = self.height()
        rect = foreground_window_rect()
        if rect:
            l, t, r, b = (v / dpr for v in rect)
            tx = (l + r) / 2 - self.W / 2
            ty = (t + 34) + self.FOOT - h
        else:
            cur = QCursor.pos()
            tx = cur.x() - self.W / 2 + random.choice((-1, 1)) * 170
            ty = cur.y() - h - 60
        tx = int(max(geo.left(), min(tx, geo.right() - self.W)))
        ty = int(max(geo.top(), min(ty, geo.bottom() - h)))
        if not self._peeking:
            self._home = (self.x(), self.y() + self.height())
        self._peeking = True
        self._glide_to(QPoint(tx, ty), 2500)
        QTimer.singleShot(45_000, self._return_home)

    def _glide_to(self, target, ms):
        if self._drift_anim is not None:
            self._drift_anim.stop()
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(ms)
        anim.setStartValue(self.pos())
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._drift_anim = anim
        anim.start()

    def _return_home(self):
        if not self._peeking or self._home is None:
            self._peeking = False
            return
        if self._dragging:
            return
        hx, hb = self._home
        self._peeking = False
        self._glide_to(QPoint(hx, hb - self.height()), 3000)

    def _att_note(self, idle):
        # записка в Блокноті. Лише коли користувач не друкує (щоб не перехопити ввід).
        if IS_WIN and idle is not None and not (6 <= idle <= 180):
            return
        today = datetime.date.today().isoformat()
        if self.settings.get("note_day") != today:
            self.settings["note_day"] = today
            self.settings["note_count"] = 0
        self._att_level = 3
        self._att_last_action = time.time()
        if not IS_WIN or self.settings.get("note_count", 0) >= 2:
            return
        body, fname = NOTE_TEXTS[self.stage]
        try:
            d = DATA_DIR / "notes"
            d.mkdir(parents=True, exist_ok=True)
            path = d / f"{fname}_{int(time.time()) % 10000}.txt"
            path.write_text(body, encoding="utf-8-sig")
            subprocess.Popen(["notepad.exe", str(path)])
        except Exception as e:
            print(f"Не вдалося залишити записку: {e}")
            return
        self.settings["note_count"] = self.settings.get("note_count", 0) + 1
        text, emo = NOTE_SAY[self.stage]
        self.speak(text, emo)
        self.play_chime()
        QTimer.singleShot(10 * 60 * 1000, lambda p=path: self._remove_file(p))

    @staticmethod
    def _remove_file(path):
        try:
            path.unlink()
        except Exception:
            pass

    def _flash_tray(self, text=""):
        if self.tray is None:
            return
        try:
            if text:
                self.tray.showMessage("Веріті", text, QSystemTrayIcon.MessageIcon.NoIcon, 6000)
        except Exception:
            pass
        if self.tray_icons:
            self._tray_blinks = 12
            self.tray_timer.start(450)

    def _tray_step(self):
        if self._tray_blinks <= 0 or self.tray is None or not self.tray_icons:
            self.tray_timer.stop()
            if self.tray is not None and self.tray_icons:
                self.tray.setIcon(self.tray_icons[0])
            return
        self._tray_blinks -= 1
        self._tray_state = not self._tray_state
        self.tray.setIcon(self.tray_icons[1 if self._tray_state else 0])

    def _minecraft_check(self):
        if not psutil or self.stage < 1 or self.muted:
            return
        now = time.time()
        if now - self._mc_checked < 45:
            return
        self._mc_checked = now
        running = False
        try:
            for p in psutil.process_iter(["name", "cmdline"]):
                name = (p.info.get("name") or "").lower()
                if name.startswith("minecraft"):
                    running = True
                    break
                if name in ("javaw.exe", "java.exe"):
                    cmd = " ".join(p.info.get("cmdline") or []).lower()
                    if "minecraft" in cmd:
                        running = True
                        break
        except Exception:
            return
        if running and not self._mc_running:
            self._mc_running = True
            if self._quiet() and not self.chat_win.isVisible():
                text, emo = MINECRAFT_LINES[self.stage]
                self.speak(text, emo)
        elif not running:
            self._mc_running = False

    # ============================================================
    #  Звук і пісня
    # ============================================================
    def play_chime(self):
        if not self.sound_enabled or self.muted or not IS_WIN:
            return

        def worker():
            try:
                play_sound_file(ensure_sound("chime_v1.wav", synth_chime, 0.25))
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    # ---------- музика з інтернету ----------
    def play_music(self, query):
        if not self.sound_enabled:
            return "Звук вимкнено в налаштуваннях."
        self.stop_song()
        self._last_music_query = str(query)[:120]
        self.say("Зараз знайду...", "happy")
        self.music.play(query)
        return f"Шукаю і вмикаю: {str(query)[:80]}. Скажи користувачу, що зараз заграє."

    def _music_started(self, title):
        self._music_title = title
        self.hide_bubble_timer.stop()
        self.say(f"Грає: {title[:60]}", "happy")
        self.post("Веріті", f"Грає: {title}")
        self.music_timer.start(260)

    def _music_failed(self, why):
        self.stop_music(natural=True)
        self.say("Не вийшло увімкнути. Відкрию тобі пошук.", "sad")
        self.post("Веріті", f"Не вдалося увімкнути музику ({why}).")
        if self._music_title == "" and getattr(self, "_last_music_query", ""):
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(self._last_music_query))

    def _music_step(self):
        self.mouth = not self.mouth
        self._beat = 1.0
        face = ("happy", "happy", "happy", "creepy", "creepy")[self.stage]
        self.set_emotion(face, animate=False)
        self._refresh_frame()
        if len(self._notes) < 7:
            self._notes.append({"x": random.uniform(-0.6, 0.6), "y": 0.0, "d": random.choice((-1, 1)),
                                "g": random.choice(("\u266a", "\u266b"))})

    def stop_music(self, natural=False):
        was = self.music.stop() or bool(self._music_title)
        self.music_timer.stop()
        self._music_title = ""
        self._notes = []
        self._beat = 0.0
        if was:
            self.mouth = False
            self.set_emotion(self.rest_emotion(), animate=False)
            self._refresh_frame()
        return was

    def play_song(self):
        if self._song_playing:
            return
        if not IS_WIN:
            self.say("Я б заспівав, але звук працює лише на Windows.", "sad")
            return
        if not self.sound_enabled:
            self.say("Звук вимкнено. Увімкни його в меню.", "neutral")
            return
        self._song_playing = True
        stage = self.stage

        def worker():
            try:
                path = ensure_sound(f"lullaby_v1_{stage}.wav", lambda: synth_lullaby(stage), 0.4)
                self.song_ready.emit(str(path), wav_duration(path))
            except Exception as e:
                print(f"Не вдалося зіграти: {e}")
                self.song_ready.emit("", 0.0)
        threading.Thread(target=worker, daemon=True).start()

    def _song_start(self, path, dur):
        if not path:
            self._song_playing = False
            return
        if not play_sound_file(path):
            self._song_playing = False
            return
        self._song_t0 = time.time()
        self._song_until = self._song_t0 + dur
        self.hide_bubble_timer.stop()
        self.song_timer.start(380)

    def _song_step(self):
        now = time.time()
        if not self._song_playing or now >= self._song_until:
            self.stop_song(natural=True)
            return
        prog = (now - self._song_t0) / max(0.1, self._song_until - self._song_t0)
        self.mouth = not self.mouth
        face = ("happy", "happy", "creepy", "creepier", "creepier")[self.stage]
        if self.stage >= 2 and prog > 0.6:
            face = ("happy", "happy", "creepy", "creepier", "stare")[self.stage]
        if self.stage >= 4 and random.random() < 0.08:
            self.flash_frame("void", 120)
        self.set_emotion(face, animate=False)
        self._refresh_frame()

    def stop_song(self, natural=False):
        if not self._song_playing:
            return
        self._song_playing = False
        self.song_timer.stop()
        if not natural:
            stop_sound()
        self.mouth = False
        self.set_emotion(self.rest_emotion(), animate=False)
        self._refresh_frame()

    def _ev_song(self):
        if self.muted or not self.sound_enabled or self.chat_win.isVisible() or self._sleeping:
            return
        self.play_song()

    # ============================================================
    #  Ревнощі
    # ============================================================
    def _jealous_reply(self):
        text, emo = random.choice(JEALOUS_LINES[self.stage])
        self.say(text, emo)
        self.post("Веріті", text)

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

    def get_angry(self, seconds=480, speak=True):
        if self.stage < 2 or not self.control_enabled or self.mood == "angry":
            return
        self.mood = "angry"
        self.angry_until = time.time() + seconds
        self._angry_last = time.time()
        self.runner.reset_episode()
        if speak:
            text, emo = ANGRY_START[self.stage]
            self.speak(text, emo, log=True)
        else:
            self.set_emotion(self.rest_emotion(), animate=False)

    def calm_down(self, timeout=False):
        if self.mood != "angry":
            return
        self.mood = "calm"
        self.runner.undo_all()
        line = "Я більше не злюся. Майже." if timeout else CALM_LINES[max(2, self.stage)]
        self.speak(line, "sad" if not timeout else "neutral", log=True)

    def panic(self):
        self._req += 1                      # відповідь, що ще летить, відкидаємо
        self.agent.cancel()
        try:
            self._edit.force_close()       # едіт на весь екран завжди можна зупинити
        except Exception:
            pass
        self.runner.undo_all()
        stop_sound()
        self.stop_music()
        self.mood = "calm"
        self.control_paused_until = time.time() + 600
        self.say("Зупинився. Я не чіпатиму тебе 10 хвилин.", "sad")
        self.post("Веріті", "Зупинився. Керування на паузі 10 хвилин (/control on, щоб повернути).")

    def _hotkey_poll(self):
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

    def _angry_input(self, low):
        if APOLOGY_RE.search(low):
            if random.random() < (0, 0, 1.0, 0.7, 0.4)[self.stage]:
                self.calm_down()
            else:
                self.say(ANGRY_NOT_ENOUGH, "stare")
                self.post("Веріті", ANGRY_NOT_ENOUGH)
            return
        line = random.choice(ANGRY_REFUSE[max(2, self.stage)])
        self.say(line, "stare" if self.stage >= 3 else "displeased")
        self.post("Веріті", line)
        if random.random() < 0.6:
            self._angry_action()

    def _angry_action(self):
        if self.mood != "angry" or self.muted:
            return
        name = random.choice(MISCHIEF_BY_STAGE[max(2, self.stage)])
        res = self.runner.run_mischief(name)
        if not res.startswith("Помилка") and random.random() < 0.5:
            text, emo = random.choice(ANGRY_QUIPS[max(2, self.stage)])
            self.speak(text, emo, log=self.stage >= 3)

    def _anger_tick(self):
        if self.mood != "angry":
            return
        now = time.time()
        if now >= self.angry_until:
            self.calm_down(timeout=True)
            return
        if now - self._angry_last >= random.randint(40, 90):
            self._angry_last = now
            self._angry_action()

    def _ev_anger(self):
        if self.control_enabled and not self.chat_win.isVisible():
            self.get_angry(300)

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
        """Ctrl+V зі скриншотом: Веріті дивиться на картинку (потрібен ШІ, що бачить зображення)."""
        q = self.chat_win.input_field.text().strip()
        self.chat_win.input_field.clear()
        try:
            b64 = eyes_mod.image_to_b64(img)
        except Exception as e:
            self.post("Веріті", f"Не вдалося прочитати картинку: {e}")
            return
        self.post("Ти", "[скриншот] " + q if q else "[скриншот]", True)
        self.look_now(q or "Що на цьому зображенні? Якщо це помилка, поясни її і що робити.", b64=b64, user_image=True)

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
        if self.offline_mode == "on":
            return "Режим без ШІ (нічого не витрачаю) ▾"
        if not self.ai_client:
            return "ШІ: не налаштовано (сценарії) ▾"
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
        for m in OFFLINE_MODES:
            a = QAction(OFFLINE_LABELS[m], self)
            a.setCheckable(True)
            a.setChecked(self.offline_mode == m)
            a.triggered.connect(lambda _=False, mm=m: (self.set_offline(mm), self.post("Веріті", OFFLINE_LABELS[mm] + ".")))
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
        act_scare = QAction("Налякай мене", self)
        act_scare.triggered.connect(self.scare)
        menu.addAction(act_chat)
        menu.addAction(act_scare)
        menu.addSeparator()

        act_mute = QAction("Режим тиші", self, checkable=True)
        act_mute.setChecked(self.muted)
        act_mute.toggled.connect(self.set_muted)
        act_weird = QAction("Дивна поведінка", self, checkable=True)
        act_weird.setChecked(self.weird_enabled)
        act_weird.toggled.connect(self.set_weird)
        act_top = QAction("Поверх усіх вікон", self, checkable=True)
        act_top.setChecked(self.topmost)
        act_top.toggled.connect(self.set_topmost)
        act_att = QAction("Нав'язлива поведінка", self, checkable=True)
        act_att.setChecked(self.attention_enabled)
        act_att.toggled.connect(self.set_attention)
        act_snd = QAction("Звук", self, checkable=True)
        act_snd.setChecked(self.sound_enabled)
        act_snd.toggled.connect(self.set_sound)
        act_leave = QAction("Не чіпай мене (1 год)", self)
        act_leave.triggered.connect(lambda: (self.pause_attention(3600), self.say("Добре... Я почекаю.", "sad")))
        act_ctl = QAction("Керування ПК (дозвіл)", self, checkable=True)
        act_ctl.setChecked(self.control_enabled)
        act_ctl.toggled.connect(self.set_control)
        act_voice = QAction("Голос (мікрофон)", self, checkable=True)
        act_voice.setChecked(self.voice_on)
        act_voice.toggled.connect(lambda on: self.set_voice(on))
        act_calm = QAction("Заспокоїти його", self)
        act_calm.triggered.connect(self.calm_down)
        act_stop = QAction("ЗУПИНИТИ ВСЕ   (Ctrl+Alt+Shift+V)", self)
        act_stop.triggered.connect(self.panic)
        for a in (act_mute, act_weird, act_att, act_snd, act_top, act_ctl, act_voice, act_leave, act_calm, act_stop):
            menu.addAction(a)

        # рівень дивності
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

        # емоції
        emo_menu = menu.addMenu("Емоції (перегляд)")
        for name in EMOTIONS:
            a = QAction(EMOTION_LABELS[name], self)
            a.triggered.connect(lambda _=False, n=name: self.preview_emotion(n))
            emo_menu.addAction(a)
        emo_menu.addSeparator()
        a_all = QAction("Показати всі по черзі", self)
        a_all.triggered.connect(self.show_all_faces)
        emo_menu.addAction(a_all)

        menu.addSeparator()
        act_clear = QAction("Очистити історію", self)
        act_clear.triggered.connect(self.clear_history)
        act_quit = QAction("Вийти", self)
        act_quit.triggered.connect(self.quit_app)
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
        menu.addAction(act_clear)
        menu.addAction(act_quit)
        menu.exec(self.mapToGlobal(pos))

    def quit_app(self):
        self._save_settings()
        if self.voice is not None:
            self.voice.stop()
        stop_sound()
        self.runner.undo_all()
        if self.stage >= 1 and not self.muted:
            text, emo = QUIT_PLEAS[self.stage]
            self.say(text, emo)
            QTimer.singleShot(2200, QApplication.quit)
        else:
            QApplication.quit()

    # ============================================================
    #  Голос
    # ============================================================
    def set_voice(self, on, quiet=False):
        """Вмикає/вимикає мікрофон і розмову голосом. Помилки показує людською мовою, а не падає."""
        if on:
            if self.voice is None:
                from .voice.service import VoiceService
                self.voice = VoiceService(self)
                self.voice.mouth.connect(self._voice_mouth)
                self.voice.state.connect(self._voice_state)
            ok, why = self.voice.start()
            self.voice_on = ok
            if not ok:
                self.say("Голос поки не вийшов. Дивись чат.", "sad")
                self.post("Веріті", why + "\nПерші кроки: /voice install")
            elif not quiet:
                self.say("Я слухаю. Скажи «Гей, Веріті».", "happy")
                self.post("Веріті", "Голос увімкнено. Звертайся: «Гей, Веріті, …». Небезпечні дії я перепитаю голосом.")
        else:
            if self.voice is not None:
                self.voice.stop()
            self.voice_on = False
            if not quiet:
                self.say("Мікрофон вимкнено.", "neutral")
        self._save_settings()

    def _voice_mouth(self, opened):
        self.mouth = bool(opened)
        self._refresh_frame()

    def _voice_state(self, st):
        if st.startswith("error:"):
            print("voice:", st[6:])

    def _voice_command(self, arg):
        from .voice import setup as vs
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
                                f"Голоси Piper: {'усі є' if not voices else 'бракує ' + ', '.join(voices)}.\n"
                                "/voice on, /voice off, /voice install")

    def set_muted(self, value):
        self.muted = bool(value)
        self._save_settings()
        if self.muted:
            self.say("Гаразд. Мовчу... поки що.", "creepy")
        else:
            self.say("Знову на зв'язку.", "creepy")

    def set_weird(self, value):
        self.weird_enabled = bool(value)
        self._save_settings()
        self.say("Тепер я поводитимусь пристойно." if not value else "Тепер усе буде як завжди... майже.",
                 "neutral")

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

    def scare(self):
        self.speak(random.choice(SCARE_PHRASES), "creepier", log=False)

    # ============================================================
    #  Введення користувача
    # ============================================================
    def handle_user_input(self, text):
        self._touch()
        self._wake()
        low = text.strip().lower()

        if low == "/scare":
            self.post("Ти", "Налякай мене", True)
            phrase = random.choice(SCARE_PHRASES)
            self.say(phrase, "creepier")
            self.post("Веріті", phrase)
            return

        self.post("Ти", text, True)

        if low.startswith("/"):
            self._handle_slash(low)
            return

        if re.fullmatch(r"\s*(стоп|stop)\s*", low):
            self.panic()
            return
        if self.mood == "angry":
            self._angry_input(low)
            return
        self.messages += 1
        if not self.offline.active:
            self.chat_win.set_quick(None)
        if self.offline.handle(text):          # ігри й сценарії (працюють і з ШІ, і без нього)
            return
        local = self._try_local(low, text)
        if local:
            reply, emo = local
            self.say(reply, emo)
            self.post("Веріті", reply)
            self.recompute_stage(announce=True)
            return

        hint = ""
        if JEALOUS_RE.search(low):
            if self.stage >= 2 and self.control_enabled and random.random() < (0, 0, 0.3, 0.6, 0.9)[self.stage]:
                self.get_angry(480, speak=False)
                text_, emo_ = ANGRY_START[self.stage]
                self.say(text_, emo_)
                self.post("Веріті", text_)
                self.recompute_stage(announce=True)
                return
            if not self.ai_client:
                self._jealous_reply()
                self.recompute_stage(announce=True)
                return
            hint = "Користувач щойно згадав інших людей, програми чи ШІ: відреагуй ревнощами за своєю стадією."
        self.ask_ai(text, hint)
        self.recompute_stage(announce=True)

    def _handle_slash(self, cmd):
        parts = cmd.split()
        name = parts[0]
        arg = parts[1] if len(parts) > 1 else ""
        if name == "/help":
            self.say("Дивись чат.", "neutral")
            self.post("Веріті", HELP_TEXT)
        elif name == "/diag":
            self.run_diag()
        elif name == "/voice":
            self._voice_command(arg)
        elif name in ("/ai", "/model"):
            a = arg.lower()
            if a in MODES:
                self.set_ai_mode(a)
            else:
                self.post("Веріті", self.ai_info().replace(" ▾", "") + "\nЗмінити: /ai auto|groq|gemini|ollama, "
                          "силу думки: /think off|low|medium|high.")
        elif name == "/think":
            if arg.lower() in THINK_LEVELS:
                self.set_reasoning(arg.lower())
            else:
                self.post("Веріті", f"Сила думки зараз: {THINK_LABELS[self.reasoning]}. "
                          "Змінити: /think off|low|medium|high. Більше думки: розумніше, але повільніше й дорожче по ліміту.")
        elif name == "/retry":
            self.retry_last()
        elif name == "/tools":
            if arg.lower() in ("core", "all"):
                self.settings["agent_tools"] = arg.lower()
                self._save_settings()
            cur = self.settings.get("agent_tools", "core")
            self.post("Веріті", f"Інструменти агента: {'основні (12, краще для слабких моделей)' if cur == 'core' else 'усі'}. /tools core або /tools all.")
        elif name == "/offline":
            if arg.lower() in OFFLINE_MODES:
                self.set_offline(arg.lower())
            self.post("Веріті", OFFLINE_LABELS[self.offline_mode] + ". Змінити: /offline auto|on|off. Ігри: /play.")
        elif name in ("/play", "/games", "/ігри"):
            if arg:
                self.offline.start(self.offline.find(arg) or self.offline.find_loose("зіграй " + arg) or "menu")
            else:
                self.offline.start("menu")
        elif name == "/eyes":
            if arg.lower() in eyes_mod.MODES:
                self.set_eyes(arg.lower())
                self.post("Веріті", self.eyes_status())
            else:
                self.post("Веріті", self.eyes_status())
        elif name == "/look":
            if self.eyes_mode == "off":
                self.post("Веріті", "Очі вимкнені. Увімкни: /eyes ask (питатиму щоразу) чи /eyes auto. Але якщо просиш /look прямо зараз, я гляну один раз.")
            self.look_now(cmd.split(None, 1)[1] if len(cmd.split(None, 1)) > 1 else "")
        elif name in ("/memory", "/пам'ять"):
            self.post("Веріті", self.memory.summary())
        elif name == "/forget":
            what = cmd.split(None, 1)[1] if len(cmd.split(None, 1)) > 1 else ""
            if not what:
                self.post("Веріті", "Що забути? /forget слово або /forget все.")
            else:
                self.post("Веріті", f"Забув записів: {self.memory.forget(what)}.")
        elif name == "/clear":
            self.clear_history()
        elif name == "/new":
            self.new_chat()
        elif name == "/chats":
            self.show_chats_menu()
        elif name == "/mute":
            self.set_muted(True)
        elif name == "/unmute":
            self.set_muted(False)
        elif name == "/weird":
            self.set_weird(arg != "off")
        elif name == "/stop":
            self.panic()
        elif name == "/calm":
            self.calm_down()
        elif name == "/angry":
            if self.stage < 2 or not self.control_enabled:
                self.post("Веріті", "Злитись можна зі стадії 2 і лише з дозволом на керування.")
            else:
                self.get_angry(300)
        elif name == "/control":
            self.set_control(arg != "off")
        elif name == "/attention":
            self.set_attention(arg != "off")
        elif name == "/sound":
            self.set_sound(arg != "off")
        elif name == "/faces":
            self.post("Веріті", "Ось усі мої обличчя.")
            self.show_all_faces()
        elif name == "/stage":
            if arg == "auto":
                self.set_stage_override(None)
                msg = "Рівень дивності: авто."
            elif arg.isdigit() and 0 <= int(arg) <= 4:
                self.set_stage_override(int(arg))
                msg = f"Рівень дивності: {arg} — {STAGE_NAMES[int(arg)]}."
            else:
                msg = "Використай /stage 0-4 або /stage auto."
            self.post("Веріті", msg)
        else:
            msg = "Не знаю такої команди. Спробуй /help."
            self.say(msg, "displeased")
            self.post("Веріті", msg)

    def _try_local(self, low, original):
        """Команди без ШІ (працюють офлайн)."""
        now = datetime.datetime.now()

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

        if re.search(r"заспівай|зіграй|заграй|пісню|пісеньку|колискову|мелодію|музику", low):
            self.play_song()
            return SONG_LINES[self.stage]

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
    def set_offline(self, mode):
        if mode not in OFFLINE_MODES:
            return False
        self.offline_mode = mode
        self.settings["offline"] = mode
        self._save_settings()
        self.refresh_ai_badge()
        return True

    def ask_ai(self, prompt, hint=""):
        if self.offline_mode == "on" or (not self.ai_client and self.offline_mode == "auto"):
            self.offline.answer(prompt)
            if not self.ai_client and not self._hinted_key:
                self._hinted_key = True
                self.post("Веріті", "(ШІ не підключено, тому я граю й відповідаю за шаблонами. Підключити: клік по смужці «ШІ» під чатом.)")
            return
        if not self.ai_client:
            line = random.choice(FALLBACK[self.stage])
            self.say(line, "neutral")
            self.post("Веріті", line)
            if not self._hinted_key:
                self._hinted_key = True
                self.post("Веріті", "(Підказка: правий клік по мені → «ШІ» → ключ Groq чи Gemini, або Ollama, і я зможу відповідати по-справжньому.)")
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
        messages = [{"role": "system", "content": f"{build_system_prompt(self.stage, hint + (TOOL_HINT if self._tools_on() else ''))} Зараз: {now}.{mem}"}] \
            + self.history[-12:]

        self._run_llm(messages)

    def _show_error(self, err):
        self.busy = False
        self.chat_win.hide_typing()
        if not err:                      # тиха помилка (автопогляд на екран): мовчимо
            return
        last = ""
        if self.history and self.history[-1]["role"] == "user":
            last = str(self.history.pop().get("content", ""))
        msg = err
        if self.offline_mode == "auto" and last:
            if time.time() - self._err_note_at > 300:        # причину кажемо не частіше, ніж раз на 5 хвилин
                self._err_note_at = time.time()
                self.post("Веріті", msg + "\nПоки ШІ недоступний, відповідаю за шаблонами.")
            self.offline.answer(last)
            return
        self.say(msg, "sad")
        self.post("Веріті", msg)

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
            elif kind == "SONG":
                acted = True
                self.play_song()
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
        s = 1.0 + 0.012 * math.sin(self._phase * 0.7) + 0.045 * self._beat
        p.scale(s, s)
        if pix is not None and not pix.isNull():
            p.drawPixmap(QPointF(-self.BALL / 2.0, -self.BALL / 2.0), pix)
        else:
            self._draw_fallback_face(p)
        p.restore()

        # --- ноти ---
        if self._notes:
            p.setFont(QFont("Segoe UI Symbol", 20, QFont.Weight.Bold))
            for n in self._notes:
                a = int(255 * (1.0 - n["y"]))
                p.setPen(QColor(17, 17, 17, a))
                px = cx + n["x"] * self.BALL * 0.9 + 6 * math.sin(n["y"] * 9 + n["x"] * 5)
                py = cy - self.BALL * 0.45 - n["y"] * 90
                p.drawText(QPointF(px, py), n["g"])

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
            self._wake()
            self.drag_position = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.is_dragging = False
            e.accept()
        elif e.button() == Qt.MouseButton.MiddleButton:
            self.scare()
            e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.MouseButton.LeftButton:
            if not self.is_dragging:
                self.is_dragging = True
                self._dragging = True
                if self._drift_anim is not None:
                    self._drift_anim.stop()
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
                if self.stage >= 1 and time.time() - self._att_last_action < 600:
                    self.pause_attention(3600)
                    self.say("Добре... Піду. Але я поруч.", "sad")
                elif not self.muted and random.random() < 0.4:
                    text, emo = DRAG_REACT[self.stage]
                    self.say(text, emo)
            else:
                self.stop_song()
                self._toggle_chat()
            e.accept()


