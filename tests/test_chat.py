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
from verity.character import prompt, speech
from verity.ui.chat import ChatWindow, to_html
from verity.ui.orb import Orb
from test_orb import make_orb

app = QApplication.instance() or QApplication([])


def test_split_reply():
    full = '{"situation": "normal", "emotion": "sad", "text": "Ох.\\n\\"Так\\" \\ud83d\\ude00"}'
    end = speech.split_reply(full, done=True)
    assert end == ("sad", "normal", 'Ох.\n"Так" \U0001F600')
    # However the stream is cut, the person sees a clean beginning of the final text and no JSON.
    for cut in range(len(full)):
        assert end.text.startswith(speech.split_reply(full[:cut]).text), full[:cut]
    assert speech.split_reply('```json\n' + full + '\n```', done=True) == end
    assert speech.split_reply('<think>{"text": "ні"}</think>' + full, done=True) == end
    assert speech.split_reply('{"situation": "хтозна", "text": "а"}').situation is None
    assert speech.split_reply('{"situation": "weird", "text": "а"}').situation == "unsure"
    assert speech.split_reply("Без формату", done=True) == (None, None, "Без формату")
    assert speech.split_reply('{"a": 1}', done=True).text == '{"a": 1}'
    assert speech.split_reply('```py\nx\n```', done=True).text == '```py\nx\n```'
    assert speech.split_reply('{"emotion": "sad", "te', done=True).text == ""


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
        for piece in ('{"situation": "normal", "emotion": "sad", "text": "Ох', ', привіт."}'):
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
    chat, orb = ChatWindow(), make_orb(tmp_path)
    conversation = Conversation(chat, orb, client.Provider(server + "/v1", "m", "secret"))
    conversation.send("привіт")
    run(conversation)
    assert conversation.history[-1]["content"] == "Ох, привіт."
    assert orb.character.times.get("last_user_message_at") and conversation.calm_timer.isActive()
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

    chat, orb = ChatWindow(), make_orb(tmp_path)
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


def test_faces_by_mode_and_stage(tmp_path):
    state = make_orb(tmp_path).character
    assert state.mode == "verity" and state.allowed("grin") == "neutral"
    state.chosen_stage = 4
    assert state.stage == 2 and state.allowed("grin") == "grin" and state.allowed("void") == "neutral"
    state.set_mode("creepy")
    assert state.allowed("void") == "void"
    for situation in ("serious", "danger", "unsure"):
        assert state.allowed("grin", situation) == "neutral" and state.allowed("sad", situation) == "sad"
    state.set_mode("sunny")
    assert state.stage == 0 and state.allowed("creepy") == "neutral"
    assert "grin" not in prompt.build(state) and "Сонячна" in prompt.build(state)
    state.settings.data["mode"] = ["junk"]
    assert state.mode == "verity"


def test_greeting_once_and_history_keeps_the_format(tmp_path):
    seen = []

    def plain(provider, messages, cancel):
        seen.extend(messages)
        yield "102."

    chat, orb = ChatWindow(), make_orb(tmp_path)
    conversation = Conversation(chat, orb, client.Provider("x", "m"), plain)
    conversation.toggle_chat()
    conversation.toggle_chat()
    conversation.toggle_chat()
    assert [m["content"] for m in conversation.history] == [prompt.GREETING]
    orb.set_emotion("sad")
    conversation.send("17 на 6?")
    run(conversation)
    assert json.loads(seen[1]["content"])["text"] == prompt.GREETING
    assert orb.emotion == "neutral"  # a reply without the format gets a calm face
    conversation.calm_timer.timeout.emit()
    chat.close()
