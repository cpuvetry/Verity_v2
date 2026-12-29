"""Міст між робочим потоком агента і потоком інтерфейсу Qt (діалоги підтвердження, Qt-інструменти)."""
import threading
from PySide6.QtCore import QObject, Signal


class _Job:
    def __init__(self, fn):
        self.fn, self.event = fn, threading.Event()
        self.result, self.error = None, None


class GuiBridge(QObject):
    """Створюється в потоці інтерфейсу. invoke() можна викликати з будь-якого потоку: виконає fn в потоці GUI й дочекається."""
    _call = Signal(object)

    def __init__(self):
        super().__init__()
        self._call.connect(self._run)
        self._gui_thread = threading.current_thread()

    def _run(self, job):
        try:
            job.result = job.fn()
        except BaseException as e:      # noqa: BLE001: повертаємо помилку у потік-викликач
            job.error = e
        finally:
            job.event.set()

    def invoke(self, fn, timeout=600.0):
        if threading.current_thread() is self._gui_thread:
            return fn()
        job = _Job(fn)
        self._call.emit(job)
        if not job.event.wait(timeout):
            raise TimeoutError("інтерфейс не відповів")
        if job.error:
            raise job.error
        return job.result
