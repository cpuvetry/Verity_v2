# -*- coding: utf-8 -*-
"""Конструктор: профіль, виклик за ім'ям, власні команди, гарячі клавіші, майстер, редактор."""
import os, sys, tempfile
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from verity import commands as C, hotkeys as H, profile as P, config  # noqa: E402
from verity.voice.text import split_wake  # noqa: E402

app = QApplication([])

# --- профіль і промпт
p = P.get({"profile": {"name": "Астра", "user": "Саша", "preset": "jarvis"}})
t = config.build_system_prompt(3, "", False, p)
assert "Астра" in t and "Саша" in t and "ревн" not in t.lower()
assert P.stage_cap("jarvis") == 0 and P.stage_cap("verity") is None
assert "Веріті" in config.build_system_prompt(1)
soft = config.build_system_prompt(2, "", False, P.get({"profile": {"preset": "soft", "user": "Іра"}}))
assert "Іра" in soft and "Веріті" in soft
assert P.get({"profile": {"preset": "nonsense"}})["preset"] == "verity"

# --- ім'я як слово виклику
assert split_wake("Гей, Астра, відкрий блокнот", extra_names=("Астра",)) == (True, "відкрий блокнот")
assert split_wake("Астра, привіт") [0] is False
assert split_wake("Гей, Веріті, привіт", extra_names=("Астра",))[0] is True

# --- валідація команд
good = {"name": "Робочий режим", "phrases": ["робочий режим"], "hotkey": "ctrl+alt+n",
        "steps": [{"type": "open_app", "value": "chrome"}, {"type": "set_volume", "value": "30"}, {"type": "wait", "value": "999"}]}
c = C.clean(good)
assert c["hotkey"] == "Ctrl+Alt+N" and c["steps"][2]["value"] == str(C.MAX_WAIT) and c["id"]
for bad in ({"name": ""}, {"name": "x", "phrases": ["a"], "steps": []},
            {"name": "x", "phrases": ["a"], "steps": [{"type": "open_url", "value": "javascript:1"}]},
            {"name": "x", "phrases": ["a"], "steps": [{"type": "set_volume", "value": "гучно"}]},
            {"name": "x", "phrases": ["a"], "hotkey": "Ctrl+Alt+Shift+V", "steps": [{"type": "say", "value": "hi"}]},
            {"name": "x", "phrases": ["a"], "hotkey": "Q", "steps": [{"type": "say", "value": "hi"}]},
            {"name": "x", "phrases": [], "steps": [{"type": "say", "value": "hi"}]}):
    try:
        C.clean(bad); raise SystemExit(f"має відхилити: {bad}")
    except ValueError:
        pass

# --- зіставлення фраз
cmds = [C.clean(good), C.clean({"name": "Ніч", "phrases": ["на добраніч", "іду спати"], "steps": [{"type": "say", "value": "Солодких снів"}]})]
assert C.match("робочий режим", cmds)["name"] == "Робочий режим"
assert C.match("будь ласка робочий режим", cmds)["name"] == "Робочий режим"
assert C.match("слухай я іду спати вже", cmds)["name"] == "Ніч"
assert C.match("відкрий блокнот", cmds) is None
assert C.match("", cmds) is None

# --- збереження на диск
f = HOME / "c.json"; C.save(cmds, f); assert [x["name"] for x in C.load(f)] == ["Робочий режим", "Ніч"]
f.write_text("зламаний json", encoding="utf-8"); assert C.load(f) == []

# --- орб: виконання команд
chat = v.VerityChatWindow(None); orb = v.VerityOrb(chat); chat.parent_ball = orb
orb.voice_on = False
ran = []
orb.runner.run = lambda name, args: (ran.append((name, args)) or "Відкрито")
orb.runner.confirm = lambda text: True
orb.set_control(False)
orb.commands.replace(cmds)
txt, _ = orb.commands.try_run("робочий режим")
assert "Керування" in txt and not ran                      # без дозволу кроки не виконуються
orb.set_control(True); orb.mood = "calm"
txt, _ = orb.commands.try_run("робочий режим")
assert "Виконую" in txt and ran[0] == ("open_app", {"name": "chrome"}) and ran[1] == ("set_volume", {"level": 30}), ran
n = len(orb.chat_log)
orb.commands.try_run("на добраніч")                        # лише «сказати» працює й без дозволу
assert any("Солодких снів" in m["text"] for m in orb.chat_log[n:])
# підтвердження: ні → не виконується
ran.clear(); orb.runner.confirm = lambda text: False
c2 = dict(cmds[0], confirm=True)
txt, _ = orb.commands.run(c2); assert not ran and "не виконую" in txt
# скасування (panic) зупиняє хвіст після паузи
orb.runner.confirm = lambda text: True; ran.clear()
orb.commands.run(cmds[0]); orb.commands.cancel()
orb.commands._step(cmds[0], [{"type": "open_app", "value": "x"}], orb.commands._gen - 1)
assert ("open_app", {"name": "x"}) not in ran
# команда з _try_local
orb.handle_user_input("робочий режим")

# --- профіль в орбі
orb.settings["profile"] = {"name": "Астра", "user": "Саша", "preset": "assistant", "custom": ""}
orb.apply_profile()
assert orb.stage == 0 and chat.title.text() == "Астра" and orb.profile["name"] == "Астра"
orb.settings["profile"] = {"name": "Веріті", "user": "", "preset": "verity", "custom": ""}
orb.apply_profile(); assert chat.title.text() == "Веріті"

# --- гарячі клавіші
assert H.parse_combo("Ctrl+Alt+A") == (0x11, 0x12, 0x41) and H.parse_combo("F8") == (0x77,)
assert H.parse_combo("A") is None and H.parse_combo("Ctrl+") is None and H.parse_combo("Ctrl+Alt") is None
assert H.normalize_combo("alt+ctrl+a") == "Ctrl+Alt+A"
pressed = set()
hk = H.Hotkeys(orb, getter=lambda vk: vk in pressed)
fired = []
orb.summon = lambda: fired.append("summon")
orb.settings["summon_key"] = "Ctrl+Alt+A"; hk.reload()
pressed.update({0x11, 0x12, 0x41}); hk.poll(); hk.poll()
assert fired == ["summon"]                                  # одне натискання = один виклик
pressed.clear(); hk.poll(); pressed.update({0x11, 0x12, 0x41}); H.time.sleep(0.7); hk.poll()
assert len(fired) == 2
orb.settings["summon_key"] = ""; hk.reload(); assert (0x11, 0x12, 0x41) not in hk.binds
orb.settings["summon_key"] = "Ctrl+Alt+Shift+V"; hk.reload(); assert not hk.binds or all(len(k) < 4 for k in hk.binds)
# гаряча клавіша команди
orb.commands.replace(cmds); orb.hotkeys = H.Hotkeys(orb, getter=lambda vk: vk in pressed)
assert (0x11, 0x12, 0x4E) in orb.hotkeys.binds

# --- сам виклик: чат відкривається, голос слухає наступну фразу
class FakeVoice:
    running = True; got = 0
    def listen_next(self): self.got += 1
del orb.summon
orb.voice = FakeVoice(); orb.summon(); assert orb.voice.got == 1 and chat.isVisible()
orb.voice = None

# --- редактор команд і майстер
from verity.settings_ui import SettingsDialog  # noqa: E402
orb.commands.replace([])
orb.open_settings(); dlg = orb._settings_dlg
pg = dlg.commands_page
pg.new(); pg.name.setText("Тест"); pg.phrases.setPlainText("тестова команда")
assert pg.save() is False and "крок" in pg.msg.text()
pg.kind.setCurrentIndex(0); pg.value.setText("блокнот"); pg.add_step.click()
assert pg.save() is True and orb.commands.commands[0]["steps"][0]["value"] == "блокнот"
pg.value.setText("калькулятор"); pg.add_step.click(); pg.steps.setCurrentRow(1); pg.up.click()
pg.save(); assert orb.commands.commands[0]["steps"][0]["value"] == "калькулятор"
pg.new(); pg.name.setText("Дубль"); pg.phrases.setPlainText("тестова команда"); pg.value.setText("x"); pg.add_step.click()
assert pg.save() is False and "вже є" in pg.msg.text()
pg.select(0); pg.delete(); assert orb.commands.commands == []
dlg.profile_form.name.setText("Нова"); dlg.profile_form.preset.setCurrentIndex(3)
from verity.wizard_ui import apply_profile_values
apply_profile_values(orb, dlg.profile_form.values()); assert orb.profile["preset"] == "jarvis" and orb.profile["name"] == "Нова"

from verity.wizard_ui import Wizard  # noqa: E402
orb.settings.pop("wizard_done", None)
w = Wizard(orb)
assert w.stack.count() == 3
w.form.name.setText("Астра"); w.form.user.setText("Саша"); w.voice_on.setChecked(False); w.control.setChecked(True)
w.summon.setCurrentIndex(1); w.stt.setCurrentIndex(w.stt.findData("local"))
w._go(1); w._go(1); assert w.next.text() == "Готово"
w._go(1)
assert orb.settings["wizard_done"] and orb.profile["name"] == "Астра" and orb.profile["user"] == "Саша"
assert orb.settings["summon_key"] == "Ctrl+Alt+V" and orb.settings["stt"] == "local" and orb.control_enabled
assert v.load_json(v.SETTINGS_FILE, {}).get("wizard_done") is True
print("ALL OK")
