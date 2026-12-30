"""When Verity may speak first, and about what. No Qt here."""
import random
import re
import sys
import time

from verity.storage.settings import Store

MIN_DELAY_S, MAX_DELAY_S = 15 * 60, 3 * 60 * 60
DAILY_CAP = 12
MAX_UNANSWERED = 2
QUIET_FROM, QUIET_TO = 22, 9

# shortcut: a few obvious phrases only, until stage B recognises farewells and "stop" properly.
_BYE = re.compile(r"\b(я пішов|я пішла|бувай|па-па|на добраніч|до завтра|до побачення)\b", re.IGNORECASE)
_STOP = re.compile(r"\b(припини|відчепись|замовкни|не пиши|досить писати)\b", re.IGNORECASE)

REASONS = {
    "topic": "повернися до чогось із вашої розмови",
    "ask": "запитай людину про щось у неї самої: дім, день, смаки",
    "wish": "поділися своєю маленькою забаганкою чи вподобанням (рук у тебе немає)",
    "remark": "скажи щось коротке від себе, як сусід по кімнаті",
}


def is_goodbye(text: str) -> bool:
    return bool(_BYE.search(text))


def is_stop(text: str) -> bool:
    return bool(_STOP.search(text))


def delay_s() -> float:
    return random.uniform(MIN_DELAY_S, MAX_DELAY_S)


def reason(talked: bool) -> str:
    return REASONS[random.choice([r for r in REASONS if talked or r != "topic"])]


def fullscreen_app() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    state = ctypes.c_int()
    failed = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return not failed and state.value in (2, 3, 4)  # busy, fullscreen game, presentation


def may_speak(settings: Store, times: Store, now: float | None = None) -> bool:
    """The switch, the night, the daily safety cap and not nagging someone who is silent."""
    if settings.get("initiative") is not True:
        return False
    local = time.localtime(now)
    if local.tm_hour >= QUIET_FROM or local.tm_hour < QUIET_TO:
        return False
    cap = settings.get("initiative_daily_cap")
    cap = cap if isinstance(cap, int) else DAILY_CAP
    return count(times, "unanswered") < MAX_UNANSWERED and _today(times, local) < cap


def spoke(times: Store, now: float | None = None):
    """Counted before the request, so failures and retries cannot eat the quota."""
    local = time.localtime(now)
    times.set(initiative_day=time.strftime("%Y-%m-%d", local), initiative_count=_today(times, local) + 1,
              last_initiative_at=time.time() if now is None else now)


def count(times: Store, key: str) -> int:
    value = times.get(key)
    return value if isinstance(value, int) else 0


def _today(times: Store, local) -> int:
    same = times.get("initiative_day") == time.strftime("%Y-%m-%d", local)
    return count(times, "initiative_count") if same else 0
