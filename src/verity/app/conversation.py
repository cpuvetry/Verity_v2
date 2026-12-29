"""Connects the chat window, the AI client and the character."""
import logging
import queue
import threading

from PySide6.QtCore import QObject, QTimer

from verity.ai import client
from verity.character import speech

TICK_MS = 28
HISTORY = 12
log = logging.getLogger("verity")


class Conversation(QObject):
    def __init__(self, chat, orb, provider=None, stream=client.stream):
        super().__init__(chat)
        self.chat, self.orb = chat, orb
        self.provider = provider or client.from_env()
        self.stream = stream
        self.history: list[dict] = []  # in memory only for now
        self._cancel = threading.Event()
        self._events: queue.Queue = queue.Queue()
        self._bubble = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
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
            self.chat.open_beside(self.orb.geometry())

    def send(self, text: str):
        self.chat.add(text, mine=True)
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

    def _ask(self):
        self._cancel = threading.Event()
        self._events = queue.Queue()  # a fresh queue drops anything a stopped request still sends
        self._raw, self._done, self._error = "", False, None
        self._typist = speech.Typist()
        self._bubble = None
        messages = [{"role": "system", "content": speech.SYSTEM_PROMPT}] + self.history[-HISTORY:]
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
        mood, text = speech.split_reply(self._raw)
        if mood:
            self.orb.set_emotion(mood)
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

    def _finish(self, error: str = ""):
        self._cancel.set()
        self.timer.stop()
        self.orb.set_mouth(False)
        self.chat.set_busy(False)
        if self._bubble is not None:
            self.history.append({"role": "assistant", "content": self._bubble.raw})
        if error:
            self.chat.add(error)
        self.chat.retry_button.setVisible(True)
