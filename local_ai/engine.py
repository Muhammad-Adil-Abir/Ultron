"""Local chat engine: loads on first use, streams answers and unloads after a quiet period."""

import base64
import json
import logging
import threading
import time
from collections.abc import Iterator
from typing import Any

import httpx

from ultron.core.config import SettingsStore
from ultron.core.errors import EngineError, EngineUnavailable, UltronError
from ultron.core.events import EngineChanged, EventBus
from ultron.core.paths import AppPaths
from ultron.core.types import CancelToken, EngineKind, EngineResult, GenerateOptions, Message, Usage
from ultron.local_ai.models import ModelLibrary, ModelRecord
from ultron.local_ai.server import LlamaServer, ServerOptions

log = logging.getLogger(__name__)


STUCK = "*I stopped here, Sir, because the model began to repeat itself.*"


class ThinkFilter:
    """Removes <think> blocks from a stream, even when a tag is split between two pieces."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self.buffer = ""
        self.inside = False
        self.started = False

    def feed(self, piece: str) -> str:
        self.buffer += piece
        out = ""
        while self.buffer:
            tag = self.CLOSE if self.inside else self.OPEN
            found = self.buffer.find(tag)
            if found >= 0:
                if not self.inside:
                    out += self.buffer[:found]
                self.buffer = self.buffer[found + len(tag) :]
                self.inside = not self.inside
                continue
            hold = next((n for n in range(min(len(tag) - 1, len(self.buffer)), 0, -1) if tag.startswith(self.buffer[-n:])), 0)
            ready, self.buffer = self.buffer[: len(self.buffer) - hold], self.buffer[len(self.buffer) - hold :]
            if not self.inside:
                out += ready
            break
        if not self.started:
            out = out.lstrip()
            self.started = bool(out)
        return out

    def finish(self) -> str:
        rest, self.buffer = ("" if self.inside else self.buffer), ""
        return rest


def loop_length(text: str) -> int:
    """Length of a passage that the end of the text repeats four times in a row, or 0. Small models sometimes get stuck like this."""
    for size in range(8, min(400, len(text) // 4) + 1):
        tail = text[-size:]
        if text.endswith(tail * 4) and len(set(tail)) > 5:
            return size
    return 0


def to_openai(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        if not message.images:
            out.append({"role": message.role, "content": message.content})
            continue
        parts: list[dict[str, Any]] = [{"type": "text", "text": message.content}]
        for image in message.images:
            data = base64.b64encode(image.data).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": f"data:{image.mime};base64,{data}"}})
        out.append({"role": message.role, "content": parts})
    return out


class LocalEngine:
    kind = EngineKind.LOCAL

    def __init__(self, paths: AppPaths, settings: SettingsStore, library: ModelLibrary, bus: EventBus) -> None:
        self.settings = settings
        self.library = library
        self.bus = bus
        self.server = LlamaServer(paths.engine)
        self._busy = threading.Lock()
        self._last_use = 0.0
        self._stop_timer = threading.Event()
        self._timer: threading.Thread | None = None

    @property
    def model_name(self) -> str:
        if self.server.model is not None:
            return self.server.model.name
        model = self.library.chat_model()
        return model.name if model else "No local model"

    def ready(self) -> bool:
        return self.server.available and self.library.chat_model() is not None

    def supports_images(self) -> bool:
        return self.server.available and self.library.vision_addon() is not None and self.library.chat_model() is not None

    @property
    def loaded(self) -> bool:
        return self.server.running

    def status(self) -> str:
        if not self.server.available:
            return "Engine missing"
        if self.server.running:
            return "Loaded"
        return "Sleeping" if self.library.chat_model() else "No model"

    def _options(self) -> ServerOptions:
        local = self.settings.current.local
        return ServerOptions(context=local.context_tokens, threads=local.threads, min_free_mb=local.min_free_ram_mb)

    def load(self, cancel: CancelToken, *, need_images: bool = False) -> ModelRecord:
        model = self.library.chat_model(fresh=True)
        if model is None:
            raise EngineUnavailable("No local model is approved yet, Sir. Please add one in Settings, AI models.")
        addon = self.library.vision_addon(fresh=True)
        if need_images and addon is None:
            raise EngineUnavailable("This needs the vision add-on for your local model, Sir.")
        # The add-on costs memory, so it is loaded only for images, or kept if it is already there.
        wanted = addon if need_images or (self.server.running and self.server.addon is not None) else None
        if not self.server.matches(model, wanted, self._options()):
            self.bus.publish(EngineChanged(f"Loading {model.name}, Sir. The first answer takes a little longer."))
            self.server.start(model, wanted, self._options(), cancel)
            self.bus.publish(EngineChanged(f"{model.name} is loaded."))
        self._last_use = time.monotonic()
        self._ensure_timer()
        return model

    def unload(self) -> None:
        if self.server.running:
            self.server.stop()
            self.bus.publish(EngineChanged("The local model was unloaded to free memory."))

    def _ensure_timer(self) -> None:
        if self._timer is None or not self._timer.is_alive():
            self._stop_timer.clear()
            self._timer = threading.Thread(target=self._idle_loop, daemon=True, name="engine-idle")
            self._timer.start()

    def _idle_loop(self) -> None:
        while not self._stop_timer.wait(5):
            minutes = self.settings.current.local.idle_unload_minutes
            if not self.server.running:
                return
            if minutes and time.monotonic() - self._last_use > minutes * 60 and self._busy.acquire(blocking=False):
                try:
                    self.unload()
                finally:
                    self._busy.release()
                return

    def close(self) -> None:
        self._stop_timer.set()
        self.server.stop()

    def stream(self, messages: list[Message], options: GenerateOptions, cancel: CancelToken) -> Iterator[str | EngineResult]:
        while not self._busy.acquire(timeout=0.2):
            cancel.check()
        try:
            model = self.load(cancel, need_images=any(m.images for m in messages))
            yield from self._generate(model, messages, options, cancel)
        finally:
            self._last_use = time.monotonic()
            self._busy.release()

    def _generate(
        self, model: ModelRecord, messages: list[Message], options: GenerateOptions, cancel: CancelToken
    ) -> Iterator[str | EngineResult]:
        body: dict[str, Any] = {
            "messages": to_openai(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_tokens": options.max_tokens,
            "temperature": options.temperature,
            "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if options.json_schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": options.json_schema}}
        usage, timings, parts, think = Usage(), {}, [], ThinkFilter()
        started, first = time.perf_counter(), 0.0
        try:
            with self.server.client.stream("POST", "/v1/chat/completions", json=body) as response:
                if response.status_code != 200:
                    detail = response.read().decode("utf-8", "replace")[:300]
                    if "context" in detail.lower() and response.status_code == 400:
                        raise EngineError(
                            "That is too long for the local model, Sir. Please shorten it or start a new chat.", detail=detail
                        )
                    raise EngineError(detail=f"{response.status_code}: {detail}")
                for line in response.iter_lines():
                    cancel.check()
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    event = json.loads(line[6:])
                    if "error" in event:
                        raise EngineError(detail=str(event["error"])[:300])
                    if event.get("usage"):
                        usage.input_tokens = int(event["usage"].get("prompt_tokens", 0))
                        usage.output_tokens = int(event["usage"].get("completion_tokens", 0))
                    if event.get("timings"):
                        timings = {k: float(v) for k, v in event["timings"].items() if isinstance(v, int | float)}
                    for choice in event.get("choices", []):
                        piece = think.feed(choice.get("delta", {}).get("content") or "")
                        if piece:
                            first = first or time.perf_counter() - started
                            parts.append(piece)
                            yield piece
                    if len(parts) % 16 == 0 and (size := loop_length("".join(parts[-600:]))):
                        parts = ["".join(parts)[: -3 * size].rstrip(), "\n\n" + STUCK]
                        break
        except (httpx.HTTPError, ValueError) as exc:
            if cancel.cancelled:
                cancel.check()
            self.server.stop()
            raise EngineError(detail=f"{type(exc).__name__}: {exc}") from exc
        if (rest := think.finish()) and parts[-1:] != ["\n\n" + STUCK]:
            parts.append(rest)
            yield rest
        timings["first_piece_s"] = first
        yield EngineResult("".join(parts), self.kind, model.name, usage, timings)


class LocalEmbedder:
    """Optional meaning-based search. It runs in its own small engine, only when an embedding model is chosen."""

    def __init__(self, paths: AppPaths, settings: SettingsStore, library: ModelLibrary) -> None:
        self.settings = settings
        self.library = library
        self.server = LlamaServer(paths.engine)

    @property
    def model_id(self) -> str:
        model = self.library.embedding_model()
        return model.sha256[:16] if model else ""

    def embed(self, texts: list[str], cancel: CancelToken) -> list[list[float]]:
        model = self.library.embedding_model(fresh=True)
        if model is None:
            return []
        options = ServerOptions(context=2048, embeddings=True, min_free_mb=self.settings.current.local.min_free_ram_mb)
        self.server.start(model, None, options, cancel)
        vectors: list[list[float]] = []
        try:
            for index in range(0, len(texts), 16):
                cancel.check()
                reply = self.server.client.post("/v1/embeddings", json={"input": texts[index : index + 16]})
                reply.raise_for_status()
                vectors += [item["embedding"] for item in sorted(reply.json()["data"], key=lambda d: d["index"])]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise UltronError("I could not index that text by meaning, Sir. Word search still works.", detail=str(exc)) from exc
        return vectors

    def close(self) -> None:
        self.server.stop()
