# -*- coding: utf-8 -*-
"""Завантаження голосових моделей: голоси Piper (uk, en) і перевірка залежностей. Викликається інсталером і командою /voice install."""
import urllib.request
from pathlib import Path

from .backends import MODELS_DIR, PIPER_VOICES

_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
VOICE_URLS = {
    "uk": _HF + "uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx",
    "en": _HF + "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
}


# Додаткові англійські голоси Piper для підбору схожого на Веріті (адреси з репозиторію rhasspy/piper-voices; якщо якоїсь нема, команда скаже про помилку)
CATALOG = {
    "amy": "en/en_US/amy/medium/en_US-amy-medium.onnx",
    "ryan": "en/en_US/ryan/medium/en_US-ryan-medium.onnx",
    "hfc_female": "en/en_US/hfc_female/medium/en_US-hfc_female-medium.onnx",
    "libritts": "en/en_US/libritts_r/medium/en_US-libritts_r-medium.onnx",
    "alba": "en/en_GB/alba/medium/en_GB-alba-medium.onnx",
    "jenny": "en/en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium.onnx",
}


def download_catalog_voice(name, progress=None):
    """Повертає ім'я файлу або кидає виняток."""
    rel = CATALOG[name]
    dst = MODELS_DIR / "piper" / rel.rsplit("/", 1)[1]
    for url, path in ((_HF + rel, dst), (_HF + rel + ".json", Path(str(dst) + ".json"))):
        if not path.exists():
            _fetch(url, path, progress)
    return dst.name


def missing_packages():
    """Які python-пакети для голосу не встановлені."""
    out = []
    for mod, pkg in (("sounddevice", "sounddevice"), ("numpy", "numpy"), ("faster_whisper", "faster-whisper"), ("piper", "piper-tts")):
        try:
            __import__(mod)
        except Exception:
            out.append(pkg)
    return out


def missing_voices():
    return [l for l in PIPER_VOICES if not (MODELS_DIR / "piper" / PIPER_VOICES[l]).exists()]


def _fetch(url, dst, progress):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    tmp.replace(dst)                 # файл з'являється лише повністю завантаженим


def download_voices(langs=("uk", "en"), progress=None):
    """Повертає список мов, що не вдалося завантажити (порожній = все добре)."""
    failed = []
    for lang in langs:
        try:
            dst = MODELS_DIR / "piper" / PIPER_VOICES[lang]
            for url, path in ((VOICE_URLS[lang], dst), (VOICE_URLS[lang] + ".json", Path(str(dst) + ".json"))):
                if not path.exists():
                    _fetch(url, path, progress)
        except Exception:
            failed.append(lang)
    return failed


def main():
    """python -m verity.voice.setup: завантажити голоси Piper (запускає Install.bat)."""
    miss = missing_packages()
    if miss:
        print("Не вистачає пакетів:", ", ".join(miss))
        return 1
    need = missing_voices()
    if not need:
        print("Голоси вже є.")
        return 0
    last = [-1]

    def prog(x):
        p = int(x * 100)
        if p // 10 != last[0] // 10:
            last[0] = p
            print(f"  {p}%")
    print("Завантажую голоси:", ", ".join(need))
    failed = download_voices(need, prog)
    print("Готово." if not failed else "Не вдалося: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
