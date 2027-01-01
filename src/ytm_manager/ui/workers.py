"""Thread-safe background task runner for PySide6.

Prevents the classic PySide6/Qt6 crash where `QRunnable.setAutoDelete(True)` destroys a
main-thread `QObject` (`WorkerSignals`) from a worker thread. Every worker uses
`setAutoDelete(False)` and is released strictly on the Qt main thread via `QueuedConnection`.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot

logger = logging.getLogger(__name__)


class WorkerSignals(QObject):
    """Signals emitted by FunctionWorker; always owned and deleted on the main thread."""

    progress = Signal(int, int, str)
    finished = Signal(object)
    error = Signal(str)
    session_expired = Signal(str)
    completed = Signal(object)  # Emits the FunctionWorker instance for main-thread cleanup


class FunctionWorker(QRunnable):
    """QRunnable executing a blocking callable on Qt's thread pool safely."""

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        pass_progress: bool = False,
        parent: QObject | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        # Critical: never let C++ QThreadPool destroy Python wrappers on a worker thread
        self.setAutoDelete(False)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._pass_progress = pass_progress
        self.signals = WorkerSignals(parent)

    def run(self) -> None:
        try:
            if self._pass_progress:
                self._kwargs["progress_cb"] = self._emit_progress
            result = self._fn(*self._args, **self._kwargs)
            self._safe_emit(self.signals.finished, result)
        except Exception as exc:
            logger.exception("Background worker error")
            from ytm_manager.domain.exceptions import SessionExpiredError

            if isinstance(exc, SessionExpiredError):
                self._safe_emit(self.signals.session_expired, str(exc))
            else:
                self._safe_emit(self.signals.error, str(exc))
        finally:
            self._safe_emit(self.signals.completed, self)

    def _emit_progress(self, current: int, total: int, message: str) -> None:
        self._safe_emit(self.signals.progress, current, total, message)

    @staticmethod
    def _safe_emit(signal: Any, *args: Any) -> None:
        with contextlib.suppress(RuntimeError):
            # Parent window may already be destroyed when the background task finishes
            signal.emit(*args)


class BackgroundTaskManager(QObject):
    """Owns active FunctionWorkers on the main thread and cleans them up safely after completion."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        self._active: set[FunctionWorker] = set()

    def submit(
        self,
        fn: Callable[..., Any],
        *,
        on_finished: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_session_expired: Callable[[str], None] | None = None,
        on_progress: Callable[[int, int, str], None] | None = None,
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
        pass_progress: bool = False,
    ) -> FunctionWorker:
        """Schedule `fn` on QThreadPool with guaranteed main-thread signal delivery & cleanup."""
        worker = FunctionWorker(
            fn,
            *args,
            pass_progress=pass_progress,
            parent=self,
            **(kwargs or {}),
        )
        self._active.add(worker)

        queued = Qt.ConnectionType.QueuedConnection
        if on_progress is not None:
            worker.signals.progress.connect(on_progress, queued)
        if on_finished is not None:
            worker.signals.finished.connect(on_finished, queued)
        if on_error is not None:
            worker.signals.error.connect(on_error, queued)
        if on_session_expired is not None:
            worker.signals.session_expired.connect(on_session_expired, queued)
        elif on_error is not None:
            worker.signals.session_expired.connect(on_error, queued)
        worker.signals.completed.connect(self._cleanup_worker, queued)

        self._pool.start(worker)
        return worker

    @Slot(object)
    def _cleanup_worker(self, worker: FunctionWorker) -> None:
        self._active.discard(worker)
        worker.signals.deleteLater()
