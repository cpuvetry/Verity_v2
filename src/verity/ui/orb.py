"""The floating character."""
import math
import random
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from verity.character import faces
from verity.character.state import MODE_LABELS, State
from verity.storage.settings import Store

SPRITES = Path(__file__).resolve().parent.parent / "resources" / "emoji"
BALL = 120
WIDTH, HEIGHT = 160, 170
MARGIN = 40
TICK_MS = 33
GAZE_PX = 2
LABELS = {
    "happy": "Щаслива", "neutral": "Спокійна", "flat": "Байдужа", "grin": "Усмішка-оскал",
    "creepy": "Моторошна", "creepier": "Жахлива", "sad": "Сумна", "displeased": "Невдоволена",
    "stare": "Витріщається", "surprised": "Здивована", "anxious": "Тривожна", "hurt": "Боляче", "sleepy": "Спить", "void": "Порожнеча",
}


def start_position(saved: dict, screens: list[QRect]) -> QPoint:
    """Saved spot if it is still on some screen, else the bottom right of the first (primary) one."""
    x, y = saved.get("x"), saved.get("y")
    if isinstance(x, int) and isinstance(y, int):
        center = QPoint(x + WIDTH // 2, y + HEIGHT // 2)
        if any(s.contains(center) for s in screens):
            return QPoint(x, y)
    primary = screens[0]
    return QPoint(primary.right() - WIDTH - MARGIN, primary.bottom() - HEIGHT - MARGIN)


class Orb(QWidget):
    clicked = Signal()
    frame_changed = Signal(QPixmap)
    initiative_toggled = Signal(bool)
    speak_now = Signal()

    def __init__(self, store: Store, character: State):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Verity")
        self.setFixedSize(WIDTH, HEIGHT)
        self.sprites = {name: QPixmap(str(SPRITES / f"{name}.webp")) for name in faces.ALL_FRAMES}
        missing = [name for name, pix in self.sprites.items() if pix.isNull()]
        if missing:
            raise FileNotFoundError(f"Sprites missing in {SPRITES}: {missing}")
        self._scaled: dict[tuple[str, float], QPixmap] = {}

        self.store, self.character = store, character
        screens = sorted(QGuiApplication.screens(), key=lambda s: s != QGuiApplication.primaryScreen())
        self.move(start_position(store.data, [s.availableGeometry() for s in screens]))

        self.emotion = "happy"
        self.mouth_open = False
        self.blinking = False
        self._shown = ""
        self._phase = 0.0
        self._gaze = QPointF()
        self._press: QPoint | None = None
        self._dragging = False

        self.ticker = QTimer(self)
        self.ticker.timeout.connect(self._tick)
        self.blink_timer = QTimer(self)
        self.blink_timer.setSingleShot(True)
        self.blink_timer.timeout.connect(self._blink)

    def showEvent(self, event):
        self.ticker.start(TICK_MS)
        self.blink_timer.start(random.randint(3000, 7500))

    def hideEvent(self, event):
        self.ticker.stop()
        self.blink_timer.stop()

    def set_mouth(self, opened: bool):
        self.mouth_open = opened
        self.refresh()

    def refresh(self):
        name = self.current_frame()
        if name != self._shown:
            self._shown = name
            self.frame_changed.emit(self.sprites[name])
            self.update()

    def current_frame(self) -> str:
        if self._dragging:
            return faces.frame("hurt")
        return faces.frame(self.emotion, self.mouth_open, self.blinking)

    def set_emotion(self, name: str):
        self.emotion = name
        self.refresh()

    def _blink(self):
        self.blinking = True
        self.refresh()
        QTimer.singleShot(110, self._open_eyes)
        self.blink_timer.start(random.randint(3000, 7500))

    def _open_eyes(self):
        self.blinking = False
        self.refresh()

    def _tick(self):
        self._phase += 0.045
        delta = QPointF(QCursor.pos() - self.geometry().center())
        distance = math.hypot(delta.x(), delta.y())
        target = delta * (GAZE_PX / max(distance, 350.0))
        self._gaze += (target - self._gaze) * 0.12
        self.refresh()
        self.update()

    def _sprite(self, name: str) -> QPixmap:
        # Cached per scale factor, so the face stays sharp on a monitor with different scaling.
        ratio = self.devicePixelRatioF()
        key = (name, ratio)
        if key not in self._scaled:
            side = round(BALL * ratio)
            pix = self.sprites[name].scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(ratio)
            self._scaled[key] = pix
        return self._scaled[key]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 55))
        width = BALL * 0.34 * (1.0 - 0.10 * math.sin(self._phase))
        painter.drawEllipse(QPointF(WIDTH / 2, BALL + 30), width, 6.0)
        corner = QPointF((WIDTH - BALL) / 2, 14 + 5.0 * math.sin(self._phase))
        painter.drawPixmap(corner + self._gaze, self._sprite(self.current_frame()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._press is None:
            return
        target = event.globalPosition().toPoint() - self._press
        if not self._dragging and (target - self.pos()).manhattanLength() < QApplication.startDragDistance():
            return
        self._dragging = True
        self.refresh()
        self.move(target)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragging:
            self._dragging = False
            self.refresh()
            self.store.set(x=self.x(), y=self.y())
        else:
            self.clicked.emit()

    def build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Чат", self.clicked.emit)
        modes = menu.addMenu("Режим")
        for mode, label in MODE_LABELS.items():
            action = modes.addAction(label, lambda m=mode: self.set_mode(m))
            action.setCheckable(True)
            action.setChecked(mode == self.character.mode)
        # shortcut: stage is picked by hand and not saved, until memory and counting arrive (stage C).
        stages = menu.addMenu("Стадія (тимчасово)")
        for stage in range(5):
            action = stages.addAction(str(stage), lambda s=stage: setattr(self.character, "chosen_stage", s))
            action.setCheckable(True)
            action.setChecked(stage == self.character.chosen_stage)
        speaks = menu.addAction("Пише першим")
        speaks.setCheckable(True)
        speaks.setChecked(self.store.get("initiative") is True)
        speaks.toggled.connect(self.set_initiative)
        # shortcut: a test button, so nobody waits hours to check it; goes away with the settings window.
        menu.addAction("Напиши зараз (тест)", self.speak_now.emit)
        emotions = menu.addMenu("Обличчя")
        for name, label in LABELS.items():
            emotions.addAction(label, lambda n=name: self.set_emotion(n))
        menu.addAction("Сховати", self.hide)
        menu.addAction("Вийти", QApplication.quit)
        return menu

    def set_mode(self, mode: str):
        self.character.set_mode(mode)
        self.set_emotion(self.character.face_after_switch(self.emotion))

    def set_initiative(self, on: bool):
        self.store.set(initiative=on)
        self.initiative_toggled.emit(on)

    def contextMenuEvent(self, event):
        menu = self.build_menu()
        menu.exec(event.globalPos())
        menu.deleteLater()
