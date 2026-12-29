import os, sys, json, tempfile, threading, time
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME); os.environ["VERITY_SANDBOX"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402
import verity.providers as P  # noqa: E402

SCRIPT = []          # відповіді сервера по черзі: (status, dict)
SEEN = []


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, self.headers.get("Authorization"), body))
        st, data = SCRIPT.pop(0) if SCRIPT else (200, ok("за замовчуванням"))
        raw = json.dumps(data).encode()
        self.send_response(st); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def log_message(self, *a): pass


def ok(text, calls=None):
    m = {"content": text}
    if calls: m["tool_calls"] = calls
    return {"choices": [{"message": m, "finish_reason": "stop"}]}


srv = HTTPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{port}"
msgs = [{"role": "user", "content": "привіт"}]

# 1. клієнт: звичайна відповідь, ключ, модель, reasoning
c = P.OpenAICompat("gemini", BASE, "AIzaKEY", "m1", send_reasoning=False)
SCRIPT[:] = [(200, ok("Привіт!"))]
r = c.chat.completions.create(model="ігнорується", messages=msgs, max_tokens=5, temperature=0.1, reasoning_effort="low")
assert r.choices[0].message.content == "Привіт!" and r.choices[0].message.tool_calls is None
path, auth, body = SEEN[-1]
assert path == "/chat/completions" and auth == "Bearer AIzaKEY" and body["model"] == "m1" and "reasoning_effort" not in body
c2 = P.OpenAICompat("groq", BASE, "k", "m2", send_reasoning=True)
c2.create(messages=msgs, reasoning_effort="low"); assert SEEN[-1][2]["reasoning_effort"] == "low"
print("клієнт ok")

# 2. виклики інструментів, відсутній id
SCRIPT[:] = [(200, ok(None, [{"function": {"name": "play_music", "arguments": {"query": "x"}}}]))]
m = c.create(messages=msgs, tools=[{"type": "function"}]).choices[0].message
assert m.tool_calls[0].function.name == "play_music" and json.loads(m.tool_calls[0].function.arguments) == {"query": "x"} and m.tool_calls[0].id
print("tool_calls ok")

# 3. помилки
for st in (401, 429, 500):
    SCRIPT[:] = [(st, {"error": {"message": "x"}})]
    try: c.create(messages=msgs); raise SystemExit("без помилки")
    except P.ProviderError as e: assert e.status_code == st and e.provider == "gemini"
dead = P.OpenAICompat("ollama", "http://127.0.0.1:1", "", "m")
try: dead.create(messages=msgs); raise SystemExit("без помилки")
except P.ProviderError as e: assert e.status_code == 0 and "connection" in str(e)
print("помилки ok")

# 4. ланцюжок: 429 -> наступний; порожня -> наступний; 400 tools -> без перемикання
a = P.OpenAICompat("groq", BASE, "k", "ma"); b = P.OpenAICompat("gemini", BASE, "k", "mb")
ch = P.Chain([a, b], cooldown=60)
SCRIPT[:] = [(429, {"error": "rate"}), (200, ok("від Gemini"))]
assert ch.create(model="x", messages=msgs).choices[0].message.content == "від Gemini" and ch.last_used == "gemini"
SEEN.clear(); SCRIPT[:] = [(200, ok("ще раз"))]
ch.create(messages=msgs); assert SEEN[0][2]["model"] == "mb", "groq має відпочивати"
ch2 = P.Chain([a, b]); SCRIPT[:] = [(200, ok("")), (200, ok("друга"))]
assert ch2.create(messages=msgs).choices[0].message.content == "друга"
ch3 = P.Chain([a, b]); SCRIPT[:] = [(400, {"error": {"message": "does not support tools"}})]
try: ch3.create(messages=msgs, tools=[1]); raise SystemExit("мало впасти")
except P.ProviderError as e: assert e.status_code == 400
ch4 = P.Chain([a, b]); SCRIPT[:] = [(500, {}), (503, {})]
try: ch4.create(messages=msgs); raise SystemExit("мало впасти")
except P.ProviderError: pass
print("ланцюжок ok")

# 5. build_chain
assert P.build_chain("auto", {}, ollama_ok=False) is None
assert P.build_chain("groq", {"gemini": "AIza" + "x" * 35}) is None
cc = P.build_chain("auto", {"groq": "gsk_" + "a" * 30, "gemini": "AIza" + "b" * 35}, ollama_ok=True)
assert cc.names == ["groq", "gemini", "ollama"], cc.names
assert P.build_chain("gemini", {"gemini": "AIza" + "b" * 35}).names == ["gemini"]
assert P.build_chain("ollama", {}, ollama_ok=False).names == ["ollama"]
assert P.build_chain("???", {"gemini": "AIza" + "b" * 35}, ollama_ok=False).names == ["gemini"]
print("build_chain ok")

# 6. ключі Gemini
K = "AIza" + "Sy" + "z" * 33
(HOME / ".verity" / "gemini_key.txt.txt").write_text("﻿\"" + K + "\"\n", encoding="utf-8")
assert v._read_key("gemini")[0] == K and v._read_key("groq")[0] == ""
assert v.extract_key("Bearer " + K, "gemini") == K
print("ключі ok")

AQ = "AQ." + "Ab-_" * 12
assert v.extract_key("x " + AQ, "gemini") == AQ and v.extract_key("Bearer " + AQ, "gemini") == AQ
c3 = P.OpenAICompat("gemini", BASE, AQ, "m"); SCRIPT[:] = [(200, ok("hi"))]; c3.create(messages=msgs)
assert SEEN[-1][1] == "Bearer " + AQ
(HOME / ".verity" / "gemini_key.txt.txt").write_text(AQ + "\n", encoding="utf-8")
assert v._read_key("gemini")[0] == AQ
(HOME / ".verity" / "gemini_key.txt.txt").write_text(K + "\n", encoding="utf-8")
print("ключі AQ ok")

# 7. програма
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication([])
chat = v.VerityChatWindow(None); orb = v.VerityOrb(chat); chat.parent_ball = orb
assert orb.ai_client is not None and orb.ai_client.names[0] == "gemini"
orb.set_ai_mode("groq"); assert orb.ai_client is None and orb.settings["provider"] == "groq"
orb.set_ai_mode("auto"); assert orb.ai_client.names[0] == "gemini"
assert "тільки" not in v.friendly_ai_error(P.ProviderError(401, "x", "gemini")).lower() and "Gemini" in v.friendly_ai_error(P.ProviderError(401, "x", "gemini"))
assert "Ollama не відповідає" in v.friendly_ai_error(P.ProviderError(0, "connection error", "ollama"))
# 8. вибір ШІ в чаті, сила думки
assert "Авто" in orb.ai_info() and "Gemini" in orb.ai_info() and "мала" in orb.ai_info()
assert orb.chat_win.ai_badge.text() == orb.ai_info(), orb.chat_win.ai_badge.text()
orb.set_ai_mode("groq"); assert orb.ai_mode == "groq" and orb.settings["provider"] == "groq" and orb.ai_client is None
assert "не налаштовано" in orb.chat_win.ai_badge.text()
orb.set_ai_mode("gemini"); assert orb.ai_mode == "gemini" and orb.ai_client.names == ["gemini"]
assert orb.ai_info().startswith("ШІ: Gemini") and "Авто" not in orb.ai_info()
orb.set_reasoning("high"); assert orb.reasoning == "high" and "висока" in orb.chat_win.ai_badge.text()
orb.set_reasoning("nonsense"); assert orb.reasoning == "high"
orb.set_ai_mode("auto"); assert orb.ai_mode == "auto"
# reasoning доходить до клієнта; «off» його не шле
seen_kw = []
class Spy:
    names = ["groq"]; providers = []
    def describe(self): return "Groq · x"
    def __init__(s): s.chat = type("C", (), {"completions": type("D", (), {"create": staticmethod(lambda **k: (seen_kw.append(k), (_ for _ in ()).throw(RuntimeError("stop")))[1])})})()
orb.ai_client = Spy(); orb.busy = False
orb.set_reasoning("medium", announce=False)
orb.ask_ai("привіт"); [app.processEvents() or time.sleep(0.02) for _ in range(40)]
assert seen_kw and seen_kw[0].get("reasoning_effort") == "medium", seen_kw[:1]
seen_kw.clear(); orb.busy = False; orb.set_reasoning("off", announce=False)
orb.ask_ai("привіт"); [app.processEvents() or time.sleep(0.02) for _ in range(40)]
assert seen_kw and "reasoning_effort" not in seen_kw[0], seen_kw[:1]
# 400 «reasoning»: провайдер сам вимикає параметр і повторює
SCRIPT[:] = [(400, {"error": {"message": "Unknown parameter: reasoning_effort"}}), (200, ok("ок"))]
cr = P.OpenAICompat("gemini", BASE, "AIza" + "k" * 35, "m", send_reasoning=True)
assert cr.create(messages=msgs, reasoning_effort="low").choices[0].message.content == "ок" and cr.send_reasoning is False
print("ALL OK")
