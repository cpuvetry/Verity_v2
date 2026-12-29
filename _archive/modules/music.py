# -*- coding: utf-8 -*-
"""Музика для Веріті: пошук треку в інтернеті (yt-dlp) і відтворення через Qt.
Потокове відтворення, нічого не зберігається на диск. Усі помилки повертаються як текст."""
import re
import threading
from PySide6.QtCore import QObject, Signal, QUrl


SHORT_MAX = 12 * 60        # бажано: звичайна пісня
LONG_MAX = 3 * 3600        # запасний варіант: довгий мікс (lofi, саундтреки)


def _is_live(e):
    return bool(e.get("is_live")) or e.get("live_status") in ("is_live", "is_upcoming")


def pick_entry(entries):
    """З результатів пошуку обирає перший придатний трек: не стрім, спершу нормальної довжини, потім довгий мікс."""
    entries = [e for e in entries if e and (e.get("url") or e.get("id")) and not _is_live(e)]
    for lo, hi in ((30, SHORT_MAX), (30, LONG_MAX)):
        for e in entries:
            d = e.get("duration")
            if d and lo <= d <= hi:
                return e
    for e in entries:                       # тривалість невідома: беремо, перевіримо після
        if not e.get("duration"):
            return e
    return None


DOWNLOAD_MAX = 25 * 60     # треки до 25 хв качаємо повністю (стабільно, не обривається); довші стрімимо
KEEP_FILES = 12


def cache_dir():
    from pathlib import Path
    d = Path.home() / ".verity" / "music_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _prune(d):
    try:
        files = sorted((f for f in d.iterdir() if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files[KEEP_FILES:]:
            f.unlink(missing_ok=True)
    except OSError:
        pass


def fetch_track(query):
    """Повертає (назва, джерело): шлях до повністю скачаного файлу або, для дуже довгих записів, пряме посилання.
    Файл плеєру надійніше за стрім: не обривається, коли минає термін посилання чи мережа смикає."""
    title, url, info = _resolve(query)
    dur = info.get("duration") or 0
    if dur and dur > DOWNLOAD_MAX:
        return title, url
    import yt_dlp  # type: ignore
    d = cache_dir()
    vid = str(info.get("id") or abs(hash(title)))
    for f in d.glob(vid + ".*"):
        if f.suffix not in (".part", ".ytdl") and f.stat().st_size > 50_000:
            f.touch()
            return title, str(f)
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20, "retries": 5,
            "fragment_retries": 5, "outtmpl": str(d / (vid + ".%(ext)s")), "overwrites": True,
            "format": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/best[ext=mp4]/bestaudio/best"}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            r = ydl.extract_info(info.get("webpage_url") or info.get("original_url") or url, download=True)
            path = ydl.prepare_filename(r)
    except Exception as e:
        return title, url                      # не вийшло скачати: пробуємо стрім
    from pathlib import Path
    if not Path(path).exists():
        return title, url
    _prune(d)
    return title, str(path)


def resolve_track(query):
    t, u, _i = _resolve(query)
    return t, u


def _resolve(query):
    """Повертає (назва, пряме_посилання_на_аудіо, info). Кидає RuntimeError з людським поясненням."""
    q = re.sub(r"\s+", " ", str(query or "")).strip()[:120]
    if not q:
        raise RuntimeError("не сказано, що саме грати")
    try:
        import yt_dlp  # type: ignore
    except ImportError:
        raise RuntimeError("немає модуля yt-dlp")
    base = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True, "socket_timeout": 15}
    is_url = re.match(r"https?://(www\.)?(youtube\.com|youtu\.be|music\.youtube\.com)/", q)
    try:
        if is_url:
            target = q
        else:
            with yt_dlp.YoutubeDL(dict(base, extract_flat="in_playlist")) as ydl:
                res = ydl.extract_info(f"ytsearch8:{q}", download=False)
            e = pick_entry(list((res or {}).get("entries") or []))
            if not e:
                raise RuntimeError("не знайшов придатного треку (самі трансляції чи задовгі записи)")
            target = e.get("url") or f"https://www.youtube.com/watch?v={e['id']}"
        with yt_dlp.YoutubeDL(dict(base, format="bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/best[ext=mp4]/bestaudio/best")) as ydl:
            info = ydl.extract_info(target, download=False)
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"не вдалося знайти трек: {str(e)[:80]}")
    if info and "entries" in info:
        info = next((x for x in info["entries"] if x), None)
    if not info or not info.get("url"):
        raise RuntimeError("трек не знайдено")
    if _is_live(info):
        raise RuntimeError("це пряма трансляція, шукай окремий трек")
    if (info.get("duration") or 0) > LONG_MAX:
        raise RuntimeError("трек задовгий (понад 3 години)")
    return str(info.get("title") or q), str(info["url"]), info


class MusicPlayer(QObject):
    started = Signal(str)       # назва
    failed = Signal(str)        # причина
    finished = Signal()

    def __init__(self, parent=None, volume=0.6):
        super().__init__(parent)
        self._player = None
        self._audio = None
        self._volume = volume
        self.playing = False
        self._token = 0
        self._pending = None
        self._got = _Bridge()
        self._got.ok.connect(self._on_resolved)
        self._got.err.connect(self.failed.emit)

    def _ensure(self):
        if self._player is None:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            self._audio = QAudioOutput()
            self._audio.setVolume(self._volume)
            self._player = QMediaPlayer()
            self._player.setAudioOutput(self._audio)
            self._player.mediaStatusChanged.connect(self._status)
            self._player.errorOccurred.connect(self._error)
        return self._player

    def play(self, query):
        self.stop()
        self._token += 1
        tok = self._token

        def worker():
            try:
                title, url = fetch_track(query)
                self._got.ok.emit(tok, title, url)
            except Exception as e:
                self._got.err.emit(str(e))
        threading.Thread(target=worker, daemon=True).start()

    def _on_resolved(self, tok, title, url):
        if tok != self._token:
            return
        try:
            p = self._ensure()
            p.setSource(QUrl.fromLocalFile(url) if not url.startswith("http") else QUrl(url))
            p.play()
        except Exception as e:
            self.failed.emit(f"немає аудіо-модуля: {str(e)[:60]}")
            return
        self.playing = True
        self.started.emit(title)

    def _status(self, st):
        try:
            from PySide6.QtMultimedia import QMediaPlayer
            if st == QMediaPlayer.MediaStatus.EndOfMedia and self.playing:
                self.playing = False
                self.finished.emit()
        except Exception:
            pass

    def _error(self, *a):
        if self.playing:
            self.playing = False
            self.failed.emit("відтворення перервалося")

    def stop(self):
        self._token += 1
        was = self.playing
        self.playing = False
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        return was

    def set_volume(self, v):
        self._volume = max(0.0, min(1.0, float(v)))
        if self._audio is not None:
            self._audio.setVolume(self._volume)


class _Bridge(QObject):
    ok = Signal(int, str, str)
    err = Signal(str)
