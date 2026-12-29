# -*- coding: utf-8 -*-
"""Вікно налаштувань Веріті (замість слеш-команд). Усе застосовується одразу, як у ChatGPT: без кнопки «Зберегти».
Стиль той самий: жовтий, товсті рамки. Кольори беруться з поточної теми (стадії)."""
import subprocess
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .config import DATA_DIR, FONT_TITLE, STAGE_NAMES
from .providers import MODE_LABELS, MODES, THINK_LABELS, THINK_LEVELS

PTT_KEYS = {"F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B, "Права Ctrl": 0xA3}
STT_LABELS = {"auto": "Авто (Groq, якщо є ключ)", "groq": "Хмара Groq (точніше, потрібен інтернет)", "local": "На цьому комп'ютері"}


def _qss(t):
    txt = t["bubble_text"]
    return f"""
    QDialog {{ background:{t['panel']}; }}
    QLabel {{ color:{txt}; font-size:13px; background:transparent; }}
    QLabel#title {{ font-family:'{FONT_TITLE}'; font-size:20px; font-weight:bold; }}
    QLabel#hint {{ color:{t['muted']}; font-size:11px; }}
    QLabel#section {{ font-size:15px; font-weight:bold; }}
    QListWidget {{ background:{t['panel']}; border:3px solid {t['border']}; border-radius:12px; font-size:14px; outline:none; padding:4px; }}
    QListWidget::item {{ padding:9px 10px; border-radius:8px; color:{txt}; }}
    QListWidget::item:selected {{ background:{t['header']}; color:{t['header_text']}; font-weight:bold; }}
    QPushButton {{ background:{t['chip_bg']}; color:{t['chip_text']}; border:2px solid {t['border']}; border-radius:12px;
        padding:6px 14px; font-size:12px; }}
    QPushButton:hover {{ background:{t['chip_hover']}; }}
    QPushButton#primary {{ background:{t['btn_bg']}; color:{t['btn_text']}; font-weight:bold; }}
    QComboBox {{ background:{t['input_bg']}; color:{t['input_text']}; border:2px solid {t['border']}; border-radius:10px;
        padding:5px 10px; min-width:260px; font-size:12px; }}
    QComboBox QAbstractItemView {{ background:{t['panel']}; color:{txt}; border:2px solid {t['border']};
        selection-background-color:{t['header']}; selection-color:{t['header_text']}; }}
    QCheckBox {{ color:{txt}; font-size:13px; spacing:10px; }}
    QCheckBox::indicator {{ width:20px; height:20px; border:2px solid {t['border']}; border-radius:6px; background:{t['input_bg']}; }}
    QCheckBox::indicator:checked {{ background:{t['header']}; }}
    """


class SettingsDialog(QDialog):
    def __init__(self, orb):
        super().__init__(None)
        self.orb = orb
        self.setWindowTitle("Налаштування Веріті")
        self.setMinimumSize(760, 520)
        if orb.topmost:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setStyleSheet(_qss(orb.theme))
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        left = QVBoxLayout()
        title = QLabel("Налаштування")
        title.setObjectName("title")
        left.addWidget(title)
        self.nav = QListWidget()
        self.nav.setFixedWidth(180)
        left.addWidget(self.nav, 1)
        root.addLayout(left)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        for name, builder in (("Загальні", self._general), ("Профіль", self._profile), ("Мої команди", self._commands),
                              ("Голос", self._voice), ("ШІ", self._ai),
                              ("Керування ПК", self._control), ("Про програму", self._about)):
            self.nav.addItem(name)
            self.pages.addWidget(builder())
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)

    # ---------- допоміжне ----------
    def _page(self, heading):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(10)
        h = QLabel(heading)
        h.setObjectName("section")
        v.addWidget(h)
        return w, v

    def _form(self, v):
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        f.setHorizontalSpacing(18)
        f.setVerticalSpacing(10)
        v.addLayout(f)
        return f

    def _check(self, text, value, slot):
        c = QCheckBox(text)
        c.setChecked(bool(value))
        c.toggled.connect(slot)
        return c

    def _combo(self, items, current, slot):
        """items: [(підпис, значення)]. Повертає QComboBox, що викликає slot(значення)."""
        c = QComboBox()
        for label, val in items:
            c.addItem(label, val)
        idx = next((i for i, (_, val) in enumerate(items) if val == current), 0)
        c.setCurrentIndex(idx)
        c.currentIndexChanged.connect(lambda i, cb=c: slot(cb.itemData(i)))
        return c

    def _btn(self, text, slot, primary=False):
        b = QPushButton(text)
        if primary:
            b.setObjectName("primary")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _=False: slot())
        return b

    def _hint(self, v, text):
        l = QLabel(text)
        l.setObjectName("hint")
        l.setWordWrap(True)
        v.addWidget(l)

    def _save(self, key, value):
        self.orb.settings[key] = value
        self.orb._save_settings()

    # ---------- сторінки ----------
    def _general(self):
        o = self.orb
        w, v = self._page("Загальні")
        v.addWidget(self._check("Режим тиші (Веріті не озвучує й мовчить без потреби)", o.muted, o.set_muted))
        v.addWidget(self._check("Поверх усіх вікон", o.topmost, o.set_topmost))
        f = self._form(v)
        stages = [("Авто (змінюється з часом)", None)] + [(f"{i}: {n}", i) for i, n in enumerate(STAGE_NAMES)]
        self.stage_box = self._combo(stages, o.stage_override, o.set_stage_override)
        f.addRow("Рівень дивності", self.stage_box)
        self._hint(v, "Рівень дивності визначає, наскільки Веріті ревнивий і моторошний. 0 — просто веселий помічник.")
        from .hotkeys import SUMMON_CHOICES, DEFAULT_SUMMON
        self.summon_box = self._combo(SUMMON_CHOICES, o.settings.get("summon_key", DEFAULT_SUMMON),
                                      lambda val: (self._save("summon_key", val), o.hotkeys.reload()))
        f.addRow("Клавіша виклику", self.summon_box)
        row = QHBoxLayout()
        row.addWidget(self._btn("Новий чат", o.new_chat))
        row.addWidget(self._btn("Очистити історію", o.clear_history))
        row.addStretch()
        v.addLayout(row)
        v.addStretch()
        return w

    def _profile(self):
        from .wizard_ui import ProfileForm, apply_profile_values, run_wizard_if_needed
        o = self.orb
        w, v = self._page("Профіль")
        self.profile_form = ProfileForm(o.profile)
        v.addWidget(self.profile_form)
        row = QHBoxLayout()
        row.addWidget(self._btn("Застосувати", lambda: apply_profile_values(o, self.profile_form.values()), True))
        row.addWidget(self._btn("Майстер налаштування ще раз", lambda: run_wizard_if_needed(o, force=True)))
        row.addStretch()
        v.addLayout(row)
        self._hint(v, "Роль змінює характер і промпт. Усі ролі, крім «Веріті: повний характер», не мають ревнивого й моторошного боку. "
                      "Ім'я помічника працює і як слово виклику.")
        v.addStretch()
        return w

    def _commands(self):
        from .commands_ui import CommandsPage
        self.commands_page = CommandsPage(self.orb)
        return self.commands_page

    def _voice(self):
        o = self.orb
        from .voice import setup as vsetup
        from .voice.backends import MODELS_DIR, PIPER_VOICES
        from .voice.mic import list_input_devices
        w, v = self._page("Голос")
        self.voice_check = self._check("Голос увімкнено (мікрофон слухає)", o.voice_on, o.set_voice)
        v.addWidget(self.voice_check)
        f = self._form(v)

        stt = [(l, k) for k, l in STT_LABELS.items()]
        self.stt_box = self._combo(stt, str(o.settings.get("stt", "auto")), lambda val: (self._save("stt", val), self._restart_voice()))
        f.addRow("Розпізнавання мови", self.stt_box)

        mics = [("Системний за замовчуванням", None)] + [(f"{i}: {n}", i) for i, n in list_input_devices()]
        self.mic_box = self._combo(mics, o.settings.get("mic_device"), lambda val: (self._save("mic_device", val), self._restart_voice()))
        f.addRow("Мікрофон", self.mic_box)

        self.ptt_box = self._combo([(k, k) for k in PTT_KEYS], str(o.settings.get("ptt_key", "F9")), lambda val: self._save("ptt_key", val))
        f.addRow("Клавіша «тримай і говори»", self.ptt_box)

        files = sorted(p.name for p in (MODELS_DIR / "piper").glob("*.onnx")) if (MODELS_DIR / "piper").exists() else []
        for lang, label in (("uk", "Голос українською"), ("en", "Голос англійською")):
            items = [(n, n) for n in files if n.lower().startswith(lang)] or [("(голосів немає)", None)]
            cur = o.settings.get(f"tts_voice_{lang}") or PIPER_VOICES[lang]
            box = self._combo(items, cur, lambda val, lg=lang: val and self._save(f"tts_voice_{lg}", val))
            row = QHBoxLayout()
            row.addWidget(box, 1)
            row.addWidget(self._btn("Прослухати", lambda lg=lang: o.voice_sample(lg)))
            holder = QWidget()
            holder.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            f.addRow(label, holder)
        spk = [(f"Диктор {i}", i) for i in range(3)]
        self.spk_box = self._combo(spk, int(o.settings.get("tts_speaker") if isinstance(o.settings.get("tts_speaker"), int) else 0),
                                   lambda val: (self._save("tts_speaker", val), o.voice_sample("uk")))
        f.addRow("Диктор українського голосу", self.spk_box)

        extra = [(k, k) for k in vsetup.CATALOG]
        self.extra_box = self._combo(extra, "amy", lambda val: None)
        row2 = QHBoxLayout()
        row2.addWidget(self.extra_box, 1)
        row2.addWidget(self._btn("Завантажити", lambda: o._voice_command("get", self.extra_box.currentData())))
        holder2 = QWidget()
        holder2.setLayout(row2)
        row2.setContentsMargins(0, 0, 0, 0)
        f.addRow("Додатковий англійський голос", holder2)

        row3 = QHBoxLayout()
        row3.addWidget(self._btn("Тест мікрофона", lambda: o._voice_command("test"), True))
        row3.addWidget(self._btn("Послухати всі голоси", lambda: o._voice_command("demo")))
        row3.addWidget(self._btn("Завантажити базові голоси", lambda: o._voice_command("install")))
        row3.addStretch()
        v.addLayout(row3)
        self._hint(v, "Тест мікрофона: 4 секунди запису, результат з'явиться в чаті. Зміна мікрофона чи розпізнавання "
                      "перезапускає голос автоматично. Нові голоси Piper: rhasspy.github.io/piper-samples (поклади .onnx та .onnx.json у ~/.verity/voice/piper).")
        v.addStretch()
        return w

    def _restart_voice(self):
        if self.orb.voice_on:
            self.orb.set_voice(False)
            self.orb.set_voice(True, quiet=True)

    def _ai(self):
        o = self.orb
        w, v = self._page("ШІ (за бажанням)")
        f = self._form(v)
        self.prov_box = self._combo([(MODE_LABELS[m], m) for m in MODES], o.ai_mode, o.set_ai_mode)
        f.addRow("Провайдер", self.prov_box)
        self.think_box = self._combo([(THINK_LABELS[k], k) for k in THINK_LEVELS], o.reasoning, o.set_reasoning)
        f.addRow("Сила думки", self.think_box)
        self.tools_box = self._combo([("Основні", "core"), ("Усі", "all")], o.settings.get("agent_tools", "core"),
                                     lambda val: self._save("agent_tools", val))
        f.addRow("Інструменти агента", self.tools_box)
        row = QHBoxLayout()
        row.addWidget(self._btn("Ключ Groq…", o.ask_key_dialog))
        row.addWidget(self._btn("Ключ Gemini…", o.ask_gemini_key_dialog))
        row.addWidget(self._btn("Модель Ollama…", o.ask_ollama_model_dialog))
        row.addStretch()
        v.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(self._btn("Перевірити ШІ", o.run_diag, True))
        row2.addStretch()
        v.addLayout(row2)
        self._hint(v, "Без ШІ Веріті виконує лише прості голосові та текстові команди. Для вільної розмови потрібен ключ Groq чи Gemini "
                      "або локальний Ollama.")
        v.addStretch()
        return w

    def _control(self):
        o = self.orb
        w, v = self._page("Керування комп'ютером")
        v.addWidget(self._check("Дозволити Веріті керувати комп'ютером (програми, файли, команди)", o.control_enabled, o.set_control))
        self._hint(v, "Небезпечні дії (видалення, PowerShell, запуск коду) завжди потребують підтвердження: кнопкою або голосом («так»/«ні»). "
                      "Системні папки Windows і .exe заблоковані. Усі дії записуються в ~/.verity/actions.log.")
        row = QHBoxLayout()
        row.addWidget(self._btn("ЗУПИНИТИ ВСЕ", o.panic, True))
        row.addStretch()
        v.addLayout(row)
        v.addWidget(QLabel("Пам'ять"))
        row2 = QHBoxLayout()
        row2.addWidget(self._btn("Що ти пам'ятаєш про мене", lambda: o.post("Веріті", o.memory.summary())))
        row2.addWidget(self._btn("Забути все", lambda: o.post("Веріті", f"Забув записів: {o.memory.forget('все')}.")))
        row2.addStretch()
        v.addLayout(row2)
        v.addStretch()
        return w

    def _about(self):
        w, v = self._page("Про програму")
        v.addWidget(QLabel("Веріті: голосовий помічник із характером."))
        self._hint(v, f"Дані та налаштування: {DATA_DIR}")
        row = QHBoxLayout()
        row.addWidget(self._btn("Відкрити папку даних", self._open_data))
        row.addStretch()
        v.addLayout(row)
        v.addStretch()
        return w

    def _open_data(self):
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", str(DATA_DIR)])
        except Exception:
            pass
