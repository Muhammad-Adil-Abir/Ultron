"""ULTRON's side of the network gate: starts it, talks to it, and enforces the privacy and cost rules."""

import base64
import json
import logging
import queue
import subprocess
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from ultron.cloud_ai.providers import (
    DOWNLOAD_HOSTS,
    HOSTS,
    PROVIDERS,
    Provider,
    cost,
    estimate_tokens,
)
from ultron.core import netguard
from ultron.core.child import python_role, spawn, stop
from ultron.core.config import SettingsStore
from ultron.core.errors import CloudError, CostCapReached, EngineUnavailable, VaultLocked
from ultron.core.types import (
    CancelToken,
    EngineKind,
    EngineResult,
    GenerateOptions,
    Message,
    Mode,
    Privacy,
    Usage,
)
from ultron.data.stores import Ledger

log = logging.getLogger(__name__)
IMAGE_TOKENS = 2100

MESSAGES = {
    "key": "{name} did not accept your key, Sir. Please check it in Settings, Cloud.",
    "model": "{name} does not offer that model any more, Sir. Please choose another in Settings, Cloud.",
    "limit": "You have reached {name}'s usage limit, Sir. Please wait a little or use the local AI.",
    "billing": "{name} says your account needs credit, Sir.",
    "too_long": "That is too long for {name}, Sir. Please shorten it or start a new chat.",
    "timeout": "{name} did not answer in time, Sir.",
    "offline": "I could not reach {name}, Sir. Please check the internet connection.",
    "server": "{name} has a problem at the moment, Sir.",
    "cut": "The answer from {name} ended too early, Sir.",
    "broken": "{name} sent an answer I could not read, Sir.",
    "blocked": "I blocked a connection to an address that is not on my list, Sir.",
    "request": "{name} did not accept that request, Sir.",
}


class GateProcess:
    """One running gate. Requests may overlap; each gets its own queue of events."""

    def __init__(self, hosts: tuple[str, ...], *, test_loopback: bool = False) -> None:
        self.hosts = hosts
        self.test_loopback = test_loopback
        self._process: Any = None
        self._queues: dict[str, queue.Queue[dict[str, Any]]] = {}
        self._lock = threading.RLock()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def pid(self) -> int | None:
        return self._process.pid if self.running else None

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            process = spawn(python_role("ultron.cloud_ai.gate"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            hello = {"hosts": list(self.hosts), "test_loopback": self.test_loopback}
            process.stdin.write(json.dumps(hello).encode() + b"\n")
            process.stdin.flush()
            line = process.stdout.readline()
            if b"ready" not in line:
                stop(process)
                raise CloudError(detail="the network gate did not start")
            self._process = process
            threading.Thread(target=self._read, args=(process,), daemon=True, name="gate-reader").start()

    def _read(self, process: Any) -> None:
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if target := self._queues.get(event.get("id", "")):
                target.put(event)
        for waiting in list(self._queues.values()):
            waiting.put({"type": "error", "kind": "gone", "detail": "gate closed"})

    def request(self, body: dict[str, Any], cancel: CancelToken) -> Iterator[dict[str, Any]]:
        self.start()
        name = uuid.uuid4().hex
        events: queue.Queue[dict[str, Any]] = queue.Queue()
        self._queues[name] = events
        try:
            self._send({"id": name, **body})
            while True:
                try:
                    event = events.get(timeout=0.1)
                except queue.Empty:
                    if cancel.cancelled:
                        self._send({"op": "cancel", "target": name})
                        cancel.check()
                    continue
                cancel.check()
                yield event
                if event["type"] in ("done", "error"):
                    return
        finally:
            if cancel.cancelled and self.running:
                self._send({"op": "cancel", "target": name})
            self._queues.pop(name, None)

    def _send(self, body: dict[str, Any]) -> None:
        with self._lock:
            if not self.running:
                raise CloudError(detail="gate closed", kind="gone")
            try:
                self._process.stdin.write(json.dumps(body).encode("utf-8") + b"\n")
                self._process.stdin.flush()
            except OSError as exc:
                raise CloudError(detail="gate closed", kind="gone") from exc

    def stop(self) -> None:
        with self._lock:
            process, self._process = self._process, None
        if process is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
            stop(process, grace=1.0)


class CloudService:
    """Everything that leaves the PC passes through `_ask`, which checks mode, key, cost and privacy first."""

    def __init__(self, settings: SettingsStore, secret: Callable[[str], str | None], ledger: Callable[[], Ledger]) -> None:
        self.settings = settings
        self._secret = secret
        self._ledger = ledger
        self._gate: GateProcess | None = None
        self._lock = threading.RLock()
        settings.on_change(lambda s: self.stop() if s.mode is Mode.LOCAL else None)

    # State ---------------------------------------------------------------------------------------
    @property
    def gate_running(self) -> bool:
        return self._gate is not None and self._gate.running

    @property
    def gate_pid(self) -> int | None:
        return self._gate.pid if self._gate else None

    def stop(self) -> None:
        with self._lock:
            if self._gate is not None:
                self._gate.stop()
                self._gate = None

    def key(self, provider: str) -> str | None:
        try:
            return self._secret(f"cloud:{provider}")
        except VaultLocked:
            return None

    def on_free_plan(self, provider: str) -> bool:
        try:
            value = self._secret(f"plan:{provider}")
        except VaultLocked:
            value = None
        return PROVIDERS[provider].free_plan if value is None else value == "free"

    def configured(self) -> list[str]:
        return [p for p in PROVIDERS if self.key(p)]

    def ready(self, provider: str | None = None) -> bool:
        if self.settings.current.mode is Mode.LOCAL:
            return False
        return bool(self.key(provider or self.settings.current.cloud.provider))

    def model_for(self, provider: str, purpose: str = "chat") -> str:
        spec = PROVIDERS[provider]
        chosen = self.settings.current.cloud.models.get(f"{provider}:{purpose}", "")
        return chosen or {"chat": spec.chat_model, "vision": spec.vision_model, "stt": spec.stt_model, "tts": spec.tts_model}[purpose]

    # Rules ---------------------------------------------------------------------------------------
    def check_cost(self, provider: str, estimate: float) -> None:
        """A cap of zero means free plans only."""
        if self.on_free_plan(provider):
            return
        cap = self.settings.current.cloud.monthly_cap_usd
        if self._ledger().month().cost_usd + estimate > cap:
            raise CostCapReached(
                None if cap else "Your monthly cloud limit is $0, Sir, so I only use free plans. You can raise it in Settings, Cloud.",
                kind="cap",
            )

    def check_privacy(self, provider: str, privacy: Privacy) -> None:
        spec = PROVIDERS[provider]
        if privacy is Privacy.SECRET:
            raise CloudError("I never send secrets to any AI, Sir.", kind="privacy")
        if privacy > Privacy.GENERAL and spec.free_plan_trains and self.on_free_plan(provider):
            raise CloudError(
                f"{spec.name}'s free plan may use what it receives to improve its products, Sir, so I only send it General "
                "content. Please use another provider or the local AI for this.",
                kind="privacy",
            )

    def _ask(
        self, provider: str, body: dict[str, Any], cancel: CancelToken, *, privacy: Privacy, estimate: float
    ) -> Iterator[dict[str, Any]]:
        if self.settings.current.mode is Mode.LOCAL:
            raise CloudError("Local AI mode is on, Sir, so nothing may go online.", kind="mode")
        if provider not in PROVIDERS:
            raise CloudError("I do not know that provider, Sir.", kind="request")
        key = self.key(provider)
        if not key:
            raise EngineUnavailable(f"There is no {PROVIDERS[provider].name} key yet, Sir. Please add one in Settings, Cloud.")
        self.check_privacy(provider, privacy)
        self.check_cost(provider, estimate)
        cloud = self.settings.current.cloud
        request = {
            "provider": provider,
            "style": PROVIDERS[provider].style,
            "key": key,
            "timeout": cloud.timeout_seconds,
            "retries": cloud.max_retries,
            "base_url": self._address(PROVIDERS[provider]),
            **body,
        }
        with self._lock:
            if self._gate is None:
                self._gate = GateProcess(HOSTS, test_loopback=bool(cloud.test_base_urls))
            gate = self._gate
        for event in gate.request(request, cancel):
            if event["type"] == "error":
                raise self._error(provider, event)
            yield event

    def _address(self, spec: Provider) -> str:
        """Tests may point a provider at this PC. Any other replacement address is ignored."""
        test = self.settings.current.cloud.test_base_urls.get(spec.id, "")
        if test.startswith("http://") and netguard.is_loopback(test.split("//")[1].split("/")[0].rsplit(":", 1)[0]):
            return test.rstrip("/")
        return spec.base_url

    def _error(self, provider: str, event: dict[str, Any]) -> CloudError:
        kind = str(event.get("kind", "server"))
        log.warning("cloud request failed: %s %s %s", provider, kind, str(event.get("detail", ""))[:200])
        text = MESSAGES.get(kind, "{name} did not answer, Sir.").format(name=PROVIDERS[provider].name)
        return CloudError(text, detail=str(event.get("detail", "")), kind=kind)

    def _record(self, provider: str, model: str, kind: str, usage: Usage) -> None:
        if self.on_free_plan(provider):
            usage.cost_usd = 0.0
        self._ledger().add(provider, model, kind, usage)

    # Uses ----------------------------------------------------------------------------------------
    def chat(self, provider: str, messages: list[Message], options: GenerateOptions, cancel: CancelToken) -> Iterator[str | EngineResult]:
        images = sum(len(m.images) for m in messages)
        model = self.model_for(provider, "vision" if images else "chat")
        if not model:
            raise EngineUnavailable(f"{PROVIDERS[provider].name} cannot look at images, Sir.")
        entry = sum(estimate_tokens(m.content) for m in messages) + images * IMAGE_TOKENS
        body = {
            "op": "chat",
            "model": model,
            "max_tokens": options.max_tokens,
            "json": options.json_schema is not None,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "images": [{"mime": i.mime, "data": base64.b64encode(i.data).decode("ascii")} for i in m.images],
                }
                for m in messages
            ],
        }
        parts: list[str] = []
        usage = Usage()
        recorded = False
        privacy = max((m.privacy for m in messages), default=Privacy.GENERAL)
        try:
            for event in self._ask(provider, body, cancel, privacy=privacy, estimate=cost(provider, model, entry, options.max_tokens)):
                if event["type"] == "delta":
                    parts.append(event["text"])
                    yield event["text"]
                elif event["type"] == "done":
                    usage = Usage(event["input_tokens"] or entry, event["output_tokens"] or estimate_tokens("".join(parts)))
                    usage.cost_usd = cost(provider, model, usage.input_tokens, usage.output_tokens)
                    self._record(provider, model, "chat", usage)
                    recorded = True
        finally:
            if parts and not recorded:  # stopped or cut off: the provider still counts it, so the ledger does too
                usage = Usage(entry, estimate_tokens("".join(parts)))
                usage.cost_usd = cost(provider, model, usage.input_tokens, usage.output_tokens)
                self._record(provider, model, "chat (stopped)", usage)
        yield EngineResult("".join(parts), EngineKind.CLOUD, f"{PROVIDERS[provider].name}, {model}", usage)

    def list_models(self, provider: str, cancel: CancelToken) -> list[str]:
        for event in self._ask(provider, {"op": "models"}, cancel, privacy=Privacy.GENERAL, estimate=0.0):
            if event["type"] == "done":
                return [str(m) for m in event["models"]]
        return []

    def transcribe(self, wav: bytes, seconds: float, language: str, cancel: CancelToken) -> str:
        provider = self.settings.current.voice.stt_provider
        spec, model = PROVIDERS[provider], self.model_for(provider, "stt")
        if not model:
            raise EngineUnavailable(f"{spec.name} cannot recognise speech, Sir. Please choose another provider.")
        price = max(seconds, spec.stt_minimum_seconds) / 3600 * spec.stt_per_hour
        body = {"op": "stt", "model": model, "audio": base64.b64encode(wav).decode("ascii"), "language": language}
        text = ""
        for event in self._ask(provider, body, cancel, privacy=Privacy.GENERAL, estimate=price):
            if event["type"] == "done":
                text = event["text"]
        self._record(provider, model, "speech to text", Usage(cost_usd=price))
        return text

    def speak(self, text: str, cancel: CancelToken, *, privacy: Privacy = Privacy.GENERAL) -> bytes:
        provider = self.settings.current.voice.tts_provider
        spec, model = PROVIDERS[provider], self.model_for(provider, "tts")
        if not model:
            raise EngineUnavailable(f"{spec.name} cannot speak, Sir. Please choose another provider.")
        if any("\u0980" <= ch <= "\u09ff" for ch in text) and "bn" not in spec.tts_languages:
            raise EngineUnavailable(f"{spec.name} has no Bangla voice, Sir. Google Gemini does.")
        price = len(text) / 1e6 * spec.tts_per_million_chars
        voice = self.settings.current.cloud.models.get(f"{provider}:voice", "") or spec.tts_voice
        body = {"op": "tts", "model": model, "tts_style": spec.tts_style, "voice": voice, "text": text}
        audio = b""
        for event in self._ask(provider, body, cancel, privacy=privacy, estimate=price):
            if event["type"] == "done":
                audio = base64.b64decode(event["audio"])
        self._record(provider, model, "speech", Usage(cost_usd=price))
        return audio


class CloudEngine:
    """The cloud seen as an ordinary chat engine, for one provider."""

    kind = EngineKind.CLOUD

    def __init__(self, service: CloudService, provider: str) -> None:
        self.service = service
        self.provider = provider

    @property
    def model_name(self) -> str:
        return f"{PROVIDERS[self.provider].name}, {self.service.model_for(self.provider)}"

    def ready(self) -> bool:
        return self.service.ready(self.provider)

    def supports_images(self) -> bool:
        return self.ready() and bool(self.service.model_for(self.provider, "vision"))

    def stream(self, messages: list[Message], options: GenerateOptions, cancel: CancelToken) -> Iterator[str | EngineResult]:
        return self.service.chat(self.provider, messages, options, cancel)


def download_model(
    url: str, target: Path, size: int, cancel: CancelToken, progress: Callable[[int], None], *, test_loopback: bool = False
) -> None:
    """Runs in its own gate that can reach only the model host, then closes."""
    gate = GateProcess(DOWNLOAD_HOSTS, test_loopback=test_loopback)
    try:
        for event in gate.request({"op": "download", "url": url, "target": str(target), "size": size, "retries": 3}, cancel):
            if event["type"] == "progress":
                progress(int(event["bytes"]))
            elif event["type"] == "error":
                text = MESSAGES.get(event["kind"], "The download stopped, Sir.").format(name="the model site")
                raise CloudError(text, detail=event.get("detail", ""), kind=event["kind"])
    finally:
        gate.stop()
