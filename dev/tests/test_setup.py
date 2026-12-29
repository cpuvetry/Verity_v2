import os, sys, tempfile, json
from pathlib import Path
tmp = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp/"home"); (tmp/"home").mkdir()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "installer"))
import setup_app as vs
assert str(vs.DATA_DIR).startswith(str(tmp)), 'DATA_DIR поза пісочницею: зупиняюсь'
from PySide6.QtWidgets import QApplication
app = QApplication([])
# normalize_dir
t = tmp/"Programs"; t.mkdir()
assert vs.normalize_dir(str(t)).name == "Verity"
(tmp/"foreign").mkdir(); (tmp/"foreign"/"x.txt").write_text("a")
try: vs.normalize_dir(str(tmp/"foreign")); 
except ValueError: pass
else: print("foreign dir (appends Verity so ok)")
try: vs.normalize_dir("rel/path"); raise SystemExit("rel path accepted")
except ValueError: pass
# install
payload = tmp/"Verity.exe"; payload.write_bytes(b"MZfake")
d = tmp/"inst"/"Verity"
log = []
o = dict(dir=str(d), desktop=False, menu=False, autostart=False, sound=True, weird=True, attention=False, control=True, key="gsk_"+"a"*40, gemini_key="AIza"+"b"*35, provider="gemini", ollama_model="qwen2.5:3b")
vs.stop_running = lambda: None
vs.do_install(o, lambda p,t: log.append(p), payload)
assert (d/"Verity.exe").exists() and log[-1]==100
assert (vs.DATA_DIR/"groq_key.txt").read_text().strip()==o["key"]
assert (vs.DATA_DIR/"gemini_key.txt").read_text().strip()==o["gemini_key"]
st = json.loads(vs.SETTINGS_FILE.read_text()); assert st["provider"]=="gemini" and st["ollama_model"]=="qwen2.5:3b"; assert st["control"] and not st["attention"] and st["consent_asked"], st
# check_key mock
import urllib.request, io
class R(io.BytesIO):
    def __enter__(s): return s
    def __exit__(s,*a): pass
urllib.request.urlopen = lambda req, timeout=0: R(b'{"data":[{"id":"openai/gpt-oss-20b"}]}')
assert vs.check_key("k")[0]
urllib.request.urlopen = lambda req, timeout=0: R(b'{"data":[{"id":"other"}]}')
assert not vs.check_key("k")[0]
import urllib.error
def raise401(req, timeout=0): raise urllib.error.HTTPError("u",401,"x",{},None)
urllib.request.urlopen = raise401
assert "401" in vs.check_key("k")[1]
# check_gemini / check_ollama на фальшивих відповідях
urllib.request.urlopen = lambda req, timeout=0: R(b'{}')
assert vs.check_gemini("AIza"+"x"*35)[0]
def raise400(req, timeout=0): raise urllib.error.HTTPError("u",400,"x",{},None)
urllib.request.urlopen = raise400; assert not vs.check_gemini("AIzabad")[0]
urllib.request.urlopen = lambda req, timeout=0: R(b'{"models":[{"name":"gemma3:4b"}]}')
assert vs.check_ollama("gemma3:4b")[0] and not vs.check_ollama("llama3")[0] and "ollama pull" in vs.check_ollama("llama3")[1]
def conn(req, timeout=0): raise urllib.error.URLError("refused")
urllib.request.urlopen = conn; assert "не запущена" in vs.check_ollama("x")[1]
# перевірки введеного
w0 = vs.SetupWindow(); w0.mode_box.setCurrentIndex(0)
assert "хоча б один" in w0._ai_problem(w0._ai_values())
w0.key_edit.setText("zzz"); assert "gsk_" in w0._ai_problem(w0._ai_values())
w0.key_edit.setText("gsk_"+"a"*30); assert w0._ai_problem(w0._ai_values()) is None
w0.mode_box.setCurrentIndex(2); assert "Gemini" in w0._ai_problem(w0._ai_values())
assert vs.gemini_looks_ok("AQ."+"x"*40) and vs.gemini_looks_ok("AIza"+"x"*35) and not vs.gemini_looks_ok("gsk_"+"x"*40)
# uninstall
dd = vs.do_uninstall(d, True)
assert not vs.DATA_DIR.exists()
vs.schedule_dir_removal(dd); assert not d.exists()
# render pages
w = vs.SetupWindow(); w.dir_edit.setText(str(d)); w.show()
from PySide6.QtGui import QImage, QPainter
imgs=[]
for i in range(6):
    w.go(i); app.processEvents(); imgs.append(w.grab().toImage())
W,H=imgs[0].width(),imgs[0].height()
sheet=QImage(W*3,H*2,QImage.Format.Format_ARGB32); sheet.fill(0xff222222)
p=QPainter(sheet)
for i,im in enumerate(imgs): p.drawImage((i%3)*W,(i//3)*H,im)
p.end(); sheet.save(sys.argv[1]+"/setup_sheet.png")
u = vs.UninstallWindow(); u.show(); app.processEvents(); u.grab().save(sys.argv[1]+"/uninstall.png")
print("ALL OK")
