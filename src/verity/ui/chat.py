"""Chat window in the old Verity style: yellow, thick borders, hard shadow."""
import html
import math
import re

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QTextDocument
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

FENCE = re.compile(r"```[\w+#.-]*[ \t]*\n?(.*?)(?:```|$)", re.S)
STYLE = """
QFrame#frame { background:#FFF6CF; border:3px solid #141414; border-radius:16px; }
QFrame#header { background:#F2CC05; border-bottom:3px solid #141414;
    border-top-left-radius:13px; border-top-right-radius:13px; }
QLabel#face { border:3px solid #141414; border-radius:26px; }
QLabel#title { color:#141414; font-family:'Segoe UI Black'; font-size:18px; font-weight:bold; }
QLabel#status { color:#141414; font-size:11px; }
QPushButton#close, QPushButton#send { background:#141414; color:#F2CC05; border:none; border-radius:15px;
    font-size:16px; font-weight:bold; }
QPushButton#mini { background:transparent; color:#141414; border:1px dashed #141414; border-radius:9px;
    padding:2px 8px; font-size:11px; }
QFrame#inputbox { background:#FFFFFF; border:2px solid #141414; border-radius:19px; }
QLineEdit { background:transparent; color:#141414; border:none; font-size:13px; }
QLabel#bot, QLabel#user { color:#141414; border:2px solid #141414; border-radius:12px; padding:7px 10px;
    font-size:13px; }
QLabel#bot { background:#F2CC05; }
QLabel#user { background:#FFFFFF; }
QScrollArea, QWidget#messages { background:transparent; border:none; }
QScrollBar:vertical { background:transparent; width:8px; }
QScrollBar::handle:vertical { background:#141414; border-radius:3px; min-height:24px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background:none; height:0; }
"""


def to_html(text: str) -> tuple[str, list[str]]:
    """Escaped text with code blocks, `code` and **bold**. Returns (html, code blocks)."""
    codes = []

    def inline(chunk):
        out = html.escape(chunk).replace("\n", "<br>")
        out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
        return re.sub(r"`([^`\n]+)`", r'<span style="font-family:Consolas,monospace">\1</span>', out)

    parts, position = [], 0
    for match in FENCE.finditer(text):
        parts.append(inline(text[position:match.start()]))
        code = match[1].strip("\n")
        codes.append(code)
        parts.append(f'<table width="100%" cellpadding="6"><tr><td bgcolor="#FFF6CF">'
                     f'<a href="{len(codes) - 1}" style="color:#141414">копіювати</a>'
                     f'<pre style="white-space:pre-wrap;font-family:Consolas,monospace">{html.escape(code)}</pre>'
                     f'</td></tr></table>')
        position = match.end()
    parts.append(inline(text[position:]))
    return "".join(parts), codes


def copy_text(text: str):
    QGuiApplication.clipboard().setText(text)


class Bubble(QLabel):
    def __init__(self, text: str, mine: bool, parent: QWidget):
        super().__init__(parent)  # parented first, so the size below is measured with the window's style
        self.setObjectName("user" if mine else "bot")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.linkActivated.connect(lambda index: copy_text(self.codes[int(index)]))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(0)
        shadow.setOffset(3, 3)
        shadow.setColor(QColor(0, 0, 0, 75))
        self.setGraphicsEffect(shadow)
        self.set_text(text)

    def set_text(self, text: str):
        self.raw = text
        rich, self.codes = to_html(text)
        self.setText(rich)
        # A wrapped QLabel in an aligned layout cuts its text off unless the width is fixed.
        self.ensurePolished()
        document = QTextDocument()
        document.setDefaultFont(self.font())
        document.setHtml(rich)
        self.setFixedWidth(300 if self.codes else min(300, math.ceil(document.idealWidth()) + 30))
        self.setFixedHeight(self.heightForWidth(self.width()))

    def _menu(self, position: QPoint):
        menu = QMenu(self)
        menu.addAction("Копіювати", lambda: copy_text(self.selectedText() or self.raw))
        menu.exec(self.mapToGlobal(position))
        menu.deleteLater()


class ChatWindow(QWidget):
    sent = Signal(str)
    stop = Signal()
    retry = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Verity: чат")
        self.setFixedSize(380, 560)
        self.setStyleSheet(STYLE)
        self.busy = False
        self._drag = None

        frame = QFrame(objectName="frame")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 10, 10)
        outer.addWidget(frame)
        self.frame = frame
        column = QVBoxLayout(frame)
        column.setContentsMargins(3, 3, 3, 10)

        header = QFrame(objectName="header")
        row = QHBoxLayout(header)
        self.face = QLabel(objectName="face")
        self.face.setFixedSize(52, 52)
        self.face.setScaledContents(True)
        names = QVBoxLayout()
        names.addWidget(QLabel("Веріті", objectName="title"))
        self.status = QLabel("поруч", objectName="status")
        names.addWidget(self.status)
        close = QPushButton("×", objectName="close", autoDefault=False)
        close.setFixedSize(30, 30)
        close.setAccessibleName("Закрити чат")
        close.clicked.connect(self.hide)
        row.addWidget(self.face)
        row.addLayout(names, 1)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        column.addWidget(header)

        self.body = QWidget(objectName="messages")
        self.messages = QVBoxLayout(self.body)
        self.messages.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.body)
        self.scroll.viewport().setAutoFillBackground(False)
        column.addWidget(self.scroll, 1)

        self.retry_button = QPushButton("↻ ще раз", objectName="mini", autoDefault=False)
        self.retry_button.clicked.connect(self.retry.emit)
        self.retry_button.hide()
        column.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignRight)

        box = QFrame(objectName="inputbox")
        line = QHBoxLayout(box)
        line.setContentsMargins(12, 3, 3, 3)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Напиши Веріті...")
        self.input.setMaxLength(8000)
        self.input.returnPressed.connect(self._submit)
        self.button = QPushButton("→", objectName="send", autoDefault=False)
        self.button.setFixedSize(32, 32)
        self.button.setAccessibleName("Надіслати")
        self.button.clicked.connect(lambda: self.stop.emit() if self.busy else self._submit())
        line.addWidget(self.input, 1)
        line.addWidget(self.button)
        column.addWidget(box)

    def paintEvent(self, event):
        # Painted here, not as a graphics effect: Qt cannot nest effects and the bubbles have their own.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 75))
        painter.drawRoundedRect(self.frame.geometry().translated(6, 6), 16, 16)

    def _submit(self):
        text = self.input.text().strip()
        if text and not self.busy:
            self.input.clear()
            self.sent.emit(text)

    def add(self, text: str, mine: bool = False) -> Bubble:
        bubble = Bubble(text, mine, self.body)
        side = Qt.AlignmentFlag.AlignRight if mine else Qt.AlignmentFlag.AlignLeft
        self.messages.addWidget(bubble, 0, side)
        self.to_bottom()
        return bubble

    def remove(self, bubble: Bubble):
        self.messages.removeWidget(bubble)
        bubble.deleteLater()

    def to_bottom(self):
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()))

    def set_busy(self, busy: bool, status: str = "поруч"):
        self.busy = busy
        self.button.setText("■" if busy else "→")
        self.button.setAccessibleName("Зупинити" if busy else "Надіслати")
        self.status.setText(status)
        if busy:
            self.retry_button.hide()

    def open_beside(self, anchor):
        area = (QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()).availableGeometry()
        x = anchor.left() - self.width()
        if x < area.left():
            x = anchor.right()
        y = min(max(anchor.bottom() - self.height(), area.top()), area.bottom() - self.height())
        self.move(min(max(x, area.left()), area.right() - self.width()), y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event):
        self._drag = None
