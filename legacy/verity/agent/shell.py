"""PowerShell лише зі списку дозволеного: діагностика, sfc/DISM, winget. Кожну команду підтверджує користувач."""
import subprocess
import sys

from .registry import AgentTool
from .safety import AgentError, ps_check

IS_WIN = sys.platform.startswith("win")
NO_WINDOW = 0x08000000 if IS_WIN else 0
OUT_LIMIT = 3000


def safe_powershell(ctx, command, purpose=""):
    cmd = str(command or "").strip()
    bad = ps_check(cmd)
    if bad:
        raise AgentError("команду не виконано: " + bad)
    if not IS_WIN:
        raise AgentError("PowerShell працює лише на Windows")
    ctx.check_cancel()
    why = f"\nНавіщо: {str(purpose)[:160]}" if purpose else ""
    if not ctx.confirm(f"Виконати команду PowerShell?\n\n{cmd}{why}\n\nЦе діагностика або обслуговування; видаляти й змінювати систему вона не може."):
        return "Користувач відмовив у виконанні команди."
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + cmd],
                           capture_output=True, timeout=120, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise AgentError("команда виконувалась надто довго, зупинено")
    out = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    out = out.strip()[:OUT_LIMIT] or "(команда нічого не вивела)"
    return f"Код завершення: {r.returncode}\n{out}"


def register(agent):
    agent.registry.add(AgentTool(
        "safe_powershell", "Виконати діагностичну команду PowerShell (Get-*, sfc /scannow, DISM, ipconfig, ping, tasklist, systeminfo, winget search/list/install). Видаляти, змінювати реєстр, завантажувати чи закривати програми вона не може. Користувач підтверджує кожну.",
        {"command": {"type": "string", "description": "команда"}, "purpose": {"type": "string", "description": "навіщо вона"}},
        safe_powershell, level="confirm", required=("command",), label="Готую команду…"))
