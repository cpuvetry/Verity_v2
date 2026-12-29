# -*- coding: utf-8 -*-
"""Текстова частина голосу: мова, виклик «Веріті», розбір «так/ні». Без мікрофона й моделей, тому тестується повністю."""
import re
import unicodedata
from difflib import SequenceMatcher

_CYR = re.compile(r"[а-щьюяєіїґ]", re.I)
_LAT = re.compile(r"[a-z]", re.I)


def norm(text):
    """Нижній регістр, без розділових знаків, апострофи прибрано, ё/ґ вирівняно."""
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    t = t.replace("ё", "е").replace("’", "").replace("'", "").replace("ʼ", "")
    t = re.sub(r"[^\w\s]", " ", t, flags=re.U)
    return re.sub(r"\s+", " ", t).strip()


def detect_lang(text):
    """'uk' або 'en' за часткою кирилиці й латиниці. Порожнє або цифри: 'uk'."""
    c, l = len(_CYR.findall(text or "")), len(_LAT.findall(text or ""))
    return "en" if l > c else "uk"


# ---------------- виклик ----------------
# Whisper пише ім'я по-різному, тому порівнюємо схоже на «веріті/verity», а не точний рядок.
_NAME_FORMS = ["веріті", "верити", "верiті", "верітi", "вереті", "верета", "verity", "veritee", "verry", "veriti", "veritty"]
_GREET = {"гей", "хей", "привіт", "привет", "агов", "ей", "ей-ей", "hey", "hi", "hello", "ok", "okay", "окей", "ало", "алло", "слухай", "слухай-но"}


def _is_name(word, extra=()):
    w = norm(word)
    if not w:
        return False
    forms = list(_NAME_FORMS) + [norm(x) for x in extra if norm(x)]
    if w in forms:
        return True
    return max(SequenceMatcher(None, w, f).ratio() for f in forms) >= 0.8


def split_wake(text, max_prefix=2, extra_names=()):
    """Шукає ім'я в перших словах. Повертає (є_виклик, команда_після_імені).
    'Гей, Веріті, відкрий блокнот' -> (True, 'відкрий блокнот'). Ім'я посеред речення не викликає.
    Команда береться з ОРИГІНАЛУ (щоб не загубити «12*7» чи «2+2»), але без початкової пунктуації."""
    raw = str(text or "")
    toks = list(re.finditer(r"\S+", raw))
    for i, m in enumerate(toks[: max_prefix + 1]):
        if _is_name(m.group(0), extra_names) and all(norm(t.group(0)) in _GREET for t in toks[:i]):
            return True, raw[m.end():].lstrip(" ,.:;!?-—…").strip()
    return False, norm(raw)


# ---------------- так / ні ----------------
_YES = {"так", "ага", "угу", "авжеж", "звісно", "звичайно", "давай", "роби", "добре", "ок", "окей", "гаразд", "дозволяю",
        "підтверджую", "підтвердити", "виконуй", "валяй", "yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "go", "proceed"}
_NO = {"ні", "нє", "ніт", "стоп", "скасуй", "скасувати", "відміна", "відмінити", "заборонити", "не треба", "стій", "зупинись",
       "no", "nope", "cancel", "stop", "dont", "abort", "never"}
_NO_PHRASES = ("не треба", "не роби", "не надо", "не можна", "не дозволяю", "не став", "не видаляй", "do not", "dont do", "no way")
_YES_PHRASES = ("так роби", "давай роби", "do it", "go ahead", "so do", "звісно так")


def parse_yes_no(text):
    """True / False / None (незрозуміло). Заперечення має пріоритет: «ні, не роби» = False.
    Двозначне («так ні», «так, але не…») = None, а це означає, що Веріті перепитає."""
    t = norm(text)
    if not t:
        return None
    words = t.split()
    if len(words) > 8:                     # довга фраза не є відповіддю
        return None
    if any(p in t for p in _NO_PHRASES):
        return False
    has_no = any(w in _NO for w in words)
    has_yes = any(w in _YES for w in words) or any(p in t for p in _YES_PHRASES)
    if has_no and has_yes:
        return None
    if has_no:
        return False
    if has_yes:
        return True
    return None


def short_confirm_question(prompt_text, limit=140):
    """Для озвучки: перший змістовний рядок підтвердження, без шляхів-довгот і коду."""
    lines = [l.strip() for l in str(prompt_text or "").splitlines() if l.strip()]
    first = lines[0] if lines else "Виконати цю дію?"
    first = re.sub(r"\s+", " ", first)
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0] + "…"
    return first


def speakable(text, limit=420):
    """Робить відповідь придатною для озвучки: без коду, посилань, markdown і службових тегів."""
    t = str(text or "")
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\[(?:EMO|OPEN|SEARCH|WEB|REMIND|SONG)[^\]]*\]", "", t)
    t = re.sub(r"^\s*[#>*\-•]+\s*", "", t, flags=re.M)
    t = re.sub(r"[*_~|]+", "", t)
    t = re.sub(r"\([^)]{0,120}\)", "", t) if t.strip().startswith("(") else t
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        cut = t[:limit]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[: end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"
    return t


# ---------------- усна математика ----------------
_UNITS = {"нуль": 0, "один": 1, "одна": 1, "одне": 1, "два": 2, "дві": 2, "три": 3, "чотири": 4, "пять": 5, "шість": 6, "сім": 7,
          "вісім": 8, "девять": 9, "десять": 10, "одинадцять": 11, "дванадцять": 12, "тринадцять": 13, "чотирнадцять": 14,
          "пятнадцять": 15, "шістнадцять": 16, "сімнадцять": 17, "вісімнадцять": 18, "дев'ятнадцять": 19, "девятнадцять": 19}
_TENS = {"двадцять": 20, "тридцять": 30, "сорок": 40, "пятдесят": 50, "шістдесят": 60, "сімдесят": 70, "вісімдесят": 80, "девяносто": 90, "сто": 100}
_OPS = [(r"помножити\s+на|помножене\s+на|множити\s+на|умножити\s+на|times|multiplied\s+by", "*"),
        (r"поділити\s+на|розділити\s+на|поділене\s+на|divided\s+by", "/"),
        (r"плюс|додати|plus", "+"), (r"мінус|відняти|minus", "-"),
        (r"у\s+степені|в\s+степені|to\s+the\s+power\s+of", "**")]
_CALC_START = re.compile(r"^(скільки\s+(буде|це)|порахуй|обчисли|how\s+much\s+is|what\s+is|calculate)\b", re.I)


def spoken_math(text):
    """'скільки буде двадцять п'ять плюс сім' -> 'скільки буде 25 + 7'. Лише для команд-обчислень."""
    raw = str(text or "")
    if not _CALC_START.match(raw.strip()):
        return raw
    t = raw.replace("’", "").replace("'", "")
    for pat, op in _OPS:
        t = re.sub(r"\b(?:" + pat + r")\b", f" {op} ", t, flags=re.I)
    words, out, i = t.split(), [], 0
    while i < len(words):
        w = words[i].lower().strip(",.?!")
        if w in _TENS and i + 1 < len(words) and words[i + 1].lower().strip(",.?!") in _UNITS and _UNITS[words[i + 1].lower().strip(",.?!")] < 10 and _TENS[w] < 100:
            out.append(str(_TENS[w] + _UNITS[words[i + 1].lower().strip(",.?!")])); i += 2; continue
        out.append(str(_TENS[w]) if w in _TENS else str(_UNITS[w]) if w in _UNITS else words[i])
        i += 1
    return " ".join(out)
