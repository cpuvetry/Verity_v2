"""Провайдери ШІ: Groq, Google Gemini, Ollama (локально). Усі мають однаковий інтерфейс
client.chat.completions.create(...), тому решта програми про різницю не знає.
Режим «авто» перебирає їх по черзі, коли один дає збій, ліміт чи порожню відповідь."""
import json
import time
import urllib.error
import urllib.request
from types import SimpleNamespace as NS

UA = "Verity/5.3"
MODES = ("auto", "groq", "gemini", "ollama")
MODE_LABELS = {"auto": "Авто (Groq, потім Gemini, потім Ollama)", "groq": "Тільки Groq",
               "gemini": "Тільки Google Gemini", "ollama": "Тільки Ollama (локально)"}

DEFAULTS = {
    "groq": {"model": "openai/gpt-oss-20b", "base": "https://api.groq.com/openai/v1"},
    "gemini": {"model": "gemini-2.5-flash", "base": "https://generativelanguage.googleapis.com/v1beta/openai"},
    "ollama": {"model": "gemma3:4b", "base": "http://localhost:11434/v1"},
}
VISION_NAMES = ('gemini', 'ollama')     # groq gpt-oss-20b бачить лише текст
PRETTY = {"groq": "Groq", "gemini": "Gemini", "ollama": "Ollama"}
THINK_LEVELS = ("off", "low", "medium", "high")
THINK_LABELS = {"off": "вимкнена", "low": "мала", "medium": "середня", "high": "висока"}


class ProviderError(Exception):
    def __init__(self, status, message, provider=""):
        super().__init__(message)
        self.status_code = status
        self.provider = provider


def _msg_obj(m):
    calls = None
    raw = m.get("tool_calls") or []
    if raw:
        calls = []
        for i, c in enumerate(raw):
            f = c.get("function") or {}
            args = f.get("arguments", "{}")
            if not isinstance(args, str):
                args = json.dumps(args, ensure_ascii=False)
            calls.append(NS(id=c.get("id") or f"call_{i}_{int(time.time() * 1000) % 100000}",
                            function=NS(name=f.get("name", ""), arguments=args or "{}")))
    return NS(content=m.get("content"), tool_calls=calls)


class OpenAICompat:
    """Мінімальний клієнт OpenAI-сумісного /chat/completions без зайвих залежностей."""

    def __init__(self, name, base, api_key="", model="", timeout=30.0, send_reasoning=False):
        self.name, self.base, self.api_key = name, base.rstrip("/"), api_key
        self.model, self.timeout, self.send_reasoning = model, timeout, send_reasoning
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        body = {"model": self.model, "messages": kw["messages"]}
        for k in ("max_tokens", "temperature", "tools", "tool_choice"):
            if kw.get(k) is not None:
                body[k] = kw[k]
        sent_reasoning = False
        if self.name == "ollama":
            # qwen3/3.5 «думають» і з'їдають увесь ліміт токенів → порожня відповідь. Вимикаємо думання, ліміт ширший.
            body["reasoning_effort"] = "none"
            body["think"] = False
            sent_reasoning = True
            if body.get("max_tokens"):
                body["max_tokens"] = max(int(body["max_tokens"]) * 2, 1200)
        elif self.send_reasoning and kw.get("reasoning_effort"):
            body["reasoning_effort"] = kw["reasoning_effort"]
            sent_reasoning = True
        headers = {"Content-Type": "application/json", "User-Agent": UA, "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            if self.name == "gemini":                 # нові ключі AQ. деякі шлюзи приймають лише так
                headers["x-goog-api-key"] = self.api_key
        req = urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                detail = ""
            if e.code == 400 and sent_reasoning and "reasoning" in detail.lower():
                if self.name == "ollama":
                    return self._plain(kw)
                self.send_reasoning = False          # цей провайдер/модель не знає параметра: більше не шлемо
                return self.create(**{k: v for k, v in kw.items() if k != "reasoning_effort"})
            raise ProviderError(e.code, f"{e.code}: {detail}", self.name)
        except (urllib.error.URLError, OSError) as e:
            raise ProviderError(0, f"connection error: {e}", self.name)
        except ValueError as e:
            raise ProviderError(0, f"bad json: {e}", self.name)
        ch = (data.get("choices") or [{}])[0]
        return NS(choices=[NS(message=_msg_obj(ch.get("message") or {}), finish_reason=ch.get("finish_reason"))])


def _plain_ollama(self, kw):
    self.name = "ollama_plain"
    try:
        return self.create(**{k: v for k, v in kw.items() if k != "reasoning_effort"})
    finally:
        self.name = "ollama"


OpenAICompat._plain = _plain_ollama


class GroqSDK:
    """Groq через офіційний пакет (він перевірений у користувачів); якщо пакета немає, працює OpenAICompat."""

    def __init__(self, sdk_client, model):
        self.name, self.model, self._c = "groq", model, sdk_client
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        kw["model"] = self.model
        try:
            return self._c.chat.completions.create(**kw)
        except ProviderError:
            raise
        except Exception as e:
            if not hasattr(e, "provider"):
                try:
                    e.provider = "groq"
                except Exception:
                    pass
            raise


def fallbackable(e):
    """Чи варто спробувати іншого провайдера."""
    code = getattr(e, "status_code", None)
    low = str(e).lower()
    if "tool" in low and code == 400:
        return False                       # орб сам повторить запит без інструментів
    if code in (400, 422):
        return False
    return True


class Chain:
    """Перебирає провайдерів. Той, що завалився, відпочиває cooldown секунд."""

    def __init__(self, providers, cooldown=60.0):
        self.providers = list(providers)
        self.cooldown = cooldown
        self.last_used = None
        self._bad = {}
        self.chat = NS(completions=NS(create=self.create))

    @property
    def names(self):
        return [p.name for p in self.providers]

    def describe(self):
        """Короткий підпис для смужки: «Groq · gpt-oss-20b» (або останній, хто відповів)."""
        by = {p.name: p for p in self.providers}
        p = by.get(self.last_used) or (self.providers[0] if self.providers else None)
        if p is None:
            return "немає"
        model = str(getattr(p, "model", "") or "").split("/")[-1]
        return f"{PRETTY.get(p.name, p.name)} · {model}"
    def can_see(self):
        return any(p.name in VISION_NAMES for p in self.providers)

    def look(self, messages, **kw):
        """Запит із картинкою: лише до провайдерів, що бачать зображення (Gemini, Ollama з vision-моделлю)."""
        now = time.time()
        cands = [p for p in self.providers if p.name in VISION_NAMES]
        if not cands:
            raise ProviderError(0, "немає провайдера, що бачить зображення (потрібен Gemini або Ollama)")
        cands = [p for p in cands if self._bad.get(p.name, 0) <= now] or cands
        last = None
        for p in cands:
            try:
                r = p.create(messages=messages, **kw)
                self.last_used = p.name
                return r.choices[0].message
            except Exception as e:
                last = e
                if not fallbackable(e):
                    raise
                self._bad[p.name] = time.time() + self.cooldown
        raise last

    def create(self, **kw):
        kw.pop("model", None)
        now = time.time()
        order = [p for p in self.providers if self._bad.get(p.name, 0) <= now] or self.providers
        last = None
        for p in order:
            try:
                r = p.create(**dict(kw))
                m = r.choices[0].message
                if not getattr(m, "tool_calls", None) and not (m.content or "").strip():
                    raise ProviderError(0, "порожня відповідь (можливо, фільтр безпеки)", p.name)
                self.last_used = p.name
                return r
            except Exception as e:
                last = e
                if not fallbackable(e):
                    raise
                self._bad[p.name] = time.time() + (15.0 if "порожня" in str(e) else self.cooldown)
        raise last if last else ProviderError(0, "немає жодного провайдера")


def ollama_alive(base=None, timeout=0.5):
    root = (base or DEFAULTS["ollama"]["base"]).rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    try:
        with urllib.request.urlopen(urllib.request.Request(root + "/api/tags", headers={"User-Agent": UA}), timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def ollama_models(base=None, timeout=1.0):
    """Список завантажених моделей Ollama; None, якщо сервер не відповідає."""
    root = (base or DEFAULTS["ollama"]["base"]).rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    try:
        with urllib.request.urlopen(urllib.request.Request(root + "/api/tags", headers={"User-Agent": UA}), timeout=timeout) as r:
            return [str(m.get("name", "")) for m in json.loads(r.read().decode("utf-8", "replace")).get("models", [])]
    except Exception:
        return None


def build_chain(mode, keys, models=None, groq_sdk=None, ollama_ok=None):
    """keys: {"groq": "...", "gemini": "..."}; models: {"groq":..., "gemini":..., "ollama":...}.
    Повертає Chain або None, якщо нічим відповідати."""
    models = models or {}
    mode = mode if mode in MODES else "auto"
    want = ["groq", "gemini", "ollama"] if mode == "auto" else [mode]
    out = []
    for n in want:
        model = models.get(n) or DEFAULTS[n]["model"]
        if n == "groq" and keys.get("groq"):
            if groq_sdk is not None:
                out.append(GroqSDK(groq_sdk(keys["groq"]), model))
            else:
                out.append(OpenAICompat("groq", DEFAULTS["groq"]["base"], keys["groq"], model, send_reasoning=True))
        elif n == "gemini" and keys.get("gemini"):
            out.append(OpenAICompat("gemini", DEFAULTS["gemini"]["base"], keys["gemini"], model, timeout=40.0,
                                    send_reasoning=True))
        elif n == "ollama":
            # запасний варіант: якщо є хмарні провайдери, Ollama додаємо завжди (вона може бути запущена пізніше)
            alive = (bool(out) or ollama_alive()) if ollama_ok is None else ollama_ok
            if alive or mode == "ollama":
                out.append(OpenAICompat("ollama", DEFAULTS["ollama"]["base"], "", model, timeout=120.0,
                                        send_reasoning=True))
    return Chain(out) if out else None
