import os, sys, tempfile, time, threading, json, http.server
from pathlib import Path
from types import SimpleNamespace as NS
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtGui import QImage, QColor, QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtCore import Qt, QEvent, QPointF  # noqa: E402
from verity import chat_ui, config, providers  # noqa: E402
app = QApplication([])
cw = v.VerityChatWindow(None); orb = v.VerityOrb(cw); cw.parent_ball = orb; orb.offline_mode = "off"
def pump(n=10):
    for _ in range(n): app.processEvents(); time.sleep(0.01)
def wait(cond, n=300):
    for _ in range(n):
        pump(1)
        if cond(): return True
    return False

# --- розмітка: код, копіювання, жирний ---
html, codes = chat_ui.to_html("Ось:\n```python\nprint('<a>')\n```\nі `x` та **важливо**", "#000", "#eee")
assert codes == ["print('<a>')"] and "&lt;a&gt;" in html and "copy:0" in html and "<b>важливо</b>" in html
assert chat_ui.to_html("```без кінця", "#000", "#eee")[1] == []
cw.show(); pump(5)
cw.append_message("x", "Приклад:\n```python\nfor i in range(3):\n    print(i)\n```\nГотово.", False); pump(20)
view = cw.view; idx = view.model_.index(view.model_.rowCount() - 1, 0); item = idx.data(chat_ui.ROLE)
rect = view.visualRect(idx); bw, bh, doc, cds = view.delegate._layout(item, rect.width()); assert cds
# шукаємо точку, де лежить посилання «копіювати»
found = None
for y in range(0, bh, 3):
    for x in range(0, bw, 6):
        a = doc.documentLayout().anchorAt(QPointF(x, y))
        if a.startswith("copy:"): found = (x, y); break
    if found: break
assert found, "посилання «копіювати» не знайдено"
d = view.delegate; px = rect.left() + 3 + d.PAD_X + found[0]; py = rect.top() + 4 + d.PAD_TOP + found[1]
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
QGuiApplication.clipboard().setText("")
ev = QMouseEvent(QEvent.MouseButtonRelease, QPointF(px, py), view.viewport().mapToGlobal(QPoint(int(px), int(py))), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
view.mouseReleaseEvent(ev); assert QGuiApplication.clipboard().text() == "for i in range(3):\n    print(i)", repr(QGuiApplication.clipboard().text())
cw.grab()
# --- підказки команд ---
comp = cw.input_field.completer(); assert comp is None

# --- <think> ---
st = config.strip_think
assert st("<think>міркую\nдовго</think>Привіт!") == "Привіт!" and st("міркування без тегу</think>Відповідь") == "Відповідь"
assert st("Привіт <think>незакінчене") == "Привіт" and st("звичайний текст") == "звичайний текст"

# --- помилка Ollama: модель не завантажена ---
e = Exception("Error code: 404 - model 'qwen3.5:4b' not found"); e.status_code = 404; e.provider = "ollama"
m = config.friendly_ai_error(e); assert "ollama pull qwen3.5:4b" in m, m
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        s.send_response(200); s.end_headers(); s.wfile.write(json.dumps({"models": [{"name": "gemma3:4b"}]}).encode())
    def log_message(s, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
assert providers.ollama_models(f"http://127.0.0.1:{srv.server_address[1]}/v1") == ["gemma3:4b"] and providers.ollama_models("http://127.0.0.1:9") is None

# --- «Стоп»: кнопка, пізня відповідь відкидається ---
def reply(text): return NS(choices=[NS(message=NS(content=text, tool_calls=None))])
gate = threading.Event()
def slow(**k): gate.wait(3); return reply("Пізня відповідь")
orb.ai_client = NS(chat=NS(completions=NS(create=slow))); orb.busy = False; orb.control_enabled = False
n0 = len(orb.chat_log); orb.handle_user_input("розкажи щось"); pump(5); assert orb.busy and cw.send_btn.text() == "■"
cw.send_message(); pump(5); assert not orb.busy and cw.send_btn.text() == "→" and orb.chat_log[-1]["text"] == "Зупинено."
gate.set(); pump(60); assert not any("Пізня відповідь" in c["text"] for c in orb.chat_log), "стара відповідь не мала з'явитись"
# --- «Ще раз» ---
seq = iter(["Перша.", "Друга."])
orb.ai_client = NS(chat=NS(completions=NS(create=lambda **k: reply(next(seq))))); orb.busy = False
orb.handle_user_input("питання"); assert wait(lambda: not orb.busy and orb.chat_log[-1]["text"].startswith("Перша"))
orb.handle_user_input("/retry"); assert wait(lambda: not orb.busy and orb.chat_log[-1]["text"].startswith("Друга")), orb.chat_log[-2:]
assert sum(1 for c in orb.chat_log if c.get("user") and c["text"] == "питання") == 1, "повтор не має дублювати питання користувача"
# --- <think> у відповіді моделі ---
orb.ai_client = NS(chat=NS(completions=NS(create=lambda **k: reply("<think>секрет</think>Видима відповідь")))); orb.busy = False
orb.handle_user_input("ще"); assert wait(lambda: not orb.busy and "Видима" in orb.chat_log[-1]["text"]) and "секрет" not in orb.chat_log[-1]["text"]
# --- інструменти: основні / усі ---
names = lambda: [s["function"]["name"] for s in orb.agent.registry.specs()]
core = names(); assert 8 <= len(core) <= 22 and "smart_launch_app" in core and "recycle_file" not in core, core
orb.settings["agent_tools"] = "all"; assert len(names()) > len(core) and "recycle_file" in names()
orb.settings["agent_tools"] = "core"; assert names() == core
print("ALL OK")
