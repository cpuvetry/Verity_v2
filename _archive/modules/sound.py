"""Синтез і відтворення звуків (колискова, дзвіночок)."""
import sys
import math
import time
import random
import array
import wave
from .config import DATA_DIR, IS_WIN


# ============================================================
#  Звук: власний синтез (музична скринька), без зовнішніх файлів
# ============================================================
SND_RATE = 16000
MELODY = [(69, 1), (72, 1), (76, 1), (72, 1), (74, 1), (71, 1), (67, 1), (71, 1),
          (69, 1), (72, 1), (76, 1), (79, 1), (77, 1.5), (74, 0.5), (72, 1), (71, 1), (69, 3)]


def _bell(freq, dur, vol=0.5, decay=3.6):
    n = int(dur * SND_RATE)
    atk = max(1, int(0.004 * SND_RATE))
    w = 2 * math.pi * freq / SND_RATE
    out = []
    for k in range(n):
        env = math.exp(-decay * k / SND_RATE) * (k / atk if k < atk else 1.0)
        out.append(vol * env * (math.sin(w * k) + 0.35 * math.sin(2.76 * w * k) + 0.12 * math.sin(5.4 * w * k)))
    return out


def synth_lullaby(stage):
    # з кожною стадією мелодія повільніша, фальшивіша і "тоне" вниз
    beat = (0.42, 0.42, 0.46, 0.56, 0.72)[stage]
    ring = 1.1
    total_beats = sum(d for _, d in MELODY)
    length = int((total_beats * beat + ring + (1.5 if stage >= 4 else 0.0)) * SND_RATE)
    buf = [0.0] * length
    rnd = random.Random(1000 + stage)
    detune = (0, 0, 12, 28, 45)[stage]
    droop = (0.0, 0.0, 0.01, 0.06, 0.15)[stage]
    wrong = (0.0, 0.0, 0.0, 0.12, 0.28)[stage]
    t = 0.0
    for i, (m, d) in enumerate(MELODY):
        if rnd.random() < wrong:
            m += rnd.choice((-1, 1))
        f = 440.0 * 2 ** ((m - 69) / 12)
        f *= (1 - droop * i / len(MELODY)) * 2 ** (rnd.uniform(-1, 1) * detune / 1200)
        s0 = int(t * SND_RATE)
        for k, v in enumerate(_bell(f, ring)):
            j = s0 + k
            if j >= length:
                break
            buf[j] += v
        t += d * beat
    if stage >= 3:
        depth = 0.12 if stage == 3 else 0.25
        for k in range(length):
            buf[k] *= 1 - depth * (0.5 + 0.5 * math.sin(2 * math.pi * 5.0 * k / SND_RATE))
    if stage >= 4:
        w = 2 * math.pi * 55.0 / SND_RATE
        for k in range(length):
            buf[k] += 0.22 * min(1.0, k / (SND_RATE * 3.0)) * math.sin(w * k)
    return buf


def synth_chime():
    length = int(1.6 * SND_RATE)
    buf = [0.0] * length
    for t0, f in ((0.0, 880.0), (0.22, 659.25)):
        s0 = int(t0 * SND_RATE)
        for k, v in enumerate(_bell(f, 1.2, vol=0.4, decay=4.5)):
            if s0 + k < length:
                buf[s0 + k] += v
    return buf


def ensure_sound(name, builder, level=0.4):
    path = DATA_DIR / "sounds" / name
    if not path.exists():
        samples = builder()
        peak = max(1e-9, max(abs(x) for x in samples))
        scale = level * 32767 / peak
        data = array.array("h", (int(max(-32767, min(32767, x * scale))) for x in samples))
        if sys.byteorder == "big":
            data.byteswap()
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SND_RATE)
            wf.writeframes(data.tobytes())
    return path


def wav_duration(path):
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def play_sound_file(path):
    if not IS_WIN:
        return False
    try:
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:
        return False


def stop_sound():
    if not IS_WIN:
        return
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass


def cleanup_old_notes():
    d = DATA_DIR / "notes"
    try:
        for f in d.glob("*.txt"):
            if time.time() - f.stat().st_mtime > 86400:
                f.unlink()
    except Exception:
        pass


