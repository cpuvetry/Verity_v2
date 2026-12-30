import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from verity.app.conversation import Conversation
from verity.character.state import State
from verity.storage.paths import log_dir, settings_file, state_file
from verity.storage.settings import Store
from verity.ui.chat import ChatWindow
from verity.ui.orb import Orb

ICON = Path(__file__).resolve().parent.parent / "icon.ico"
log = logging.getLogger("verity")


def setup_logging() -> None:
    folder = log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "verity.log", maxBytes=500_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # A windowed .exe has no console, so without this hook errors vanish.
    sys.excepthook = lambda *exc: log.critical("Unhandled error", exc_info=exc)


def show_window(window) -> None:
    window.showNormal()
    window.raise_()
    window.activateWindow()


def ask_running_instance_to_show(name: str) -> bool:
    if sys.platform == "win32":
        import ctypes

        # Windows lets another process take focus only if the foreground one (us) allows it.
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    socket = QLocalSocket()
    socket.connectToServer(name)
    return socket.waitForConnected(2000)


def listen_for_second_launch(name: str, window) -> QLocalServer:
    QLocalServer.removeServer(name)
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def on_connect():
        server.nextPendingConnection().close()
        show_window(window)

    server.newConnection.connect(on_connect)
    if not server.listen(name):
        log.error("Cannot listen for a second launch: %s", server.errorString())
    return server


def main(argv: list[str]) -> int:
    smoke = "--smoke" in argv
    setup_logging()
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)

    # The smoke run skips the single-instance guard so a running Verity cannot make it pass falsely.
    if not smoke:
        user = Path.home().name
        name = f"verity-v3-{user}"
        lock = QLockFile(QDir.temp().filePath(f"{name}.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100):
            if ask_running_instance_to_show(name):
                return 0
            log.error("Verity is already running but does not answer")
            return 1

    icon = QIcon(str(ICON))
    if icon.isNull():
        log.error("Icon not found: %s", ICON)
        return 1
    app.setWindowIcon(icon)

    try:
        store = Store(settings_file())
        window = Orb(store, State(store, Store(state_file())))
    except FileNotFoundError:
        log.exception("Sprites are missing")
        return 1

    chat = ChatWindow()
    conversation = Conversation(chat, window)

    if not smoke:
        server = listen_for_second_launch(name, window)  # noqa: F841 (kept alive by the window)

    tray = QSystemTrayIcon(icon, app)
    menu = QMenu()
    menu.addAction("Чат", conversation.toggle_chat)
    menu.addAction("Показати", lambda: show_window(window))
    menu.addAction("Сховати", window.hide)
    menu.addAction("Вийти", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: show_window(window) if reason == QSystemTrayIcon.ActivationReason.Trigger else None
    )
    tray.show()

    window.show()
    log.info("Verity started")
    if smoke:
        QTimer.singleShot(0, app.quit)
    code = app.exec()
    tray.hide()
    log.info("Verity stopped")
    return code
