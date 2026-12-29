import os, sys, tempfile, time
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from verity import chat_ui  # noqa: E402
from verity.config import THEMES  # noqa: E402
app = QApplication([])
def pump(n=10):
    for _ in range(n): app.processEvents(); time.sleep(0.01)

cw = v.VerityChatWindow(None); orb = v.VerityOrb(cw); cw.parent_ball = orb
# --- довгий чат: нічого не зникає, ліміт, прокрутка вниз ---
for i in range(1500): cw.append_message("x", f"повідомлення {i} " + "слово " * (i % 40), bool(i % 3 == 0))
cw.show(); pump(30)
m = cw.view.model_; assert m.rowCount() == chat_ui.MAX_ITEMS and "1499" in m.items[-1]["text"]
sb = cw.view.verticalScrollBar(); assert sb.maximum() > 1000 and sb.value() >= sb.maximum() - 5, (sb.value(), sb.maximum())
img = cw.grab().toImage(); assert img.width() > 0
# читаєш старе: нове повідомлення не смикає вниз
sb.setValue(sb.maximum() // 2); pump(5); mid = sb.value(); cw.append_message("x", "нове", False); pump(10); assert abs(sb.value() - mid) < 5
cw.append_message("x", "моє", True); pump(40); assert sb.value() >= sb.maximum() - 5, "своє повідомлення має гортати вниз"
# --- друкує / очищення / теми ---
cw.show_typing(); cw.show_typing(); assert sum(1 for i in m.items if i.get("typing")) == 1
cw.hide_typing(); assert not m.has_typing()
for t in THEMES: cw.apply_theme(t); cw.grab()
cw.hide(); cw.show(); pump(30); assert sb.value() >= sb.maximum() - 5, "після повторного показу чат має бути внизу"
cw.clear_messages(); assert m.rowCount() == 0
cw.append_message("x", "😀 емодзі, <b>теги</b> і дуже_довге_слово_без_пробілів_" + "а" * 300, False); pump(10); cw.grab()
# --- орб: у відкритому чаті бульбашка над кулькою не дублює ---
orb.chat_log.clear(); orb.settings["voice"] = False
cw.show(); pump(5)
orb.say("Привіт із чату", "happy"); pump(40)
assert orb._bubble_h == 0 and not orb.displayed_text, "бульбашка мала бути прихована"
assert any(c["text"] == "Привіт із чату" for c in orb.chat_log), "репліка має потрапити в чат"
orb.post("Веріті", "Відповідь моделі"); orb.say("Відповідь моделі", "happy"); pump(40)
assert sum(1 for c in orb.chat_log if c["text"] == "Відповідь моделі") == 1, "дубль у чаті"
cw.hide(); orb.say("Тільки бульбашка", "happy"); pump(8)
assert orb._bubble_h > 0 and not any(c["text"] == "Тільки бульбашка" for c in orb.chat_log)
orb._toggle_chat(); pump(20)
if cw.isVisible():
    assert any(c["text"].startswith("Тільки бульбашка") for c in orb.chat_log) and orb._bubble_h == 0, "бульбашка має переїхати в чат"
print("ALL OK")
