"""Едіт Веріті: завантажується один раз у ~/.verity/edit.mp4 і грається на весь екран.
Закрити кліком чи Alt+F4 не можна: відео закривається саме, коли закінчиться. Запасні виходи (завжди є):
утримувати Esc 3 секунди, «ЗУПИНИТИ ВСЕ» в треї, Ctrl+Alt+Shift+V, команда /stop."""
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .config import DATA_DIR

EDIT_FILE = DATA_DIR / "edit.mp4"
MAX_BYTES = 400 * 1024 * 1024
FORMAT = "best[ext=mp4][height<=720]/best[ext=mp4]/best"      # готовий mp4 (без ffmpeg), щоб Qt зміг відтворити


def download_edit(url, dest=EDIT_FILE, hook=None):
    """Завантажити едіт. Кидає RuntimeError з зрозумілим поясненням."""
    try:
        import yt_dlp  # type: ignore
    except ImportError:
        raise RuntimeError("немає модуля yt-dlp")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "format": FORMAT, "outtmpl": str(tmp),
            "socket_timeout": 20, "max_filesize": MAX_BYTES, "overwrites": True, "retries": 2}
    if hook:
        opts["progress_hooks"] = [hook]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as e:
        raise RuntimeError(f"не вдалося завантажити едіт ({type(e).__name__}: {str(e)[:160]})")
    if not tmp.exists() or tmp.stat().st_size < 10_000:
        raise RuntimeError("едіт не завантажився")
    tmp.replace(dest)
    return dest


class EditPlayer(QWidget):
    finished = Signal(bool)            # True: дограло до кінця, False: закрито/збій
    HOLD_MS = 3000

    def __init__(self, path):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        from PySide6.QtMultimediaWidgets import QVideoWidget
        self.setStyleSheet("background:#000;")
        self._allow = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.video = QVideoWidget()
        lay.addWidget(self.video)
        self.hint = QLabel("Закрити достроково: утримуй Esc 3 секунди", self)
        self.hint.setStyleSheet("color:#bbb;background:rgba(0,0,0,150);padding:6px 12px;font:11pt 'Segoe UI';")
        self.hint.adjustSize()
        self.player = QMediaPlayer()
        self.audio = QAudioOutput()
        self.audio.setVolume(0.8)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.mediaStatusChanged.connect(self._status)
        self.player.errorOccurred.connect(lambda *a: self._end(False))
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(lambda: self._end(False))
        self._front = QTimer(self)
        self._front.timeout.connect(self._to_front)
        self.setFocusPolicy(Qt.StrongFocus)

    def start(self):
        self.showFullScreen()
        self.hint.move(20, self.height() - self.hint.height() - 20)
        self.player.play()
        self._front.start(1500)
        QTimer.singleShot(7000, self.hint.hide)

    def _to_front(self):
        if not self._allow:
            self.raise_()
            self.activateWindow()

    def _status(self, st):
        from PySide6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.MediaStatus.EndOfMedia:
            self._end(True)
        elif st == QMediaPlayer.MediaStatus.InvalidMedia:
            self._end(False)

    def _end(self, completed):
        if self._allow:
            return
        self._allow = True
        self._front.stop()
        self._hold.stop()
        self.player.stop()
        self.close()
        self.finished.emit(completed)

    def force_close(self):
        self._end(False)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if not e.isAutoRepeat() and not self._hold.isActive():
                self.hint.show()
                self._hold.start(self.HOLD_MS)
            return
        e.ignore()

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Escape and not e.isAutoRepeat():
            self._hold.stop()
            return
        e.ignore()

    def closeEvent(self, e):
        if self._allow:
            e.accept()
        else:
            e.ignore()


class EditFlow(QObject):
    """Завантажити (якщо ще немає) і показати едіт. done(ok) надсилається завжди."""
    downloaded = Signal(str)
    failed = Signal(str)
    done = Signal(bool)

    def __init__(self, url, parent=None):
        super().__init__(parent)
        self.url, self.player = url, None
        self.downloaded.connect(self._play)
        self.failed.connect(lambda msg: (self._msg(msg), self.done.emit(False)))
        self._msg = lambda m: None

    def run(self, on_message=None):
        if on_message:
            self._msg = on_message
        if EDIT_FILE.exists() and EDIT_FILE.stat().st_size > 10_000:
            self._play(str(EDIT_FILE))
            return

        def work():
            try:
                self.downloaded.emit(str(download_edit(self.url)))
            except Exception as e:
                self.failed.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _play(self, path):
        try:
            self.player = EditPlayer(path)
            self.player.finished.connect(self.done.emit)
            self.player.start()
        except Exception as e:
            self.failed.emit(f"не вдалося показати едіт ({type(e).__name__})")

    def force_close(self):
        if self.player is not None:
            self.player.force_close()
