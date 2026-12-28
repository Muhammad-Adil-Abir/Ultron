"""Voice Mode: wait quietly for "Hey, ULTRON", listen, answer, and go back to waiting.

    off -> starting -> idle -> active (or typing) -> idle -> ... -> off

Off means that the listening process does not run and the microphone is closed. Voice Mode never switches itself on, and it
is never remembered between two starts of ULTRON. While muted, or while the PC sleeps or is locked, the microphone is closed.
"""

import json
import logging
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from ultron.core.child import python_role, spawn, stop
from ultron.core.config import SettingsStore
from ultron.core.errors import UltronError, VoiceUnavailable
from ultron.core.events import EventBus, Notice, VoiceModeChanged
from ultron.core.types import CancelToken
from ultron.voice.audio import AudioBackend
from ultron.voice.session import VoiceSession

log = logging.getLogger(__name__)
SILENT = 8.0  # seconds without a word from the listening process before it is started again
RESTARTS = 3
MOST = 1_000_000


class Listener(Protocol):
    """The listening process, or a stand-in for tests."""

    def start(self, on_message: Callable[[str, Any], None], device: str, sensitivity: str) -> None: ...

    def order(self, what: str, **more: Any) -> None: ...

    def close(self) -> None: ...

    @property
    def running(self) -> bool: ...


class EarProcess:
    """Starts the helper in ear.py and passes messages both ways."""

    def __init__(self) -> None:
        self.process: Any = None
        self.heard_at = 0.0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, on_message: Callable[[str, Any], None], device: str, sensitivity: str) -> None:
        self.process = spawn(
            python_role("ultron.voice.ear"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, memory_mb=400
        )
        self.heard_at = time.monotonic()
        threading.Thread(target=self._read, args=(self.process, on_message), daemon=True, name="ear").start()
        self.order("closed", device=device, sensitivity=sensitivity)

    def _read(self, process: Any, on_message: Callable[[str, Any], None]) -> None:
        pipe = process.stdout
        try:
            while True:
                head = pipe.read(5)
                if len(head) < 5:
                    break
                kind, length = head[:1].decode("latin-1"), struct.unpack("<I", head[1:])[0]
                if length > MOST:
                    break
                content = pipe.read(length)
                self.heard_at = time.monotonic()
                on_message(kind, content if kind == "A" else json.loads(content))
        except OSError, ValueError:
            pass
        on_message("END", process)

    def order(self, what: str, **more: Any) -> None:
        with self._lock:
            if not self.running:
                return
            try:
                self.process.stdin.write(json.dumps({"do": what, **more}).encode() + b"\n")
                self.process.stdin.flush()
            except OSError, ValueError:
                log.warning("the listening process did not take an order")

    def close(self) -> None:
        """Ends the process. Windows then closes the microphone, whatever state the process was in."""
        process, self.process = self.process, None
        if process is not None:
            stop(process, grace=0.4)


class PassedSound:
    """Gives the voice session the sound that the listening process passes on after the phrase."""

    def __init__(self, mode: VoiceMode, card: AudioBackend) -> None:
        self.mode, self.card = mode, card
        self.on_frame: Callable[[bytes], None] | None = None

    def open_microphone(self, on_frame: Callable[[bytes], None], device: str) -> None:
        self.on_frame = on_frame

    def close_microphone(self) -> None:
        self.on_frame = None

    def play(self, wav: bytes, cancel: CancelToken, device: str) -> None:
        self.card.play(wav, cancel, device)


class VoiceMode:
    def __init__(
        self,
        settings: SettingsStore,
        bus: EventBus,
        session: VoiceSession,
        card: AudioBackend,
        listener: Callable[[], Listener] = EarProcess,
    ) -> None:
        self.settings, self.bus, self.session, self.make = settings, bus, session, listener
        self.sound = PassedSound(self, card)
        self.listener: Listener | None = None
        self.state = "off"
        self.microphone = False
        self.holds: set[str] = set()  # reasons to keep the microphone closed: muted, sleep, locked
        self.trouble = ""
        self.phrase_heard_at = 0.0
        self._starts: list[float] = []
        self.on_level: Callable[[dict[str, Any]], None] = lambda _level: None  # only used by the test in Settings
        self._early: list[bytes] = []  # sound that came before the session was ready
        self._lock = threading.RLock()
        self._sensitivity = settings.current.voice.wake_sensitivity
        settings.on_change(self._settings_changed)

    @property
    def on(self) -> bool:
        return self.state != "off"

    # Words for the user --------------------------------------------------------------------------------
    def words(self) -> str:
        if self.state == "idle" and not self.microphone:
            return self.trouble or "I am opening the microphone, Sir."
        return {
            "off": "Voice Mode is off. The microphone is closed.",
            "starting": "Voice Mode is starting, Sir.",
            "idle": "Waiting for “Hey, ULTRON”. Sound stays on this PC.",
            "active": "Listening to you, Sir.",
            "typing": "I heard you, Sir. Please type.",
            "muted": "Muted. The microphone is closed.",
            "testing": "Testing the phrase, Sir. Sound stays on this PC and is not kept.",
            "paused": "Paused while the PC is locked or asleep. The microphone is closed.",
        }[self.state]

    def _tell(self) -> None:
        self.bus.publish(VoiceModeChanged(self.state, self.words(), self.microphone))

    # The user's switches -------------------------------------------------------------------------------
    def start(self, *, test: Callable[[dict[str, Any]], None] | None = None) -> None:
        """With `test`, the phrase is only tried out: nothing is passed on and nothing is answered."""
        with self._lock:
            if self.on:
                return
            self.on_level = test or (lambda _level: None)
            self.session.stop()  # one microphone user at a time
            self.holds.clear()
            self._starts.clear()
            self.trouble = ""
            self.state = "testing" if test else "starting"
            try:
                self._launch()
            except (UltronError, OSError) as exc:
                self.state = "off"
                self.listener = None
                raise VoiceUnavailable("Voice Mode could not start, Sir.", detail=str(exc)) from exc
        self._tell()

    def _launch(self) -> None:
        voice = self.settings.current.voice
        self._starts = [t for t in self._starts if time.monotonic() - t < 60] + [time.monotonic()]
        self.listener = self.make()
        self.listener.start(self._message, voice.input_device, voice.wake_sensitivity)

    def stop(self, reason: str = "") -> None:
        """Ends the listening process first. After this, no part of ULTRON can hear."""
        with self._lock:
            if not self.on:
                return
            listener, self.listener = self.listener, None
            self.state, self.microphone = "off", False
            self.holds.clear()
            self._early.clear()
            if listener is not None:
                listener.close()
        self.session.stop()
        self._tell()
        if reason:
            self.bus.publish(Notice(reason))

    def mute(self) -> None:
        self.hold("muted")

    def unmute(self) -> None:
        self.release("muted")

    def hold(self, why: str) -> None:
        """Closes the microphone and keeps it closed until the same reason is released."""
        if self.state == "testing":
            self.stop()
            return
        with self._lock:
            if not self.on or why in self.holds:
                return
            self.holds.add(why)
            self.state = "muted" if "muted" in self.holds else "paused"
            self.microphone = False
            self._early.clear()
            if self.listener is not None:
                self.listener.order("closed")
        self.session.stop()
        self._tell()

    def release(self, why: str) -> None:
        with self._lock:
            if not self.on or why not in self.holds:
                return
            self.holds.discard(why)
            if self.holds:
                self.state = "muted" if "muted" in self.holds else "paused"
            else:
                self._wait()
        self._tell()

    def _wait(self) -> None:
        self.state = "idle"
        self.trouble = ""
        self._early.clear()
        if self.listener is not None:
            self.listener.order("wait")

    def talk(self) -> None:
        """The user pressed Talk now while Voice Mode waits, or has just unlocked the vault: the same as saying the phrase."""
        with self._lock:
            if self.state not in ("idle", "typing") or self.listener is None:
                return
            if self.session.problem() is None:
                self.listener.order("pass")
            self.state = "idle"
        self._heard(1.0)

    def finish(self) -> None:
        """The conversation is over: back to waiting for the phrase."""
        if self.on and self.session.asked_off:
            self.session.asked_off = False
            self.stop()
            return
        with self._lock:
            if self.state not in ("active", "typing"):
                return
            self._wait()
        self.session.stop()
        self._tell()

    def _session_over(self) -> None:
        """The spoken conversation ended by itself: quiet time, goodbye, or a change to Local AI."""
        if self.state == "active":
            self.finish()

    def type_instead(self) -> None:
        """The user types in the popup: stop passing sound on, but keep the popup."""
        with self._lock:
            if self.state != "active":
                return
            self.state = "typing"
            self._early.clear()
            if self.listener is not None:
                self.listener.order("closed")
            self.microphone = False
        self.session.stop()
        self._tell()

    # Messages from the listening process -----------------------------------------------------------------
    def _message(self, kind: str, content: Any) -> None:
        if kind == "A":
            self._frame(content)
        elif kind == "H":
            self._heard(float(content.get("score", 0)))
        elif kind == "L":
            if self.state == "testing":
                self.on_level(content)
        elif kind == "S":
            self._status(str(content.get("state")), str(content.get("detail", "")))
        elif kind == "END":
            self._ended(content)

    def _frame(self, frame: bytes) -> None:
        with self._lock:
            if self.state != "active":
                return
            target = self.sound.on_frame
            if target is None:
                if len(self._early) < 250:
                    self._early.append(frame)
                return
            waiting, self._early = self._early, []
        for old in waiting:
            target(old)
        target(frame)

    def _status(self, state: str, detail: str) -> None:
        tell = False
        with self._lock:
            if not self.on:
                return
            if state == "ready":
                if self.state == "testing" and self.listener is not None:
                    self.listener.order("test")
                elif not self.holds:
                    self._wait()
                    tell = True
            elif state == "open":
                tell, self.microphone, self.trouble = not self.microphone, True, ""
            elif state in ("closed", "lost", "slept"):
                tell = self.microphone or state == "lost"
                self.microphone = False
                if state == "lost":
                    log.warning("microphone lost: %s", detail)
                    self.trouble = "I cannot hear, Sir. Please check the microphone and the Windows privacy settings. I keep trying."
            elif state == "failed":
                log.error("listening process: %s", detail)
        if state in ("lost", "slept") and self.state == "active":
            self.finish()
        elif state == "failed":
            self.stop("Voice Mode stopped, Sir, because the part that listens for my name could not start.")
        elif tell:
            self._tell()

    def _heard(self, score: float) -> None:
        with self._lock:
            if self.state != "idle" or self.holds:
                return
            self.phrase_heard_at = time.monotonic()
            self._early.clear()
            problem = self.session.problem()
            self.state = "typing" if problem else "active"
            if problem and self.listener is not None:
                self.listener.order("closed")  # nothing can be done with speech now, so nobody listens
                self.microphone = False
        log.info("phrase heard, %.2f, %s", score, self.state)
        self._tell()
        if problem:
            self.bus.publish(Notice(f"{problem} Please type, Sir." if "Sir" not in problem else f"{problem} You can type."))
            return
        try:
            self.session.start(self.sound, quiet_seconds=self.settings.current.voice.follow_up_seconds, ended=self._session_over)
        except UltronError as exc:
            self.bus.publish(Notice(exc.user_message, "error"))
            self.finish()

    def _ended(self, process: Any) -> None:
        """The listening process is gone. Start it again a few times, then give up and say so."""
        with self._lock:
            listener = self.listener
            if not self.on or listener is None or getattr(listener, "process", process) is not process:
                return
            again = self.state != "testing" and len([t for t in self._starts if time.monotonic() - t < 60]) < RESTARTS
            self.microphone = False
            if again:
                log.warning("the listening process ended by itself; starting it again")
                self.state = "starting"
                try:
                    self._launch()
                except (UltronError, OSError) as exc:
                    log.error("it could not be started: %s", exc)
                    again = False
        if again:
            self.session.stop()
            self._tell()
        else:
            self.stop("Voice Mode stopped, Sir, because the part that listens for my name ended.")

    def check(self) -> None:
        """Called now and then: a listening process that says nothing is started again."""
        listener = self.listener
        silent = isinstance(listener, EarProcess) and listener.running and time.monotonic() - listener.heard_at > SILENT
        if silent and self.on and "sleep" not in self.holds and listener is not None:
            log.warning("the listening process is silent; ending it")
            stop(listener.process, grace=0.2)  # type: ignore[attr-defined]

    def _settings_changed(self, settings: Any) -> None:
        if settings.voice.wake_sensitivity != self._sensitivity:
            self._sensitivity = settings.voice.wake_sensitivity
            if self.listener is not None:
                self.listener.order("", sensitivity=self._sensitivity)
