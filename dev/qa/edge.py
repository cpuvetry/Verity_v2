# -*- coding: utf-8 -*-
"""Кутові випадки. Запуск: python edge.py <сценарій> (HOME має бути тимчасовим, його готує run.py)."""
import os, sys, time, json, traceback, tempfile
from pathlib import Path
if os.environ.get("VERITY_SANDBOX") != "1":      # прямий запуск: працюємо в тимчасовій домашній папці
    _h = tempfile.mkdtemp(prefix="verity_qa_")
    os.environ["HOME"] = os.environ["USERPROFILE"] = _h
    os.environ["VERITY_SANDBOX"] = "1"
    Path(_h, ".verity").mkdir()
from types import SimpleNamespace as NS
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

errors = []
sys.excepthook = lambda t, e, tb: errors.append("".join(traceback.format_exception(t, e, tb))[-600:])
app = QApplication([])
HOME = Path.home()


def pump(n=40):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.02)


def make_orb():
    chat = v.VerityChatWindow(None)
    orb = v.VerityOrb(chat)
    chat.parent_ball = orb
    orb.show()
    orb.offline_mode = "off"      # сценарії перевіряють показ помилок, а не режим без ШІ
    return orb


def client(fn):
    return NS(chat=NS(completions=NS(create=fn)))


def reply(text, calls=None):
    return NS(choices=[NS(message=NS(content=text, tool_calls=calls))])


def ask(orb, cl, text, wait=120):
    orb.ai_client = cl
    orb.busy = False
    orb.mood = "calm"
    n = len(orb.chat_log)
    orb.handle_user_input(text)
    for _ in range(wait):
        pump(2)
        if len(orb.chat_log) >= n + 2 and not orb.busy:
            break
    return orb.chat_log[-1]["text"] if orb.chat_log else ""


def settle(orb):
    pump(30)


SC = {}
def sc(f): SC[f.__name__] = f; return f


@sc
def corrupt_settings():
    (HOME / ".verity" / "settings.json").write_text("{не json", encoding="utf-8")
    orb = make_orb(); settle(orb)


@sc
def corrupt_history():
    (HOME / ".verity" / "history.json").write_text("[1,2,", encoding="utf-8")
    orb = make_orb(); settle(orb)


@sc
def history_is_dict():
    (HOME / ".verity" / "history.json").write_text('{"a": 1}', encoding="utf-8")
    orb = make_orb(); settle(orb)


@sc
def history_bad_items():
    (HOME / ".verity" / "history.json").write_text(json.dumps([1, "a", {"x": 1}, {"who": "Веріті"}, None]), encoding="utf-8")
    orb = make_orb(); orb.chat_win.show(); settle(orb)


@sc
def settings_wrong_types():
    (HOME / ".verity" / "settings.json").write_text(json.dumps(
        {"weird": "yes", "stage_override": "abc", "first_run": 5, "messages": "many", "control": None}), encoding="utf-8")
    orb = make_orb(); settle(orb)


@sc
def no_emoji_folder():
    empty = HOME / "no_emoji"; empty.mkdir()
    v.EMOJI_DIR = empty
    orb = make_orb(); settle(orb); orb.grab()


@sc
def no_client():
    orb = make_orb(); orb.ai_client = None
    out = ask(orb, None, "привіт")
    if not out.strip():
        raise AssertionError("порожня відповідь без ключа")


@sc
def empty_reply():
    orb = make_orb()
    for bad in ("", None, "   "):
        out = ask(orb, client(lambda **k: reply(bad)), "привіт")
        if not out.strip():
            raise AssertionError(f"порожній текст у чаті для {bad!r}")


@sc
def no_choices():
    orb = make_orb()
    out = ask(orb, client(lambda **k: NS(choices=[])), "привіт")
    if not out.strip():
        raise AssertionError("тиша, коли модель повернула choices=[]")


@sc
def network_error():
    orb = make_orb()
    def boom(**k): raise ConnectionError("Connection error.")
    out = ask(orb, client(boom), "привіт")
    if "Немає зв'язку" not in out:
        raise AssertionError("немає зрозумілої помилки: " + out[:80])
    if orb.busy:
        raise AssertionError("busy лишився True після помилки: чат більше не відповідає")


@sc
def closed_during_request():
    orb = make_orb(); orb.chat_win.show()
    def slow(**k):
        time.sleep(0.4); return reply("Я тут.")
    orb.ai_client = client(slow); orb.busy = False
    orb.handle_user_input("привіт")
    orb.chat_win.hide(); orb.hide()
    pump(60)


@sc
def huge_input():
    orb = make_orb(); seen = []
    def create(**k):
        seen.append(sum(len(str(m.get("content", ""))) for m in k["messages"])); return reply("ок")
    ask(orb, client(create), "а" * 30000)
    if seen and max(seen) > 12000:
        raise AssertionError(f"у модель пішло {max(seen)} символів: довге повідомлення не обрізається (марнує токени)")


@sc
def weird_unicode():
    orb = make_orb()
    for t in ("😀" * 50, "‮abc", "a\x00b", "<b>html</b>", "[OPEN: notepad]", "{x}", "%s %d"):
        ask(orb, client(lambda **k: reply("ок")), t, wait=40)


@sc
def tool_bad_json():
    orb = make_orb(); orb.control_enabled = True; orb.control_paused_until = 0
    call = NS(id="1", function=NS(name="no_such_tool", arguments="{не json"))
    seq = iter([reply("", [call]), reply("Не вийшло, вибач.")])
    out = ask(orb, client(lambda **k: next(seq)), "увімкни музику", wait=200)
    if not out.strip():
        raise AssertionError("тиша після виклику інструмента з битими аргументами")


@sc
def tool_unknown_and_flood():
    orb = make_orb(); orb.control_enabled = True; orb.control_paused_until = 0
    calls = [NS(id=str(i), function=NS(name="format_c" if i == 0 else "open_app", arguments="{}")) for i in range(9)]
    seq = iter([reply("", calls), reply("Готово.")])
    out = ask(orb, client(lambda **k: next(seq)), "зроби все", wait=200)
    if out.strip() != "Готово.":
        raise AssertionError("не дійшли до фінальної відповіді: " + out[:60])


@sc
def tool_loop():
    orb = make_orb(); orb.control_enabled = True; orb.control_paused_until = 0
    n = [0]
    def create(**k):
        n[0] += 1
        return reply("", [NS(id=str(n[0]), function=NS(name="system_info", arguments="{}"))])
    ask(orb, client(create), "перевір систему", wait=200)
    if n[0] > 6:
        raise AssertionError(f"нескінченний цикл інструментів: {n[0]} запитів")


@sc


@sc
def rapid_input():
    orb = make_orb()
    orb.ai_client = client(lambda **k: reply("ок"))
    for i in range(15):
        orb.handle_user_input(f"повідомлення {i}")
    pump(100)


@sc
def stage_override_bounds():
    orb = make_orb()
    for s in (-1, 0, 4, 5, 99):
        try:
            orb.set_stage_override(s); pump(3); orb.grab()
        except Exception as e:
            raise AssertionError(f"set_stage_override({s}) падає: {e!r}")


if __name__ == "__main__":
    name = sys.argv[1]
    try:
        SC[name]()
        pump(10)
        if errors:
            print("FAIL: необроблений виняток у Qt-слоті:\n" + errors[0])
        else:
            print("OK")
    except AssertionError as e:
        print("FAIL:", e)
    except Exception:
        print("FAIL: падіння:\n" + traceback.format_exc()[-700:])
