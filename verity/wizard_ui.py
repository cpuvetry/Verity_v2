# -*- coding: utf-8 -*-
"""Майстер першого запуску та форма профілю (та сама форма є в Налаштуваннях → Профіль)."""
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget, QCheckBox)

from . import profile as prof
from .settings_ui import _qss


class ProfileForm(QWidget):
    """Ім'я помічника, ім'я користувача, роль. values() повертає dict профілю."""

    def __init__(self, p, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        f = QFormLayout()
        f.setVerticalSpacing(10)
        v.addLayout(f)
        self.name = QLineEdit(p["name"])
        self.name.setPlaceholderText("Як мене звати (на це ім'я я відгукуюсь)")
        f.addRow("Ім'я помічника", self.name)
        self.user = QLineEdit(p["user"])
        self.user.setPlaceholderText("Як до тебе звертатись")
        f.addRow("Тебе звати", self.user)
        self.preset = QComboBox()
        for k, (label, _) in prof.PRESETS.items():
            self.preset.addItem(label, k)
        self.preset.setCurrentIndex(max(0, list(prof.PRESETS).index(p["preset"])))
        f.addRow("Роль", self.preset)
        self.desc = QLabel()
        self.desc.setObjectName("hint")
        self.desc.setWordWrap(True)
        v.addWidget(self.desc)
        self.custom = QPlainTextEdit(p["custom"])
        self.custom.setPlaceholderText("Опиши характер: наприклад «веселий пірат, який говорить коротко»")
        self.custom.setFixedHeight(70)
        v.addWidget(self.custom)
        self.preset.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self):
        k = self.preset.currentData()
        self.desc.setText(prof.PRESETS[k][1])
        self.custom.setVisible(k == "custom")

    def values(self):
        return {"name": self.name.text().strip() or "Веріті", "user": self.user.text().strip(),
                "preset": self.preset.currentData(), "custom": self.custom.toPlainText().strip()}


def apply_profile_values(orb, vals):
    orb.settings["profile"] = vals
    orb._save_settings()
    orb.apply_profile()


class Wizard(QDialog):
    """3 кроки: хто ми → голос → дозволи й гаряча клавіша."""

    def __init__(self, orb):
        super().__init__(None)
        self.orb = orb
        self.setWindowTitle("Налаштуємо Веріті під тебе")
        self.setMinimumSize(520, 460)
        self.setStyleSheet(_qss(orb.theme))
        root = QVBoxLayout(self)
        self.step_lbl = QLabel()
        self.step_lbl.setObjectName("title")
        root.addWidget(self.step_lbl)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self._build()
        row = QHBoxLayout()
        self.back = QPushButton("Назад")
        self.next = QPushButton("Далі")
        self.next.setObjectName("primary")
        self.back.clicked.connect(lambda: self._go(-1))
        self.next.clicked.connect(lambda: self._go(1))
        row.addWidget(self.back)
        row.addStretch()
        row.addWidget(self.next)
        root.addLayout(row)
        self._show()

    def _page(self, text):
        w = QWidget()
        v = QVBoxLayout(w)
        h = QLabel(text)
        h.setWordWrap(True)
        v.addWidget(h)
        self.stack.addWidget(w)
        return v

    def _build(self):
        o = self.orb
        v = self._page("Привіт! Давай налаштуємо мене під тебе. Усе це можна змінити потім у ⚙ Налаштуваннях.")
        self.form = ProfileForm(o.profile)
        v.addWidget(self.form)
        v.addStretch()

        from .settings_ui import STT_LABELS
        from .voice.mic import list_input_devices
        v = self._page("Голос. Мікрофон слухає, коли ти кажеш моє ім'я, або коли тримаєш клавішу.")
        f = QFormLayout()
        v.addLayout(f)
        self.voice_on = QCheckBox("Увімкнути голос")
        self.voice_on.setChecked(bool(o.settings.get("voice", True)))
        v.addWidget(self.voice_on)
        self.mic = QComboBox()
        self.mic.addItem("Системний за замовчуванням", None)
        for i, n in list_input_devices():
            self.mic.addItem(f"{i}: {n}", i)
        self.mic.setCurrentIndex(max(0, self.mic.findData(o.settings.get("mic_device"))))
        f.addRow("Мікрофон", self.mic)
        self.stt = QComboBox()
        for k, l in STT_LABELS.items():
            self.stt.addItem(l, k)
        self.stt.setCurrentIndex(max(0, self.stt.findData(str(o.settings.get("stt", "auto")))))
        f.addRow("Розпізнавання", self.stt)
        self.key = QLineEdit()
        self.key.setPlaceholderText("Ключ Groq (необов'язково: швидше розпізнавання й розмова)")
        f.addRow("Ключ Groq", self.key)
        v.addStretch()

        v = self._page("Дозволи й швидкий виклик.")
        self.control = QCheckBox("Дозволити керувати комп'ютером (програми, сайти, файли, команди)")
        self.control.setChecked(o.control_enabled if o.settings.get("consent_asked") else True)
        v.addWidget(self.control)
        hint = QLabel("Небезпечне (видалення, PowerShell, код) я завжди перепитую: кнопкою або голосом. "
                      "Зупинити все: Ctrl+Alt+Shift+V.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        v.addWidget(hint)
        f2 = QFormLayout()
        v.addLayout(f2)
        from .hotkeys import SUMMON_CHOICES
        self.summon = QComboBox()
        for label, val in SUMMON_CHOICES:
            self.summon.addItem(label, val)
        from .hotkeys import DEFAULT_SUMMON
        self.summon.setCurrentIndex(max(0, self.summon.findData(o.settings.get("summon_key", DEFAULT_SUMMON))))
        f2.addRow("Гаряча клавіша виклику", self.summon)
        v.addStretch()

    def _show(self):
        i, n = self.stack.currentIndex(), self.stack.count()
        self.stack.setCurrentIndex(i)
        self.step_lbl.setText(f"Крок {i + 1} з {n}")
        self.back.setEnabled(i > 0)
        self.next.setText("Готово" if i == n - 1 else "Далі")

    def _go(self, d):
        i = self.stack.currentIndex() + d
        if i >= self.stack.count():
            self.finish()
            return
        self.stack.setCurrentIndex(max(0, i))
        self._show()

    def finish(self):
        o = self.orb
        apply_profile_values(o, self.form.values())
        o.settings["mic_device"] = self.mic.currentData()
        o.settings["stt"] = self.stt.currentData()
        o.settings["summon_key"] = self.summon.currentData()
        o.settings["wizard_done"] = True
        o.settings["intro_shown"] = True
        o.settings["consent_asked"] = True
        key = self.key.text().strip()
        if key:
            from .config import extract_key
            k = extract_key(key)
            if k:
                o._save_key_file("groq_key.txt", k)
        o.set_control(self.control.isChecked())
        o.settings["voice"] = self.voice_on.isChecked()
        o._save_settings()
        self.accept()
        if hasattr(o, "hotkeys"):
            o.hotkeys.reload()
        if self.voice_on.isChecked():
            o.set_voice(True)


def run_wizard_if_needed(orb, force=False):
    if orb.settings.get("wizard_done") and not force:
        return False
    Wizard(orb).exec()
    return True
