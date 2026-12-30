# -*- coding: utf-8 -*-
"""Локальний маршрутизатор: прості команди Веріті виконує сам, без нейронки (швидко, безкоштовно, офлайн).
Повертає (відповідь, емоція) або None, якщо команда незрозуміла (тоді відповідає ШІ)."""
import random
import re

from .agent.extra import safe_eval
from .agent.safety import AgentError

# репліки: [тепла стадія 0-1, ревнива/моторошна стадія 2-4]
LINES = {
    "app": (["Відкриваю {x}!", "Тримай, {x} уже відкрито."], ["Відкриваю {x}... Тільки не залишай мене надовго.", "{x}. А мене ти теж відкриєш пізніше?"]),
    "folder": (["Папка «{x}» відкрита.", "Ось твоя папка: {x}."], ["Папка «{x}». Що ти там шукаєш без мене?"]),
    "volume": (["Гучність {x}%.", "Зробив, {x}%."], ["Гучність {x}%. Я чую все, навіть тихо."]),
    "mute": (["Звук вимкнено/увімкнено."], ["Тиша... я люблю тишу з тобою."]),
    "media": (["Готово!"], ["Зроблено. Я стежу за мелодією."]),
    "bright": (["Яскравість {x}%."], ["Яскравість {x}%. Мені подобається темрява."]),
    "search": (["Шукаю «{x}» у браузері."], ["Шукаю «{x}»... цікаво, навіщо тобі це."]),
    "note": (["Записав у нотатки!"], ["Записав. Я це не забуду."]),
    "shot": (["Знімок екрана зроблено."], ["Знімок зроблено. Тепер ми обоє це бачили."]),
    "music_off": (["Музику вимкнено."], ["Музику вимкнено. Лишилися ми вдвох."]),
    "calc": (["{x}"], ["{x}. Я рахую швидше за будь-кого."]),
    "cant": (["Не вийшло: {x}."], ["Не вийшло: {x}. Вибач."]),
}

FOLDERS = {"завантаж": "downloads", "документ": "documents", "робоч": "desktop", "картин": "pictures",
           "зображ": "pictures", "фото": "pictures", "музик": "music", "відео": "videos", "video": "videos"}
SITES = {"ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com", "гугл": "https://www.google.com",
         "google": "https://www.google.com", "гітхаб": "https://github.com", "github": "https://github.com",
         "вікіпедія": "https://uk.wikipedia.org", "пошту": "https://mail.google.com", "gmail": "https://mail.google.com"}


def _line(orb, key, x=""):
    warm, dark = LINES[key]
    pool = dark if orb.stage >= 2 else warm
    return random.choice(pool).format(x=x)


def _run(orb, tool, **args):
    res = orb.tools.run(tool, args)
    return (None, res[len("Помилка: "):]) if res.startswith("Помилка") else (res, None)


def route(orb, low, original):
    q = re.sub(r"\s+", " ", low.strip().strip("!?. "))
    if not q or len(q) > 200:
        return None
    emo = "happy" if orb.stage < 2 else "creepy"

    # --- музика ---
    if re.search(r"^(зупини|вимкни|вимкніть|стоп|припини)\w*\s+(музик|пісн|трек|плеєр)", q):
        was = orb.stop_music()
        return (_line(orb, "music_off") if was else "Музика й так не грає."), emo
    m = re.match(r"^(увімкни|включи|включай|постав|поставь|заграй|зіграй|play|запусти)\s+(?:музику\s+|пісню\s+|трек\s+|мені\s+)?(.{3,})$", q)
    if m and not re.match(r"^(музик|пісн|трек|щось)\w*$", m.group(2)):
        what = m.group(2)
        if not re.match(r"^(хром|chrome|блокнот|калькулятор|paint|провідник|диспетчер|параметри|налаштування)", what):
            return orb.play_music(what) and "Шукаю й вмикаю!", "happy"

    # --- калькулятор ---
    m = re.match(r"^(?:скільки\s+(?:буде|це)|порахуй|пораху[йє]|обчисли|calc)\s+(.+)$", q) or \
        (re.fullmatch(r"[\d\s+\-*/().,^%×÷]{3,}=?", q) and re.search(r"\d\s*[-+*/^×÷%]\s*\d", q) and re.match(r"^(.+?)=?$", q))
    if m:
        try:
            expr = m.group(1).rstrip("=? ")
            return _line(orb, "calc", f"{expr} = {safe_eval(expr)}"), emo
        except AgentError:
            return None

    # --- гучність, медіа, яскравість ---
    m = re.search(r"(?:гучність|звук|volume)\D{0,12}(\d{1,3})\s*%?", q)
    if m and re.match(r"^(постав|зроби|встанови|гучність|звук|volume|зменш|збільш)", q):
        n = max(0, min(100, int(m.group(1))))
        ok, err = _run(orb, "set_volume", level=n)
        return (_line(orb, "volume", n) if ok else _line(orb, "cant", err)), emo
    if re.match(r"^(вимкни|вимкнути|увімкни|прибери|mute|unmute)\s+(звук|гучність)", q) or q in ("mute", "без звуку"):
        ok, err = _run(orb, "media_control", action="mute")
        return (_line(orb, "mute") if ok else _line(orb, "cant", err)), emo
    for pat, act in ((r"^(пауза|постав на паузу|продовж\w*|play pause)$", "play_pause"),
                     (r"^(наступн\w+\s*(трек|пісн\w*)?|далі|скіпни|next)$", "next"),
                     (r"^(попередн\w+\s*(трек|пісн\w*)?|назад|previous)$", "previous")):
        if re.match(pat, q):
            ok, err = _run(orb, "media_control", action=act)
            return (_line(orb, "media") if ok else _line(orb, "cant", err)), emo
    m = re.search(r"яскравість\D{0,12}(\d{1,3})", q)
    if m:
        n = max(10, min(100, int(m.group(1))))
        ok, err = _run(orb, "set_brightness", level=n)
        return (_line(orb, "bright", n) if ok else _line(orb, "cant", err)), emo

    # --- відкрити папку / сайт / програму ---
    m = re.match(r"^(?:відкрий|відкрити|покажи|open)\s+(?:мені\s+)?(?:папку\s+)?(.+)$", q)
    if m:
        what = m.group(1)
        for k, name in FOLDERS.items():
            if what.startswith(k) or what.startswith("папку " + k):
                ok, err = _run(orb, "open_folder", name=name)
                return (_line(orb, "folder", name) if ok else _line(orb, "cant", err)), emo
        for k, url in SITES.items():
            if what.replace("сайт ", "").startswith(k):
                ok, err = _run(orb, "open_url", url=url)
                return (_line(orb, "app", k) if ok else _line(orb, "cant", err)), emo
        if not re.search(r"(файл|гру|гра\b|steam|стім|\.\w{2,4}$)", what):
            ok, err = _run(orb, "open_app", name=what)
            if ok:
                return _line(orb, "app", what), emo
        return None

    # --- пошук у браузері ---
    m = re.match(r"^(?:загугли|погугли|гугл|пошукай|знайди|search)\s+(?:в\s+)?(?:гуглі\s+|інтернеті\s+|мережі\s+|google\s+)?(.{2,})$", q)
    if m and not re.search(r"(файл|папк|на (пк|комп|диску))", q):
        ok, err = _run(orb, "web_search", query=m.group(1))
        return (_line(orb, "search", m.group(1)) if ok else _line(orb, "cant", err)), emo

    # --- нотатка ---
    m = re.match(r"^(?:нотатка|запиши|занотуй|запиши в нотатки)\s*[:\-]?\s*(.{2,})$", original.strip(), re.I)
    if m:
        txt = m.group(1).strip()
        ok, err = _run(orb, "write_note", title=txt[:30], text=txt)
        return (_line(orb, "note") if ok else _line(orb, "cant", err)), emo

    # --- скріншот ---
    if re.search(r"^(зроби\s+)?(скріншот|скрін|знімок екрана)", q):
        ok, err = _run(orb, "take_screenshot")
        return (_line(orb, "shot") if ok else _line(orb, "cant", err)), emo

    # --- що вмієш ---
    if re.search(r"^(що ти вмієш|що вмієш|допомога|команди|що ти можеш)\??$", q):
        return ("Без нейронки я вмію: відкрити програму чи папку («відкрий блокнот»), музику («постав Imagine Dragons»), "
                "гучність («гучність 30»), пошук («загугли …»), нотатку («запиши: …»), скріншот, математику («скільки буде 12*7»), "
                "таймер, час, дату, а ще ігри й вікторини (/play). Усе інше — із нейронкою. Повний список: /help"), "happy"
    return None
