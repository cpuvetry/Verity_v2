# -*- coding: utf-8 -*-
"""Голосовий сервіс: мікрофон → Whisper → (той самий мозок, що й чат) → Piper.
Весь мозок (роутер, агент, нейронка, ігри, слеш-команди) працює через orb.handle_user_input,
тому голос уміє рівно те саме, що й чат, без дублювання логіки."""
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from . import setup as vsetup
from .backends import AutoSTT, Speaker
from .mic import MicStream, normalize_pcm
from .pipeline import Reply, VoiceLoop
from .text import speakable, spoken_math

THINK_TIMEOUT_S = 90.0      # агент із кількома кроками може думати довго
SETTLE_S = 0.8              # після першої репліки трохи чекаємо наступні (кілька повідомлень поспіль)


class _Pending:
    def __init__(self):
        self.parts, self.first, self.lock = [], threading.Event(), threading.Lock()

    def add(self, text):
        with self.lock:
            self.parts.append(text)
        self.first.set()

    def collect(self, timeout):
        if not self.first.wait(timeout):
            return ""
        time.sleep(SETTLE_S)
        with self.lock:
            return " ".join(self.parts)


class VoiceService(QObject):
    submit = Signal(str)        # потік розпізнавання → потік GUI (handle_user_input)
    mouth = Signal(bool)        # рот смайлика за гучністю озвучки
    state = Signal(str)         # idle | listening | thinking | speaking | off | error:<текст>

    def __init__(self, orb, stt=None, speaker=None, mic_factory=MicStream, device=None):
        super().__init__()
        self.orb = orb
        self.stt = stt or AutoSTT(orb)
        self.speaker = speaker or Speaker(on_level=lambda lv: self.mouth.emit(lv > 0.25), settings_fn=lambda: orb.settings)
        self.mic_factory, self.device = mic_factory, device
        self.loop = VoiceLoop(self._think, self._speak, self._listen_once, stop_speaking=self.speaker.stop,
                              on_event=self._event)
        self.loop.extra_names = lambda: (orb.profile['name'],)
        self.submit.connect(orb.handle_user_input)
        self._utt = queue.Queue(maxsize=4)
        self._answers = queue.Queue()
        self._awaiting = False
        self._pending = None
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._brain_busy = False
        self._mic = None
        self._force_next = False
        self._running = False
        self._thread = None

    # ---------- запуск / зупинка ----------
    def start(self):
        """Повертає (True, '') або (False, причина, яку можна показати користувачу)."""
        if self._running:
            return True, ""
        miss = vsetup.missing_packages()
        if miss:
            return False, "Для голосу не вистачає пакетів: " + ", ".join(miss) + ". Встанови: pip install " + " ".join(miss)
        try:
            self._mic = self.mic_factory(self._on_utterance, device=self.device, is_muted=self._muted, on_level=self._on_level)
            self._mic.start()
        except Exception as e:
            self._mic = None
            return False, f"Мікрофон недоступний: {e}"
        self._running = True
        self._thread = threading.Thread(target=self._stt_loop, daemon=True)
        self._thread.start()
        threading.Thread(target=self._preload, daemon=True).start()
        return True, ""

    def _preload(self):
        """Модель розпізнавання вантажимо одразу, а не на першій фразі (тоді здається, що нічого не відбувається)."""
        try:
            self.state.emit("loading")
            if hasattr(self.stt, "load"):
                self.stt.load()
            self.state.emit("ready")
        except Exception as e:
            self.state.emit(f"error:Не вдалося завантажити модель розпізнавання: {e}")

    def stop(self):
        self._running = False
        if self._mic:
            try:
                self._mic.stop()
            except Exception:
                pass
            self._mic = None
        self.speaker.stop()
        self.state.emit("off")

    @property
    def running(self):
        return self._running

    def _muted(self):
        # поки Веріті говорить, мікрофон «глухий», щоб він не слухав сам себе
        return self.loop.talking or getattr(self.orb, "muted", False)

    # ---------- розпізнавання ----------
    def _on_level(self, lvl):
        now = time.monotonic()
        if now - getattr(self, "_lvl_t", 0) > 0.2:
            self._lvl_t = now
            self.state.emit(f"level:{lvl:.0f}")

    def self_test(self):
        """/voice test: пише 4 секунди й показує рівень та що розпізнав (або точну помилку)."""
        note = self.orb._voice_note.emit
        if not (self._running and self._mic and hasattr(self._mic, "ptt_start")):
            note("Голос вимкнено. Спершу /voice on.")
            return

        def work():
            import array
            note("Тест: говори щось 4 секунди (наприклад «Гей, Веріті, привіт»)…")
            self._mic.ptt_start()
            time.sleep(4)
            pcm = self._mic.ptt_stop()
            a = array.array("h", pcm)
            peak = max(max(a), -min(a)) if a else 0
            if peak < 300:
                note(f"Мікрофон майже нічого не чує (пік {peak} із 32767). Не той мікрофон або вимкнений звук у Windows. Спробуй /voice mic.")
                return
            note(f"Рівень нормальний (пік {peak}). Розпізнаю…")
            try:
                text, lang = self.stt.transcribe(normalize_pcm(pcm))
                note(f"Розпізнав [{getattr(self.stt, 'last', '')}, {lang}]: «{text or '— нічого'}»")
            except Exception as e:
                note(f"Помилка розпізнавання: {type(e).__name__}: {e}")
        threading.Thread(target=work, daemon=True).start()

    def listen_next(self):
        """Наступна почута фраза виконується без слова-виклику (гаряча клавіша виклику)."""
        self._force_next = True
        if self._mic:
            self._mic.seg.reset()

    def ptt_down(self):
        if self._running and self._mic and hasattr(self._mic, "ptt_start") and not self._mic.ptt and not self.loop.talking:
            self._mic.ptt_start()
            self.state.emit("ptt")

    def ptt_up(self):
        if self._mic and getattr(self._mic, "ptt", False):
            pcm = self._mic.ptt_stop()
            if len(pcm) > 16000 * 2 * 0.25:
                self._on_utterance((pcm, True))
            self.state.emit("listening")

    def _on_utterance(self, pcm):
        try:
            self._utt.put_nowait(pcm)
        except queue.Full:
            pass                                    # перевантаження: краще втратити фразу, ніж зависнути

    def _stt_loop(self):
        while self._running:
            try:
                pcm = self._utt.get(timeout=0.5)
            except queue.Empty:
                continue
            force = isinstance(pcm, tuple)
            if force:
                pcm = pcm[0]
            if self._force_next:
                force, self._force_next = True, False
            try:
                text, lang = self.stt.transcribe(normalize_pcm(pcm))
            except Exception as e:
                self.state.emit(f"error:{e}")
                continue
            if not text:
                continue
            self.state.emit("heard:" + text)
            if self._awaiting:                      # це відповідь на «підтверджуєш?»
                self._answers.put(text)
            elif not self._brain_busy:
                self._brain_busy = True
                self._pool.submit(self._handle, text, lang, force)

    def _handle(self, text, lang, force=False):
        try:
            self.loop.on_text(text, lang, force=force)
        finally:
            self._brain_busy = False

    # ---------- мозок ----------
    def _think(self, command, lang):
        pend = _Pending()
        self._pending = pend
        self.orb.runner.voice_confirm = self.loop.confirm      # небезпечні дії питають і голосом
        try:
            self.submit.emit(spoken_math(command))             # виконається в потоці GUI
            text = speakable(pend.collect(THINK_TIMEOUT_S))
        finally:
            self._pending = None
            self.orb.runner.voice_confirm = None
        return Reply(text, "happy") if text else None

    def on_bot_post(self, text):
        """Викликається з orb.post для реплік Веріті, поки чекаємо відповідь на голосову команду."""
        if str(text).lstrip().startswith("("):                         # «(підказка…)» службова, не репліка
            return
        p = self._pending
        if p is not None:
            p.add(text)
        elif self._running and not self._brain_busy:                   # відповідь на текстове повідомлення: теж озвучуємо
            clean = speakable(text)
            if clean:
                self._brain_busy = True
                self._pool.submit(self._say_plain, clean)

    def _say_plain(self, text):
        try:
            from .text import detect_lang
            self.loop.last_lang = detect_lang(text)
            self.loop._say(Reply(text, "happy"))
        finally:
            self._brain_busy = False

    # ---------- озвучка / слухання ----------
    def _speak(self, text, lang, emotion):
        if getattr(self.orb, "muted", False):
            return
        self.speaker.speak(text, lang, emotion)

    def _listen_once(self, timeout):
        while not self._answers.empty():
            self._answers.get_nowait()
        self._awaiting = True
        try:
            return self._answers.get(timeout=timeout)
        except queue.Empty:
            return None
        finally:
            self._awaiting = False

    def _event(self, kind, data=None):
        if kind in ("wake", "heard"):
            self.state.emit("listening")
        elif kind == "thinking":
            self.state.emit("thinking")
        elif kind == "speaking":
            self.state.emit("speaking")
        elif kind == "idle":
            self.state.emit("listening" if self._running else "off")
