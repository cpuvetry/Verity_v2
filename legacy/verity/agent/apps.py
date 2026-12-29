"""Запуск програм і ігор за нечіткою назвою: ярлики з «Пуск» і Стільниці."""
import difflib
import os
import re
import sys
import time
from pathlib import Path

from .registry import AgentTool
from .safety import AgentError

IS_WIN = sys.platform.startswith("win")
_SKIP = re.compile(r"(uninstall|видалити|удалить|деінстал|readme|manual|help|довідка|documentation|license)", re.I)
_CACHE = {"t": 0.0, "items": None, "key": None}


def shortcut_roots():
    env = os.environ
    roots = []
    for var, sub in (("ProgramData", r"Microsoft\Windows\Start Menu\Programs"),
                     ("APPDATA", r"Microsoft\Windows\Start Menu\Programs")):
        if env.get(var):
            roots.append(Path(env[var]) / sub)
    home = Path.home()
    roots += [home / "Desktop", home / "OneDrive" / "Desktop"]
    if env.get("PUBLIC"):
        roots.append(Path(env["PUBLIC"]) / "Desktop")
    return [r for r in roots if r.exists()]


def collect(roots, limit=6000):
    items = []
    for root in roots:
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in (".lnk", ".url") and not _SKIP.search(f):
                    items.append((os.path.splitext(f)[0], os.path.join(dirpath, f)))
                    if len(items) >= limit:
                        return items
    return items


def _norm(s):
    return re.sub(r"[^\w]+", " ", str(s).lower(), flags=re.UNICODE).strip()


def score(query, name):
    q, n = _norm(query), _norm(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    s = difflib.SequenceMatcher(None, q, n).ratio()
    qt, nt = set(q.split()), set(n.split())
    if qt and qt <= nt:
        s = 0.9 - 0.02 * (len(nt) - len(qt))
    elif q in n:
        s = max(s, 0.8)
    elif n in q:
        s = max(s, 0.7)
    return min(s, 1.0)


def best(query, items, threshold=0.6):
    """Повертає (збіг, [кілька схожих]). Якщо двоє майже однаково схожі, повертає список для уточнення."""
    scored = sorted(((score(query, n), n, p) for n, p in items), reverse=True)
    seen, uniq = set(), []
    for s, n, p in scored:                       # той самий ярлик у «Пуск» і на столі лише раз
        if n.lower() not in seen:
            seen.add(n.lower())
            uniq.append((s, n, p))
    if not uniq or uniq[0][0] < threshold:
        return None, []
    top = uniq[0]
    close = [u for u in uniq[1:4] if top[0] - u[0] < 0.06 and u[0] >= threshold and top[0] < 0.99]
    return top, ([top] + close if close else [])


def make_launcher(builtin_open, roots_fn=shortcut_roots, start=None):
    def smart_launch_app(ctx, app_name):
        name = str(app_name or "").strip()[:80]
        if not name:
            raise AgentError("не сказано, яку програму відкрити")
        ctx.check_cancel()
        try:
            if builtin_open and builtin_open(name):
                return f"Відкрито: {name}"
        except Exception:
            pass
        now = time.time()
        roots = roots_fn()
        key = tuple(str(r) for r in roots)
        if _CACHE["items"] is None or now - _CACHE["t"] > 300 or _CACHE["key"] != key:
            _CACHE.update(t=now, items=collect(roots), key=key)
        top, ambiguous = best(name, _CACHE["items"])
        if not top:
            raise AgentError(f"не знайшов програми «{name}» серед ярликів. Уточни назву або відкрий її сам")
        if ambiguous:
            opts = "; ".join(n for _s, n, _p in ambiguous)
            return f"Знайшов кілька схожих: {opts}. Спитай користувача, яку саме відкрити, і повтори з точною назвою."
        _s, n, p = top
        if not IS_WIN and start is None:
            raise AgentError("запуск ярликів працює лише на Windows")
        (start or os.startfile)(p)  # type: ignore[attr-defined]
        return f"Запущено: {n}"
    return smart_launch_app


def register(agent):
    agent.registry.add(AgentTool(
        "smart_launch_app", "Запустити програму або гру за назвою (шукає ярлики в меню «Пуск» і на Стільниці, терпить неточну назву).",
        {"app_name": {"type": "string", "description": "назва програми чи гри"}},
        make_launcher(agent.runner.open_app), required=("app_name",), label="Шукаю програму…"))
