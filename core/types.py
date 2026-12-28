"""Shared vocabulary: modes, privacy levels, messages and the engine contract."""

import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any, Protocol

from ultron.core.errors import Cancelled


class Mode(StrEnum):
    LOCAL = "local"
    CLOUD = "cloud"
    AUTO = "auto"


class Privacy(IntEnum):
    """Set from where data came from, never guessed by an AI. Higher is more private."""

    GENERAL = 0
    PERSONAL = 1
    PRIVATE = 2
    SECRET = 3

    @property
    def label(self) -> str:
        return ("General", "Personal", "Private", "Secret")[self.value]


class EngineKind(StrEnum):
    LOCAL = "local"
    CLOUD = "cloud"
    DEVICE = "device"  # answered by a rule or an action on this PC, with no AI

    @property
    def label(self) -> str:
        return {"local": "local AI", "cloud": "cloud AI", "device": "on this PC"}[self.value]


@dataclass(frozen=True)
class ImagePart:
    mime: str
    data: bytes
    name: str = "image"
    width: int = 0
    height: int = 0


@dataclass(frozen=True)
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str
    privacy: Privacy = Privacy.GENERAL
    images: tuple[ImagePart, ...] = ()


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class EngineResult:
    text: str
    engine: EngineKind
    model: str
    usage: Usage = field(default_factory=Usage)
    timings: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class GenerateOptions:
    max_tokens: int = 1024
    temperature: float = 0.6
    json_schema: dict[str, Any] | None = None


class CancelToken:
    """Shared between the screen and a worker so that Stop always works."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled()

    def wait(self, seconds: float) -> bool:
        return self._event.wait(seconds)


class Engine(Protocol):
    kind: EngineKind

    @property
    def model_name(self) -> str: ...

    def ready(self) -> bool: ...

    def supports_images(self) -> bool: ...

    def stream(self, messages: list[Message], options: GenerateOptions, cancel: CancelToken) -> Iterator[str | EngineResult]:
        """Yield text pieces, then exactly one EngineResult."""
        ...
