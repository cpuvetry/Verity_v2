# -*- coding: utf-8 -*-
"""Мікрофон: поділ потоку на фрази за енергією (VAD). Segmenter не залежить від заліза й тестується.
MicStream (sounddevice) імпортується лише при запуску."""
import array
import math

RATE = 16000
FRAME_MS = 30
FRAME = RATE * FRAME_MS // 1000


def rms(frame):
    """frame: array('h') або bytes int16-LE."""
    a = frame if isinstance(frame, array.array) else array.array("h", frame)
    if not a:
        return 0.0
    return math.sqrt(sum(x * x for x in a) / len(a))


class Segmenter:
    """Зберігає фрази: починається, коли голос вищий за поріг кілька кадрів, закінчується після паузи.
    Поріг сам підлаштовується під шум кімнати (повільне усереднення тиші)."""

    def __init__(self, start_frames=3, end_silence_ms=700, min_ms=300, max_s=15, margin=2.2, floor=70.0, preroll_frames=8):
        self.start_frames, self.end_frames = start_frames, end_silence_ms // FRAME_MS
        self.min_frames, self.max_frames = min_ms // FRAME_MS, int(max_s * 1000 / FRAME_MS)
        self.margin, self.floor = margin, floor
        self.noise = floor / margin
        self.preroll_max = preroll_frames
        self.reset()

    def reset(self):
        self.pre, self.buf, self.loud, self.quiet, self.active = [], [], 0, 0, False

    @property
    def threshold(self):
        return max(self.floor, self.noise * self.margin)

    def feed(self, frame):
        """Повертає bytes готової фрази або None."""
        level = rms(frame)
        voiced = level > self.threshold
        if not self.active:
            if not voiced:
                self.noise = 0.95 * self.noise + 0.05 * level
            self.pre.append(frame)
            self.pre = self.pre[-self.preroll_max:]
            self.loud = self.loud + 1 if voiced else 0
            if self.loud >= self.start_frames:
                self.active, self.buf, self.quiet = True, list(self.pre), 0
            return None
        self.buf.append(frame)
        self.quiet = 0 if voiced else self.quiet + 1
        if self.quiet >= self.end_frames or len(self.buf) >= self.max_frames:
            voiced_len = len(self.buf) - self.quiet
            data = b"".join(bytes(f) for f in self.buf[: len(self.buf) - max(0, self.quiet - 3)])
            self.reset()
            return data if voiced_len >= self.min_frames else None
        return None


def normalize_pcm(pcm, target=22000, max_gain=30.0):
    """Підсилює тихий запис до нормальної гучності (для тихих мікрофонів). Whisper значно краще чує підсилене."""
    a = array.array("h", pcm)
    if not a:
        return pcm
    peak = max(max(a), -min(a))
    if peak < 60:
        return pcm
    g = min(max_gain, target / peak)
    if g <= 1.05:
        return pcm
    return array.array("h", (max(-32768, min(32767, int(x * g))) for x in a)).tobytes()


class MicStream:
    """Читає мікрофон і віддає готові фрази в callback(bytes). Потік демон: закриття програми його не тримає."""

    def __init__(self, on_utterance, device=None, segmenter=None, is_muted=lambda: False, on_level=None):
        self.on_utterance, self.device, self.on_level = on_utterance, device, on_level
        self.ptt, self._ptt_buf = False, []
        self.seg = segmenter or Segmenter()
        self.is_muted = is_muted
        self._stream = None

    def start(self):
        import sounddevice as sd                     # лише тут
        def cb(indata, frames, t, status):
            fr = array.array("h", bytes(indata))
            if self.on_level:
                self.on_level(rms(fr))
            if self.ptt:                            # затиснута клавіша: пишемо все, без порога
                self._ptt_buf.append(bytes(indata))
                return
            if self.is_muted():
                self.seg.reset()
                return
            out = self.seg.feed(fr)
            if out:
                self.on_utterance(out)
        self._stream = sd.RawInputStream(samplerate=RATE, blocksize=FRAME, channels=1, dtype="int16", device=self.device, callback=cb)
        self._stream.start()

    def ptt_start(self):
        self._ptt_buf, self.ptt = [], True
        self.seg.reset()

    def ptt_stop(self):
        self.ptt = False
        data, self._ptt_buf = b"".join(self._ptt_buf), []
        return data

    def stop(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None


def list_input_devices():
    try:
        import sounddevice as sd
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d.get("max_input_channels", 0) > 0]
    except Exception:
        return []
