"""Голос Веріті: перша фраза при знайомстві. Оригінальний запис (assets/voice/intro_en.mp3) для англійської;
для української: свій запис intro_uk.mp3, інакше озвучення тексту через edge-tts (кеш у ~/.verity/voice), інакше
англійський запис із українськими субтитрами. Усе безкоштовно."""
import asyncio
import json
import re
import threading
import time

from PySide6.QtCore import QObject, Signal, QUrl

from .config import ASSETS_DIR, DATA_DIR

VOICE_DIR = ASSETS_DIR / "voice"
CACHE_DIR = DATA_DIR / "voice"
LANGS = ("uk", "en")
EDGE_VOICE = {"uk": "uk-UA-OstapNeural", "en": "en-US-GuyNeural"}
EDGE_STYLE = {"pitch": "-18Hz", "rate": "-12%"}          # нижче й повільніше: ближче до «моторошного» тембру
# голос темнішає зі стадіями: (висота, швидкість, гучність)
STAGE_STYLE = [("-12Hz", "-5%", "+0%"), ("-18Hz", "-10%", "+0%"), ("-24Hz", "-14%", "-5%"),
               ("-30Hz", "-18%", "-10%"), ("-38Hz", "-24%", "-15%")]
MAX_SPOKEN = 220
_URL = re.compile(r"https?://\S+|www\.\S+")
_JUNK = re.compile(r"[*_`#>|~\[\]{}<]|[\U00010000-\U0010ffff]|[\u2600-\u27bf]")


def spoken_text(text):
    """Те, що варто промовити: без посилань, розмітки й емодзі; перші 1-2 речення, до ~220 знаків."""
    t = _URL.sub("", str(text or ""))
    t = _JUNK.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) < 3 or not re.search(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]{2}", t):
        return ""
    out = ""
    for s in re.split(r"(?<=[.!?…])\s+", t):
        if out and len(out) + len(s) > MAX_SPOKEN:
            break
        out = (out + " " + s).strip()
        if len(out) >= 80:
            break
    return out[:MAX_SPOKEN].rstrip(",;: ")


def edge_available():
    import importlib
    try:
        importlib.import_module("edge_tts")
        return True
    except ImportError:
        return False


def synth_reply(text, lang, stage, out):
    import edge_tts  # type: ignore
    pitch, rate, vol = STAGE_STYLE[max(0, min(stage, 4))]
    out.parent.mkdir(parents=True, exist_ok=True)

    async def go():
        await edge_tts.Communicate(text, EDGE_VOICE[lang], pitch=pitch, rate=rate, volume=vol).save(str(out))
    asyncio.run(go())
    if not out.exists() or out.stat().st_size < 500:
        raise RuntimeError("порожній звук")


def clean_tts_cache(keep=12):
    try:
        files = sorted((CACHE_DIR / "tts").glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[keep:]:
            p.unlink()
    except Exception:
        pass


def load_texts():
    try:
        d = json.loads((VOICE_DIR / "intro.json").read_text(encoding="utf-8"))
        return {k: str(d.get(k) or "").strip() for k in LANGS}
    except Exception:
        return {k: "" for k in LANGS}


def find_audio(lang):
    for base in (VOICE_DIR, CACHE_DIR):
        for ext in ("mp3", "wav"):
            p = base / f"intro_{lang}.{ext}"
            if p.exists() and p.stat().st_size > 1000:
                return p
    return find_line_id(f"intro_{lang}")


LINES_DIRS = (CACHE_DIR / "lines", VOICE_DIR / "lines")      # ~/.verity/voice/lines працює без перезбирання exe


def find_line_id(lid):
    for base in LINES_DIRS:
        for ext in ("mp3", "wav"):
            p = base / f"{lid}.{ext}"
            if p.exists() and p.stat().st_size > 500:
                return p
    return None


def find_line(text):
    """Готовий запис цієї фіксованої репліки (XTTS із Colab), якщо він є."""
    from .voice_lines import line_id
    return find_line_id(line_id(text))


def synth_edge(text, lang, out):
    """Озвучити текст голосами Microsoft (потрібен інтернет і пакет edge-tts). Кидає виняток при невдачі."""
    import edge_tts  # type: ignore
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")

    async def go():
        await edge_tts.Communicate(text, EDGE_VOICE[lang], **EDGE_STYLE).save(str(tmp))
    asyncio.run(go())
    if not tmp.exists() or tmp.stat().st_size < 1000:
        raise RuntimeError("порожній звук")
    tmp.replace(out)


class VoicePlayer(QObject):
    done = Signal()
    prepared = Signal(str, str)        # шлях до звуку ("" якщо немає), текст субтитрів
    started = Signal(str)              # субтитри, коли звук починає грати
    ready = Signal(str)                # готовий звук відповіді

    def __init__(self, parent=None, volume=0.9):
        super().__init__(parent)
        self._player = self._audio = None
        self._volume = volume
        self.prepared.connect(self._on_prepared)
        self.ready.connect(self._on_ready)
        self._seq = 0

    def prepare_intro(self, lang):
        """Знайти чи створити звук (у фоновому потоці), потім зіграти. Субтитри: текст мови користувача."""
        def work():
            texts = load_texts()
            path, sub = find_audio(lang), texts.get(lang, "")
            if path is None and lang != "en" and texts.get(lang):
                try:
                    synth_edge(texts[lang], lang, CACHE_DIR / f"intro_{lang}.mp3")
                    path = find_audio(lang)
                except Exception:
                    path = None
            if path is None:
                path = find_audio("en")          # запасний варіант: оригінал + субтитри
            self.prepared.emit(str(path) if path else "", sub)
        threading.Thread(target=work, daemon=True).start()

    def speak_fixed(self, text):
        """Зіграти готовий запис репліки. True, якщо він є."""
        p = find_line(text)
        if not p:
            return False
        self.stop()
        self.play(p)
        return True

    def say(self, text, lang, stage):
        """Озвучити відповідь (фоново). Нова фраза скасовує стару. Збої мовчки ігноруються."""
        t = spoken_text(text)
        if not t or not edge_available():
            return False
        self.stop()
        self._seq += 1
        seq = self._seq
        out = CACHE_DIR / "tts" / f"r{int(time.time() * 1000)}.mp3"

        def work():
            try:
                synth_reply(t, lang if lang in LANGS else "uk", stage, out)
                if seq == self._seq:
                    self.ready.emit(str(out))
            except Exception:
                pass
            clean_tts_cache()
        threading.Thread(target=work, daemon=True).start()
        return True

    def _on_ready(self, path):
        self.play(path)

    def _on_prepared(self, path, sub):
        self.subtitle = sub
        self.started.emit(sub)
        if path:
            self.play(path)
        else:
            self.done.emit()

    def play(self, path):
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        if self._player is None:
            self._audio = QAudioOutput()
            self._audio.setVolume(self._volume)
            self._player = QMediaPlayer()
            self._player.setAudioOutput(self._audio)
            self._player.mediaStatusChanged.connect(
                lambda st: self.done.emit() if st == QMediaPlayer.MediaStatus.EndOfMedia else None)
            self._player.errorOccurred.connect(lambda *a: self.done.emit())
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def stop(self):
        self._seq += 1
        if self._player is not None:
            self._player.stop()
