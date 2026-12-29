import os, sys, time, shutil, json
from pathlib import Path
import tempfile
HOME=Path(tempfile.mkdtemp())
shutil.rmtree(HOME, ignore_errors=True); (HOME/".verity").mkdir(parents=True)
os.environ["QT_QPA_PLATFORM"]="offscreen"; os.environ["HOME"]=os.environ["USERPROFILE"]=str(HOME); os.environ["VERITY_SANDBOX"]="1"
sys.path.insert(0,str(Path(__file__).resolve().parent))
from _shim import v
import verity.music as vm

from PySide6.QtWidgets import QApplication
app=QApplication([])
def pump(n=30):
    for _ in range(n): app.processEvents(); time.sleep(0.02)
chat=v.VerityChatWindow(None); orb=v.VerityOrb(chat); chat.parent_ball=orb; orb.show()
orb.sound_enabled=True
# resolve_track без yt_dlp -> зрозуміла помилка
try: vm.resolve_track("x"); print("yt_dlp є?")
except RuntimeError as e: print("resolve err:", e)
try: vm.resolve_track("  "); raise SystemExit("empty ok?!")
except RuntimeError as e: assert "не сказано" in str(e)
# мок відтворення
played=[]
import verity.music as vm; vm.fetch_track=lambda q:("Test Song – Artist","http://x/a.m4a")
class FakePlayer:
    def __init__(s): pass
FP=type("P",(),{"setSource":lambda s,u:played.append(u.toString()),"play":lambda s:played.append("play"),"stop":lambda s:played.append("stop")})()
orb.music._player=FP
orb.music._ensure=lambda: FP
r=orb.play_music("Imagine Dragons Believer"); print(r)
pump(60)
assert played[-2:]==["http://x/a.m4a","play"], played
assert orb._music_title.startswith("Test Song")
pump(80)
assert orb._notes, "ноти не з'явилися"
orb.grab()  # paint з нотами
# інструмент через runner
orb.control_enabled=True; orb.mood="calm"; orb.control_paused_until=0
res=orb.runner.run("stop_music","{}"); print(res)
assert orb._music_title=="" and not orb._notes and "stop" in played
res=orb.runner.run("play_music",json.dumps({"query":"lofi"})); pump(60); assert orb._music_title
orb.panic(); assert orb._music_title=="" and not orb.music_timer.isActive()
# помилка -> повідомлення без падіння
orb.music.failed.emit("тест"); pump(5)
print("specs:", [x["function"]["name"] for x in orb.runner.specs() if "music" in x["function"]["name"]])
from verity.music import pick_entry
E=lambda i,d=None,live=None: {"id":i,"duration":d,"live_status":live}
assert pick_entry([E("a",None,"is_live"),E("b",7200),E("c",200)])["id"]=="c"
assert pick_entry([E("a",None,"is_live"),E("b",7200)])["id"]=="b"
assert pick_entry([E("a",None,"is_live"),E("b",9*3600)]) is None
assert pick_entry([]) is None
print("вибір треку ok")
print("ALL OK")
