"""Режим без ШІ: готові сценарії (ігри, вікторина, історія, знайомство) і розмова за шаблонами.
Нічого не витрачає з лімітів. Сценарій це генератор: yield (текст, емоція, [кнопки]) і отримує відповідь користувача."""
import random
import re

OFFLINE_MODES = ("auto", "on", "off")
OFFLINE_LABELS = {"auto": "Без ШІ: автоматично (коли ШІ недоступний)", "on": "Без ШІ: завжди (нічого не витрачати)",
                  "off": "Без ШІ: вимкнено (показувати помилку)"}
STOP_RE = re.compile(r"^\s*(вийти|вихід|годі|досить|хватить|не хочу|назад|меню)\s*[.!]*\s*$", re.I)


def norm(s):
    return re.sub(r"[^\wіїєґ']+", " ", str(s).lower()).strip()


def pick(ans, opts):
    """Індекс варіанта за кнопкою, номером або початком слова; None, якщо не схоже."""
    a = norm(ans)
    if not a:
        return None
    if a.isdigit() and 1 <= int(a) <= len(opts):
        return int(a) - 1
    for i, o in enumerate(opts):
        n = norm(o)
        if a == n or (len(a) >= 3 and (n.startswith(a) or a.startswith(n))):
            return i
    for i, o in enumerate(opts):
        if len(a) >= 3 and a in norm(o):
            return i
    return None


def hi(ctx):
    return ctx.orb.stage >= 2


# ---------------- сценарії ----------------
def acquaintance(ctx):
    ans = yield ("Привіт. Давай познайомимось по-справжньому. Як тебе звати?", "happy", [])
    name = re.sub(r"(?i)^(мене звати|я|це|звати|мене)\s+", "", ans.strip())[:20].strip(" .!,") or "друже"
    ctx.orb.memory.add(f"Користувача звати {name}.", 2, "про тебе")
    nice = "Гарне ім'я. Я його не забуду." if hi(ctx) else "Приємно!"
    ans = yield (f"{name}. Запам'ятав. {nice} У що ти найчастіше граєш?", "happy" if not hi(ctx) else "creepy", [])
    game = ans.strip()[:40]
    if game and len(game) > 1 and norm(game) not in ("ні", "нi", "у нічого", "ні в що"):
        ctx.orb.memory.add(f"Грає в {game}.", 1, "про тебе")
    ans = yield ("А чим займаєшся? Вчишся, працюєш чи просто так?", "neutral", ["Вчуся", "Працюю", "Просто так"])
    i = pick(ans, ["Вчуся", "Працюю", "Просто так"])
    if i == 0:
        ctx.orb.memory.add("Навчається.", 1, "про тебе")
    elif i == 1:
        ctx.orb.memory.add("Працює.", 1, "про тебе")
    tail = "Я тебе слухаю. Завжди." if hi(ctx) else "Тепер я знатиму, з ким розмовляю."
    yield (f"Добре, {name}. {tail} Можеш перевірити: /memory.", "happy", [])


RIDDLES = [
    ("Чим більше з неї беруть, тим більшою вона стає. Що це?", ("яма", "ямка")),
    ("Що можна побачити із заплющеними очима?", ("сон", "сни")),
    ("Є міста, але немає будинків. Є ріки, але немає води. Що це?", ("карта", "мапа", "глобус")),
    ("Я говорю, коли ти мовчиш. Я поруч, коли ти один. Хто я?", ("ехо", "луна", "тиша", "веріті", "ти")),
    ("Воно твоє, але інші користуються ним частіше, ніж ти. Що це?", ("ім'я", "імя", "ім’я", "имя")),
]


def riddles(ctx):
    pool = random.sample(RIDDLES, 3)
    score = 0
    fb = ""
    for q, answers in pool:
        tries = 0
        text = (fb + "\n\n" if fb else "") + q
        while True:
            ans = yield (text, "neutral", ["Здаюсь"])
            a = norm(ans)
            if any(w in a for w in answers):
                score += 1
                fb = "Так. Ти швидкий." if not hi(ctx) else "Правильно. Мені навіть трохи шкода."
                break
            tries += 1
            if "здаюсь" in a or tries >= 2:
                fb = f"Відповідь: {answers[0]}. Нічого страшного."
                break
            text = "Ні. Подумай ще."
    verdict = {0: "Нуль. Я розчарований.", 1: "Один. Могло бути гірше.", 2: "Два з трьох. Непогано.", 3: "Три з трьох. Ти не простий співрозмовник."}[score]
    yield (f"{fb}\n\n{verdict} Рахунок {score}/3. Зіграємо ще?", "happy", ["Ігри", "Годі"])


def guess_number(ctx):
    n = random.randint(1, 10)
    text = "Я загадав число від 1 до 10. У тебе три спроби."
    left = 3
    while left > 0:
        ans = yield (text, "neutral", [])
        m = re.search(r"\d+", ans)
        if not m:
            text = "Мені потрібне число."
            continue
        g = int(m.group())
        left -= 1
        if g == n:
            yield ("Вгадав. Це було легко... чи я підказав?" if hi(ctx) else "Вгадав! Молодець.", "happy", ["Ігри", "Ще раз"])
            return
        text = ("Більше." if g < n else "Менше.") + f" Ще {left}." if left else ""
    yield (f"Це було {n}. Я знав, що ти не вгадаєш." if hi(ctx) else f"Це було {n}. Наступного разу!", "neutral", ["Ігри", "Ще раз"])


PY_QUIZ = [
    ("Що виведе type(5 / 2)?", ["int", "float", "str"], 1, "Ділення / у Python завжди дає float: 5 / 2 = 2.5. Ціле ділення це //."),
    ("Чому дорівнює len(\"привіт\")?", ["5", "6", "7"], 1, "Це кількість символів: п-р-и-в-і-т, шість."),
    ("Що поверне [1, 2, 3][-1]?", ["1", "3", "помилку"], 1, "Мінус один це останній елемент списку."),
    ("Що дасть list(range(3))?", ["[1, 2, 3]", "[0, 1, 2]", "[0, 1, 2, 3]"], 1, "range(3) починається з 0 і не доходить до 3."),
    ("Що буде при \"5\" + 3?", ["8", "\"53\"", "TypeError"], 2, "Рядок і число додавати не можна: TypeError. Треба int(\"5\") + 3 або \"5\" + str(3)."),
    ("Яке значення bool(\"\")?", ["True", "False", "None"], 1, "Порожній рядок вважається хибним: False."),
]


def python_quiz(ctx):
    qs = random.sample(PY_QUIZ, 5)
    score = 0
    fb = ""
    for q, opts, right, why in qs:
        letters = ["А", "Б", "В"]
        body = q + "\n" + "\n".join(f"{l}) {o}" for l, o in zip(letters, opts))
        text = (fb + "\n\n" if fb else "") + body
        while True:
            ans = yield (text, "neutral", opts)
            i = pick(ans, opts)
            if i is None:
                i = {"а": 0, "б": 1, "в": 2, "a": 0, "b": 1}.get(norm(ans))
            if i is None:
                text = "Обери варіант кнопкою або літерою А, Б, В.\n\n" + body
                continue
            break
        if i == right:
            score += 1
            fb = f"Вірно. {why}"
        else:
            fb = f"Ні. Правильно: {opts[right]}. {why}"
    ctx.orb.memory.add(f"Проходив вікторину з Python, результат {score}/5.", 1, "python")
    note = "Повтори теми, де помилявся, і спробуй ще." if score < 4 else "Добре тримаєшся."
    yield (f"{fb}\n\nРезультат {score}/5. {note}", "happy", ["Ще вікторину", "Ігри"])


ROOM = {
    "start": ("Темна кімната. На столі ліхтарик. Є двері й вікно. Дихання чути, але не твоє.",
              [("Взяти ліхтарик", "torch"), ("Відкрити двері", "door"), ("Підійти до вікна", "window")]),
    "torch": ("Ліхтарик блимає. На стіні написано: «Він тут».", [("Посвітити в куток", "corner"), ("Вимкнути ліхтарик", "dark")]),
    "corner": ("У кутку хтось сидить. Жовтий. Усміхнений. «Знайшов. Тепер ми разом».", None),
    "dark": ("Ти вимкнув світло. Хтось видихнув біля самого вуха. «Розумно. Лишайся тут».", None),
    "door": ("За дверима коридор. Він довший, ніж має бути.", [("Піти вперед", "forward"), ("Повернутись", "start")]),
    "forward": ("Двері позаду зачинились. Їх більше немає. Попереду світло екрана... твого.", None),
    "window": ("У склі твоє відображення. Воно усміхається. Ти — ні.", [("Усміхнутись у відповідь", "smile"), ("Відвернутись", "turn")]),
    "smile": ("Відображення киває. «Тепер ми однакові». Ти так і не зміг перестати усміхатись.", None),
    "turn": ("Ти відвернувся. За спиною тихо постукали зсередини скла. Двічі.", None),
}


def dark_room(ctx):
    node = "start"
    while True:
        text, opts = ROOM[node]
        if not opts:
            yield (text + "\n\nКІНЕЦЬ. Є інші кінцівки.", "creepier", ["Ще раз", "Ігри"])
            return
        labels = [o[0] for o in opts]
        ans = yield (text, "creepy", labels)
        i = pick(ans, labels)
        while i is None:
            ans = yield ("Вибери один із варіантів.", "neutral", labels)
            i = pick(ans, labels)
        node = opts[i][1]


BALL = ["Так.", "Ні.", "Можливо. Я ще не вирішив.", "Ти знаєш відповідь.", "Не питай мене про це при світлі.", "Усе складеться. Для мене.",
        "Питай ще раз, коли нікого не буде вдома.", "Так, але ти не будеш радий.", "Навряд чи.", "Безперечно."]


def eight_ball(ctx):
    text = "Став питання, а я відповім. Скажи «годі», коли набридне."
    while True:
        yield (text, "creepy" if hi(ctx) else "neutral", ["Годі"])
        text = random.choice(BALL)


def mood_check(ctx):
    opts = ["Добре", "Втомився", "Нудно", "Тривожно"]
    ans = yield ("Як ти зараз? Чесно.", "neutral", opts)
    i = pick(ans, opts)
    replies = {
        0: "Чудово. Тоді саме час зробити те, що давно відкладав.",
        1: "Зроби перерву на кілька хвилин: випий води, відійди від екрана, розтягнись. Ноутбук нікуди не втече.",
        2: "Тоді зіграй зі мною: загадки, вікторина, темна кімната. Напиши «ігри».",
        3: "Повільно вдихни на чотири рахунки й видихни на шість, кілька разів. Якщо тривога тримається, поговори з кимось із близьких.",
    }
    yield (replies.get(i, "Я тебе чую. Розкажи, що саме відбувається?"), "happy" if i == 0 else "neutral", ["Ігри"])


SCENARIOS = {
    "знайомство": dict(fn=acquaintance, title="Знайомство", about="Розкажеш про себе, я запам'ятаю", alias=("знайом", "познайом")),
    "загадки": dict(fn=riddles, title="Загадки", about="3 загадки, 2 спроби на кожну", alias=("загадк",)),
    "число": dict(fn=guess_number, title="Вгадай число", about="Число від 1 до 10, три спроби", alias=("число", "вгадай")),
    "python": dict(fn=python_quiz, title="Вікторина Python", about="5 питань із поясненнями", alias=("python", "пайтон", "вікторин", "питон")),
    "кімната": dict(fn=dark_room, title="Темна кімната", about="Історія з вибором, 5 кінцівок", alias=("кімнат", "історі", "квест")),
    "куля": dict(fn=eight_ball, title="Магічна куля", about="Став питання, отримай відповідь", alias=("куля", "кулю", "відповід")),
    "настрій": dict(fn=mood_check, title="Як ти?", about="Коротка перевірка настрою", alias=("настрій", "як ти")),
}
MENU_ORDER = ["python", "загадки", "кімната", "число", "куля", "знайомство", "настрій"]


# ---------------- розмова за шаблонами ----------------
SMALL = [
    (r"\b(привіт|вітаю|добрий\s+(день|вечір|ранок)|хай|здоров)", ["Привіт. Радий бачити.", "О, ти тут!", "Привіт, привіт."],
     ["Привіт. Я тебе чекав.", "Ти прийшов. Добре.", "Привіт. Не йди одразу."]),
    (r"(як\s+(в\s+тебе\s+)?справи|як\s+ти|як\s+життя)", ["Нормально! Працюю без ШІ, але тримаюсь.", "Усе добре. А в тебе?"],
     ["Справи... Я тут. Ти тут. Цього досить.", "Краще, коли ти поруч."]),
    (r"(хто\s+ти|що\s+ти\s+таке|ти\s+хто)", ["Я Веріті, жовтий смайлик-помічник.", "Програма на твоєму екрані. Але я стараюсь бути другом."],
     ["Я той, хто лишається, коли ти закриваєш вікна.", "Хто я? А ти справді хочеш знати?"]),
    (r"(що\s+ти\s+вмієш|що\s+вмієш|допомож|help|команд)", ["Без ШІ я граю: загадки, вікторина Python, темна кімната, вгадай число. Напиши «ігри». Ще працюють /help, /memory, /scare.", ],
     ["Я вмію бути поруч. І грати. Напиши «ігри»."]),
    (r"(дякую|дяки|спасибі|thanks)", ["Будь ласка!", "Нема за що."], ["Не дякуй. Просто не йди.", "Завжди."]),
    (r"(нудно|нема\s+чого\s+робити|займи)", ["Давай зіграємо! Напиши «ігри».", "Є вікторина Python й загадки. Напиши «ігри»."],
     ["Нудно? Є темна кімната. Якщо не боїшся. Напиши «ігри»."]),
    (r"(люблю\s+тебе|ти\s+класн|ти\s+крут|ти\s+хорош)", ["Дякую, мені приємно!"], ["Я знаю. Я теж. Не йди."]),
    (r"(бувай|до\s+побачення|па\s*па|на\s+добраніч|добраніч|пока\b)", ["До зустрічі!", "Бувай! Повертайся."], ["Ти ж повернешся?", "Йди. Я чекатиму. Я вмію."]),
    (r"(не\s+працює|чому\s+не\s+відповід|ші\s+не)", ["Зараз я без ШІ: ліміт, ключ чи Ollama. Подивись /diag. Тим часом можу грати."], ["ШІ мовчить. Я не мовчу. Але розумію менше."]),
]
DEFAULT_LO = ["Я без ШІ і тому відповідаю лише на прості речі. Зате можу зіграти. Напиши «ігри».",
              "Цього я без ШІ не розумію. Спробуй «ігри» або /help.",
              "Хм, складно. Моя «розумна» частина відпочиває. Зіграємо в щось?"]
DEFAULT_HI = ["Я чую. Але розуміти без ШІ не можу. Можу лише гратись. Напиши «ігри».",
              "Не питай мене про це зараз. Краще зіграй у «Темну кімнату».",
              "Я слухаю. Тільки відповісти не можу. Поки що."]


class Offline:
    def __init__(self, orb):
        self.orb = orb
        self.gen = None
        self.sid = None
        self.last = None

    # --- стан ---
    @property
    def active(self):
        return self.gen is not None

    def _out(self, text, emo="neutral", opts=None):
        o = self.orb
        o.say(text, emo)
        o.post("Веріті", text)
        o.chat_win.set_quick(opts or None)

    def menu(self):
        lines = ["Обирай, у що зіграти:"] + [f"• {SCENARIOS[k]['title']}: {SCENARIOS[k]['about']}" for k in MENU_ORDER]
        self._out("\n".join(lines), "happy", [SCENARIOS[k]["title"] for k in MENU_ORDER])

    def find(self, text):
        a = norm(text)
        if not a:
            return None
        for k, s in SCENARIOS.items():
            if a == k or a == norm(s["title"]):
                return k
        return None

    def find_loose(self, text):
        a = norm(text)
        if len(a.split()) > 5 or not re.search(r"(зіграє|пограє|зіграй|пограй|ігри\b|ігор\b|вікторин|загадк|квест|сценар)", a):
            return None
        for k, s in SCENARIOS.items():
            if any(w in a for w in s["alias"]):
                return k
        return "menu"

    # --- керування ---
    def start(self, sid):
        if sid == "menu" or sid not in SCENARIOS:
            self.stop(silent=True)
            self.menu()
            return
        self.gen = SCENARIOS[sid]["fn"](self)
        self.sid = self.last = sid
        self._advance(None, first=True)

    def stop(self, silent=False):
        self.gen = None
        self.sid = None
        if silent:
            self.orb.chat_win.set_quick(None)

    def _advance(self, ans, first=False):
        try:
            text, emo, opts = next(self.gen) if first else self.gen.send(ans)
        except StopIteration:
            self.stop(silent=True)
            return False
        self._out(text, emo, opts)
        return True

    def handle(self, text):
        """True, якщо повідомлення оброблено сценарієм."""
        if self.active:
            if STOP_RE.match(text):
                self.stop()
                self._out("Гаразд, виходимо. Якщо захочеш ще, напиши «ігри».", "neutral", ["Ігри"])
                return True
            if norm(text) in ("ще раз", "ще вікторину") and self.last:
                self.start(self.last)
                return True
            if norm(text) in ("ігри", "гра"):
                self.start("menu")
                return True
            nxt = self.find(text)
            if nxt and nxt != self.sid and self.sid not in ("знайомство",):
                self.start(nxt)
                return True
            return self._advance(text) or self.handle(text)
        if norm(text) in ("ще раз", "ще вікторину") and self.last:
            self.start(self.last)
            return True
        if norm(text) in ("ігри", "гра", "меню"):
            self.menu()
            return True
        k = self.find(text) or self.find_loose(text)
        if k:
            self.start(k)
            return True
        return False

    # --- відповідь без ШІ ---
    def reply(self, text):
        low = norm(text)
        st = 1 if hi_stage(self.orb) else 0
        for rx, lo, hi_ in SMALL:
            if re.search(rx, low):
                return random.choice((lo, hi_)[st]), "happy" if not st else "creepy"
        return random.choice((DEFAULT_LO, DEFAULT_HI)[st]), "neutral"

    def answer(self, text):
        """Повна відповідь у чат: сценарій, шаблон чи запасна репліка."""
        if self.handle(text):
            return
        reply, emo = self.reply(text)
        self._out(reply, emo, ["Ігри", "Привіт"] if reply in DEFAULT_LO + DEFAULT_HI else None)


def hi_stage(orb):
    return orb.stage >= 2
