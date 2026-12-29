"""Реєстр інструментів агента: опис для моделі, перевірка аргументів, виконання в потрібному потоці."""
import json
import threading
from dataclasses import dataclass, field
from typing import Callable

from .safety import AgentError


@dataclass
class AgentTool:
    name: str
    desc: str
    params: dict
    func: Callable                  # func(ctx, **kwargs) -> str
    level: str = "safe"             # safe: одразу; confirm: сама питає дозвіл через ctx.confirm
    thread: str = "worker"          # worker: у фоновому потоці; gui: у потоці інтерфейсу Qt
    required: tuple = ()
    label: str = ""                 # що показати в чаті, поки працює («Шукаю в інтернеті…»)
    taints: bool = False            # повертає дані з інтернету
    enabled: Callable = None        # () -> bool: чи показувати інструмент моделі зараз


class Registry:
    def __init__(self):
        self.tools = {}

    def add(self, tool):
        self.tools[tool.name] = tool

    def specs(self):
        return [{"type": "function", "function": {
            "name": t.name, "description": t.desc,
            "parameters": {"type": "object", "properties": t.params, "required": list(t.required)}}}
            for t in self.tools.values() if t.enabled is None or t.enabled()]

    def parse_args(self, raw):
        try:
            args = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
        except Exception:
            raise AgentError("некоректні аргументи (потрібен JSON)")
        if not isinstance(args, dict):
            raise AgentError("некоректні аргументи")
        return args


@dataclass
class Ctx:
    """Стан одного запиту користувача до агента."""
    confirm_fn: Callable                          # (текст) -> bool, виконується в потоці GUI
    cancel: threading.Event = field(default_factory=threading.Event)
    tainted: bool = False                         # агент уже читав інтернет у цьому запиті
    known_dirs: list = field(default_factory=list)  # папки, знайдені пошуком: сюди можна копіювати
    undo_fn: Callable = None                      # додати дію скасування

    def confirm(self, text):
        if self.cancel.is_set():
            raise AgentError("зупинено користувачем")
        warn = ("\n\n⚠ Це пропонується після читання даних з інтернету. Переконайся, що це справді те, що ти просив."
                if self.tainted else "")
        return bool(self.confirm_fn(text + warn))

    def check_cancel(self):
        if self.cancel.is_set():
            raise AgentError("зупинено користувачем")
