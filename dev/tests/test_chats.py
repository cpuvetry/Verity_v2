import os, sys, tempfile, time
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication([])
chat = v.VerityChatWindow(None); orb = v.VerityOrb(chat); chat.parent_ball = orb
orb.ai_client = None; orb.offline_mode = "off"
def pump(n=10):
    for _ in range(n): app.processEvents(); time.sleep(0.01)
orb.post("Ти", "привіт перший чат", True); orb.post("Веріті", "відповідь 1")
assert len(chat.view.model_.items) >= 2
first = orb._cur_id
orb.new_chat(); pump()
assert orb._cur_id != first and len(chat.view.model_.items) == 1, len(chat.view.model_.items)
orb.post("Ти", "друга розмова про Python", True)
assert orb._cur_chat()["title"].startswith("друга"), orb._cur_chat()["title"]
orb.switch_chat(first); pump()
assert any("привіт перший" in i.get("text", "") for i in chat.view.model_.items)
assert not any("Python" in i.get("text", "") for i in chat.view.model_.items)
assert orb.history and orb.history[0]["role"] == "user"
# збереження й завантаження
orb2chats, cur = orb._load_chats()
assert len(orb2chats) == 2 and cur == first
# видалення
orb.delete_chat(first); pump()
assert len(orb.chats) == 1 and orb._cur_id != first
orb.delete_chat(); pump()
assert len(orb.chats) == 1 and orb.chats[0]["log"] == []
# фото з файлу
from PySide6.QtGui import QImage
got = []; chat.image_pasted.connect(got.append)
img = QImage(8, 8, QImage.Format.Format_RGB32); img.fill(0xff0000); p = HOME / "a.png"; img.save(str(p))
chat.image_pasted.emit(QImage(str(p))); assert got
for w in ("chats_btn", "retry_btn", "attach_btn", "ai_badge"): assert hasattr(chat, w), w
orb.show_chats_menu if hasattr(orb, "show_chats_menu") else (_ for _ in ()).throw(AssertionError)
print("ALL OK")
