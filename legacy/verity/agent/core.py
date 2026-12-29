"""Агент Веріті: збирає інструменти, виконує їх у потрібному потоці й веде цикл «модель → інструменти → модель»."""

from ..tools import ToolError
from . import apps, extra, files, shell, system, web
from .bridge import GuiBridge
from .loop import AgentLoop
from .registry import AgentTool, Ctx, Registry
from .safety import AgentError

# старі інструменти, які замінені новими (щоб модель не плуталась у дублях)
CORE_TOOLS = {"smart_launch_app", "web_search", "read_webpage", "find_files_or_folders", "safe_file_action", "safe_powershell",
              "system_control", "open_folder", "write_note", "set_reminder", 
              "read_text_file", "list_folder", "read_clipboard", "calculate", "remember_fact", "write_text_file", "run_python"}
HIDDEN = {"open_app", "web_search", "open_url", "set_volume", "media_control", "set_brightness", "system_info", "move_file"}


class Agent:
    def __init__(self, orb, runner):
        self.orb, self.runner = orb, runner
        self.bridge = GuiBridge()
        self.registry = Registry()
        self._ctx = None
        self.loop = AgentLoop(self.execute, self.registry.specs)
        for mod in (apps, web, files, shell, system, extra):
            mod.register(self)
        self._wrap_runner_tools()
        # слабким моделям (4B) складно вибирати з 19 інструментів: за замовчуванням показуємо основні,
        # решта доступна через /tools all
        for name, tool in self.registry.tools.items():
            if name not in CORE_TOOLS:
                tool.enabled = lambda: self.orb.settings.get("agent_tools", "core") == "all"

    def _wrap_runner_tools(self):
        """Інструменти, що працюють з Qt (Блокнот, нагадування, музика...), виконуємо в потоці інтерфейсу."""
        for t in self.runner.tools.values():
            if t.mode != "help" or t.name in HIDDEN:
                continue

            def func(ctx, _n=t.name, **kw):
                res = self.runner.run(_n, kw)
                return res
            self.registry.add(AgentTool(t.name, t.desc, t.params, func, thread="gui", required=t.required,
                                        level="confirm" if t.name in ("recycle_file", "lock_screen") else "safe",
                                        label=LABELS.get(t.name, "Виконую…")))

    # ---------- стан запиту ----------
    def new_ctx(self):
        ctx = Ctx(confirm_fn=lambda text: self.bridge.invoke(lambda: self.runner.confirm(text)),
                  undo_fn=self.runner.add_undo)
        self._ctx = ctx
        return ctx

    def cancel(self):
        if self._ctx:
            self._ctx.cancel.set()

    def gate(self):
        if not self.orb.control_ok() or self.orb.mood != "calm":
            return "керування зараз недоступне"
        return None

    # ---------- виконання ----------
    def execute(self, name, raw, ctx):
        tool = self.registry.tools.get(str(name))
        if not tool:
            return "Помилка: невідомий інструмент."
        blocked = self.gate()
        if blocked:
            return f"Помилка: {blocked}."
        try:
            args = self.registry.parse_args(raw)
            kw = {k: args[k] for k in tool.params if k in args}
            missing = [k for k in tool.required if k not in kw]
            if missing:
                raise AgentError("бракує параметра: " + ", ".join(missing))
            if tool.thread == "gui":
                res = self.bridge.invoke(lambda: tool.func(ctx, **kw))
            else:
                res = tool.func(ctx, **kw)
            if tool.taints:
                ctx.tainted = True
        except (AgentError, ToolError) as e:
            res = f"Помилка: {e}"
        except TimeoutError:
            res = "Помилка: інтерфейс не відповів."
        except Exception as e:  # noqa: BLE001: збій інструмента не має валити цикл
            res = f"Помилка: {type(e).__name__}"
        res = str(res)
        try:
            self.runner._log(tool.name, args if isinstance(args, dict) else {}, res)
        except Exception:
            pass
        return res

    def run(self, messages, chat_fn, on_step=None):
        """Блокує потік-викликач (викликати з робочого потоку). Повертає фінальний текст."""
        ctx = self.new_ctx()
        label = lambda n: (self.registry.tools[n].label if n in self.registry.tools else "") or "Виконую…"
        text, _steps = self.loop.run(messages, chat_fn, ctx, on_step=on_step, label_fn=label)
        return text


LABELS = {"list_folder": "Дивлюсь папку…", "read_text_file": "Читаю файл…", "write_note": "Пишу нотатку…",
          "set_reminder": "Ставлю нагадування…", "take_screenshot": "Роблю знімок…", 
          "open_folder": "Відкриваю папку…", "recycle_file": "Готую видалення…", "lock_screen": "Готую блокування…"}
