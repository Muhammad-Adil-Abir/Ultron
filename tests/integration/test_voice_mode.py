"""Voice Mode: the switch, the phrase, the conversation and the way back. The listening process is a stand-in here;
the real one is tested in tests/integration/test_ear.py and, with a virtual microphone, in tests/e2e."""

import time

import pytest

from tests.integration.test_voice import FRAME, SILENCE, FakeCard, sound, wait
from ultron.core.errors import VoiceUnavailable
from ultron.core.events import Notice, VoiceModeChanged
from ultron.core.types import Mode


class FakeEar:
    made = []

    def __init__(self):
        self.orders, self.closed, self.say, self.device = [], 0, None, None
        self.process = object()
        FakeEar.made.append(self)

    @property
    def running(self):
        return not self.closed

    def start(self, on_message, device, sensitivity):
        self.say, self.device, self.sensitivity = on_message, device, sensitivity
        self.say("S", {"state": "ready"})

    def order(self, what, **more):
        self.orders.append(what or more)
        if what in ("wait", "test", "pass"):
            self.say("S", {"state": "open"})
        elif what == "closed":
            self.say("S", {"state": "closed"})

    def close(self):
        self.closed += 1

    def phrase(self, score=0.97):
        self.say("H", {"score": score})

    def talk(self, pcm):
        for i in range(0, len(pcm), FRAME * 2):
            self.say("A", pcm[i : i + FRAME * 2])


@pytest.fixture
def card():
    return FakeCard()


@pytest.fixture
def talk(make_app, provider, card):
    provider.reset()
    FakeEar.made = []
    app = make_app(audio=card, listener=FakeEar)
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "tts_provider", "groq")) and None)
    app.replies, app.states, app.notes = [], [], []
    app.on_voice_turn = lambda text, reply: app.replies.append((text, reply))
    app.bus.subscribe(VoiceModeChanged, lambda e: app.states.append((e.state, e.microphone)))
    app.bus.subscribe(Notice, lambda n: app.notes.append(n.text))
    return app


def ear():
    return FakeEar.made[-1]


QUESTION = SILENCE * 20 + sound(1.0) + SILENCE * 60


@pytest.mark.tid("T-51")
def test_off_means_that_nothing_listens(talk, card):
    time.sleep(0.2)
    assert talk.voice_mode.state == "off" and not FakeEar.made and card.opened == 0
    talk.voice_mode.finish()
    talk.voice_mode.unmute()
    talk.voice_mode.talk()
    assert not FakeEar.made and talk.voice_mode.state == "off"
    talk.voice_mode.start()
    assert ear().running
    talk.voice_mode.stop()
    assert ear().closed == 1 and not talk.voice_mode.on and not talk.voice_mode.microphone and card.opened == 0
    ear().phrase()  # a late message from a process that is ending
    ear().talk(QUESTION)
    assert talk.voice_mode.state == "off" and not talk.voice.active


@pytest.mark.tid("T-51")
def test_voice_mode_is_never_remembered(talk, home):
    talk.voice_mode.start()
    assert "voice_mode" not in home.settings_file.read_text(encoding="utf-8")
    talk.close()
    from ultron.app import Application

    again = Application(home, listener=FakeEar)
    try:
        assert not again.voice_mode.on and len(FakeEar.made) == 1
    finally:
        again.close()


@pytest.mark.tid("T-52")
def test_phrase_question_answer_and_back_to_waiting(talk, card, provider):
    talk.settings.update(lambda s: setattr(s.voice, "follow_up_seconds", 5))
    talk.voice_mode.start()
    assert talk.voice_mode.state == "idle" and talk.voice_mode.microphone and ear().orders[-1] == "wait"
    ear().talk(QUESTION)  # nothing may be used before the phrase, even if it arrived
    time.sleep(0.3)
    assert not provider.requests and not talk.voice.active
    ear().phrase()
    assert talk.voice_mode.state == "active" and talk.voice.active and talk.voice.woken
    ear().talk(QUESTION)
    assert wait(lambda: talk.replies and card.played)
    assert talk.replies[0][0] == "what is the ram usage" and card.opened == 0, "the listening process already holds the microphone"
    assert wait(lambda: talk.voice_mode.state == "idle", 9) and not talk.voice.active
    assert ear().orders[-1] == "wait" and len(FakeEar.made) == 1
    count = len(provider.requests)
    ear().talk(QUESTION)
    time.sleep(0.3)
    assert len(provider.requests) == count
    ear().phrase()  # and again
    assert talk.voice_mode.state == "active"


@pytest.mark.tid("T-52")
def test_sound_that_comes_before_the_session_is_ready_is_kept(talk, provider, monkeypatch):
    talk.voice_mode.start()
    began = talk.voice.start

    def slow(source, **more):
        ear().talk(SILENCE * 5 + sound(0.6))
        began(source, **more)

    monkeypatch.setattr(talk.voice, "start", slow)
    ear().phrase()
    ear().talk(sound(0.4) + SILENCE * 60)
    assert wait(lambda: talk.replies)
    from ultron.voice.audio import read_wav

    pcm, rate, _ = read_wav(provider.requests[0]["form"]["file"])
    assert len(pcm) / 2 / rate > 1.0


@pytest.mark.tid("T-52")
@pytest.mark.parametrize(("heard", "asked"), [("Hey Ultron, what is the RAM usage?", "what is the RAM usage?"), ("tron what is the ram usage", "what is the ram usage"),
                                             ("Neutron stars are heavy", "Neutron stars are heavy"), ("Tell me about Tron", "Tell me about Tron")])
def test_the_phrase_is_not_part_of_the_question(talk, provider, heard, asked):
    provider.transcript = heard
    seen = []
    talk.voice.handler = lambda text, cancel: seen.append(text) or (_ for _ in ()).throw(VoiceUnavailable("enough, Sir"))
    talk.voice_mode.start()
    ear().phrase()
    ear().talk(QUESTION)
    assert wait(lambda: seen) and seen == [asked]


@pytest.mark.tid("T-52")
def test_goodbye_waits_again_and_stop_listening_switches_off(talk, provider):
    provider.transcript = "Thank you, that's all."
    talk.voice_mode.start()
    ear().phrase()
    ear().talk(QUESTION)
    assert wait(lambda: talk.voice_mode.state == "idle") and not talk.replies
    provider.transcript = "Stop listening."
    ear().phrase()
    ear().talk(QUESTION)
    assert wait(lambda: talk.voice_mode.state == "off") and ear().closed == 1 and not talk.replies


@pytest.mark.tid("T-53")
def test_local_mode_hears_the_phrase_but_sends_nothing(talk, provider):
    talk.set_mode(Mode.LOCAL)
    talk.voice_mode.start()
    assert talk.voice_mode.state == "idle"
    ear().phrase()
    assert talk.voice_mode.state == "typing" and not talk.voice.active and ear().orders[-1] == "closed" and not talk.voice_mode.microphone
    ear().talk(QUESTION)
    time.sleep(0.3)
    assert not provider.requests and not talk.cloud.gate_running and any("type" in n for n in talk.notes)
    talk.voice_mode.finish()
    assert talk.voice_mode.state == "idle" and ear().orders[-1] == "wait"


@pytest.mark.tid("T-53", "T-20")
def test_changing_to_local_mode_ends_the_conversation(talk, provider):
    talk.voice_mode.start()
    ear().phrase()
    ear().talk(SILENCE * 20 + sound(1.0))
    talk.set_mode(Mode.LOCAL)
    assert wait(lambda: talk.voice_mode.state == "idle") and not talk.voice.active
    ear().talk(SILENCE * 80)
    time.sleep(0.3)
    assert not provider.requests


@pytest.mark.tid("T-54")
def test_mute_closes_the_microphone_at_every_moment(talk, provider):
    talk.voice_mode.start()
    talk.voice_mode.mute()
    assert talk.voice_mode.state == "muted" and not talk.voice_mode.microphone and ear().orders[-1] == "closed"
    ear().phrase()
    assert talk.voice_mode.state == "muted" and not talk.voice.active
    talk.voice_mode.unmute()
    assert talk.voice_mode.state == "idle" and ear().orders[-1] == "wait"
    ear().phrase()
    ear().talk(SILENCE * 20 + sound(1.0))
    started = time.perf_counter()
    talk.voice_mode.mute()
    assert time.perf_counter() - started < 0.2 and not talk.voice.active and talk.voice_mode.state == "muted"
    ear().talk(SILENCE * 80)
    time.sleep(0.3)
    assert not provider.requests
    talk.voice_mode.unmute()
    assert talk.voice_mode.state == "idle", "a talk never continues by itself"


@pytest.mark.tid("T-55")
def test_sleep_and_a_locked_pc_close_the_microphone(talk, provider):
    talk.voice_mode.start()
    ear().phrase()
    talk.voice_mode.hold("sleep")
    talk.voice_mode.hold("locked")
    assert talk.voice_mode.state == "paused" and not talk.voice.active and ear().orders[-1] == "closed"
    talk.voice_mode.release("sleep")
    assert talk.voice_mode.state == "paused", "still locked"
    talk.voice_mode.release("locked")
    assert talk.voice_mode.state == "idle" and ear().orders[-1] == "wait"
    talk.voice_mode.mute()
    talk.voice_mode.hold("sleep")
    talk.voice_mode.release("sleep")
    assert talk.voice_mode.state == "muted", "waking up must not unmute"


@pytest.mark.tid("T-55")
def test_sleep_noticed_by_the_listening_process(talk):
    talk.voice_mode.start()
    ear().phrase()
    assert talk.voice.active
    ear().say("S", {"state": "slept"})
    assert talk.voice_mode.state == "idle" and not talk.voice.active


@pytest.mark.tid("T-56")
def test_a_missing_or_forbidden_microphone_is_explained_and_tried_again(talk):
    talk.voice_mode.start()
    ear().say("S", {"state": "lost", "detail": "Error opening RawInputStream: Unanticipated host error [PaErrorCode -9999]"})
    assert talk.voice_mode.state == "idle" and not talk.voice_mode.microphone
    assert "privacy settings" in talk.voice_mode.words() and "Sir" in talk.voice_mode.words()
    ear().say("S", {"state": "open"})
    assert talk.voice_mode.microphone and "Hey, ULTRON" in talk.voice_mode.words()


@pytest.mark.tid("T-56")
def test_a_broken_listening_process_is_started_again_but_not_for_ever(talk):
    talk.voice_mode.start()
    for number in range(2):
        old = ear()
        old.say("END", old.process)
        assert len(FakeEar.made) == number + 2 and talk.voice_mode.state == "idle"
    ear().say("END", ear().process)
    assert talk.voice_mode.state == "off" and len(FakeEar.made) == 3 and any("Sir" in n for n in talk.notes)


@pytest.mark.tid("T-56")
def test_a_listening_process_that_cannot_start(make_app, card):
    class Broken(FakeEar):
        def start(self, *_):
            raise OSError("no such file")

    app = make_app(audio=card, listener=Broken)
    with pytest.raises(VoiceUnavailable):
        app.voice_mode.start()
    assert app.voice_mode.state == "off"


@pytest.mark.tid("T-52", "T-30")
def test_a_locked_vault_asks_for_the_password_first(talk, provider):
    from tests.conftest import PASSWORD

    talk.voice_mode.start()
    talk.lock()
    assert talk.voice_mode.state == "idle", "waiting for the phrase needs nothing from the vault"
    ear().phrase()
    assert talk.voice_mode.state == "typing" and any("vault is locked" in n for n in talk.notes)
    talk.unlock(PASSWORD)
    talk.voice_mode.talk()
    assert talk.voice_mode.state == "active" and talk.voice.active and ear().orders[-1] == "pass"


@pytest.mark.tid("T-30", "T-52")
def test_the_vault_still_locks_while_waiting_unless_the_user_chose_otherwise(talk, monkeypatch):
    talk.voice_mode.start()
    monkeypatch.setattr(talk, "seconds_to_lock", lambda: 0.0)
    talk.settings.update(lambda s: setattr(s.voice, "keep_vault_open", True))
    assert not talk.lock_if_idle() and talk.vault.unlocked
    talk.settings.update(lambda s: setattr(s.voice, "keep_vault_open", False))
    assert talk.lock_if_idle() and not talk.vault.unlocked and talk.voice_mode.state == "idle"


@pytest.mark.tid("T-57")
def test_trying_the_phrase_passes_nothing_on(talk, provider):
    levels = []
    talk.voice_mode.start(test=levels.append)
    assert talk.voice_mode.state == "testing" and ear().orders[-1] == "test"
    ear().say("L", {"score": 0.9, "loud": 0.3, "heard": True})
    ear().phrase()
    ear().talk(QUESTION)
    time.sleep(0.2)
    assert len(levels) == 1 and not talk.voice.active and not provider.requests
    talk.voice_mode.hold("sleep")
    assert talk.voice_mode.state == "off" and ear().closed == 1


def test_sensitivity_reaches_the_listening_process(talk):
    talk.voice_mode.start()
    talk.settings.update(lambda s: setattr(s.voice, "wake_sensitivity", "low"))
    assert {"sensitivity": "low"} in ear().orders


@pytest.mark.tid("T-52")
def test_talk_now_button_works_while_waiting(talk, card):
    talk.voice_mode.start()
    talk.voice_mode.talk()
    assert talk.voice_mode.state == "active" and talk.voice.active and card.opened == 0
    talk.voice_mode.type_instead()
    assert talk.voice_mode.state == "typing" and not talk.voice.active and not talk.voice_mode.microphone
