# -*- coding: utf-8 -*-
"""Голосове ядро без заліза: виклик, так/ні, конвеєр, підтвердження, VAD."""
import array
import math
import os
import sys
from pathlib import Path

if os.environ.get("VERITY_SANDBOX") != "1":
    raise SystemExit("запускай через qa/run.py")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from verity.voice.text import spoken_math, detect_lang, parse_yes_no, split_wake, short_confirm_question  # noqa: E402
from verity.voice.pipeline import VoiceLoop, Reply, FOLLOW_UP_S  # noqa: E402
from verity.voice.mic import Segmenter, FRAME  # noqa: E402

# ---- мова ----
assert detect_lang("відкрий блокнот") == "uk"
assert detect_lang("open notepad") == "en"
assert detect_lang("") == "uk"

# ---- виклик ----
assert split_wake("Гей, Веріті, відкрий блокнот") == (True, "відкрий блокнот")
assert split_wake("Hey Verity, what time is it?") == (True, "what time is it?")
assert split_wake("Веріті") == (True, "")
assert split_wake("привіт верити постав музику") == (True, "постав музику")
assert split_wake("Whisper helped me understand verity")[0] is False       # ім'я не на початку
assert split_wake("просто розмова поруч")[0] is False
assert split_wake("гей веріті")[1] == ""

# ---- команда з оригіналу: математика не губиться ----
assert split_wake("Веріті, скільки буде 12*7")[1] == "скільки буде 12*7"
assert spoken_math("скільки буде двадцять п'ять плюс сім") == "скільки буде 25 + 7"
assert spoken_math("скільки буде дванадцять помножити на сім") == "скільки буде 12 * 7"
assert spoken_math("розкажи про плюс і мінус") == "розкажи про плюс і мінус"      # не обчислення: не чіпаємо

# ---- так/ні ----
for t in ("так", "Так, роби!", "yes", "Давай", "do it", "підтверджую"):
    assert parse_yes_no(t) is True, t
for t in ("ні", "Ні, не роби", "no", "стоп", "скасуй", "не треба", "cancel"):
    assert parse_yes_no(t) is False, t
for t in ("", "ну не знаю", "так ні", "може", "це довга фраза яка точно не є простою відповіддю на питання про дію"):
    assert parse_yes_no(t) is None, t

assert short_confirm_question("Видалити файл?\nC:\\Users\\x\\very\\long\\path") == "Видалити файл?"
assert len(short_confirm_question("слово " * 100)) <= 142


# ---- конвеєр ----
class Rig:
    def __init__(self, answers=()):
        self.said, self.thought, self.t = [], [], 0.0
        self.answers = list(answers)
        self.stopped = 0
        self.loop = VoiceLoop(self.think, lambda txt, lang, emo: self.said.append((txt, lang, emo)),
                              lambda timeout: self.answers.pop(0) if self.answers else None,
                              stop_speaking=lambda: setattr(self, "stopped", self.stopped + 1), clock=lambda: self.t)

    def think(self, cmd, lang):
        self.thought.append((cmd, lang))
        return Reply("Готово!", "happy")


r = Rig()
assert r.loop.on_text("щось сказали на кухні") is False and not r.said      # без виклику мовчить
assert r.loop.on_text("Веріті, скільки буде два плюс два") is True
assert r.thought == [("скільки буде два плюс два", "uk")] and r.said[-1][0] == "Готово!"
r.t += FOLLOW_UP_S - 1
assert r.loop.on_text("а тепер три плюс три") is True                       # у вікні розмови виклик не потрібен
r.t += FOLLOW_UP_S + 1
assert r.loop.on_text("ще раз") is False                                    # вікно закрилось
assert r.loop.on_text("Hey Verity, open notepad") is True and r.thought[-1] == ("open notepad", "en")
n = len(r.said)
assert r.loop.on_text("Веріті") is True and r.said[n][0] == "Слухаю."          # лише ім'я

# мозок упав: Веріті не мовчить і цикл живий
r2 = Rig()
r2.loop.think = lambda c, l: 1 / 0
assert r2.loop.on_text("Веріті, зроби щось") is True and r2.said and r2.loop.talking is False

# перебив: під час мови лише «стоп»
r3 = Rig()
r3.loop.talking = True
assert r3.loop.on_text("відкрий щось") is False and r3.stopped == 0
assert r3.loop.on_text("стоп") is True and r3.stopped == 1

# ---- підтвердження ----
assert Rig(["так"]).loop.confirm("Видалити файл?") is True
assert Rig(["ні"]).loop.confirm("Видалити файл?") is False
assert Rig([]).loop.confirm("Видалити файл?") is False                      # тиша = ні
assert Rig(["ну не знаю", "так"]).loop.confirm("x") is True                 # перепитав
assert Rig(["ну не знаю", "мммм"]).loop.confirm("x") is False               # так і не зрозумів = ні
bad = Rig(["так"])
bad.loop.listen_once = lambda t: 1 / 0
assert bad.loop.confirm("x") is False                                       # збій мікрофона = ні

# ---- VAD ----
def tone(ms, amp):
    n = FRAME * ms // 30
    return [array.array("h", [int(amp * math.sin(i / 3)) for i in range(FRAME)]) for _ in range(ms // 30)]


seg = Segmenter()
out = None
for f in tone(600, 60) + tone(900, 6000) + tone(1000, 60):
    out = seg.feed(f) or out
assert out and len(out) > FRAME * 2 * 20                                    # фразу вирізано
seg2 = Segmenter()
assert not any(seg2.feed(f) for f in tone(3000, 80))                        # тихий шум не фраза
seg3 = Segmenter()
assert not any(seg3.feed(f) for f in tone(60, 6000) + tone(1000, 60))       # клац коротший за мінімум
print("ALL OK")
