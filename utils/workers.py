"""Background workers so long operations do not freeze the UI."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Slot


class Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc))


class JobRunner(QObject):
    """Owns a QThread for one background job. Results are delivered on the GUI thread."""

    succeeded = Signal(object)
    errored = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: Worker | None = None
        self._on_done: Callable[[Any], None] | None = None
        self._on_error: Callable[[str], None] | None = None
        self.succeeded.connect(self._handle_done)
        self.errored.connect(self._handle_error)

    def start(self, fn: Callable[[], Any], on_done: Callable[[Any], None], on_error: Callable[[str], None]) -> None:
        self.cancel()
        self._on_done = on_done
        self._on_error = on_error
        thread = QThread(self)
        worker = Worker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self.succeeded)
        worker.failed.connect(self.errored)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear)
        self._thread = thread
        self._worker = worker
        thread.start()

    def _handle_done(self, result: object) -> None:
        callback = self._on_done
        self._on_done = None
        if callback:
            callback(result)

    def _handle_error(self, message: str) -> None:
        callback = self._on_error
        self._on_error = None
        if callback:
            callback(message)

    def _clear(self) -> None:
        self._thread = None
        self._worker = None

    def cancel(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(200)
        self._clear()

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.isRunning()
