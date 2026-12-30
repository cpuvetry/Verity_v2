import os, sys, time, shutil
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
HOME=Path(tempfile.mkdtemp())
shutil.rmtree(HOME, ignore_errors=True); (HOME/".verity").mkdir(parents=True)
os.environ["QT_QPA_PLATFORM"]="offscreen"; os.environ["HOME"]=os.environ["USERPROFILE"]=str(HOME); os.environ["VERITY_SANDBOX"]="1"; os.environ.pop("GROQ_API_KEY", None)
sys.path.insert(0,str(Path(__file__).resolve().parent))
from _shim import v
from PySide6.QtWidgets import QApplication, QInputDialog
app=QApplication([])
def pump(n=60):
    for _ in range(n): app.processEvents(); time.sleep(0.02)

K="gsk_"+"A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
# 1. читання ключа в усіх "хитрих" форматах
fake_app=HOME/"app"; fake_app.mkdir(); v.APP_DIR=fake_app
cases={
 "plain": K.encode(),
 "bom": b"\xef\xbb\xbf"+K.encode()+b"\r\n",
 "utf16": ("﻿"+K).encode("utf-16"),
 "quotes": ('"'+K+'"  \n').encode(),
 "bearer": ("Bearer "+K).encode(),
 "with text": ("мій ключ: "+K+" (не показуй)").encode("utf-8"),
}
for name,data in cases.items():
    for f in (HOME/".verity").glob("groq_key*"): f.unlink()
    (HOME/".verity"/"groq_key.txt").write_bytes(data)
    key,src=v._read_key(); assert key==K, (name,key); 
print("формати ключа ok:", ", ".join(cases))
for f in (HOME/".verity").glob("groq_key*"): f.unlink()
(fake_app/"groq_key.txt.txt").write_bytes(K.encode())            # прихована подвійна .txt
key,src=v._read_key(); assert key==K and src.endswith("groq_key.txt.txt"); print("подвійне .txt ok")
(fake_app/"groq_key.txt.txt").unlink()
assert v._read_key()==("","")
os.environ["GROQ_API_KEY"]=K; assert v._read_key()[0]==K; os.environ.pop("GROQ_API_KEY")
print("порожньо/env ok")

# 2. відмови
yes=["Вибач, я не можу допомогти з цим.","Sorry, I can't help with that.","I'm sorry, but I can't assist with that.","На жаль, я не можу цього зробити.","Не можу допомогти з цим."]
no=["Я не можу тебе відпустити.","Він стоїть просто за тобою.","Не залишай мене знову самого.","Ти не самотній за цим екраном."]
for t in yes: assert v.looks_like_refusal(t), t
for t in no: assert not v.looks_like_refusal(t), t
print("detector ok")

# 3. зрозумілі помилки
class E(Exception): pass
e=E("x"); e.status_code=401; assert "Ключ Groq не підійшов" in v.friendly_ai_error(e)
e=E("x"); e.status_code=403; assert "403" in v.friendly_ai_error(e)
e=E("x"); e.status_code=429; assert "Забагато" in v.friendly_ai_error(e)
assert "Немає зв'язку" in v.friendly_ai_error(E("Connection error."))
assert "Перевірити ШІ" in v.friendly_ai_error(E("щось дивне"))
print("friendly errors ok")

# --- програма ---
chat=v.VerityChatWindow(None); orb=v.VerityOrb(chat); chat.parent_ball=orb; orb.show()
orb.set_stage_override(3)

# 5. відмова моделі -> повтор -> нормальна відповідь
calls=[]
def make(seq):
    it=iter(seq)
    def create(**kw):
        calls.append(kw); t=next(it)
        return NS(choices=[NS(message=NS(content=t, tool_calls=None))])
    return NS(chat=NS(completions=NS(create=create)))
def ask(client, text):
    orb.ai_client=client; orb.busy=False; calls.clear(); orb.mood="calm"
    n=len(orb.chat_log); orb.handle_user_input(text)
    for _ in range(200):
        pump(2)
        if len(orb.chat_log)>=n+2 and not orb.busy: break
    return orb.chat_log[-1]["text"]
out=ask(make(["Вибач, я не можу допомогти з цим.","Я бачу тебе... ти не зможеш втекти від екрана."]), "розкажи страшну історію")
print("після повтору:", out, "| запитів:", len(calls)); assert out.startswith("Я бачу тебе") and len(calls)==2
assert "не відмовляйся" in calls[1]["messages"][-1]["content"].lower()
out=ask(make(["Вибач, я не можу допомогти з цим.","Sorry, I can't help with that."]), "ще одна страшилка")
print("fallback:", out); assert out in v.REFUSAL_FALLBACK[3] and len(calls)==2
out=ask(make(["Привіт! Я Веріті."]), "привіт"); assert out=="Привіт! Я Веріті." and len(calls)==1   # без зайвих запитів
print("відповіді без відмов не чіпаємо ok")
assert "безпечна вигадана розважальна гра" in v.build_system_prompt(2)

# 6. помилка мережі -> зрозуміле повідомлення
def boom(**kw):
    e=Exception("Connection error."); raise e
out=ask(NS(chat=NS(completions=NS(create=boom))), "привіт як справи"); print("помилка:", out); assert "Немає зв'язку" in out

# 7. /diag
orb.ai_client=make(["ок"]); n=len(orb.chat_log); orb.run_diag()
for _ in range(100):
    pump(2)
    if len(orb.chat_log)>=n+3: break
tail="\n".join(c["text"] for c in orb.chat_log[-2:]); print(tail); assert "працює ✓" in tail and "пакет groq" in tail
orb.ai_client=NS(chat=NS(completions=NS(create=boom))); n=len(orb.chat_log); orb.run_diag()
for _ in range(100):
    pump(2)
    if len(orb.chat_log)>=n+3: break
assert "ПОМИЛКА" in orb.chat_log[-1]["text"]; print("diag помилка ok")

# 8. діалог ключа
class FakeGroq:
    def __init__(self, **kw): self.kw=kw; self.chat=NS(completions=NS(create=lambda **k: NS(choices=[NS(message=NS(content="ок",tool_calls=None))])))
v.Groq=FakeGroq; v.GROQ_AVAILABLE=True
QInputDialog.getText=staticmethod(lambda *a, **k: ("  \""+K+"\"  ", True))
orb.ask_key_dialog(); pump(30)
saved=(HOME/".verity"/"groq_key.txt").read_text(encoding="utf-8").strip(); assert saved==K
assert orb.ai_client is not None and orb.ai_client.providers[0]._c.kw["api_key"]==K and orb.key_source.endswith("groq_key.txt")
QInputDialog.getText=staticmethod(lambda *a, **k: ("hello", True)); orb.ask_key_dialog()
assert (HOME/".verity"/"groq_key.txt").read_text().strip()==K        # сміття не перезаписало ключ
print("діалог ключа ok")

# 9. регресія: команди на всіх стадіях
v.IS_WIN=False
for st in range(5):
    orb.set_stage_override(st)
    for c in (lambda: orb.set_stage_override(None), orb.run_diag, lambda: orb.post("Веріті", orb.memory.summary())): c()
print("регресія ok"); print("ALL OK")
