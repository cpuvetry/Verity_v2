"""Streaming client for OpenAI-compatible /chat/completions. No Qt here."""
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class AiError(Exception):
    """The message is shown to the user as is."""


@dataclass
class Provider:
    base: str
    model: str
    key: str = field(default="", repr=False)


def from_env(env=os.environ) -> Provider:
    # shortcut: environment variables only, until step 4 stores keys in Windows Credential Manager.
    base = env.get("VERITY_API_BASE") or "https://api.groq.com/openai/v1"
    key = env.get("VERITY_API_KEY", "")
    if not key and urlparse(base).hostname == "api.groq.com":
        key = env.get("GROQ_API_KEY", "")
    return Provider(base.rstrip("/"), env.get("VERITY_MODEL") or "openai/gpt-oss-20b", key.strip())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would resend the Authorization header to wherever the server points.
    def redirect_request(self, *args):
        return None


def stream(provider: Provider, messages: list[dict], cancel):
    """Yields pieces of the reply text. Stops quietly once `cancel` is set."""
    url = urlparse(provider.base)
    if url.scheme not in ("http", "https") or not url.hostname:
        raise AiError("Неправильна адреса AI-сервера (VERITY_API_BASE).")
    if provider.key and url.scheme == "http" and url.hostname not in LOCAL_HOSTS:
        raise AiError("Не надсилаю ключ незахищеним з'єднанням. Потрібна адреса https.")
    if not provider.key and url.hostname == "api.groq.com":
        raise AiError("Немає ключа. Задай змінну VERITY_API_KEY і запусти мене знову.")
    headers = {"Content-Type": "application/json", "User-Agent": "Verity/3"}
    if provider.key:
        headers["Authorization"] = f"Bearer {provider.key}"
    body = json.dumps({"model": provider.model, "messages": messages, "stream": True}).encode()
    request = urllib.request.Request(provider.base + "/chat/completions", body, headers)
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=60) as response:
            for line in response:
                if cancel.is_set():
                    return
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    return
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise AiError("Сервер AI повернув помилку посеред відповіді.")
                for choice in chunk.get("choices") or []:
                    text = (choice.get("delta") or {}).get("content")
                    if text:
                        yield text
    except urllib.error.HTTPError as error:
        reasons = {401: "ключ не підходить", 403: "доступ заборонено", 404: "немає такої моделі або адреси",
                   429: "вичерпано ліміт, зачекай трохи"}
        raise AiError(f"AI не відповів: {reasons.get(error.code, f'помилка {error.code}')}.") from None
    except (OSError, ValueError, AttributeError) as error:
        # AttributeError covers valid JSON of an unexpected shape.
        raise AiError("Немає зв'язку з AI або відповідь незрозуміла. Перевір інтернет.") from error
