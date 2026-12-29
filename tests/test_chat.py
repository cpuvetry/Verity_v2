import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from verity.ai import client
from verity.app.conversation import Conversation
from verity.character import speech
from verity.ui.chat import ChatWindow, to_html
from verity.ui.orb import Orb

app = QApplication.instance() or QApplication([])


def test_split_reply():
    assert speech.split_reply("[sa") == (None, "")
    assert speech.split_reply("[sad] Ох.") == ("sad", "Ох.")
    assert speech.split_reply("[EMO: happy]Привіт!") == ("happy", "Привіт!")
    assert speech.split_reply("<think>hmm") == (None, "")
    assert speech.split_reply("Без позначки") == (None, "Без позначки")
    assert speech.split_reply("[1] пункт") == (None, "[1] пункт")


def test_mouth_is_shut_in_pauses():
    typist, mouths = speech.Typist(), []
    for _ in range(40):
        typist.tick("Привіт. Так")
        mouths.append(typist.mouth_open)
    assert any(mouths) and not any(mouths[7:17]) and typist.shown == 11 and not mouths[-1]


def test_html_is_escaped():
    rich, codes = to_html('<img src="//evil/x">\n```py\na<b\n```')
    assert "<img" not in rich and codes == ["a<b"]


class FakeAi(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/bad"):
            self.send_error(401)
            return
        if self.path.startswith("/redirect"):
            self.send_response(307)
            self.send_header("Location", "/v1/chat/completions")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        for piece in ("[sad] Ох", ", привіт."):
            chunk = {"choices": [{"delta": {"content": piece}}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    http = ThreadingHTTPServer(("127.0.0.1", 0), FakeAi)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()


def run(conversation):
    deadline = time.time() + 30
    while conversation.timer.isActive():
        assert time.time() < deadline
        app.processEvents()
        time.sleep(0.005)


def test_reply_retry_and_error(server, tmp_path):
    chat, orb = ChatWindow(), Orb(tmp_path / "s.json")
    conversation = Conversation(chat, orb, client.Provider(server + "/v1", "m", "secret"))
    conversation.send("привіт")
    run(conversation)
    assert conversation.history[-1] == {"role": "assistant", "content": "Ох, привіт."}
    assert orb.emotion == "sad" and not orb.mouth_open and not chat.busy
    conversation.retry()
    run(conversation)
    assert [m["role"] for m in conversation.history] == ["user", "assistant"]
    conversation.provider = client.Provider(server + "/bad", "m", "secret")
    conversation.send("ще")
    run(conversation)
    assert conversation.history[-1]["role"] == "user" and "ключ" in chat.messages.itemAt(
        chat.messages.count() - 1).widget().raw


def test_stop_drops_the_late_reply(tmp_path):
    gate = threading.Event()

    def slow(provider, messages, cancel):
        gate.wait(5)
        yield "пізно"

    chat, orb = ChatWindow(), Orb(tmp_path / "s.json")
    conversation = Conversation(chat, orb, client.Provider("x", "m"), slow)
    conversation.send("а")
    conversation.stop()
    gate.set()
    app.processEvents()
    assert not chat.busy and [m["role"] for m in conversation.history] == ["user"]


def test_key_is_never_sent_somewhere_unsafe(server):
    for base in ("http://example.com/v1", server + "/redirect"):
        with pytest.raises(client.AiError):
            list(client.stream(client.Provider(base, "m", "secret"), [], threading.Event()))
    assert "secret" not in repr(client.Provider("x", "m", "secret"))


def test_long_message_is_not_cut_off():
    chat = ChatWindow()
    bubble = chat.add("дуже довге повідомлення, яке мусить переноситися на кілька рядків " * 3)
    chat.show()
    for _ in range(10):
        app.processEvents()
    assert bubble.height() >= bubble.heightForWidth(bubble.width()) > 40
    chat.close()
