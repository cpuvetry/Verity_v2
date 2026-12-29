"""Створює voice_lines.json (усі фіксовані репліки) і блокнот Colab Verity_voice_colab.ipynb.
Запуск: python tools/make_colab.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from verity import voice as V  # noqa: E402
from verity.voice_lines import collect  # noqa: E402

lines = collect()
texts = V.load_texts()
if texts.get("uk"):
    lines["intro_uk"] = texts["uk"]
(ROOT / "tools" / "voice_lines.json").write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")

CELLS = [
    ("md", "# Голос Веріті (XTTS-v2, безкоштовно)\n"
           "1. Меню **Середовище виконання → Змінити тип → T4 GPU**.\n"
           "2. Запускай клітинки по черзі. У клітинці 2 завантаж **свій запис голосу** (mp3/wav, чим довший і чистіший, тим краще; "
           "краще кілька файлів) і файл **voice_lines.json**.\n"
           "3. Після клітинки 4 **послухай пробну фразу**. Якщо не подобається: додай чистіші записи або змін `SPEED`/`TEMP`.\n"
           "4. Клітинка 5 генерує всі репліки й дає `lines.zip`."),
    ("code", "!pip -q install coqui-tts\nimport os\nos.environ['COQUI_TOS_AGREED'] = '1'   # ліцензія XTTS: лише некомерційне використання\nprint('ok')"),
    ("code", "from google.colab import files\nup = files.upload()\nprint(list(up))"),
    ("code", "import glob, json, subprocess, os\nos.makedirs('refs', exist_ok=True)\n"
             "for i, f in enumerate([f for f in up if not f.endswith('.json')]):\n"
             "    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', f, '-ar', '22050', '-ac', '1', f'refs/ref{i}.wav'], check=True)\n"
             "REFS = sorted(glob.glob('refs/*.wav'))\nLINES = json.load(open('voice_lines.json', encoding='utf-8'))\nprint(len(REFS), 'зразків;', len(LINES), 'реплік')\n"
             "from TTS.api import TTS\nimport IPython.display as ipd\n"
             "import torch\nDEV = 'cuda' if torch.cuda.is_available() else 'cpu'\nprint('Пристрій:', DEV, '(на cpu буде значно повільніше)')\ntts = TTS('tts_models/multilingual/multi-dataset/xtts_v2').to(DEV)\n"
             "SPEED, TEMP = 0.92, 0.65\n"
             "import re, numpy as np, soundfile as sf\n"
             "def chunks(text, limit=180):\n"
             "    # свій розподіл на речення: вбудований сегментатор TTS не знає української (KeyError: 'uk')\n"
             "    out, cur = [], ''\n"
             "    for s in re.split(r'(?<=[.!?…])\\s+', text.strip()):\n"
             "        if cur and len(cur) + len(s) + 1 > limit:\n            out.append(cur); cur = s\n"
             "        else:\n            cur = (cur + ' ' + s).strip()\n"
             "    if cur:\n        out.append(cur)\n    return out or [text]\n"
             "def say(text, path):\n"
             "    sr = tts.synthesizer.output_sample_rate\n"
             "    gap = np.zeros(int(sr * 0.25), dtype=np.float32)\n"
             "    parts = []\n"
             "    for c in chunks(text):\n"
             "        w = tts.tts(text=c, speaker_wav=REFS, language='uk', split_sentences=False, speed=SPEED, temperature=TEMP)\n"
             "        parts += [np.asarray(w, dtype=np.float32), gap]\n"
             "    sf.write(path, np.concatenate(parts[:-1]), sr)\n"
             "say('Привіт! Я Веріті. Не відводь очей.', 'test.wav')\nipd.Audio('test.wav')"),
    ("code", "os.makedirs('lines', exist_ok=True)\nfrom tqdm import tqdm\n"
             "for k, t in tqdm(LINES.items()):\n"
             "    mp3 = f'lines/{k}.mp3'\n"
             "    if os.path.exists(mp3):\n        continue\n"
             "    say(t, 'tmp.wav')\n"
             "    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', 'tmp.wav', '-b:a', '64k', mp3], check=True)\n"
             "!zip -qr lines.zip lines\nfiles.download('lines.zip')"),
]
nb = {"cells": [({"cell_type": "markdown", "metadata": {}, "source": s.splitlines(True)} if k == "md" else
                 {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.splitlines(True)})
                for k, s in CELLS],
      "metadata": {"accelerator": "GPU", "colab": {"provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"}},
      "nbformat": 4, "nbformat_minor": 5}
(ROOT / "tools" / "Verity_voice_colab.ipynb").write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(lines), "реплік; блокнот записано")
