"""One spoken conversation: listen, recognise, answer, speak.

It starts with the Talk now button, or in Voice Mode after "Hey, ULTRON" was heard on this PC. See mode.py for the waiting part.
"""

import logging
import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from ultron.cloud_ai.client import CloudService
from ultron.cloud_ai.providers import PROVIDERS
from ultron.core.config import SettingsStore
from ultron.core.errors import Cancelled, UltronError, VoiceUnavailable
from ultron.core.events import EventBus, Notice, StateChanged, VoiceChanged
from ultron.core.types import CancelToken, Mode, Privacy
from ultron.intelligence.commands import Internal, parse
from ultron.intelligence.personality import Personality, spoken_text
from ultron.voice.audio import FRAME, RATE, AudioBackend, SpeechDetector, make_wav

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SpokenReply:
    text: str
    privacy: Privacy = Privacy.GENERAL


LEFTOVER = re.compile(r"^\W*(?:(?:hey|hi)\W+)?(?:ul|al|ol)?tron\b\W*", re.I)  # the end of the phrase that woke ULTRON
Handler = Callable[[str, CancelToken], SpokenReply]


class VoiceSession:
    def __init__(
        self,
        settings: SettingsStore,
        cloud: CloudService,
        bus: EventBus,
        backend: AudioBackend,
        handler: Handler,
        personality: Callable[[], Personality],
        locked: Callable[[], bool] = lambda: False,
    ) -> None:
        self.settings, self.cloud, self.bus, self.backend = settings, cloud, bus, backend
        self.handler, self.personality, self.locked = handler, personality, locked
        self.detector = SpeechDetector()
        self._frames: queue.Queue[bytes] = queue.Queue(maxsize=500)
        self._cancel = CancelToken()
        self._thread: threading.Thread | None = None
        self._listening = threading.Event()  # frames are dropped unless this is set
        self._lock = threading.RLock()
        self.active = False
        self.woken = False  # started by the phrase, not by the button
        self._open: AudioBackend = backend
        self._quiet_seconds = 0.0
        self._turns = 0
        self.asked_off = False  # the user said "stop listening": in Voice Mode this closes the microphone altogether
        self._ended: Callable[[], None] | None = None
        self.last_stop_seconds = 0.0
        settings.on_change(
            lambda s: self.stop("Local AI mode is on, Sir, so voice is off.") if s.mode is Mode.LOCAL and self.active else None
        )

    def problem(self) -> str | None:
        """Why voice cannot start now, in words for the user."""
        current = self.settings.current
        if current.mode is Mode.LOCAL:
            return "Voice needs the internet, Sir, so it is off in Local AI mode."
        if self.locked():
            return "The vault is locked, Sir, so I cannot use the speech service."
        name = PROVIDERS[current.voice.stt_provider].name
        if not self.cloud.ready(current.voice.stt_provider):
            return f"Voice needs a {name} key, Sir. Please add one in Settings, Cloud."
        return None

    def loudness(self) -> float:
        """How loud the user speaks now, 0 to 1, for the moving core."""
        return min(1.0, self.detector.level / 6000) if self.active and self._listening.is_set() else 0.0

    def start(self, source: AudioBackend | None = None, *, quiet_seconds: float = 0, ended: Callable[[], None] | None = None) -> None:
        """Without a source, the microphone is opened here. In Voice Mode the listening process already holds it."""
        with self._lock:
            if self.active:
                return
            if problem := self.problem():
                raise VoiceUnavailable(problem)
            self.woken = source is not None
            self._open, self._ended = source or self.backend, ended
            self._quiet_seconds = quiet_seconds or self.settings.current.voice.auto_off_minutes * 60
            self._turns, self.asked_off = 0, False
            self._cancel = CancelToken()
            self.detector = SpeechDetector()
            self._drain()
            self._listening.set()
            self._open.open_microphone(self._on_frame, self.settings.current.voice.input_device)
            self.active = True
            self._thread = threading.Thread(target=self._loop, args=(self._cancel,), daemon=True, name="voice")
            self._thread.start()
        self.bus.publish(VoiceChanged(True, "Microphone is on"))
        self.bus.publish(StateChanged("listening", "Listening, Sir."))

    def stop(self, reason: str = "") -> None:
        """Closes the microphone first, then discards everything already captured."""
        began = time.perf_counter()
        with self._lock:
            if not self.active:
                return
            self.active = False
            self._listening.clear()
            self._cancel.cancel()
            self._open.close_microphone()
            self._drain()
            self.detector.reset()
            self.last_stop_seconds = time.perf_counter() - began
            ended, self._ended = self._ended, None
        self.bus.publish(VoiceChanged(False, reason or "Microphone is off"))
        self.bus.publish(StateChanged("ready", "Ready, Sir."))
        if reason:
            self.bus.publish(Notice(reason))
        if ended is not None:
            ended()

    def _on_frame(self, frame: bytes) -> None:
        if self._listening.is_set() and self.active:
            try:
                self._frames.put_nowait(frame)
            except queue.Full:
                pass

    def _drain(self) -> None:
        while True:
            try:
                self._frames.get_nowait()
            except queue.Empty:
                return

    def _loop(self, cancel: CancelToken) -> None:
        quiet_since = time.monotonic()
        while not cancel.cancelled:
            try:
                frame = self._frames.get(timeout=0.1)
            except queue.Empty:
                frame = b""
            if frame:
                spoken = self.detector.feed(frame)
                if self.detector.in_speech:
                    quiet_since = time.monotonic()
                if spoken is not None:
                    self._turn(spoken, cancel)
                    quiet_since = time.monotonic()
            if time.monotonic() - quiet_since > self._quiet_seconds:
                self.stop("" if self.woken else "I switched the microphone off after a quiet period, Sir.")
                return

    def _turn(self, pcm: bytes, cancel: CancelToken) -> None:
        """One question and answer. The microphone is ignored while ULTRON thinks and speaks, so it never hears itself."""
        self._listening.clear()
        try:
            self.bus.publish(StateChanged("thinking", "Understanding, Sir."))
            language = {"auto": "", "en": "en", "bn": "bn"}[self.settings.current.voice.language]
            text = self.cloud.transcribe(make_wav(pcm), len(pcm) / 2 / RATE, language, cancel)
            if not text or not any(ch.isalnum() for ch in text):
                return
            if self.woken and not self._turns:
                text = LEFTOVER.sub("", text) or text
            self._turns += 1
            if self.woken and LEFTOVER.fullmatch(text):
                return  # only the phrase itself
            command = parse(text)
            if isinstance(command, Internal) and command.name in ("stop_listening", "goodbye"):
                self.asked_off = command.name == "stop_listening"
                said = "I have stopped listening, Sir." if self.asked_off else ""
                threading.Thread(target=self.stop, args=(said,), daemon=True).start()
                cancel.wait(1)
                return
            reply = self.handler(text, cancel)
            cancel.check()
            if self.settings.current.voice.speak_replies:
                self.say(reply, cancel)
        except Cancelled:
            return
        except UltronError as exc:
            log.warning("voice turn failed: %s", exc.detail or type(exc).__name__)
            self.bus.publish(Notice(exc.user_message, "error"))
        finally:
            if not cancel.cancelled:
                self._drain()
                self.detector.reset()
                self._listening.set()
                self.bus.publish(StateChanged("listening", "Listening, Sir."))

    def say(self, reply: SpokenReply, cancel: CancelToken) -> None:
        """Speaking sends the words online, so private answers stay on the screen."""
        limit = Privacy.PERSONAL if self.settings.current.cloud.allow_personal else Privacy.GENERAL
        text = spoken_text(reply.text)
        if reply.privacy > limit:
            text = "That answer is private, Sir, so I have put it on the screen instead of speaking it."
        text = self.personality().ensure_address(self.personality().localise(text))
        if not text:
            return
        if not self.cloud.ready(self.settings.current.voice.tts_provider):
            self.bus.publish(
                Notice("I cannot speak yet, Sir, because the speech provider has no key. The answer is on the screen.", "warning")
            )
            return
        audio = self.cloud.speak(text, cancel)
        cancel.check()
        self.bus.publish(StateChanged("speaking", "Speaking, Sir."))
        self.backend.play(audio, cancel, self.settings.current.voice.output_device)


__all__ = ["FRAME", "RATE", "SpokenReply", "VoiceSession"]
