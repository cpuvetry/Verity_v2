"""system_control: гучність, медіа, яскравість, стан системи, відкриття адреси (через наявні перевірені інструменти)."""
from .registry import AgentTool
from .safety import AgentError

ACTIONS = ("volume", "mute", "play_pause", "next", "previous", "brightness", "info", "open_url")


def register(agent):
    r = agent.runner

    def system_control(ctx, action, value=""):
        a = str(action).strip().lower()
        if a not in ACTIONS:
            raise AgentError("дії: " + ", ".join(ACTIONS))
        if a in ("volume", "brightness"):
            try:
                n = int(float(str(value).strip().rstrip("%")))
            except ValueError:
                raise AgentError("для цієї дії потрібне число 0-100 у value")
            return r.t_set_volume(n) if a == "volume" else r.t_set_brightness(n)
        if a in ("mute", "play_pause", "next", "previous"):
            return r.t_media_control(a)
        if a == "info":
            return r.t_system_info()
        return r.t_open_url(str(value))

    agent.registry.add(AgentTool(
        "system_control", "Керування системою. action: volume (value 0-100), mute, play_pause, next, previous, brightness (value 10-100), info (CPU, RAM, диск, батарея), open_url (value = адреса http/https).",
        {"action": {"type": "string", "enum": list(ACTIONS), "description": "дія"},
         "value": {"type": "string", "description": "число чи адреса, якщо дія цього потребує"}},
        system_control, thread="gui", required=("action",), label="Керую системою…"))
