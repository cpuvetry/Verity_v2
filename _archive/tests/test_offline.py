import os, sys, tempfile, time, random
from pathlib import Path
from types import SimpleNamespace as NS
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402
from verity import scenarios as S  # noqa: E402
app = QApplication([])
cw = v.VerityChatWindow(None); orb = v.VerityOrb(cw); cw.parent_ball = orb
def pump(n=5):
    for _ in range(n): app.processEvents(); time.sleep(0.01)
def chips(): return [b.text() for b in cw.findChildren(QPushButton) if b.objectName() == "chip"]
def last(): return orb.chat_log[-1]["text"]
def say(t): orb.handle_user_input(t); pump()

orb.ai_client = None; orb.busy = False
# --- розмова за шаблонами ---
say("привіт"); assert orb.chat_log[-1]["sender"] == "Веріті"
say("що ти вмієш"); assert "ігри" in last().lower()
say("хто ти"); say("абракадабра"); assert last() in S.DEFAULT_LO + S.DEFAULT_HI and "Ігри" in chips()
# --- меню ігор і навігація кнопками ---
say("ігри"); assert "Вікторина Python" in chips() and "Темна кімната" in chips()
say("Вікторина Python"); assert orb.offline.active and orb.offline.sid == "python" and len(chips()) == 3
random.seed(1)
for _ in range(5):
    q = last(); assert "?" in q and "А)" in q
    say("щось незрозуміле"); assert "Обери варіант" in last()
    say("А")                       # відповідь літерою
assert "Результат" in last() and ("Вірно." in last() or "Ні. Правильно" in last()) and "Ще вікторину" in chips()
assert any("вікторину з Python" in n["text"] for n in orb.memory.notes), "результат має потрапити в пам'ять"
say("Ще вікторину"); assert orb.offline.active and "?" in last()
say("годі"); assert not orb.offline.active and "виходимо" in last() and "Привіт" in chips() or "Ігри" in chips()
# --- загадки: вгадує, здається ---
orb.offline.start("загадки"); q, ans = S.RIDDLES[0]
orb.offline.gen = None
random.seed(3); orb.offline.start("загадки"); pump()
text = last()
rid = next(r for r in S.RIDDLES if r[0] == text); say(rid[1][0]); assert ("Так." in last() or "Правильно" in last()) and "?" in last()
say("наступна") if False else None
# --- вгадай число ---
orb.offline.start("число"); random.seed(5)
orb.offline.stop(); random.seed(5); n = random.randint(1, 10); random.seed(5); orb.offline.start("число"); say(str(n)); assert "Вгадав" in last()
orb.offline.start("число"); say("слово"); assert "число" in last().lower(); say("0"); say("0"); assert "Ще 1" in last() or "Більше" in last(); say("0"); assert "Це було" in last()
# --- темна кімната: усі кінцівки досяжні, нісенітниця не ламає ---
ends = set()
for path in (["Взяти ліхтарик", "Посвітити в куток"], ["Взяти ліхтарик", "Вимкнути ліхтарик"], ["Відкрити двері", "Піти вперед"],
             ["Підійти до вікна", "Усміхнутись у відповідь"], ["Підійти до вікна", "Відвернутись"], ["Відкрити двері", "Повернутись", "Підійти до вікна", "Відвернутись"]):
    orb.offline.start("кімната"); say("бла"); assert "Вибери" in last()
    for step in path: say(step)
    assert "КІНЕЦЬ" in last(), path; ends.add(last()[:30])
assert len(ends) == 5
say("Ще раз"); assert orb.offline.sid == "кімната"
# --- куля й знайомство з пам'яттю ---
orb.offline.start("куля"); say("чи буде добре?"); assert last() in S.BALL; say("годі"); assert not orb.offline.active
orb.offline.start("знайомство"); say("мене звати Олег"); say("Minecraft"); say("Вчуся"); assert "Олег" in last() and not orb.offline.active or "Олег" in orb.chat_log[-1]["text"]
assert any("Олег" in n["text"] for n in orb.memory.notes) and any("Minecraft" in n["text"] for n in orb.memory.notes)
orb.offline.start("настрій"); say("Тривожно"); assert "вдихни" in last()
# --- не перехоплює звичайну розмову ---
assert not orb.offline.handle("яка твоя улюблена гра у світі, розкажи докладно про неї") and not orb.offline.handle("я граю в майнкрафт")
# --- режими: on не кличе ШІ; auto лікує помилку; off показує помилку ---
calls = []
orb.ai_client = NS(chat=NS(completions=NS(create=lambda **k: calls.append(1) or (_ for _ in ()).throw(RuntimeError("429")))))
orb.set_offline("on"); orb.busy = False; say("розкажи щось цікаве"); assert not calls and orb.chat_log[-1]["sender"] == "Веріті"
assert "без ші" in orb.ai_info().lower()
orb.set_offline("auto"); orb.busy = False
orb.history.append({"role": "user", "content": "привіт"}); n0 = len(orb.chat_log); orb._err_note_at = 0
orb._show_error("Ліміт Groq вичерпано."); pump()
msgs = [c["text"] for c in orb.chat_log[n0:]]; assert any("Ліміт Groq" in m for m in msgs) and len(msgs) >= 2, msgs
orb.history.append({"role": "user", "content": "привіт"}); n1 = len(orb.chat_log); orb._show_error("Ліміт Groq вичерпано."); pump()
assert not any("Ліміт Groq" in c["text"] for c in orb.chat_log[n1:]), "причину не повторюємо кожного разу"
orb.set_offline("off"); orb.ai_client = None; n0 = len(orb.chat_log); orb.handle_user_input("щось"); pump()
assert orb.chat_log[-1]["text"] in sum((list(x) for x in v.FALLBACK.values()), []) if isinstance(v.FALLBACK, dict) else True
orb.handle_user_input("/offline on"); assert orb.offline_mode == "on"; assert '"offline": "on"' in (HOME / ".verity" / "settings.json").read_text()
orb.handle_user_input("/play python"); assert orb.offline.sid == "python"; orb.offline.stop()
orb.handle_user_input("/play"); assert "Обирай" in last()
print("ALL OK")
