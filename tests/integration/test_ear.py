"""The listening process itself, first with a simulated microphone and clock, then as a real process."""

import io
import json
import struct
import subprocess
import threading
import time

import psutil
import pytest

from tests.integration.test_voice import SILENCE, sound
from ultron.core.child import python_role, spawn, stop
from ultron.core.errors import VoiceUnavailable
from ultron.voice import ear as ear_module
from ultron.voice.audio import FRAME
from ultron.voice.ear import BACK, Ear

SECRET = b"\x11\x22"


class Card:
    def __init__(self):
        self.opened = self.closed = self.refreshed = 0
        self.broken = 0
        self.on_frame = None

    def refresh(self):
        self.refreshed += 1

    def open_microphone(self, on_frame, device):
        if self.broken:
            self.broken -= 1
            raise VoiceUnavailable("I could not open the microphone, Sir.", detail="access denied")
        self.opened += 1
        self.on_frame = on_frame

    def close_microphone(self):
        self.closed += 1
        self.on_frame = None

    def say(self, pcm):
        for i in range(0, len(pcm), FRAME * 2):
            if self.on_frame:
                self.on_frame(pcm[i : i + FRAME * 2])


class Engine:
    """Hears the phrase in any step whose first sample is 4417."""

    def __init__(self):
        self.resets, self.fed, self.limit = 0, 0, 0.5

    def feed(self, pcm):
        self.fed += 1
        return 0.95 if struct.unpack_from("<h", pcm)[0] == 4417 else 0.02

    def heard(self, score):
        return score >= self.limit

    def reset(self):
        self.resets += 1

    def set_sensitivity(self, name):
        self.limit = {"low": 0.99, "normal": 0.5, "high": 0.3}[name]


class Running:
    def __init__(self):
        self.out, self.card, self.engine = io.BytesIO(), Card(), Engine()
        self.ear = Ear(self.out, self.card, self.engine)
        self.thread = threading.Thread(target=self.ear.run, daemon=True)
        self.thread.start()

    def order(self, what, **more):
        self.ear.orders.put({"do": what, **more})

    def messages(self):
        data, found, at = self.out.getvalue(), [], 0
        while at + 5 <= len(data):
            size = struct.unpack_from("<I", data, at + 1)[0]
            found.append((data[at : at + 1], data[at + 5 : at + 5 + size]))
            at += 5 + size
        return found

    def states(self):
        return [json.loads(c)["state"] for k, c in self.messages() if k == b"S" and b'"alive"' not in c]

    def wait(self, check, seconds=4):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return True
            time.sleep(0.01)
        return False


@pytest.fixture
def running():
    made = Running()
    yield made
    made.order("stop")
    made.thread.join(3)
    assert not made.thread.is_alive() and not made.ear.open


PHRASE = struct.pack("<h", 4417) + sound(0.08)[2:]


@pytest.mark.tid("T-51", "T-53")
def test_nothing_leaves_before_the_phrase(running):
    assert running.wait(lambda: "ready" in running.states()) and running.card.opened == 0
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 1)
    running.card.say(SECRET * 16_000 * 3 + SILENCE * 40)
    assert running.wait(lambda: running.engine.fed >= 30)
    assert {k for k, _ in running.messages()} == {b"S"} and SECRET * 8 not in running.out.getvalue()
    assert len(running.ear.recent) <= BACK and len(running.ear.step) < 2560


@pytest.mark.tid("T-52")
def test_after_the_phrase_the_sound_is_passed_on_until_told_to_wait(running):
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 1)
    running.card.say(SILENCE * 4 + PHRASE)
    assert running.wait(lambda: any(k == b"H" for k, _ in running.messages()))
    running.card.say(SECRET * FRAME * 10)
    assert running.wait(lambda: sum(k == b"A" for k, _ in running.messages()) == BACK + 10)
    running.order("wait")
    assert running.wait(lambda: running.ear.job == "wait")
    count = len([1 for k, _ in running.messages() if k == b"A"])
    running.card.say(SECRET * FRAME * 20)
    assert running.wait(lambda: running.engine.fed >= 7)
    assert len([1 for k, _ in running.messages() if k == b"A"]) == count and running.card.opened == 1


@pytest.mark.tid("T-54")
def test_closing_forgets_and_closes(running):
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 1)
    running.card.say(SECRET * FRAME * 3)
    running.order("closed")
    assert running.wait(lambda: running.card.closed == 1 and "closed" in running.states())
    assert not running.ear.recent and not running.ear.step and running.ear.frames.empty() and running.engine.resets >= 2


@pytest.mark.tid("T-56")
def test_a_microphone_that_is_refused_is_tried_again(running, monkeypatch):
    monkeypatch.setattr(ear_module, "RETRY", (0.05, 0.05, 0.05))
    running.card.broken = 3
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 1)
    assert "open" not in running.states(), "no claim before sound arrives"
    running.card.say(SILENCE)
    assert running.wait(lambda: "open" in running.states())
    assert running.states()[-2:] == ["lost", "open"] and running.states().count("lost") == 1 and running.card.refreshed == 3


@pytest.mark.tid("T-55")
def test_a_microphone_that_goes_silent_is_opened_again(running, monkeypatch):
    monkeypatch.setattr(ear_module, "STALLED", 0.3)
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 2, 6) and running.card.closed == 1
    assert "lost" in running.states() and running.card.refreshed == 1


@pytest.mark.tid("T-55")
def test_waking_up_after_sleep(running, monkeypatch):
    running.order("wait")
    assert running.wait(lambda: running.card.opened == 1)
    running.card.say(SILENCE * 4 + PHRASE)
    assert running.wait(lambda: running.ear.job == "pass")
    real = time.time
    monkeypatch.setattr(ear_module.time, "time", lambda: real() + 3600)  # the clock of the PC went on, the program did not
    assert running.wait(lambda: "slept" in running.states())
    monkeypatch.setattr(ear_module.time, "time", real)
    assert running.wait(lambda: running.card.opened >= 2, 6)
    assert running.ear.job == "wait", "after sleep it waits for the phrase again"


@pytest.mark.tid("T-57")
def test_the_test_shows_levels_and_no_sound(running):
    running.order("test", sensitivity="low")
    assert running.wait(lambda: running.card.opened == 1)
    running.card.say(SECRET * 1280 * 3 + PHRASE)
    assert running.wait(lambda: sum(k == b"L" for k, _ in running.messages()) == 4)
    kinds = {k for k, _ in running.messages()}
    assert kinds == {b"S", b"L"} and not json.loads(running.messages()[-1][1]).get("heard"), "low sensitivity wants more than 0.95"


class Real:
    """The real process, without a microphone order."""

    def __init__(self):
        self.process = spawn(python_role("ultron.voice.ear"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, memory_mb=400)

    def message(self):
        head = self.process.stdout.read(5)
        return head[:1], self.process.stdout.read(struct.unpack("<I", head[1:])[0])


@pytest.mark.tid("T-53", "T-58")
def test_the_real_process_starts_small_and_without_connections():
    real = Real()
    try:
        started = time.perf_counter()
        kind, content = real.message()
        assert kind == b"S" and json.loads(content)["state"] == "ready", content
        took = time.perf_counter() - started
        process = psutil.Process(real.process.pid)
        time.sleep(1.2)
        try:
            links = process.net_connections() if hasattr(process, "net_connections") else process.connections()
        except (psutil.Error, OSError, NotImplementedError):
            links = []
        memory = process.memory_info().rss / 1024**2
        print(f"ready after {took:.1f} s, {memory:.0f} MB")
        assert not links and memory < 200
        real.process.stdin.write(b'{"do": "stop"}\n')
        real.process.stdin.flush()
        assert real.process.wait(5) == 0
    finally:
        stop(real.process)


@pytest.mark.tid("T-51")
def test_the_real_process_ends_with_the_main_program():
    real = Real()
    assert real.message()[0] == b"S"
    real.process.stdin.close()  # what happens when the main program ends or crashes
    assert real.process.wait(5) == 0


@pytest.mark.tid("T-53")
def test_the_listening_process_cannot_use_any_network():
    code = python_role("ultron.voice.ear")
    code[-1] = code[-1].replace("sys.exit(main())", (
        "import socket, threading; from ultron.voice import ear; ear.WakeEngine = lambda: (_ for _ in ()).throw(ear.UltronError('stop, Sir')); main();\n"
        "for host in ('127.0.0.1', '8.8.8.8', 'example.com'):\n"
        "    try: socket.create_connection((host, 80), 1); print('OPEN', host)\n"
        "    except PermissionError: print('blocked', host)\n"))
    done = subprocess.run(code, capture_output=True, timeout=30, check=False)
    text = done.stdout.decode("utf-8", "replace")
    assert text.count("blocked") == 3 and "OPEN" not in text, (text, done.stderr[-400:])
