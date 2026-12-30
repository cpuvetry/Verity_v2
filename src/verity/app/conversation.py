"""Connects the chat window, the AI client and the character."""
import json
import logging
import queue
import random
import threading

from PySide6.QtCore import QObject, QTimer

from verity.ai import client
from verity.character import initiative, prompt, speech
from verity.ui.note import Note

TICK_MS = 28
HISTORY = 12
CALM_AFTER_MS = 120_000
ENABLED_NOTICE = ("Тепер я зможу іноді писати першим. Запит іде до AI без твоєї дії, разом з останніми "
                  "повідомленнями розмови, і витрачає твій ліміт.")
log = logging.getLogger("verity")


def _for_model(message: dict) -> dict:
    """Its own past replies go back in the reply format, or the model drifts away from it."""
    if message["role"] != "assistant":
        return {"role": message["role"], "content": message["content"]}
    reply = {"situation": message.get("situation") or "normal",
             "emotion": message.get("emotion") or "neutral", "text": message["content"]}
    return {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)}


class Conversation(QObject):
    def __init__(self, chat, orb, provider=None, stream=client.stream):
        super().__init__(chat)
        self.chat, self.orb = chat, orb
        self.character = orb.character
        self._greeted = False
        self.provider = provider or client.from_env()
        self.stream = stream
        self.history: list[dict] = []  # in memory only for now
        self._cancel = threading.Event()
        self._events: queue.Queue = queue.Queue()
        self._bubble = None
        self._situation = None
        self._cancel_initiative = False
        self._muted, self._left = False, False  # "stop" or trouble; said goodbye
        self.note = Note()
        self.note.clicked.connect(self.toggle_chat)
        self.speak_timer = QTimer(self)
        self.speak_timer.setSingleShot(True)
        self.speak_timer.timeout.connect(self.speak_up)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.calm_timer = QTimer(self)
        self.calm_timer.setSingleShot(True)
        self.calm_timer.timeout.connect(lambda: orb.set_emotion("neutral"))
        orb.initiative_toggled.connect(self.initiative_toggled)
        orb.speak_now.connect(lambda: self.speak_up(test=True))
        self._wait()
        chat.sent.connect(self.send)
        chat.stop.connect(self.stop)
        chat.retry.connect(self.retry)
        orb.clicked.connect(self.toggle_chat)
        orb.frame_changed.connect(chat.face.setPixmap)
        chat.face.setPixmap(orb.sprites[orb.current_frame()])

    def toggle_chat(self):
        if self.chat.isVisible():
            self.chat.hide()
        else:
            self.note.hide()
            self.chat.open_beside(self.orb.geometry())
            self.greet()

    def greet(self):
        """He introduces himself once per run, always with the same words and without the AI."""
        if self._greeted or self.history:
            return
        self._greeted = True
        self.chat.add(prompt.GREETING)
        self.history.append({"role": "assistant", "content": prompt.GREETING, "emotion": "happy"})
        self.orb.set_emotion("happy")
        self.calm_timer.start(CALM_AFTER_MS)

    def send(self, text: str):
        self._greeted = True  # the chat was used; no late introduction
        self.chat.add(text, mine=True)
        self.character.user_wrote()
        self.character.times.set(unanswered=0)
        self.note.hide()
        self._left = initiative.is_goodbye(text)
        self._muted = self._muted or initiative.is_stop(text)
        self.history.append({"role": "user", "content": text})
        self._ask()

    def retry(self):
        if self._bubble is not None:
            self.chat.remove(self._bubble)
        if self.history and self.history[-1]["role"] == "assistant":
            self.history.pop()
        self._ask()

    def stop(self):
        self._finish()

    def initiative_toggled(self, on: bool):
        if on:
            self._muted = self._left = False
            self.chat.add(ENABLED_NOTICE)
            self.note.say(ENABLED_NOTICE, self.orb.geometry())
        self._wait()

    def _wait(self):
        self.speak_timer.start(int(initiative.delay_s() * 1000))

    def speak_up(self, test: bool = False):
        """Says something unprompted, or only looks. `test` skips the waiting rules, never a running reply."""
        self._wait()
        if self.timer.isActive():
            return
        times = self.character.times
        if not test:
            if self._muted or self._left or not self.orb.isVisible() or self.chat.input.text():
                return
            if not initiative.may_speak(self.character.settings, times) or initiative.fullscreen_app():
                return
            if random.random() < 0.5:  # often just a look: no words, no request
                self.orb.set_emotion(random.choice(("stare", "happy", "neutral")))
                self.calm_timer.start(CALM_AFTER_MS // 8)
                return
        initiative.spoke(times)
        self._ask(initiative.reason(any(m["role"] == "user" for m in self.history)))

    def _ask(self, reason: str = ""):
        self._cancel.set()
        self._cancel_initiative = bool(reason)
        self._cancel = threading.Event()
        self._events = queue.Queue()  # a fresh queue drops anything a stopped request still sends
        self._raw, self._done, self._error = "", False, None
        self._emotion, self._situation = None, None
        self.calm_timer.stop()
        self._typist = speech.Typist()
        self._bubble = None
        system = prompt.build(self.character)
        messages = [{"role": "system", "content": system}] + [_for_model(m) for m in self.history[-HISTORY:]]
        if reason:
            messages.append({"role": "user", "content": (
                "(Це не людина, а програма: людина зараз нічого не писала. Заговори першим, одне коротке "
                f"речення, не повторюйся: {reason}.)")})
            self.chat.retry_button.hide()  # "again" would redo the wrong message
        else:
            self.chat.set_busy(True, "думає…")
        threading.Thread(target=self._worker, args=(messages, self._events, self._cancel), daemon=True).start()
        self.timer.start(TICK_MS)

    def _worker(self, messages, events, cancel):
        try:
            for piece in self.stream(self.provider, messages, cancel):
                events.put(("text", piece))
            events.put(("done", None))
        except client.AiError as error:
            log.warning("AI request failed: %s", error)
            events.put(("error", str(error)))
        except Exception:
            log.exception("AI request crashed")
            events.put(("error", "Щось зламалося. Подробиці в логах."))

    def tick(self):
        while not self._events.empty():
            kind, value = self._events.get()
            if kind == "text":
                self._raw += value
            else:
                self._done, self._error = True, value
        if self._cancel_initiative:
            if self._done:
                self._deliver()
            return
        reply = speech.split_reply(self._raw, self._done)
        text = reply.text
        if reply.emotion or text:
            # No emotion next to some text means the model ignored the format: a calm face.
            self._situation = reply.situation
            self._emotion = self.character.allowed(reply.emotion, reply.situation)
            self.orb.set_emotion(self._emotion)
        shown = self._typist.tick(text)
        self.orb.set_mouth(self._typist.mouth_open)
        if shown:
            if self._bubble is None:
                self._bubble = self.chat.add(shown)
                self.chat.set_busy(True, "говорить")
            elif shown != self._bubble.raw:
                self._bubble.set_text(shown)
                self.chat.to_bottom()
        if self._done and self._typist.shown >= len(text):
            self._finish(self._error or ("" if text else "AI повернув порожню відповідь."))

    def _deliver(self):
        """An unprompted line arrives whole; if the request failed, nobody is bothered."""
        self.timer.stop()
        reply = speech.split_reply(self._raw, True)
        if self._error or not reply.text or reply.situation not in (None, "normal"):
            self.calm_timer.start(CALM_AFTER_MS)
            return
        emotion = self.character.allowed(reply.emotion, reply.situation)
        self.history.append({"role": "assistant", "content": reply.text, "emotion": emotion})
        self.chat.add(reply.text)
        self.chat.retry_button.hide()
        self._bubble = None
        times = self.character.times
        times.set(unanswered=initiative.count(times, "unanswered") + 1)
        self.character.replied()
        self.orb.set_emotion(emotion)
        self.calm_timer.start(CALM_AFTER_MS)
        if not self.chat.isVisible() and self.orb.isVisible():
            self.note.say(reply.text, self.orb.geometry())

    def _finish(self, error: str = ""):
        if self._situation not in (None, "normal"):
            self._muted = True
        self._wait()
        self._cancel.set()
        self.timer.stop()
        self.orb.set_mouth(False)
        self.chat.set_busy(False)
        if self._bubble is not None:
            self.history.append({"role": "assistant", "content": self._bubble.raw,
                                 "emotion": self._emotion, "situation": self._situation})
            self.character.replied()
        self.calm_timer.start(CALM_AFTER_MS)
        if error:
            self.chat.add(error)
        self.chat.retry_button.setVisible(True)
