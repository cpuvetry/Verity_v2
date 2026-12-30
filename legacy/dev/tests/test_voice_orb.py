# -*- coding: utf-8 -*-
"""Голос + справжній VerityOrb (headless): голосова команда проходить через той самий мозок, що й чат,
відповідь озвучується очищеною, небезпечна дія питає голосом, тиша = відмова."""
import os, sys, tempfile, time, threading
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from verity.voice.service import VoiceService  # noqa: E402
import verity.voice.service as svc  # noqa: E402
svc.SETTLE_S = 0.05

app = QApplication([])
chat = v.VerityChatWindow(None); orb = v.VerityOrb(chat); chat.parent_ball = orb
orb.ai_client = None; orb.offline_mode = "on"


class FakeSTT:
    def transcribe(self, pcm): return pcm.decode(), "uk"


class FakeSpeaker:
    def __init__(self): self.said = []
    def speak(self, text, lang, emo=None): self.said.append(text)
    def stop(self): pass


class FakeMic:
    def __init__(self, cb, device=None, is_muted=None, **kw): self.cb = cb
    def start(self): pass
    def stop(self): pass


def pump(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents(); time.sleep(0.01)


sp = FakeSpeaker()
vs = VoiceService(orb, stt=FakeSTT(), speaker=sp, mic_factory=FakeMic)
orb.voice = vs
vs.speaker.on_level = lambda x: None

# 1) голосова команда → мозок → відповідь озвучується
th = threading.Thread(target=vs._handle, args=("Гей, Веріті, скільки буде 12*7", "uk")); th.start()
while th.is_alive(): pump(0.05)
pump(0.2)
assert any("84" in s for s in sp.said), sp.said
assert any(m.get("user") for m in orb.chat_log) and any("84" in m["text"] for m in orb.chat_log if not m.get("user"))   # у чаті теж видно

# 2) чужа розмова без виклику ігнорується
n = len(sp.said)
th = threading.Thread(target=vs._handle, args=("ми вчора ходили в магазин", "uk")); th.start(); th.join()
assert len(sp.said) == n

# 3) голосове підтвердження: діалог закривається голосом «так»
orb.runner.voice_confirm = lambda text: (time.sleep(0.2), True)[1]
res = {}
QTimer.singleShot(0, lambda: res.update(v=orb.runner._confirm_dialog("Видалити файл?")))
end = time.time() + 5
while "v" not in res and time.time() < end: pump(0.05)
assert res.get("v") is True, res

# 4) «ні» голосом = відмова
orb.runner.voice_confirm = lambda text: False
res = {}
QTimer.singleShot(0, lambda: res.update(v=orb.runner._confirm_dialog("Видалити файл?")))
end = time.time() + 5
while "v" not in res and time.time() < end: pump(0.05)
assert res.get("v") is False, res

# 5) увімкнення без пакетів/мікрофона не падає й каже причину
orb2_ok, why = VoiceService(orb, stt=FakeSTT(), speaker=sp, mic_factory=lambda *a, **k: (_ for _ in ()).throw(OSError("нема мікрофона"))).start()
assert orb2_ok is False and why
print("ALL OK")
