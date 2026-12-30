import os, sys, tempfile, time, threading, http.server
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
(HOME / "x.mp4").write_bytes(b"x")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME); os.environ["VERITY_SANDBOX"] = "1"; os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtCore import Qt, QEvent  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402

# у пісочниці немає аудіо-бекенду (QtMultimedia падає), тому підставляємо заглушки
import types, enum  # noqa: E402
class _Sig:
    def __init__(s): s.f = []
    def connect(s, f): s.f.append(f)
    def emit(s, *a): [f(*a) for f in s.f]
class _MP:
    class MediaStatus(enum.Enum): EndOfMedia = 1; InvalidMedia = 2
    def __init__(s): s.mediaStatusChanged = _Sig(); s.errorOccurred = _Sig(); s.src = None; s.on = False
    def setAudioOutput(s, a): pass
    def setVideoOutput(s, a): pass
    def setSource(s, u): s.src = u
    def play(s): s.on = True
    def stop(s): s.on = False
class _AO:
    def setVolume(s, v): pass
mm = types.ModuleType("PySide6.QtMultimedia"); mm.QMediaPlayer, mm.QAudioOutput = _MP, _AO
from PySide6.QtWidgets import QWidget as _W  # noqa: E402
mw = types.ModuleType("PySide6.QtMultimediaWidgets"); mw.QVideoWidget = _W
sys.modules["PySide6.QtMultimedia"], sys.modules["PySide6.QtMultimediaWidgets"] = mm, mw
from verity import edit_player as ep  # noqa: E402
app = QApplication([])
def pump(cond, n=200):
    for _ in range(n):
        app.processEvents(); time.sleep(0.02)
        if cond(): return True
    return False
# едіт: закрити не можна, доки не мине утримання Esc / не кінець
w = ep.EditPlayer(str(HOME / "x.mp4")); ends = []; w.finished.connect(ends.append)
w.show(); w.close(); app.processEvents(); assert w.isVisible() and not ends, "закрилось без дозволу"
w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F4, Qt.AltModifier)); assert w.isVisible()
w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)); w.keyReleaseEvent(QKeyEvent(QEvent.KeyRelease, Qt.Key_Escape, Qt.NoModifier))
pump(lambda: False, 10); assert w.isVisible() and not ends, "короткий Esc не має закривати"
w.HOLD_MS = 100; w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)); assert pump(lambda: ends) and ends == [False] and not w.isVisible()
w2 = ep.EditPlayer(str(HOME / "x.mp4")); e2 = []; w2.finished.connect(e2.append); w2.show(); w2.force_close(); assert e2 == [False]
w2.force_close(); assert e2 == [False]
# завантаження: локальний сервер, фальшивий yt_dlp
class FakeYDL:
    def __init__(s, o): s.o = o
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def download(s, urls):
        assert "mp4" in s.o["format"] and s.o["noplaylist"]; Path(s.o["outtmpl"]).write_bytes(b"v" * 20000)
sys.modules["yt_dlp"] = type(sys)("yt_dlp"); sys.modules["yt_dlp"].YoutubeDL = FakeYDL
d = ep.download_edit("https://youtu.be/x", HOME / "e.mp4"); assert d.exists() and d.stat().st_size == 20000 and not (HOME / "e.part.mp4").exists()
class Bad(FakeYDL):
    def download(s, urls): raise ValueError("x")
sys.modules["yt_dlp"].YoutubeDL = Bad
try: ep.download_edit("u", HOME / "f.mp4"); raise SystemExit()
except RuntimeError as e: assert "не вдалося" in str(e) and "ValueError" in str(e)
msgs = []; fl = ep.EditFlow("u"); fl.done.connect(lambda ok: msgs.append(ok)); ep.EDIT_FILE = HOME / "none.mp4"
fl.run(lambda m: msgs.append(m)); assert pump(lambda: len(msgs) >= 2) and msgs[-1] is False, msgs
print("ALL OK")
