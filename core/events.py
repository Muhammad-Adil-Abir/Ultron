"""A small thread-safe event bus. Parts announce facts; the interface listens."""

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StateChanged:
    """Reactor state: ready, listening, thinking, speaking, acting, approval, offline."""

    state: str
    text: str


@dataclass(frozen=True)
class Notice:
    """A short message for the user."""

    text: str
    level: str = "info"  # info | success | warning | error


@dataclass(frozen=True)
class VaultChanged:
    unlocked: bool


@dataclass(frozen=True)
class EngineChanged:
    text: str


@dataclass(frozen=True)
class VoiceChanged:
    active: bool
    text: str = ""


@dataclass(frozen=True)
class VoiceModeChanged:
    """Voice Mode: off, starting, idle (waiting for the phrase), active, typing, muted, paused or testing."""

    state: str
    text: str = ""
    microphone: bool = False  # whether any part of ULTRON has the microphone open


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: dict[type, list[Callable[[Any], None]]] = defaultdict(list)

    def subscribe[T](self, kind: type[T], listener: Callable[[T], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners[kind].append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners[kind]:
                    self._listeners[kind].remove(listener)

        return unsubscribe

    def publish(self, event: object) -> None:
        with self._lock:
            listeners = list(self._listeners[type(event)])
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                log.exception("listener failed for %s", type(event).__name__)
