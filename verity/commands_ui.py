# -*- coding: utf-8 -*-
"""Редактор власних команд (сторінка в Налаштуваннях)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from . import commands as C
from .commands import STEP_TYPES


def step_text(s):
    return f"{STEP_TYPES[s['type']][0]}: {s['value']}"


class CommandsPage(QWidget):
    def __init__(self, orb, parent=None):
        super().__init__(parent)
        self.orb = orb
        self.cmds = [dict(c) for c in orb.commands.commands]
        self.cur = None
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        h = QLabel("Мої команди")
        h.setObjectName("section")
        root.addWidget(h)
        hint = QLabel("Скажи фразу (чи натисни клавішу), і Веріті виконає всі кроки. Приклад: «робочий режим» → відкрити Chrome, "
                      "відкрити папку Документи, поставити гучність 30.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        root.addWidget(hint)
        body = QHBoxLayout()
        root.addLayout(body, 1)

        left = QVBoxLayout()
        self.lst = QListWidget()
        self.lst.setFixedWidth(170)
        left.addWidget(self.lst, 1)
        self.add_btn = QPushButton("+ Нова")
        self.del_btn = QPushButton("Видалити")
        left.addWidget(self.add_btn)
        left.addWidget(self.del_btn)
        body.addLayout(left)

        right = QVBoxLayout()
        f = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Назва, наприклад: Робочий режим")
        f.addRow("Назва", self.name)
        self.phrases = QPlainTextEdit()
        self.phrases.setFixedHeight(56)
        self.phrases.setPlaceholderText("Фрази, по одній на рядок: «робочий режим», «почнемо роботу»")
        f.addRow("Фрази", self.phrases)
        self.hotkey = QLineEdit()
        self.hotkey.setPlaceholderText("Необов'язково: Ctrl+Alt+N")
        f.addRow("Клавіша", self.hotkey)
        right.addLayout(f)
        self.confirm = QCheckBox("Питати підтвердження перед виконанням")
        right.addWidget(self.confirm)
        right.addWidget(QLabel("Кроки"))
        self.steps = QListWidget()
        right.addWidget(self.steps, 1)
        add = QHBoxLayout()
        self.kind = QComboBox()
        for k, (label, _, _) in STEP_TYPES.items():
            self.kind.addItem(label, k)
        self.value = QLineEdit()
        self.add_step = QPushButton("Додати")
        add.addWidget(self.kind)
        add.addWidget(self.value, 1)
        add.addWidget(self.add_step)
        right.addLayout(add)
        ops = QHBoxLayout()
        self.up, self.down, self.rm = QPushButton("↑"), QPushButton("↓"), QPushButton("Прибрати крок")
        for b in (self.up, self.down, self.rm):
            ops.addWidget(b)
        ops.addStretch()
        right.addLayout(ops)
        bot = QHBoxLayout()
        self.save_btn = QPushButton("Зберегти")
        self.save_btn.setObjectName("primary")
        self.test_btn = QPushButton("Перевірити")
        self.msg = QLabel("")
        self.msg.setObjectName("hint")
        bot.addWidget(self.save_btn)
        bot.addWidget(self.test_btn)
        bot.addWidget(self.msg, 1)
        right.addLayout(bot)
        body.addLayout(right, 1)

        self.kind.currentIndexChanged.connect(self._hint)
        self.add_btn.clicked.connect(self.new)
        self.del_btn.clicked.connect(self.delete)
        self.add_step.clicked.connect(self.add_step_clicked)
        self.rm.clicked.connect(self.remove_step)
        self.up.clicked.connect(lambda: self.move(-1))
        self.down.clicked.connect(lambda: self.move(1))
        self.save_btn.clicked.connect(self.save)
        self.test_btn.clicked.connect(self.test)
        self.lst.currentRowChanged.connect(self.select)
        self._hint()
        self._refresh()

    # ---------- список ----------
    def _hint(self):
        self.value.setPlaceholderText(STEP_TYPES[self.kind.currentData()][1])

    def _refresh(self, row=None):
        self.lst.blockSignals(True)
        self.lst.clear()
        for c in self.cmds:
            self.lst.addItem(c["name"])
        self.lst.blockSignals(False)
        if self.cmds:
            self.lst.setCurrentRow(min(row if row is not None else 0, len(self.cmds) - 1))
            self.select(self.lst.currentRow())
        else:
            self.select(-1)

    def select(self, row):
        self.cur = row if 0 <= row < len(self.cmds) else None
        c = self.cmds[self.cur] if self.cur is not None else {"name": "", "phrases": [], "hotkey": "", "steps": [], "confirm": False}
        self.name.setText(c["name"])
        self.phrases.setPlainText("\n".join(c["phrases"]))
        self.hotkey.setText(c["hotkey"])
        self.confirm.setChecked(c["confirm"])
        self.steps.clear()
        for s in c["steps"]:
            it = QListWidgetItem(step_text(s))
            it.setData(Qt.ItemDataRole.UserRole, s)
            self.steps.addItem(it)
        self.msg.setText("")

    def new(self):
        self.cmds.append({"name": f"Команда {len(self.cmds) + 1}", "phrases": [], "hotkey": "", "steps": [], "confirm": False,
                          "_draft": True})
        self._refresh(len(self.cmds) - 1)
        self.name.setFocus()

    def delete(self):
        if self.cur is None:
            return
        del self.cmds[self.cur]
        self._persist(quiet=True)
        self._refresh(max(0, (self.cur or 1) - 1))

    # ---------- кроки ----------
    def add_step_clicked(self):
        v = self.value.text().strip()
        if not v:
            self.msg.setText("Впиши значення кроку.")
            return
        s = {"type": self.kind.currentData(), "value": v}
        it = QListWidgetItem(step_text(s))
        it.setData(Qt.ItemDataRole.UserRole, s)
        self.steps.addItem(it)
        self.value.clear()
        self.msg.setText("")

    def remove_step(self):
        r = self.steps.currentRow()
        if r >= 0:
            self.steps.takeItem(r)

    def move(self, d):
        r = self.steps.currentRow()
        n = r + d
        if r < 0 or not (0 <= n < self.steps.count()):
            return
        it = self.steps.takeItem(r)
        self.steps.insertItem(n, it)
        self.steps.setCurrentRow(n)

    # ---------- збереження ----------
    def _form_cmd(self):
        base = self.cmds[self.cur] if self.cur is not None else {}
        return {"id": base.get("id"), "name": self.name.text(),
                "phrases": [p for p in self.phrases.toPlainText().splitlines() if p.strip()],
                "hotkey": self.hotkey.text(), "confirm": self.confirm.isChecked(),
                "steps": [self.steps.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.steps.count())]}

    def _persist(self, quiet=False):
        good = [c for c in self.cmds if not c.get("_draft")]
        self.orb.commands.replace(good)
        return good

    def save(self):
        try:
            c = C.clean(self._form_cmd())
        except ValueError as e:
            self.msg.setText(str(e))
            return False
        dup = next((o for i, o in enumerate(self.cmds) if i != self.cur and {C.norm(p) for p in o["phrases"]} & {C.norm(p) for p in c["phrases"]}), None)
        if dup:
            self.msg.setText(f"Така фраза вже є в команді «{dup['name']}».")
            return False
        if self.cur is None:
            self.cmds.append(c)
            self.cur = len(self.cmds) - 1
        else:
            self.cmds[self.cur] = c
        self._persist()
        row = self.cur
        self._refresh(row)
        self.msg.setText("Збережено ✓")
        return True

    def test(self):
        try:
            c = C.clean(self._form_cmd())
        except ValueError as e:
            self.msg.setText(str(e))
            return
        text, _ = self.orb.commands.run(c)
        self.msg.setText(text)
