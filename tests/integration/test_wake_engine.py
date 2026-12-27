"""The phrase finder with recorded speech. The sounds are a small part of the evaluation in docs/testing/WAKE_WORD_EVALUATION.md."""

import io
import json
import random
import time
import wave
import zipfile
from array import array
from pathlib import Path

import pytest

from ultron.core.errors import VoiceUnavailable
from ultron.voice import wake
from ultron.voice.wake import STEP, Head, WakeEngine

SOUNDS = Path(__file__).resolve().parents[1] / "data" / "wake.zip"


def sounds(kind):
    with zipfile.ZipFile(SOUNDS) as archive:
        for name in sorted(archive.namelist()):
            if name.startswith(kind + "/"):
                with wave.open(io.BytesIO(archive.read(name))) as file:
                    yield name.split("/")[1], file.readframes(file.getnframes())


def listen(engine, pcm, noise=2.0, seed=1):
    """Feeds one recording in steps, with quiet before and after it, as a microphone would. Returns the best score."""
    engine.reset()
    rng = random.Random(seed)
    samples = array("h", bytes(2 * STEP * 26)) + array("h", pcm[: len(pcm) // 2 * 2]) + array("h", bytes(2 * STEP * 10))
    samples = array("h", [max(-32768, min(32767, v + round(rng.gauss(0, noise)))) for v in samples])
    return max(engine.feed(samples[i : i + STEP].tobytes()) for i in range(0, len(samples) - STEP, STEP))


@pytest.fixture(scope="module")
def engine():
    return WakeEngine()


@pytest.mark.tid("T-60")
@pytest.mark.parametrize("noise", [2, 60])
def test_the_phrase_is_found(engine, noise):
    scores = {name: listen(engine, pcm, noise) for name, pcm in sounds("phrase")}
    missed = [name for name, score in scores.items() if not engine.heard(score)]
    print(f"found {len(scores) - len(missed)} of {len(scores)}; missed: {missed}")
    assert len(scores) >= 20 and len(missed) <= len(scores) * 0.1


@pytest.mark.tid("T-61")
def test_other_words_are_not_taken_for_the_phrase(engine):
    scores = {name: listen(engine, pcm) for name, pcm in sounds("other")}
    wrong = {name: round(score, 2) for name, score in scores.items() if engine.heard(score)}
    print(f"{len(wrong)} of {len(scores)} taken for the phrase: {wrong}")
    assert len(scores) >= 30 and len(wrong) <= 1


@pytest.mark.tid("T-61")
def test_noise_music_and_silence(engine):
    import math

    rng = random.Random(4)
    tones = [int(6000 * math.sin(i / 9) * math.sin(i / 4000) + 3000 * math.sin(i / 31)) for i in range(16_000 * 12)]
    for name, samples in {
        "silence": [0] * 16_000 * 5,
        "noise": [round(rng.gauss(0, 1500)) for _ in range(16_000 * 12)],
        "tones": tones,
        "clicks": [30_000 if i % 4000 < 20 else 0 for i in range(16_000 * 12)],
        "loudest": [32767 if i % 80 < 40 else -32768 for i in range(16_000 * 5)],
    }.items():
        assert not engine.heard(listen(engine, array("h", samples).tobytes())), name


@pytest.mark.tid("T-58")
def test_processor_use(engine):
    """Measured on this computer; the numbers are in the evaluation."""
    pcm = b"".join(p for _, p in sounds("other"))
    steps = [pcm[i : i + STEP * 2] for i in range(0, min(len(pcm), 16_000 * 2 * 20) - STEP * 2, STEP * 2)]

    def use(pieces):
        engine.reset()
        for piece in (pieces * 5)[:120]:  # long enough to get used to the room
            engine.feed(piece)
        began = time.process_time()
        for piece in pieces:
            engine.feed(piece)
        return (time.process_time() - began) / (len(pieces) * 0.08) * 100

    rng = random.Random(2)
    room = [array("h", [round(rng.gauss(0, 40)) for _ in range(STEP)]).tobytes() for _ in range(120)]
    with_speech, in_a_room = use(steps), use(room)
    print(f"one processor core: {with_speech:.1f}% with speech, {in_a_room:.1f}% in a quiet room")
    assert with_speech < 10 and in_a_room < 3


def test_the_rest_in_steady_noise_loses_nothing(engine):
    """After a long quiet time, the first phrase must be found as well as always."""
    rng = random.Random(7)
    room = [array("h", [round(rng.gauss(0, 40)) for _ in range(STEP)]).tobytes() for _ in range(150)]
    found = 0
    chosen = list(sounds("phrase"))[:10]
    for _, pcm in chosen:
        engine.reset()
        for piece in room:
            engine.feed(piece)
        assert engine.behind > 0, "it should be resting now"
        pcm = pcm[: len(pcm) // (STEP * 2) * STEP * 2]
        best = max([engine.feed(pcm[i : i + STEP * 2]) for i in range(0, len(pcm), STEP * 2)] + [engine.feed(piece) for piece in room[:8]])
        found += engine.heard(best)
    assert found >= len(chosen) - 1


def test_reset_forgets(engine):
    name, pcm = next(iter(sounds("phrase")))
    listen(engine, pcm)
    engine.reset()
    assert max(abs(v) for v in engine.sound) < 30, "only the made-up quiet room may remain"
    fresh = WakeEngine()
    assert engine.sound == fresh.sound and engine.lines == fresh.lines and list(engine.rows) == list(fresh.rows)


def test_the_phrase_is_found_right_after_the_start(engine):
    chosen = list(sounds("phrase"))[:10]
    found = 0
    for _, pcm in chosen:
        engine.reset()
        pcm = bytes(2 * 1600) + pcm + bytes(STEP * 2 * 8)
        found += engine.heard(max(engine.feed(pcm[i : i + STEP * 2]) for i in range(0, len(pcm) - STEP * 2, STEP * 2)))
    assert found >= len(chosen) - 1


def test_damaged_files_are_refused(monkeypatch):
    with pytest.raises(VoiceUnavailable):
        Head(b"NOPE" + bytes(200))
    about = json.dumps({"layers": [[4, 1]], "limits": {}}).encode()
    with pytest.raises((VoiceUnavailable, IndexError)):
        Head(b"WAKE" + len(about).to_bytes(4, "little") + about + bytes(0) + bytes(4 * 500))
    monkeypatch.setattr(wake.importlib.util, "find_spec", lambda _name: None)
    with pytest.raises(VoiceUnavailable) as caught:
        WakeEngine()
    assert "Sir" in caught.value.user_message


def test_sensitivity_changes_the_limit(engine):
    limits = []
    for name in ("low", "normal", "high"):
        engine.set_sensitivity(name)
        limits.append(engine.limit)
    engine.set_sensitivity("normal")
    assert limits[0] > limits[1] > limits[2] > 0.2
