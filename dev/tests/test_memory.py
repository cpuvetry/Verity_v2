import os, sys, json, tempfile, time, threading
from pathlib import Path
from types import SimpleNamespace as NS
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME); os.environ["VERITY_SANDBOX"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from verity.memory import Memory  # noqa: E402
from verity import providers as P  # noqa: E402
from verity.agent.registry import Ctx  # noqa: E402

# ---------- пам'ять ----------
m = Memory(HOME / "m.json")
a = m.learn("Мене звати Діма, мені 15 років, я люблю Minecraft і я вчу Python")
assert "Користувача звати Діма." in a and "Любить Minecraft." in a and "Вчить: Python." in a, a
assert m.learn("запам'ятай: мій пароль 12345") == [] and m.learn("мій ключ gsk_abcdefghijklmnopqrstuvwxyz") == []
assert m.learn("/clear") == [] and m.learn("привіт") == []
assert m.learn("у мене python TypeError у коді") == ["Python: TypeError"]
assert m.learn("запам'ятай: у мене є кіт Барсик") == ["у мене є кіт Барсик"]
assert m.learn("запам'ятай: у мене є кіт Барсик") == []                      # дубль
c = m.context("допоможи з пайтон програмою")
assert "Діма" in c and "кіт" not in c, c                                       # назва важливого факту є завжди, кіт зайвий
assert "Барсик" in m.context("як там мій кіт")
assert len(m.recall("щось")) <= 4
m2 = Memory(HOME / "m.json"); assert len(m2.notes) == len(m.notes)               # збереглось на диск
assert m.forget("кіт") == 1 and "Барсик" not in m.context("кіт")
# забування
old = time.time() - 900 * 86400
m.notes.append({"text": "Дрібниця про погоду", "k": ["дріб", "погод"], "w": 1, "t": old, "t_used": old, "uses": 0}); m.prune()
assert not any("погод" in n["text"] for n in m.notes) and any("Діма" in n["text"] for n in m.notes)
import verity.memory as _vm; _vm.MAX_NOTES = 300
for i in range(400): m.add(f"Унікальний факт номер {i} про річ{i}x", 1)
assert len(m.notes) <= 300 and any("Діма" in n["text"] for n in m.notes)
assert "Пам'ятаю" in m.summary() and m.forget("все") > 0 and "нічого" in m.summary()
Path(HOME / "m.json").write_text("{зламано"); assert Memory(HOME / "m.json").notes == []
print("пам'ять ok")

# ---------- пам'ять в орбі ----------
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication([])
chat_w = v.VerityChatWindow(None); orb = v.VerityOrb(chat_w); chat_w.parent_ball = orb
def pump(cond, n=300):
    for _ in range(n):
        app.processEvents(); time.sleep(0.02)
        if cond(): return True
    return False
captured = []
orb.ai_client = NS(chat=NS(completions=NS(create=lambda **k: (captured.append(k["messages"]), NS(choices=[NS(message=NS(content="Привіт, Діма!", tool_calls=None))]))[1])))
orb.busy = False; orb.control_enabled = False
orb.handle_user_input("Мене звати Максим, я люблю шахи")
assert pump(lambda: captured and not orb.busy)
assert "Максим" in captured[0][0]["content"] and "шахи" in captured[0][0]["content"]
orb.post("Веріті", orb.memory.summary()); assert "Максим" in orb.chat_log[-1]["text"]
orb.post("Веріті", f"Забув записів: {orb.memory.forget('шахи')}."); assert "Забув записів: 1" in orb.chat_log[-1]["text"]
print("ALL OK")
