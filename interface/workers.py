"""Background work and safe questions. Long tasks run off the screen thread, so the window never freezes."""

import logging
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ultron.core.errors import Cancelled, UltronError
from ultron.core.types import CancelToken
from ultron.desktop_control.pilot import Plan
from ultron.desktop_control.pipeline import ConfirmReply, ConfirmRequest
from ultron.orchestration.assistant import ConsentRequest

log = logging.getLogger(__name__)


class Job(QObject):
    """Runs one function in a thread and reports back on the screen thread."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)
    ended = Signal()
    _alive: set[Job] = set()

    def __init__(self, work: Callable[[Job], Any]) -> None:
        super().__init__()
        self.cancel = CancelToken()
        self._work = work
        self._thread = threading.Thread(target=self._run, daemon=True, name="job")

    def start(self) -> Job:
        Job._alive.add(self)
        self.ended.connect(self._release, Qt.ConnectionType.QueuedConnection)
        self._thread.start()
        return self

    def _run(self) -> None:
        try:
            self.done.emit(self._work(self))
        except Cancelled, InterruptedError:
            self.failed.emit("Stopped, Sir.")
        except UltronError as exc:
            log.info("job stopped: %s", exc.detail or type(exc).__name__)
            self.failed.emit(exc.user_message)
        except Exception:
            log.exception("job failed")
            self.failed.emit(UltronError.default)
        finally:
            self.ended.emit()

    @Slot()
    def _release(self) -> None:
        Job._alive.discard(self)

    @classmethod
    def stop_all(cls) -> None:
        for job in list(cls._alive):
            job.cancel.cancel()


class _Question:
    def __init__(self, kind: str, payload: object) -> None:
        self.kind, self.payload = kind, payload
        self.answer: Any = None
        self.ready = threading.Event()


class Bridge(QObject):
    """Lets a worker thread ask the user something, and wait until the answer or until Stop is pressed."""

    text = Signal()  # new text is waiting in take_text()
    asked = Signal(object)
    step = Signal(int, int, str)

    def __init__(self, cancel: CancelToken) -> None:
        super().__init__()
        self.cancel = cancel
        self._pieces: list[str] = []
        self._lock = threading.Lock()

    def _ask(self, kind: str, payload: object, otherwise: Any) -> Any:
        question = _Question(kind, payload)
        self.asked.emit(question)
        while not question.ready.wait(0.1):
            if self.cancel.cancelled:
                return otherwise
        return question.answer

    def on_text(self, piece: str) -> None:
        """Pieces are collected, so a fast answer cannot flood the window with work."""
        with self._lock:
            first = not self._pieces
            self._pieces.append(piece)
        if first:
            self.text.emit()

    def take_text(self) -> str:
        with self._lock:
            text = "".join(self._pieces)
            self._pieces.clear()
        return text

    def confirm(self, request: ConfirmRequest) -> ConfirmReply:
        answer = self._ask("confirm", request, ConfirmReply(False))
        return answer if isinstance(answer, ConfirmReply) else ConfirmReply(False)

    def consent(self, request: ConsentRequest) -> bool:
        return self._ask("consent", request, False) is True

    def approve_plan(self, plan: Plan) -> bool:
        return self._ask("plan", plan, False) is True

    def on_step(self, number: int, total: int, text: str) -> None:
        self.step.emit(number, total, text)
