"""Mode, stage, which faces are allowed now, and when we last talked. No Qt here."""
import time

from verity.storage.settings import Store

MODE_LABELS = {"sunny": "Сонячна", "verity": "Веріті", "creepy": "Моторошна"}
MAX_STAGE = {"sunny": 0, "verity": 2, "creepy": 4}
CALM_FACES = ("happy", "neutral", "flat", "sad", "displeased", "stare", "surprised", "anxious")


class State:
    def __init__(self, settings: Store, times: Store):
        self.settings, self.times = settings, times
        self.chosen_stage = 0

    @property
    def mode(self) -> str:
        mode = self.settings.get("mode")
        return mode if mode in list(MAX_STAGE) else "verity"  # a list: junk may be unhashable

    def set_mode(self, mode: str):
        self.settings.set(mode=mode)

    @property
    def stage(self) -> int:
        return min(self.chosen_stage, MAX_STAGE[self.mode])

    def faces(self, situation: str | None = None) -> tuple[str, ...]:
        if situation in ("serious", "danger", "unsure"):
            return ("neutral", "sad")
        extra = ()
        if self.stage >= 2:
            extra = ("grin", "creepy")
        if self.mode == "creepy" and self.stage >= 3:
            extra += ("creepier", "void")
        return CALM_FACES + extra

    def allowed(self, emotion: str | None, situation: str | None = None) -> str:
        return emotion if emotion in self.faces(situation) else "neutral"

    def face_after_switch(self, emotion: str) -> str:
        return "happy" if self.mode == "sunny" else self.allowed(emotion)

    def user_wrote(self):
        self.times.set(last_user_message_at=time.time())

    def replied(self):
        self.times.set(last_reply_at=time.time())
