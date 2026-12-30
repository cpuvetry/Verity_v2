"""Reading the model's reply while it streams, gradual typing, mouth movement. No Qt here."""
import json
import re
from typing import NamedTuple

SITUATIONS = ("normal", "serious", "danger", "unsure")

_THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
_FENCE = re.compile(r"```(?:json)?\s*(?=\{)", re.IGNORECASE)
_PENDING = re.compile(r"`{1,3}(j(s(on?)?)?)?\s*|<(t(h(i(nk?)?)?)?)?", re.IGNORECASE)
_TEXT = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)', re.DOTALL)
# A \uXXXX escape still arriving, or the first half of an emoji without its second half.
_HALF = re.compile(r"(?<!\\)((?:\\\\)*)(\\u[dD][89abAB][0-9a-fA-F]{2})?(\\u[0-9a-fA-F]{0,3}|\\)?$")


class Reply(NamedTuple):
    emotion: str | None = None
    situation: str | None = None
    text: str = ""


def _field(name: str, raw: str) -> str | None:
    match = re.search(rf'"{name}"\s*:\s*"([a-zA-Z]*)"', raw)
    return match[1].lower() if match else None


def split_reply(raw: str, done: bool = False) -> Reply:
    """What can be read from {"situation", "emotion", "text"} so far. Anything else is plain text."""
    body = _THINK.sub("", raw).lstrip()
    if done:
        body = body.rstrip()
    elif _PENDING.fullmatch(body):
        return Reply()
    fence = _FENCE.match(body)
    if fence:
        body = body[fence.end():]
    if not body.startswith("{"):
        return Reply(text=body)
    situation = _field("situation", body)
    if situation and situation not in SITUATIONS:
        situation = "unsure"
    match = _TEXT.search(body)
    if not match:
        # Still arriving, or JSON that is not ours (then it is shown whole at the end).
        ours = situation or _field("emotion", body)
        return Reply(text=body if done and not ours else "")
    text = _HALF.sub(r"\1", match[1])
    try:
        text = json.loads(f'"{text}"', strict=False)
    except ValueError:
        pass  # a broken escape: better shown as written than lost
    return Reply(_field("emotion", body), situation, text)


PAUSE_TICKS = {".": 10, "!": 10, "?": 10, "…": 10, ",": 4, "\n": 6}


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
