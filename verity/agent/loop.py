"""Цикл агента: модель → інструменти → модель, поки не буде фінальної відповіді."""
import json

MAX_STEPS = 8
MAX_CALLS_PER_STEP = 4
MAX_SAME_CALL = 2
RESULT_LIMIT = 3500

BUDGET_NOTE = ("Ліміт кроків вичерпано. Дай користувачу коротку відповідь українською з тим, що вже відомо, "
               "і скажи, що ще можна спробувати.")


class AgentLoop:
    def __init__(self, execute, specs_fn, max_steps=MAX_STEPS):
        self.execute = execute            # (name, raw_args, ctx) -> str
        self.specs_fn = specs_fn
        self.max_steps = max_steps

    def run(self, messages, chat_fn, ctx, on_step=None, label_fn=None):
        """chat_fn(messages, tools|None) -> повідомлення моделі. Повертає (текст, кількість_кроків)."""
        msgs = list(messages)
        seen = {}
        steps = 0
        for step in range(self.max_steps):
            tools = self.specs_fn() if (step < self.max_steps - 1 and not ctx.cancel.is_set()) else None
            msg = chat_fn(msgs, tools)
            calls = (getattr(msg, "tool_calls", None) or []) if tools else []
            if not calls:
                return (getattr(msg, "content", "") or "").strip(), steps
            msgs.append({"role": "assistant", "content": getattr(msg, "content", "") or "", "tool_calls": [
                {"id": c.id, "type": "function",
                 "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}} for c in calls]})
            blocked = 0
            for i, c in enumerate(calls):
                name, raw = c.function.name, c.function.arguments or "{}"
                key = (name, _norm(raw))
                seen[key] = seen.get(key, 0) + 1
                if ctx.cancel.is_set():
                    res = "Помилка: зупинено користувачем."
                elif i >= MAX_CALLS_PER_STEP:
                    res = "Помилка: забагато викликів за раз, роби по кілька."
                    blocked += 1
                elif seen[key] > MAX_SAME_CALL:
                    res = "Помилка: цей виклик з тими ж аргументами вже був. Зміни підхід або дай відповідь."
                    blocked += 1
                else:
                    if on_step:
                        on_step(label_fn(name) if label_fn else name)
                    res = self.execute(name, raw, ctx)
                    steps += 1
                msgs.append({"role": "tool", "tool_call_id": c.id, "content": str(res)[:RESULT_LIMIT]})
            if ctx.cancel.is_set() or blocked == len(calls):
                break                      # модель крутиться по колу: просимо фінальну відповідь
        msgs.append({"role": "system", "content": BUDGET_NOTE})
        msg = chat_fn(msgs, None)
        return (getattr(msg, "content", "") or "").strip(), steps


def _norm(raw):
    try:
        return json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False)
    except Exception:
        return str(raw)
