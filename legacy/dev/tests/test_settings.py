# -*- coding: utf-8 -*-
"""Вікно налаштувань: відкривається, а перемикачі реально змінюють стан орба й зберігаються."""
import os, sys, tempfile
from pathlib import Path
HOME = Path(tempfile.mkdtemp()); (HOME / ".verity").mkdir()
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), VERITY_SANDBOX="1", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
chat = v.VerityChatWindow(None); orb = v.VerityOrb(chat); chat.parent_ball = orb
orb.voice_on = False
orb.open_settings(); dlg = orb._settings_dlg
assert dlg.isVisible() and dlg.nav.count() == 7

# перемикачі змінюють реальний стан
orb.set_muted(False)
dlg.pages.widget(0).findChildren(type(dlg.voice_check))[0].setChecked(True)
assert orb.muted is True
dlg.stage_box.setCurrentIndex(3)                    # 2-й етап (0 = авто)
assert orb.stage_override == 2, orb.stage_override
dlg.stage_box.setCurrentIndex(0)
assert orb.stage_override is None
dlg.stt_box.setCurrentIndex(1)
assert orb.settings["stt"] == "groq"
dlg.ptt_box.setCurrentIndex(2)
assert orb.settings["ptt_key"] == "F10"
dlg.tools_box.setCurrentIndex(1)
assert orb.settings["agent_tools"] == "all"
dlg.spk_box.setCurrentIndex(2)
assert orb.settings["tts_speaker"] == 2
assert v.load_json(v.SETTINGS_FILE, {}).get("stt") == "groq"       # збережено на диск

# слеш-команди прибрано: підказка замість виконання
n = len(orb.chat_log)
orb.handle_user_input("/voice test")
assert any("Налаштування" in m["text"] for m in orb.chat_log[n:] if not m.get("user"))
# повторне відкриття не плодить вікна
orb.open_settings(); assert orb._settings_dlg is dlg
print("ALL OK")
