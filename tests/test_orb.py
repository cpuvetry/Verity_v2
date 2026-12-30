import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from verity.character import faces
from verity.character.state import State
from verity.storage import settings
from verity.ui.orb import LABELS, Orb, start_position

app = QApplication.instance() or QApplication([])


def make_orb(folder):
    store = settings.Store(folder / "settings.json")
    return Orb(store, State(store, settings.Store(folder / "state.json")))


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
        assert path.with_suffix(".corrupt").read_text() == junk


def test_drag_saves_position_and_click_opens_chat(tmp_path):
    path = tmp_path / "settings.json"
    orb = make_orb(tmp_path)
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
    assert make_orb(tmp_path).pos() == orb.pos()
    orb.close()


def test_drag_does_not_erase_the_mode(tmp_path):
    orb = make_orb(tmp_path)
    orb.show()
    orb.set_mode("creepy")
    QTest.mousePress(orb, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
    QTest.mouseMove(orb, QPoint(20, 40))
    QTest.mouseRelease(orb, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
    saved = make_orb(tmp_path)
    assert saved.character.mode == "creepy" and saved.store.get("x") == orb.x()
    orb.close()
