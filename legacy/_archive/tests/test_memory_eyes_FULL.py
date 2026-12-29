import os, sys, json, tempfile, time, threading
from pathlib import Path
from types import SimpleNamespace as NS
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME); os.environ["VERITY_SANDBOX"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from verity.memory import Memory  # noqa: E402
from verity import eyes, providers as P  # noqa: E402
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

# ---------- очі: провайдери ----------
seen = []
class Fake:
    def __init__(s, name, fail=False): s.name, s.fail = name, fail; s.model = "m"
    def create(s, **kw):
        seen.append((s.name, kw["messages"][-1]["content"]))
        if s.fail: raise P.ProviderError(500, "boom", s.name)
        return NS(choices=[NS(message=NS(content="Ти пишеш код.", tool_calls=None))])
ch = P.Chain([Fake("groq"), Fake("gemini", True), Fake("ollama")])
assert ch.can_see()
msg = ch.look([{"role": "user", "content": "x"}]); assert msg.content == "Ти пишеш код." and [n for n, _ in seen] == ["gemini", "ollama"]
assert not P.Chain([Fake("groq")]).can_see()
try: P.Chain([Fake("groq")]).look([{}]); raise SystemExit("groq не має бачити")
except P.ProviderError: pass
seen.clear(); t = eyes.describe(ch, "QUJD", "що це?")
parts = seen[-1][1]; assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,QUJD") and "Не переписуй" in parts[0]["text"]

# ---------- очі + пам'ять в орбі ----------
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication([])
chat_w = v.VerityChatWindow(None); orb = v.VerityOrb(chat_w); chat_w.parent_ball = orb
def pump(cond, n=300):
    for _ in range(n):
        app.processEvents(); time.sleep(0.02)
        if cond(): return True
    return False
assert orb.eyes_mode == "off" and "look_at_screen" not in [s["function"]["name"] for s in orb.agent.registry.specs()]
orb.handle_user_input("/eyes ask"); assert orb.eyes_mode == "ask" and json.loads((HOME / ".verity" / "settings.json").read_text())["eyes"] == "ask"
assert "look_at_screen" in [s["function"]["name"] for s in orb.agent.registry.specs()]
orb.handle_user_input("/eyes qwerty"); assert orb.eyes_mode == "ask"
# без vision-провайдера
orb.ai_client = P.Chain([Fake("groq")]); n0 = len(orb.chat_log); orb.handle_user_input("/look"); assert "не бачу" in orb.chat_log[-1]["text"]
# зі vision
orb.ai_client = P.Chain([Fake("gemini")]); orb.busy = False; n0 = len(orb.chat_log)
orb.handle_user_input("/look що це?")
assert pump(lambda: not orb.busy and "Ти пишеш код" in orb.chat_log[-1]["text"]), orb.chat_log[-2:]
# автопогляд
orb.set_eyes("auto"); orb.busy = False; orb._next_look = 0; orb.mood = "calm"; orb.muted = False; orb._sleeping = False
orb.control_enabled = True; orb._quiet = lambda: True; n1 = len(orb.chat_log); orb._maybe_look()
assert pump(lambda: len(orb.chat_log) > n1 and not orb.busy), "автопогляд мовчить"
orb._next_look = 0; orb.ai_client = P.Chain([Fake("gemini", True)]); n1 = len(orb.chat_log); orb._maybe_look(); pump(lambda: False, 40)
assert len(orb.chat_log) == n1 and not orb.busy, "помилка автопогляду має бути тихою"
# інструмент агента: режим ask питає дозвіл
orb.ai_client = P.Chain([Fake("gemini")]); orb.set_eyes("ask"); asked = []
tool = orb.agent.registry.tools["look_at_screen"]
ctx = Ctx(confirm_fn=lambda t: asked.append(t) or False)
assert "не дозволив" in tool.func(ctx, "що?") and asked
orb.set_eyes("off")
try: tool.func(ctx, "що?"); raise SystemExit()
except Exception as e: assert "вимкнені" in str(e)
# пам'ять потрапляє в запит до моделі
captured = []
orb.ai_client = NS(chat=NS(completions=NS(create=lambda **k: (captured.append(k["messages"]), NS(choices=[NS(message=NS(content="Привіт, Діма!", tool_calls=None))]))[1])))
orb.busy = False; orb.control_enabled = False
orb.handle_user_input("Мене звати Максим, я люблю шахи")
assert pump(lambda: captured and not orb.busy)
assert "Максим" in captured[0][0]["content"] and "шахи" in captured[0][0]["content"]
orb.handle_user_input("/memory"); assert "Максим" in orb.chat_log[-1]["text"]
orb.handle_user_input("/forget шахи"); assert "Забув записів: 1" in orb.chat_log[-1]["text"]
print("ALL OK")
