"""A line Verity says beside the ball while the chat is closed. It never takes focus and makes no sound."""
from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel

SHOWN_MS = 30_000


class Note(QLabel):
    clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setTextFormat(Qt.TextFormat.PlainText)  # the text comes from the AI
        self.setWordWrap(True)
        self.setStyleSheet("background:#F2CC05; color:#141414; border:2px solid #141414; padding:8px 10px;"
                           "font-size:13px;")
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)

    def say(self, text: str, anchor: QRect):
        self.setText(text)
        self.setFixedWidth(min(280, self.fontMetrics().horizontalAdvance(text) + 30))
        self.setFixedHeight(self.heightForWidth(self.width()))
        area = (QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()).availableGeometry()
        x = anchor.left() - self.width()
        if x < area.left():
            x = anchor.right()
        self.move(x, min(max(anchor.top(), area.top()), area.bottom() - self.height()))
        self.show()
        self.hide_timer.start(SHOWN_MS)

    def mousePressEvent(self, event):
        self.hide()
        self.clicked.emit()
