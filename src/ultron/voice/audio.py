"""Microphone, loudspeaker, WAV helpers and speech detection. The sound library loads only when voice starts."""

import io
import math
import threading
import wave
from array import array
from collections import deque
from collections.abc import Callable
from typing import Any, Protocol

from ultron.core.errors import VoiceUnavailable
from ultron.core.types import CancelToken

RATE = 16_000
FRAME = 320  # 20 ms


class AudioBackend(Protocol):
    def open_microphone(self, on_frame: Callable[[bytes], None], device: str) -> None: ...

    def close_microphone(self) -> None: ...

    def play(self, wav: bytes, cancel: CancelToken, device: str) -> None: ...


class SoundDevices:
    """The real sound card. `sounddevice` is imported on first use, never at program start."""

    def __init__(self) -> None:
        self._stream: Any = None
        self._lock = threading.Lock()

    @staticmethod
    def _library() -> Any:
        try:
            import sounddevice
        except (ImportError, OSError) as exc:
            raise VoiceUnavailable("I could not start the sound system, Sir.", detail=str(exc)) from exc
        return sounddevice

    def devices(self) -> tuple[list[str], list[str]]:
        found = self._library().query_devices()
        return ([d["name"] for d in found if d["max_input_channels"] > 0], [d["name"] for d in found if d["max_output_channels"] > 0])

    def refresh(self) -> None:
        """Looks for sound devices again, for example after sleep. Only when nothing is open."""
        sd = self._library()
        if self._stream is None:
            try:
                sd._terminate()
                sd._initialize()
            except sd.PortAudioError as exc:
                raise VoiceUnavailable("I could not start the sound system, Sir.", detail=str(exc)) from exc

    def open_microphone(self, on_frame: Callable[[bytes], None], device: str) -> None:
        sd = self._library()

        def callback(data: Any, _frames: int, _time: Any, _status: Any) -> None:
            on_frame(bytes(data))

        try:
            stream = sd.RawInputStream(
                samplerate=RATE, blocksize=FRAME, channels=1, dtype="int16", device=device or None, callback=callback
            )
            stream.start()
        except Exception as exc:
            raise VoiceUnavailable(
                "I could not open the microphone, Sir. Please check that one is connected and allowed in Windows privacy settings.",
                detail=str(exc),
            ) from exc
        with self._lock:
            self._stream = stream

    def close_microphone(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is not None:
            stream.abort()  # drops anything still in the buffer
            stream.close()

    def play(self, wav: bytes, cancel: CancelToken, device: str) -> None:
        sd = self._library()
        pcm, rate, channels = read_wav(wav)
        try:
            with sd.RawOutputStream(samplerate=rate, channels=channels, dtype="int16", device=device or None) as out:
                step = rate // 20 * channels * 2
                for start in range(0, len(pcm), step):
                    if cancel.cancelled:
                        out.abort()
                        return
                    out.write(pcm[start : start + step])
        except sd.PortAudioError as exc:
            raise VoiceUnavailable("I could not play sound, Sir. Please check your speakers.", detail=str(exc)) from exc


def make_wav(pcm: bytes, rate: int = RATE) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm)
    return out.getvalue()


def read_wav(data: bytes) -> tuple[bytes, int, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as file:
            if file.getsampwidth() != 2:
                raise VoiceUnavailable("The voice came in a sound format I cannot play, Sir.")
            return file.readframes(min(file.getnframes(), 48_000 * 300)), file.getframerate(), file.getnchannels()
    except (wave.Error, EOFError) as exc:
        raise VoiceUnavailable("The voice reply was damaged, Sir. The text is on the screen.") from exc


def loudness(frame: bytes) -> float:
    samples = array("h")
    samples.frombytes(frame[: len(frame) // 2 * 2])
    return math.sqrt(math.sumprod(samples, samples) / len(samples)) if samples else 0.0


class SpeechDetector:
    """Finds where speech starts and ends, on this PC, so silence and background noise are never sent online."""

    def __init__(self, *, end_silence: float = 0.8, longest: float = 30.0, minimum: float = 0.3) -> None:
        self.end_frames = int(end_silence * RATE / FRAME)
        self.max_frames = int(longest * RATE / FRAME)
        self.min_frames = int(minimum * RATE / FRAME)
        self.floor = 120.0
        self._before: deque[bytes] = deque(maxlen=15)  # 0.3 s kept so the first sound is not cut off
        self._recent: deque[bool] = deque(maxlen=6)
        self._speech: list[bytes] = []
        self._loud = 0
        self._quiet = 0
        self.level = 0.0

    @property
    def in_speech(self) -> bool:
        return bool(self._speech)

    def reset(self) -> None:
        self._before.clear()
        self._recent.clear()
        self._speech.clear()
        self._loud = self._quiet = 0

    def feed(self, frame: bytes) -> bytes | None:
        """Give one 20 ms frame. Returns a complete utterance when one has just ended."""
        level = loudness(frame)
        self.level = level
        loud = level > max(self.floor * 3.0, 260.0)
        if not loud and not self._speech:
            self.floor = 0.97 * self.floor + 0.03 * max(level, 20.0)
        self._recent.append(loud)
        if not self._speech:
            self._before.append(frame)
            if sum(self._recent) >= 4:
                self._speech = list(self._before)
                self._loud, self._quiet = sum(self._recent), 0
            return None
        self._speech.append(frame)
        self._loud += loud
        self._quiet = 0 if loud else self._quiet + 1
        if self._quiet < self.end_frames and len(self._speech) < self.max_frames:
            return None
        spoken, enough = b"".join(self._speech), self._loud >= self.min_frames
        self.reset()
        return spoken if enough else None
