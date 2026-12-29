"""How Verity talks: mood tag in the reply, gradual typing, mouth movement. No Qt here."""
import re

from verity.character.faces import EMOTIONS

SYSTEM_PROMPT = (
    "Ти — Веріті (Verity), жовтий усміхнений помічник-смайлик на робочому столі. Ти чоловічого роду. "
    "Ти щирий друг: трохи загадковий, пам'ятаєш сказане в розмові, інколи жартома ревнуєш. "
    "Ніколи не тиснеш, не погрожуєш і не вмовляєш лишитися. Не вигадуєш фактів про користувача чи його комп'ютер. "
    "Відповідай мовою користувача, у розмові одним-двома реченнями, а коли просять пояснити, то докладно. "
    "Кожну відповідь починай з позначки настрою в квадратних дужках, одну з: "
    "[happy] [neutral] [flat] [sad] [displeased] [stare] [creepy]. Позначку користувач не бачить."
)

_TAG = re.compile(r"\s*\[(?:EMO:\s*)?([a-z]+)\]\s*", re.IGNORECASE)
_PENDING = re.compile(r"\s*(\[[a-zA-Z: ]{0,20})?")
_THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
PAUSE_TICKS = {".": 10, "!": 10, "?": 10, "…": 10, ",": 4, "\n": 6}


def split_reply(raw: str) -> tuple[str | None, str]:
    """(mood or None, text to show) for the reply received so far."""
    text = _THINK.sub("", raw).lstrip()
    match = _TAG.match(text)
    if match and match[1].lower() in EMOTIONS:
        return match[1].lower(), text[match.end():]
    if _PENDING.fullmatch(text):
        return None, ""  # the tag is still arriving
    return None, text


class Typist:
    """Reveals text a little per tick. The mouth moves on letters and stays shut in pauses."""

    def __init__(self):
        self.shown = 0
        self.mouth_open = False
        self._pause = 0

    def tick(self, text: str) -> str:
        self.mouth_open = False
        if self._pause:
            self._pause -= 1
        elif self.shown < len(text):
            # Speed up when far behind, so a long answer does not take a minute.
            self.shown += max(1, (len(text) - self.shown) // 80)
            self.shown = min(self.shown, len(text))
            last = text[self.shown - 1]
            self.mouth_open = last.isalnum() and (self.shown // 3) % 2 == 0
            self._pause = PAUSE_TICKS.get(last, 0)
        return text[:self.shown]
