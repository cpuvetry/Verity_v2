"""Запуск: трей, вступ, згода, головний цикл."""
import sys
import time
import traceback
from .chat_ui import VerityChatWindow
from .config import DATA_DIR, EMOJI_DIR, FONT_UI
from .lines import BOOT_FIRST, BOOT_LINES
from .orb import VerityOrb


from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QMessageBox
from PySide6.QtCore import QTimer, QLockFile, QDir
from PySide6.QtGui import QColor, QAction, QFont, QPixmap, QIcon


# ============================================================
#  Старт
# ============================================================
def build_tray(app, ball):
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    pix = ball.sprites.get("happy")
    if pix is None or pix.isNull():
        pix = QPixmap(32, 32)
        pix.fill(QColor("#F2CC05"))
    tray = QSystemTrayIcon(QIcon(pix), app)
    tray.setToolTip("Веріті")
    ball.tray = tray
    void = ball.sprites.get("void")
    ball.tray_icons = (QIcon(pix), QIcon(void) if void is not None and not void.isNull() else QIcon(pix))

    menu = QMenu()
    a_show = QAction("Показати / сховати Веріті")
    a_show.triggered.connect(ball.toggle_visible)
    a_chat = QAction("Чат")
    a_chat.triggered.connect(ball._toggle_chat)
    a_quit = QAction("Вийти")
    a_quit.triggered.connect(ball.quit_app)
    menu.addAction(a_show)
    menu.addAction(a_chat)
    a_stop = QAction("ЗУПИНИТИ ВСЕ")
    a_stop.triggered.connect(ball.panic)
    menu.addAction(a_stop)
    menu.addSeparator()
    menu.addAction(a_quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: ball.toggle_visible()
        if reason == QSystemTrayIcon.ActivationReason.Trigger else None
    )
    tray.show()
    tray._menu = menu
    return tray


def cleanup_old_notes():
    d = DATA_DIR / "notes"
    try:
        for f in d.glob("*.txt"):
            if time.time() - f.stat().st_mtime > 86400:
                f.unlink()
    except Exception:
        pass


def show_intro_if_needed(ball):
    if ball.settings.get("intro_shown"):
        return
    box = QMessageBox()
    box.setWindowTitle("Веріті")
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setText("<b>Привіт! Я Веріті.</b>")
    box.setInformativeText(
        "Я голосовий помічник із характером. Звертайся: «Гей, Веріті, …» (мікрофон вмикається правим кліком по мені "
        "або в ⚙ Налаштуваннях). Я відкриваю програми й сайти, шукаю в інтернеті, керую звуком, працюю з файлами "
        "та виконую команди, а небезпечні дії завжди перепитую.\n\n"
        "Для вільної розмови потрібен ШІ (за бажанням): правий клік по мені → «ШІ»."
    )
    box.exec()
    ball.settings["intro_shown"] = True
    ball._save_settings()


def ask_consent_if_needed(ball):
    if ball.settings.get("consent_asked"):
        return
    box = QMessageBox()
    box.setWindowTitle("Веріті: дозвіл")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText("<b>Дозволити Веріті керувати комп'ютером?</b>")
    box.setInformativeText(
        "Він відкриватиме програми, сайти й папки, керуватиме звуком і яскравістю, робитиме знімки екрана, "
        "працюватиме з файлами у твоїй папці користувача (переміщення, Кошик, блокування, команди PowerShell і код "
        "лише після твого підтвердження, голосом або кнопкою). Вміст файлів, які він читає, надсилається в сервіс ШІ "
        "разом із розмовою.\n\n"
        "Він НЕ чіпає системні файли Windows, не вимикає комп'ютер і нічого не встановлює.\n\n"
        "Зупинити все: Ctrl+Alt+Shift+V, значок у треї або кнопка «Зупинити все» в налаштуваннях. Усі дії записуються в ~/.verity/actions.log."
    )
    allow = box.addButton("Дозволити", QMessageBox.ButtonRole.AcceptRole)
    chat_only = box.addButton("Тільки спілкування", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(chat_only)
    box.exec()
    ball.control_enabled = box.clickedButton() is allow
    ball.settings["consent_asked"] = True
    ball._save_settings()


def boot_line(ball):
    if ball.messages == 0 and ball.life_minutes < 1:
        text, emo = BOOT_FIRST
    else:
        text, emo = BOOT_LINES[ball.stage]
    ball.speak(text, emo, log=False)


def start_sequence(ball):
    QTimer.singleShot(900, lambda: boot_line(ball))


def install_crash_log():
    """У .exe без консолі помилки зникали безслідно: тепер вони пишуться в ~/.verity/crash.log."""
    log = DATA_DIR / "crash.log"

    def hook(etype, value, tb):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if log.exists() and log.stat().st_size > 200_000:
                log.write_text("", encoding="utf-8")
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
                f.write("".join(traceback.format_exception(etype, value, tb)))
        except Exception:
            pass
    sys.excepthook = hook


def main():
    install_crash_log()
    app = QApplication(sys.argv)
    app.setFont(QFont(FONT_UI, 10))
    app.setQuitOnLastWindowClosed(False)
    _single = QLockFile(QDir.tempPath() + "/verity_single_instance.lock")
    if not _single.tryLock(300):
        sys.exit(0)   # Веріті вже запущений
    _icon_path = EMOJI_DIR / "Verity.webp"
    if _icon_path.exists():
        app.setWindowIcon(QIcon(str(_icon_path)))

    chat_win = VerityChatWindow(None)
    ball = VerityOrb(chat_win)
    chat_win.parent_ball = ball
    chat_win.set_topmost(ball.topmost)
    app.aboutToQuit.connect(ball._save_settings)
    app.aboutToQuit.connect(ball.runner.undo_all)

    ball.show()
    ball._tray = build_tray(app, ball)   # тримаємо посилання, інакше значок зникне
    cleanup_old_notes()
    from .wizard_ui import run_wizard_if_needed
    run_wizard_if_needed(ball)
    start_sequence(ball)

    sys.exit(app.exec())

