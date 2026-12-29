"""Довготривала пам'ять Веріті («блокноти»). Усе локально, без моделі: нуль токенів на запис і пошук.
Записуємо короткі факти про користувача, згадуємо лише доречні (3-4 рядки) і поступово забуваємо дрібниці."""
import json
import re
import time
from pathlib import Path

MAX_NOTES = 5000
MAX_LEN = 140
FORGET_DAYS = 730          # дрібниця зникає, лише якщо її не згадували 2 роки
RECALL_N = 4

SECRET_RE = re.compile(r"(gsk_|AIza|AQ\.|sk-|api[_ -]?key|парол|password|token|токен|\b\d{12,19}\b)", re.I)
ERR_RE = re.compile(r"\b([A-Z][A-Za-z]+(?:Error|Exception)|SyntaxError|IndentationError)\b")

# (регулярка, шаблон факту, важливість 0..2). Важливість 2 = пам'ятати завжди.
PATTERNS = [
    (r"(?:мене звати|моє ім'я|мо[єе] ім[’']я)\s+([^\s,.!?]{2,20})", "Користувача звати {0}.", 2),
    (r"мені\s+(\d{1,2})\s*(?:рок|рік|років|р\.)", "Користувачу {0} років.", 2),
    (r"я\s+(?:живу|мешкаю)\s+(?:в|у)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,30})", "Живе в {0}.", 2),
    (r"я\s+(?:вчусь|навчаюсь|вчуся)\s+(?:в|у|на)?\s*((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Навчається: {0}.", 1),
    (r"я\s+(?:вчу|вивчаю|учу)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Вчить: {0}.", 1),
    (r"я\s+(?:люблю|обожнюю)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Любить {0}.", 1),
    (r"мій\s+улюблен(?:ий|а|е)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,50})", "Улюблене: {0}.", 1),
    (r"мо(?:я|є|й)\s+улюблен\w*\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,50})", "Улюблене: {0}.", 1),
    (r"я\s+(?:боюсь|боюся)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Боїться: {0}.", 1),
    (r"я\s+працюю\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Працює {0}.", 1),
    (r"я\s+граю\s+(?:в|у)\s+((?:(?!\s(?:і|та|а|але|й|бо)\s)[^,.!?]){2,40})", "Грає в {0}.", 1),
]
EXPLICIT = re.compile(r"^\s*(?:запам[’']?ятай|запамʼятай|запиши|не забудь)[:,\s]+(.{3,%d})" % MAX_LEN, re.I | re.S)
STOP = set("це так але або чи що як для від при про над під без його її їх мене тебе тобі мені моя мій моє мої який яка яке які там тут вже ще дуже".split())


def words(text):
    """Грубі «корені»: перші 5 літер слів, щоб «програмування» знаходило «програмувати»."""
    return {w[:5] for w in re.findall(r"[\w']{3,}", str(text).lower()) if w not in STOP}


class Memory:
    def __init__(self, path):
        self.path = Path(path)
        self.notes = []
        self.load()

    # ---------- збереження ----------
    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.notes = [n for n in data if isinstance(n, dict) and isinstance(n.get("text"), str)][-MAX_NOTES * 2:]
        except Exception:
            self.notes = []

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.notes, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:
            pass

    # ---------- запис ----------
    def add(self, text, weight=1, topic=""):
        text = re.sub(r"\s+", " ", str(text)).strip()[:MAX_LEN]
        if len(text) < 4 or SECRET_RE.search(text):
            return False
        key = words(text)
        for n in self.notes:                                   # дубль: лише оновити
            nk = set(n.get("k", []))
            if key and nk and len(key & nk) / max(len(key | nk), 1) > 0.7:
                n["t_used"] = time.time()
                n["w"] = max(n.get("w", 1), weight)
                self.save()
                return False
        now = time.time()
        self.notes.append({"text": text, "k": sorted(key), "w": weight, "topic": topic, "t": now, "t_used": now, "uses": 0})
        self.prune()
        self.save()
        return True

    def learn(self, user_text):
        """Витягує факти з повідомлення користувача. Повертає список доданого."""
        t = str(user_text or "").strip()
        if not t or t.startswith("/") or len(t) > 600:
            return []
        added = []
        m = EXPLICIT.match(t)
        if m:
            if self.add(m.group(1), 1.5, "явно"):
                added.append(m.group(1).strip())
        low = t.lower()
        for pat, tpl, w in PATTERNS:
            for g in re.finditer(pat, t, re.I):
                fact = tpl.format(*[x.strip() for x in g.groups()]).replace("{", "")
                if self.add(fact, w, "про тебе"):
                    added.append(fact)
        if re.search(r"python|пайтон|питон", low):
            for e in set(ERR_RE.findall(t)):
                if self.add(f"З Python розбирали помилку {e}.", 1, "python"):
                    added.append(f"Python: {e}")
        return added

    # ---------- згадування ----------
    def recall(self, query, n=RECALL_N):
        q = words(query)
        now = time.time()
        scored = []
        for note in self.notes:
            k = set(note.get("k", []))
            overlap = len(q & k)
            core = note.get("w", 1) >= 2
            if not overlap and not core:
                continue
            age_days = (now - note.get("t_used", now)) / 86400
            s = overlap * 3 + note.get("w", 1) + (1.5 if core else 0) - min(age_days / 60, 1.0)
            scored.append((s, note))
        scored.sort(key=lambda x: -x[0])
        picked = [nt for _s, nt in scored[:n]]
        for nt in picked:
            nt["uses"] = nt.get("uses", 0) + 1
            nt["t_used"] = now
        if picked:
            self.save()
        return [nt["text"] for nt in picked]

    def context(self, query):
        facts = self.recall(query)
        if not facts:
            return ""
        return " Що ти знаєш про користувача (використовуй лише коли доречно, не перелічуй): " + " ".join(facts)

    # ---------- забування ----------
    def prune(self):
        now = time.time()
        keep = []
        for n in self.notes:
            idle = (now - n.get("t_used", now)) / 86400
            if n.get("w", 1) < 2 and n.get("uses", 0) < 3 and idle > FORGET_DAYS:
                continue
            keep.append(n)
        if len(keep) > MAX_NOTES:
            keep.sort(key=lambda n: (n.get("w", 1) >= 2, n.get("uses", 0), n.get("t_used", 0)))
            keep = keep[len(keep) - MAX_NOTES:]
            keep.sort(key=lambda n: n.get("t", 0))
        self.notes = keep

    def forget(self, what):
        what = str(what or "").strip().lower()
        if what in ("все", "all", "*"):
            n = len(self.notes)
            self.notes = []
            self.save()
            return n
        q = words(what)
        before = len(self.notes)
        self.notes = [n for n in self.notes if not (q and q & set(n.get("k", []))) and what not in n["text"].lower()]
        self.save()
        return before - len(self.notes)

    def summary(self, limit=12):
        if not self.notes:
            return "Поки що я нічого про тебе не запам'ятав. Розкажи щось: «я люблю…», «мене звати…» чи «запам'ятай: …»."
        rows = sorted(self.notes, key=lambda n: (-n.get("w", 1), -n.get("t_used", 0)))[:limit]
        return f"Пам'ятаю записів: {len(self.notes)}. Ось головне:\n" + "\n".join("• " + n["text"] for n in rows) + \
               "\nЗабути: /forget слово або /forget все."
