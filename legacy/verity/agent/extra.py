"""Додаткові інструменти: буфер обміну, калькулятор, пам'ять, запис текстових файлів, безпечний Python."""
import ast
import datetime
import operator
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .files import BACKUP_DIR, _dest_allowed
from .registry import AgentTool
from .safety import EXECUTABLE_EXT, AgentError, untrusted

TEXT_EXT = {".txt", ".md", ".csv", ".json", ".log", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".html", ".css",
            ".py", ".js", ".ts", ".toml", ".tex", ".srt", ".rtf"}
MAX_WRITE = 100 * 1024
MAX_OUT = 4000

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expr):
    expr = str(expr).replace("^", "**").replace(",", ".").replace("×", "*").replace("÷", "/")
    if len(expr) > 200:
        raise AgentError("вираз задовгий")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e6):
                raise AgentError("степінь завелика")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise AgentError("можна лише числа та + - * / // % ** ( )")
    try:
        r = ev(ast.parse(expr.strip(), mode="eval"))
    except ZeroDivisionError:
        raise AgentError("ділення на нуль")
    except SyntaxError:
        raise AgentError("не розумію вираз")
    return round(r, 10) if isinstance(r, float) else r


# ---- безпечний Python ----
ALLOWED_IMPORTS = {"math", "random", "statistics", "datetime", "time", "json", "re", "string", "itertools",
                   "functools", "collections", "decimal", "fractions", "textwrap", "heapq", "bisect"}
FORBIDDEN_NAMES = {"eval", "exec", "compile", "open", "__import__", "input", "breakpoint", "globals", "locals",
                   "getattr", "setattr", "delattr", "vars", "dir", "help", "exit", "quit", "memoryview"}


def check_code(code):
    if len(code) > 6000:
        raise AgentError("код задовгий (макс. 6000 символів)")
    if "__" in code:
        raise AgentError("подвійне підкреслення заборонене")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise AgentError(f"синтаксична помилка: {e.msg} (рядок {e.lineno})")
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    raise AgentError(f"імпорт «{a.name}» заборонений. Дозволено: {', '.join(sorted(ALLOWED_IMPORTS))}")
        elif isinstance(n, ast.ImportFrom):
            if n.level or (n.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                raise AgentError(f"імпорт із «{n.module}» заборонений")
        elif isinstance(n, ast.Name) and n.id in FORBIDDEN_NAMES:
            raise AgentError(f"«{n.id}» заборонено")
        elif isinstance(n, ast.Attribute) and n.attr in FORBIDDEN_NAMES:
            raise AgentError(f"«.{n.attr}» заборонено")
    return code


def find_python():
    if getattr(sys, "frozen", False):
        for c in (["py", "-3"], ["python"], ["python3"]):
            if shutil.which(c[0]):
                return c
        return None
    return [sys.executable]


def run_code(code, timeout=10):
    py = find_python()
    if not py:
        raise AgentError("на цьому ПК не знайдено Python (команди py/python)")
    with tempfile.TemporaryDirectory(prefix="verity_py_") as d:
        f = Path(d) / "snippet.py"
        f.write_text(code, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            p = subprocess.run(py + ["-I", str(f)], cwd=d, env=env, capture_output=True, timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise AgentError(f"код працював довше {timeout} с, зупинено")
    out = (p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")).strip()
    if len(out) > MAX_OUT:
        out = out[:MAX_OUT] + "\n…(обрізано)"
    return (out or "(без виводу)") + ("" if p.returncode == 0 else f"\n[код завершення {p.returncode}]")


def register(agent):
    orb = agent.orb

    def read_clipboard(ctx):
        from PySide6.QtWidgets import QApplication
        t = (QApplication.clipboard().text() or "").strip()
        if not t:
            return "Буфер обміну порожній (або там не текст)."
        return untrusted(t[:MAX_OUT] + ("…" if len(t) > MAX_OUT else ""), "буфер обміну")

    def calculate(ctx, expression):
        return f"{expression} = {safe_eval(expression)}"

    def remember_fact(ctx, text):
        t = str(text).strip()
        if not t or len(t) > 300:
            raise AgentError("факт має бути від 1 до 300 символів")
        orb.memory.add(t, 1.5, "")
        return "Запам'ятав."

    def write_text_file(ctx, path, content, append=False):
        dst = Path(str(path).strip().strip('"')).expanduser()
        if not dst.is_absolute():
            dst = Path.home() / "Documents" / dst
        ext = dst.suffix.lower()
        if ext in EXECUTABLE_EXT or ext not in TEXT_EXT:
            raise AgentError("писати можна лише текстові файли: " + ", ".join(sorted(TEXT_EXT)))
        data = str(content)
        if len(data.encode("utf-8")) > MAX_WRITE:
            raise AgentError("файл завеликий (макс. 100 КБ)")
        if not _dest_allowed(ctx, dst):
            raise AgentError("сюди писати не можна (системні та службові папки заборонені)")
        exists = dst.exists()
        if exists and not dst.is_file():
            raise AgentError("це не файл")
        if not ctx.confirm(f"Записати {len(data)} символів у файл:\n{dst}\n" +
                           ("(файл існує — " + ("додам у кінець" if append else "стару версію збережу в резерв") + ")" if exists else "(новий файл)")):
            return "Користувач відмовив."
        backup = None
        if exists:
            backup = BACKUP_DIR / datetime.datetime.now().strftime("%Y%m%d_%H%M%S") / dst.name
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, backup)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(dst, "a" if append else "w", encoding="utf-8") as f:
            f.write(data)
        if ctx.undo_fn:
            def undo(dst=dst, backup=backup):
                if backup and backup.exists():
                    shutil.copy2(backup, dst)
                elif dst.exists():
                    dst.unlink()
            ctx.undo_fn(undo)
        return f"Записано: {dst}." + (f" Стару версію збережено: {backup}" if backup else "")

    def run_python(ctx, code):
        check_code(code)
        if not ctx.confirm("Запустити цей Python-код (без доступу до файлів, мережі й системи, ліміт 10 с)?\n\n" + code[:1500]):
            return "Користувач відмовив."
        return run_code(code)

    add = agent.registry.add
    add(AgentTool("read_clipboard", "Прочитати текст, який користувач скопіював (буфер обміну).", {},
                  read_clipboard, thread="gui", label="Дивлюсь буфер обміну…", taints=True))
    add(AgentTool("calculate", "Порахувати математичний вираз точно: + - * / // % ** та дужки. Завжди користуйся цим для арифметики.",
                  {"expression": {"type": "string", "description": "наприклад (12.5+3)*4"}},
                  calculate, thread="worker", required=("expression",), label="Рахую…"))
    add(AgentTool("remember_fact", "Запам'ятати факт про користувача надовго (ім'я, вподобання, плани). Не зберігай паролі й ключі.",
                  {"text": {"type": "string", "description": "короткий факт одним реченням"}},
                  remember_fact, thread="worker", required=("text",), label="Запам'ятовую…"))
    add(AgentTool("write_text_file", "Створити або доповнити текстовий файл (txt, md, csv, json, py…). Користувач підтверджує; стара версія зберігається. Відносний шлях = папка Документи.",
                  {"path": {"type": "string", "description": "шлях до файлу"},
                   "content": {"type": "string", "description": "текст"},
                   "append": {"type": "boolean", "description": "true — дописати в кінець"}},
                  write_text_file, thread="worker", required=("path", "content"), label="Пишу файл…"))
    add(AgentTool("run_python", "Виконати короткий Python-код для обчислень чи обробки тексту. Лише безпечні модулі (math, random, json, re, datetime…), без файлів і мережі. Результат — те, що код друкує через print.",
                  {"code": {"type": "string", "description": "Python-код"}},
                  run_python, thread="worker", required=("code",), label="Запускаю код…"))

