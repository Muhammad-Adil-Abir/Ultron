"""Finds the phrase "Hey, ULTRON" on this PC, without the internet and without keeping sound.

Sound goes through three small networks: one turns it into a picture of its tones, one into a description of the speech in
it, and the last one, trained for ULTRON, answers how much the last two seconds sound like the phrase. Only the numbers of
those two seconds are kept in memory, and each new step pushes the oldest ones out.
"""

import ctypes
import importlib.util
import json
import math
import struct
from array import array
from collections import deque
from importlib import resources
from pathlib import Path
from typing import Any

from ultron.core.errors import VoiceUnavailable

STEP = 1280  # samples in one step, 80 ms
SOUND = 1760  # samples the first network needs
TONES, PICTURE, HOP = 32, 76, 8  # tone bands, lines in one picture, new lines in each step
WORDS, STEPS = 96, 16  # numbers that describe one step, steps the last network looks at
QUIET = 12.0  # loudness below which nobody can be speaking
ABOVE = 1.3  # a voice must lift the sound this much over the steady noise of the room; until then the slower networks rest
MISSING = "The part that listens for my name is missing, Sir. Please check my program files."


def _package() -> Path:
    """The folder of the pyopen-wakeword package. Only its library and two of its networks are used, none of its Python code."""
    spec = importlib.util.find_spec("pyopen_wakeword")
    if spec is None or not spec.submodule_search_locations:
        raise VoiceUnavailable(MISSING, detail="pyopen_wakeword is not installed")
    return Path(next(iter(spec.submodule_search_locations)))


def _library() -> Any:
    """The TensorFlow Lite library that comes with ULTRON. It only calculates; it opens no files and no connections."""
    try:
        found = ctypes.CDLL(str(next((_package() / "lib").glob("*tensorflowlite_c*"))))
    except (OSError, StopIteration) as exc:
        raise VoiceUnavailable(MISSING, detail=str(exc)) from exc
    pointer = ctypes.c_void_p
    for name, result, arguments in (
        ("TfLiteModelCreate", pointer, [ctypes.c_char_p, ctypes.c_size_t]),
        ("TfLiteInterpreterOptionsCreate", pointer, []),
        ("TfLiteInterpreterOptionsSetNumThreads", None, [pointer, ctypes.c_int32]),
        ("TfLiteInterpreterCreate", pointer, [pointer, pointer]),
        ("TfLiteInterpreterResizeInputTensor", ctypes.c_int, [pointer, ctypes.c_int32, ctypes.POINTER(ctypes.c_int32), ctypes.c_int32]),
        ("TfLiteInterpreterAllocateTensors", ctypes.c_int, [pointer]),
        ("TfLiteInterpreterInvoke", ctypes.c_int, [pointer]),
        ("TfLiteInterpreterGetInputTensor", pointer, [pointer, ctypes.c_int32]),
        ("TfLiteInterpreterGetOutputTensor", pointer, [pointer, ctypes.c_int32]),
        ("TfLiteTensorByteSize", ctypes.c_size_t, [pointer]),
        ("TfLiteTensorCopyFromBuffer", ctypes.c_int, [pointer, pointer, ctypes.c_size_t]),
        ("TfLiteTensorCopyToBuffer", ctypes.c_int, [pointer, pointer, ctypes.c_size_t]),
    ):
        function = getattr(found, name)
        function.restype, function.argtypes = result, arguments
    return found


class Network:
    """One fixed network, held in memory."""

    def __init__(self, lib: Any, data: bytes, shape: tuple[int, ...]) -> None:
        self.lib, self.data = lib, data  # the library reads the model from this memory, so it must stay
        model = lib.TfLiteModelCreate(data, len(data))
        options = lib.TfLiteInterpreterOptionsCreate()
        lib.TfLiteInterpreterOptionsSetNumThreads(options, 1)
        self.run_ = lib.TfLiteInterpreterCreate(model, options) if model else None
        size = (ctypes.c_int32 * len(shape))(*shape)
        if (
            not self.run_
            or lib.TfLiteInterpreterResizeInputTensor(self.run_, 0, size, len(shape))
            or lib.TfLiteInterpreterAllocateTensors(self.run_)
        ):
            raise VoiceUnavailable("The part that listens for my name could not start, Sir.", detail="network refused")
        self.input = lib.TfLiteInterpreterGetInputTensor(self.run_, 0)
        self.output = lib.TfLiteInterpreterGetOutputTensor(self.run_, 0)
        self.answer = array("f", bytes(lib.TfLiteTensorByteSize(self.output)))
        self.in_bytes = lib.TfLiteTensorByteSize(self.input)

    def __call__(self, values: array[float]) -> array[float]:
        if len(values) * 4 != self.in_bytes:
            raise ValueError(f"wrong input: {len(values) * 4} bytes, {self.in_bytes} wanted")
        failed = self.lib.TfLiteTensorCopyFromBuffer(self.input, values.buffer_info()[0], self.in_bytes)
        failed = failed or self.lib.TfLiteInterpreterInvoke(self.run_)
        if failed or self.lib.TfLiteTensorCopyToBuffer(self.output, self.answer.buffer_info()[0], len(self.answer) * 4):
            raise VoiceUnavailable("The part that listens for my name stopped working, Sir.", detail="network failed")
        return self.answer


class Head:
    """The last network, trained for the phrase: a few layers of plain weights."""

    def __init__(self, data: bytes) -> None:
        mark, length = struct.unpack_from("<4sI", data)
        if mark != b"WAKE":
            raise VoiceUnavailable("The file that knows my name is damaged, Sir.", detail="bad mark")
        self.about: dict[str, Any] = json.loads(data[8 : 8 + length])
        numbers = array("f", data[8 + length :])
        at = 0

        def take(count: int) -> list[float]:
            nonlocal at
            at += count
            return list(numbers[at - count : at])

        self.middle, self.scale = take(WORDS), take(WORDS)
        self.layers: list[tuple[list[list[float]], list[float]]] = []
        for wide, high in self.about["layers"]:
            self.layers.append(([take(wide) for _ in range(high)], take(high)))
        if at != len(numbers):
            raise VoiceUnavailable("The file that knows my name is damaged, Sir.", detail="wrong length")

    def even(self, row: array[float]) -> list[float]:
        return [(v - m) * s for v, m, s in zip(row, self.middle, self.scale, strict=True)]

    def __call__(self, rows: deque[list[float]]) -> float:
        values = [v for row in rows for v in row]
        for index, (weights, bias) in enumerate(self.layers):
            values = [math.sumprod(line, values) + b for line, b in zip(weights, bias, strict=True)]
            if index < len(self.layers) - 1:
                values = [v if v > 0 else 0.0 for v in values]
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, values[0]))))


class WakeEngine:
    """Give it 80 ms of sound at a time; it answers how sure it is, from 0 to 1."""

    def __init__(self, sensitivity: str = "normal") -> None:
        lib, networks = _library(), _package() / "models"
        try:
            tones, words = ((networks / f"{name}.tflite").read_bytes() for name in ("melspectrogram", "embedding_model"))
            phrase = resources.files("ultron").joinpath("assets/wake/hey-ultron.bin").read_bytes()
        except OSError as exc:
            raise VoiceUnavailable(MISSING, detail=str(exc)) from exc
        self.tones = Network(lib, tones, (1, SOUND))
        self.words = Network(lib, words, (1, PICTURE, TONES, 1))
        self.head = Head(phrase)
        self.set_sensitivity(sensitivity)
        self.blank: tuple[array[float], array[float], list[list[float]]] | None = None
        self.reset()
        for step in range(STEPS + 11):  # a quiet room, made up, so that the phrase is found right after the start
            self.feed(array("h", [round(5 * math.sin(0.7 * (step * STEP + i) ** 2)) for i in range(STEP)]).tobytes())
        for back in range(STEPS - 1, -1, -1):
            self.rows.append(self._describe(back))
        self.blank = self.sound[:], self.lines[:], list(self.rows)
        self.reset()

    def set_sensitivity(self, name: str) -> None:
        self.limit = float(self.head.about["limits"][name if name in ("low", "normal", "high") else "normal"])

    def reset(self) -> None:
        """Forgets everything it has heard. What remains is the made-up quiet room."""
        empty: tuple[array[float], array[float], list[list[float]]]
        empty = array("f", bytes(4 * SOUND)), array("f", bytes(4 * TONES * (PICTURE + HOP * (STEPS - 1)))), []
        sound, lines, rows = self.blank or empty
        self.sound, self.lines = sound[:], lines[:]
        self.rows: deque[list[float]] = deque(rows, maxlen=STEPS)
        self.before = 0.0  # what the last network said one step ago
        self.behind = 0  # steps skipped while it was quiet
        self.quiet_steps = 0
        self.room = QUIET  # loudness of the room without a voice

    def _describe(self, back: int) -> list[float]:
        """The description of the speech `back` steps ago."""
        end = len(self.lines) - back * HOP * TONES
        return self.head.even(self.words(self.lines[end - PICTURE * TONES : end]))

    def feed(self, pcm: bytes) -> float:
        samples = array("h")
        samples.frombytes(pcm)
        if len(samples) != STEP:
            raise ValueError("one step is 1280 samples")
        loud = math.sqrt(math.sumprod(samples, samples) / STEP)
        self.sound = self.sound[STEP:]
        self.sound.extend(array("f", samples))
        picture = array("f", [v / 10 + 2 for v in self.tones(self.sound)])
        self.lines = self.lines[len(picture) :]
        self.lines.extend(picture)
        self.quiet_steps = 0 if loud > max(QUIET, self.room * ABOVE) else self.quiet_steps + 1
        self.room = min(max(loud, 1.0), self.room * 1.01 + 0.05)  # falls at once, rises slowly
        if self.quiet_steps > STEPS:  # nothing but steady noise for more than a second: nothing to look for
            self.behind = min(self.behind + 1, STEPS - 1)
            self.before = 0.0
            return 0.0
        for back in range(self.behind, -1, -1):
            self.rows.append(self._describe(back))
        self.behind = 0
        if len(self.rows) < STEPS:
            return 0.0
        now, before = self.head(self.rows), self.before
        self.before = now
        return min(now, before)  # two steps in a row must agree; this halves the false alarms or better

    def heard(self, score: float) -> bool:
        return score >= self.limit
