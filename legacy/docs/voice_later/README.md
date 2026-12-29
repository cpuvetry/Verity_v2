# Голос (відкладено)
Усе про озвучку, прибране з програми 24.11. Щоб повернути: покласти voice.py і voice_lines.py в verity/, assets_voice у assets/voice, повернути хуки в orb.py (_play_fixed_voice, _speak_aloud, /voice, /lang) і app.py (greet).
- assets_voice/intro_en.mp3 — твій оригінальний запис.
- XTTS-v2 НЕ підтримує українську (є en, ru, pl, cs та ін.). Ідея: англійські репліки (en_lines.py, готові переклади) голосом із запису, або OpenVoice поверх українського edge-tts (Python 3.9).
- Verity_voice_colab.ipynb — блокнот (для англійської треба language='en' і тексти з en_lines.py).
