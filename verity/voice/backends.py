# -*- coding: utf-8 -*-
"""Рушії розпізнавання й озвучки. Усе вантажиться ліниво, щоб програма запускалась і без голосових моделей."""
import array
import io
import subprocess
import sys
import wave

from ..config import DATA_DIR

MODELS_DIR = DATA_DIR / "voice"
PIPER_VOICES = {                       # мова -> (файл голосу, де лежить)
    "uk": "uk_UA-ukrainian_tts-medium.onnx",
    "en": "en_US-lessac-medium.onnx",
}


HINT_PROMPT = "Гей, Веріті. Hey Verity. Веріті, відкрий, постав, скільки буде."


class GroqSTT:
    """Whisper у хмарі Groq (whisper-large-v3-turbo): швидкий і точний, не вантажить комп'ютер. Потрібні ключ Groq та інтернет."""

    def __init__(self, key_fn):
        self.key_fn = key_fn

    def available(self):
        return bool(self.key_fn())

    def load(self):
        if not self.key_fn():
            raise RuntimeError("немає ключа Groq")

    def transcribe(self, pcm16, rate=16000):
        from groq import Groq
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm16)
        r = Groq(api_key=self.key_fn(), timeout=30.0, max_retries=1).audio.transcriptions.create(
            file=("speech.wav", buf.getvalue()), model="whisper-large-v3-turbo", response_format="verbose_json", prompt=HINT_PROMPT)
        text = (getattr(r, "text", "") or "").strip()
        lang = {"ukrainian": "uk", "english": "en", "uk": "uk", "en": "en"}.get(str(getattr(r, "language", "")).lower())
        from .text import detect_lang
        return text, lang or detect_lang(text)


class AutoSTT:
    """Вибір рушія розпізнавання за налаштуванням stt: auto (Groq, якщо є ключ, інакше локальний), groq, local. Збій хмари -> локальний."""

    def __init__(self, orb):
        self.orb = orb
        self.local = WhisperSTT()
        self.cloud = GroqSTT(lambda: getattr(orb, "api_key", "") or "")
        self.last = ""

    def mode(self):
        m = str(self.orb.settings.get("stt", "auto"))
        return m if m in ("auto", "groq", "local") else "auto"

    def _pick(self):
        m = self.mode()
        return self.cloud if (m == "groq" or (m == "auto" and self.cloud.available())) else self.local

    def load(self):
        eng = self._pick()
        eng.load()

    def transcribe(self, pcm, rate=16000):
        eng = self._pick()
        self.last = "Groq" if eng is self.cloud else "локальний Whisper"
        try:
            return eng.transcribe(pcm, rate)
        except Exception:
            if eng is self.cloud and self.local.available():       # немає інтернету чи ліміт: падаємо на локальний
                self.last = "локальний Whisper (Groq недоступний)"
                return self.local.transcribe(pcm, rate)
            raise


class WhisperSTT:
    """faster-whisper: локально, українська й англійська, мову визначає сам. Повертає (текст, мова)."""

    def __init__(self, size="small", device="cpu"):
        self.size, self.device, self._m = size, device, None

    def available(self):
        import importlib.util
        return importlib.util.find_spec("faster_whisper") is not None

    def load(self):
        """Завантажує модель (при першому запуску качає з інтернету)."""
        if self._m is None:
            from faster_whisper import WhisperModel
            self._m = WhisperModel(self.size, device=self.device, compute_type="int8", download_root=str(MODELS_DIR / "whisper"))

    def transcribe(self, pcm16, rate=16000):
        import numpy as np
        self.load()
        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        segs, info = self._m.transcribe(audio, language=None, beam_size=1, vad_filter=False, initial_prompt=HINT_PROMPT,
                                        language_detection_segments=1, condition_on_previous_text=False)
        lang = info.language if info.language in ("uk", "en") else ("en" if info.language == "en" else "uk")
        return " ".join(s.text.strip() for s in segs).strip(), lang


class PiperTTS:
    """Piper: локальні голоси uk/en. Потрібні файли .onnx у ~/.verity/voice/piper (ставить інсталер)."""

    def __init__(self, settings_fn=lambda: {}):
        self._v = {}
        self._stop = False
        self.settings_fn = settings_fn

    def _file(self, lang):
        return str(self.settings_fn().get(f"tts_voice_{lang}") or PIPER_VOICES.get(lang, "?"))

    def has(self, lang):
        return (MODELS_DIR / "piper" / self._file(lang)).exists()

    def _voice(self, lang):
        f = self._file(lang)
        if f not in self._v:
            from piper import PiperVoice
            self._v[f] = PiperVoice.load(str(MODELS_DIR / "piper" / f))
        return self._v[f]

    def synth(self, text, lang):
        """Повертає (pcm16 bytes, sample_rate)."""
        v = self._voice(lang)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            if hasattr(v, "synthesize_wav"):          # piper-tts >= 1.3
                sid = self.settings_fn().get("tts_speaker") if lang == "uk" else None
                kw = {}
                if isinstance(sid, int):
                    try:
                        from piper import SynthesisConfig
                        kw["syn_config"] = SynthesisConfig(speaker_id=sid)
                    except Exception:
                        pass
                v.synthesize_wav(text, w, **kw)
            else:                                     # старіші версії
                v.synthesize(text, w)
        buf.seek(0)
        with wave.open(buf, "rb") as r:
            return r.readframes(r.getnframes()), r.getframerate()

    def speak(self, text, lang, on_level=lambda x: None):
        import sounddevice as sd
        self._stop = False
        pcm, rate = self.synth(text, lang)
        a = array.array("h", pcm)
        step = rate // 25                              # ~25 разів/с віддаємо гучність для «рота» смайлика
        stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16")
        stream.start()
        try:
            for i in range(0, len(a), step):
                if self._stop:
                    break
                chunk = a[i:i + step]
                on_level(min(1.0, (sum(abs(x) for x in chunk) / max(1, len(chunk))) / 6000))
                stream.write(chunk.tobytes())
        finally:
            stream.stop()
            stream.close()
            on_level(0.0)

    def stop(self):
        self._stop = True


class SapiTTS:
    """Запасний голос: системний Windows (System.Speech). Лише Windows; якщо немає потрібної мови, мовчить і повідомляє."""

    def __init__(self):
        self._p = None

    def has(self, lang):
        return sys.platform.startswith("win")

    def speak(self, text, lang, on_level=lambda x: None):
        safe = text.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
              f"$v=$s.GetInstalledVoices()|?{{$_.VoiceInfo.Culture.Name -like '{lang}*'}}|select -First 1;"
              "if($v){$s.SelectVoice($v.VoiceInfo.Name)};"
              f"$s.Speak('{safe}')")
        self._p = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000 if sys.platform.startswith("win") else 0)
        on_level(0.5)
        self._p.wait()
        on_level(0.0)

    def stop(self):
        if self._p and self._p.poll() is None:
            self._p.terminate()


class Speaker:
    """Вибирає Piper, а якщо голосу цієї мови нема, то SAPI. Один об'єкт для VoiceLoop."""

    def __init__(self, piper=None, sapi=None, on_level=lambda x: None, settings_fn=lambda: {}):
        self.piper, self.sapi, self.on_level = piper or PiperTTS(settings_fn), sapi or SapiTTS(), on_level
        self.active = None

    def speak(self, text, lang, emotion=None):
        eng = self.piper if self.piper.has(lang) else self.sapi
        self.active = eng
        eng.speak(text, lang, self.on_level)

    def stop(self):
        if self.active:
            self.active.stop()
