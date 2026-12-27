"""Voice with a simulated sound card and provider. The test in tests/e2e uses a virtual microphone."""

import math
import threading
import time
from array import array

import pytest

from ultron.core.errors import UltronError
from ultron.core.events import Notice, VoiceChanged
from ultron.core.types import Mode, Privacy
from ultron.voice.audio import FRAME, RATE, SpeechDetector
from ultron.voice.session import SpokenReply


def sound(seconds, level=6000):
    return array("h", [int(level * math.sin(i / 7)) for i in range(int(RATE * seconds))]).tobytes()


SILENCE = bytes(FRAME * 2)


class FakeCard:
    def __init__(self):
        self.opened, self.closed, self.played, self.on_frame = 0, 0, [], None
        self.play_seconds = 0.0

    def open_microphone(self, on_frame, device):
        self.opened += 1
        self.on_frame = on_frame

    def close_microphone(self):
        self.closed += 1

    def play(self, wav, cancel, device):
        self.played.append(wav)
        cancel.wait(self.play_seconds)

    def say(self, pcm):
        for i in range(0, len(pcm), FRAME * 2):
            self.on_frame(pcm[i : i + FRAME * 2])


@pytest.fixture
def card():
    return FakeCard()


@pytest.fixture
def talk(make_app, provider, card):
    provider.reset()
    app = make_app(audio=card)
    urls = {n: f"{provider.url}/{n}" for n in ("groq", "openai")}
    app.settings.update(lambda s: s.cloud.test_base_urls.update(urls))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "tts_provider", "groq")) and None)
    app.replies = []
    app.on_voice_turn = lambda text, reply: app.replies.append((text, reply))
    return app


def wait(check, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


@pytest.mark.tid("T-33")
def test_voice_is_off_by_default_and_never_opens_the_microphone(talk, card):
    assert not talk.voice.active
    talk.status_text()
    talk.assistant.new_conversation()
    time.sleep(0.3)
    assert card.opened == 0
    talk.set_mode(Mode.LOCAL)
    with pytest.raises(UltronError):
        talk.voice.start()
    assert card.opened == 0


@pytest.mark.tid("T-33")
def test_whole_spoken_question(talk, card, provider):
    talk.voice.start()
    assert card.opened == 1 and talk.voice.active
    card.say(SILENCE * 30 + sound(1.0) + SILENCE * 60)
    assert wait(lambda: talk.replies and card.played)
    text, reply = talk.replies[0]
    assert text == "what is the ram usage" and "RAM" in reply.text
    paths = [r["path"].split("/")[-1] for r in provider.requests]
    assert paths == ["transcriptions", "speech"]
    assert b"Sir" in str(provider.requests[1]["body"]).encode()
    talk.voice.stop()
    assert card.closed == 1


@pytest.mark.tid("T-33")
def test_silence_and_noise_are_never_sent(talk, card, provider):
    talk.voice.start()
    import random

    rng = random.Random(1)
    noise = array("h", [rng.randint(-60, 60) for _ in range(RATE * 4)]).tobytes()
    card.say(SILENCE * 100 + noise)
    card.say(sound(0.06) + SILENCE * 60)
    time.sleep(0.5)
    assert not provider.requests
    talk.voice.stop()


@pytest.mark.tid("T-34")
def test_switching_off_in_mid_sentence(talk, card, provider):
    talk.voice.start()
    card.say(SILENCE * 20 + sound(1.0))
    assert wait(lambda: talk.voice.detector.in_speech)
    started = time.perf_counter()
    talk.voice.stop()
    assert time.perf_counter() - started < 0.2 and card.closed == 1
    card.on_frame(sound(0.02))  # a frame that arrives late
    time.sleep(0.4)
    assert not provider.requests and talk.voice._frames.empty() and not talk.voice.detector.in_speech


@pytest.mark.tid("T-34")
def test_switching_off_while_recognising_and_speaking(talk, card, provider):
    provider.script = ["hang"]
    talk.voice.start()
    card.say(SILENCE * 20 + sound(1.0) + SILENCE * 60)
    assert wait(lambda: provider.requests)
    started = time.perf_counter()
    talk.voice.stop()
    assert time.perf_counter() - started < 0.2
    time.sleep(0.3)
    assert not talk.replies and not card.played
    card.play_seconds = 5
    provider.script = []
    talk.voice.start()
    card.say(SILENCE * 20 + sound(1.0) + SILENCE * 60)
    assert wait(lambda: card.played)
    card.say(sound(1.0) + SILENCE * 60)  # its own voice must not be heard
    count = len(provider.requests)
    talk.voice.stop()
    time.sleep(0.3)
    assert len(provider.requests) == count


@pytest.mark.tid("T-33", "T-20")
def test_local_mode_and_lock_close_the_microphone(talk, card):
    changes = []
    talk.bus.subscribe(VoiceChanged, changes.append)
    talk.voice.start()
    talk.set_mode(Mode.LOCAL)
    assert not talk.voice.active and card.closed == 1 and not changes[-1].active
    talk.set_mode(Mode.AUTO)
    assert not talk.voice.active, "voice must not come back by itself"
    talk.voice.start()
    talk.lock()
    assert not talk.voice.active and card.closed == 2


@pytest.mark.tid("T-33")
def test_quiet_time_switches_voice_off(talk, card, monkeypatch):
    clock = [time.monotonic()]
    seen = []
    talk.bus.subscribe(Notice, seen.append)
    monkeypatch.setattr("ultron.voice.session.time.monotonic", lambda: clock[0])
    talk.voice.start()
    clock[0] += talk.settings.current.voice.auto_off_minutes * 60 + 5
    assert wait(lambda: not talk.voice.active) and card.closed == 1 and any("quiet" in n.text for n in seen)


@pytest.mark.tid("T-27", "T-14")
def test_private_answers_are_not_spoken(talk, card, provider):
    from ultron.core.types import CancelToken

    talk.voice.say(SpokenReply("Your deposit is 4500 dollars", Privacy.PRIVATE), CancelToken())
    said = str(provider.requests[-1]["body"])
    assert "4500" not in said and "Sir" in said
    talk.voice.say(SpokenReply("Paris is the capital of France."), CancelToken())
    assert "Sir" in str(provider.requests[-1]["body"])


@pytest.mark.tid("T-34")
def test_spoken_stop_command(talk, card, provider):
    provider.transcript = "Stop listening."
    talk.voice.start()
    card.say(SILENCE * 20 + sound(1.0) + SILENCE * 60)
    assert wait(lambda: not talk.voice.active) and not talk.replies


@pytest.mark.tid("T-36")
def test_spoken_action_still_asks(talk, card, provider, desktop, person):
    provider.transcript = "open notepad"
    user = person(confirm=False)
    talk.voice_ui = lambda: user
    talk.voice.start()
    card.say(SILENCE * 20 + sound(1.0) + SILENCE * 60)
    assert wait(lambda: talk.replies)
    assert user.confirms and not desktop.calls
    talk.voice.stop()


@pytest.mark.tid("T-14", "T-27")
def test_results_are_spoken_without_file_names(talk, provider, person, tmp_path):
    from ultron.core.types import CancelToken

    (tmp_path / "PRIVATENAME report.txt").write_text("x")
    talk.permissions.add_search_folder(tmp_path)
    talk.voice_ui = lambda: person(confirm=True)

    def spoken(text):
        talk.voice.say(talk._voice_turn(text, CancelToken()), CancelToken())
        return str(provider.requests[-1]["body"])

    assert "Notepad is open, Sir." in spoken("open notepad")
    assert "RAM" in spoken("show system status")
    said = spoken("find my latest report file")
    assert "PRIVATENAME" not in said and "Done, Sir" in said and "PRIVATENAME" in talk.replies[-1][1].text


def test_microphone_failure_is_explained(talk, card):
    from ultron.core.errors import VoiceUnavailable

    def broken(*_):
        raise VoiceUnavailable("I could not open the microphone, Sir.")

    card.open_microphone = broken
    with pytest.raises(VoiceUnavailable):
        talk.voice.start()
    assert not talk.voice.active and threading.active_count() < 30


def test_detector_keeps_the_first_sound():
    detector = SpeechDetector()
    out = None
    pcm = SILENCE * 30 + sound(0.6) + SILENCE * 50
    for i in range(0, len(pcm), FRAME * 2):
        out = detector.feed(pcm[i : i + FRAME * 2]) or out
    assert out and 0.6 < len(out) / 2 / RATE < 2.0
