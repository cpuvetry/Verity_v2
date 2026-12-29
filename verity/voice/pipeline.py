# -*- coding: utf-8 -*-
"""Голосовий цикл Веріті: почув → зрозумів, чи це до нього → подумав → відповів. Усе, що залежить від заліза
(мікрофон, Whisper, Piper), приходить ззовні, тому цикл тестується з фейками."""
import time
from dataclasses import dataclass

from .text import detect_lang, norm, parse_yes_no, short_confirm_question, split_wake

STOP_WORDS = {"стоп", "замовкни", "тихо", "досить", "мовчи", "stop", "quiet", "shut up", "enough"}
FOLLOW_UP_S = 10.0          # після відповіді можна говорити без «Веріті» цей час
CONFIRM_RETRIES = 1         # скільки разів перепитати, якщо відповідь незрозуміла


@dataclass
class Reply:
    text: str
    emotion: str = "happy"


class VoiceLoop:
    """
    think(text, lang) -> Reply | str      мозок: локальний роутер / агент / нейронка
    speak(text, lang, emotion)            озвучка (блокує до кінця або до stop_speaking)
    listen_once(timeout) -> str | None    чекає одну фразу БЕЗ слова-виклику (для підтверджень)
    stop_speaking()                       обірвати озвучку
    clock()                               для тестів
    """

    def __init__(self, think, speak, listen_once, stop_speaking=lambda: None, clock=time.monotonic,
                 wake_required=True, on_event=lambda kind, data=None: None):
        self.think, self.speak, self.listen_once = think, speak, listen_once
        self.stop_speaking, self.clock = stop_speaking, clock
        self.wake_required = wake_required
        self.on_event = on_event
        self.talking = False
        self._open_until = 0.0
        self.last_lang = "uk"
        self.extra_names = lambda: ()

    # ---------- стан розмови ----------
    def _conversation_open(self):
        return self.clock() < self._open_until

    def _keep_open(self):
        self._open_until = self.clock() + FOLLOW_UP_S

    # ---------- вхід: розпізнаний текст ----------
    def on_text(self, text, lang=None, force=False):
        """Повертає True, якщо Веріті відреагував. Чужі розмови поруч ігноруються."""
        raw = (text or "").strip()
        if not raw:
            return False
        low = norm(raw)
        if self.talking:                                  # перебив: тільки команда замовкнути
            if low in STOP_WORDS or any(w in low.split() for w in ("стоп", "замовкни", "stop")):
                self.stop_speaking()
                self.on_event("barge_in")
                return True
            return False
        woke, command = split_wake(raw, extra_names=self.extra_names())
        if self.wake_required and not woke and not force and not self._conversation_open():
            return False
        if not woke:
            command = raw.strip()
        self.last_lang = lang or detect_lang(raw)
        if not command:                                   # просто «Веріті?»
            self.on_event("wake")
            self._say(Reply("Слухаю." if self.last_lang == "uk" else "I'm listening.", "happy"))
            self._keep_open()
            return True
        if command in STOP_WORDS:
            return True
        self.on_event("heard", command)
        self.on_event("thinking")
        try:
            rep = self.think(command, self.last_lang)
        except Exception as e:                            # мозок не має валити голосовий цикл
            rep = Reply("Щось пішло не так, але я тут." if self.last_lang == "uk" else "Something broke, but I'm here.", "sad")
            self.on_event("error", str(e))
        if isinstance(rep, str):
            rep = Reply(rep)
        if rep and rep.text:
            self._say(rep)
        self._keep_open()
        return True

    def _say(self, rep):
        self.talking = True
        self.on_event("speaking", rep)
        try:
            self.speak(rep.text, self.last_lang, rep.emotion)
        finally:
            self.talking = False
            self.on_event("idle")

    # ---------- підтвердження небезпечних дій ----------
    def confirm(self, prompt_text):
        """Голосове «точно?». Правило безпеки: тиша, незрозуміла відповідь або помилка = НІ."""
        lang = self.last_lang
        q = short_confirm_question(prompt_text)
        ask = (q + " Підтверджуєш? Скажи «так» або «ні».") if lang == "uk" else (q + " Confirm? Say yes or no.")
        for attempt in range(CONFIRM_RETRIES + 1):
            self._say(Reply(ask if attempt == 0 else ("Не зрозумів. Так чи ні?" if lang == "uk" else "Didn't catch that. Yes or no?"), "neutral"))
            try:
                ans = self.listen_once(8.0)
            except Exception:
                return False
            if ans is None:
                self.on_event("confirm", "timeout")
                return False
            verdict = parse_yes_no(ans)
            if verdict is not None:
                self.on_event("confirm", verdict)
                return verdict
        self.on_event("confirm", "unclear")
        return False
