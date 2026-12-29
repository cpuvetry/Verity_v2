import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from verity.character import faces
from verity.storage import settings
from verity.ui.orb import LABELS, Orb, start_position

app = QApplication.instance() or QApplication([])


def test_frames():
    assert faces.frame("happy") == "Verity"
    assert faces.frame("happy", mouth_open=True) == "VerityOpen"
    assert faces.frame("happy", blinking=True) == faces.BLINK
    assert faces.frame("sad", blinking=True) == "VeritySad1"
    assert faces.frame("flat", mouth_open=True) == "VerityNeutral"
    assert set(LABELS) == set(faces.EMOTIONS)


def test_position_stays_on_a_screen():
    screens = [QRect(0, 0, 1920, 1080), QRect(-1280, 0, 1280, 1024)]
    assert start_position({"x": -900, "y": 100}, screens) == QPoint(-900, 100)
    for bad in ({"x": 5000, "y": 100}, {"x": "1", "y": 2}, {}):
        assert screens[0].contains(start_position(bad, screens))


def test_broken_settings_are_ignored(tmp_path):
    path = tmp_path / "settings.json"
    for junk in ("{", "[1]", ""):
        path.write_text(junk)
        assert settings.load(path) == {}


def test_drag_saves_position_and_click_opens_chat(tmp_path):
    path = tmp_path / "settings.json"
    orb = Orb(path)
    orb.show()
    center = QPoint(80, 80)
    clicks = []
    orb.clicked.connect(lambda: clicks.append(1))
    QTest.mouseClick(orb, Qt.MouseButton.LeftButton, pos=center)
    assert clicks and not path.exists()
    start = orb.pos()
    QTest.mousePress(orb, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(orb, center + QPoint(-60, -40))
    assert orb._dragging and orb.current_frame() == "VerityHurt"
    QTest.mouseRelease(orb, Qt.MouseButton.LeftButton, pos=center)
    assert orb.pos() != start
    assert settings.load(path)["x"] == orb.x()
    assert Orb(path).pos() == orb.pos()
    orb.close()
