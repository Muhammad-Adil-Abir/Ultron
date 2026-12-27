"""Voice Mode through the sound system of the computer, on Linux and with the Windows files: what the program plays comes back
through the microphone. Needs a loudspeaker that is connected to the microphone, for example a virtual one."""

import io
import os
import time
import wave
import zipfile
from pathlib import Path

import pytest

from ultron.core.types import CancelToken, Mode
from ultron.voice.audio import SoundDevices, make_wav

pytestmark = [pytest.mark.audio, pytest.mark.skipif(not os.environ.get("ULTRON_TEST_LOOPBACK"), reason="needs a loudspeaker that feeds the microphone")]


def recording(kind, number):
    with zipfile.ZipFile(Path(__file__).resolve().parents[1] / "data" / "wake.zip") as archive:
        data = archive.read(sorted(n for n in archive.namelist() if n.startswith(kind + "/"))[number])
    with wave.open(io.BytesIO(data)) as file:
        pcm = file.readframes(file.getnframes())
    return make_wav(bytes(3200) + pcm + bytes(16000))


def play(wav):
    SoundDevices().play(wav, CancelToken(), "")


def wait(check, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.tid("T-51", "T-52", "T-54")
def test_phrase_question_answer_and_mute(make_app, provider):
    provider.reset()
    app = make_app(audio=SoundDevices())
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "speak_replies", False), setattr(s.voice, "follow_up_seconds", 5)) and None)
    replies, mode = [], app.voice_mode
    app.on_voice_turn = lambda text, reply: replies.append(reply.text)
    mode.start()
    assert wait(lambda: mode.state == "idle" and mode.microphone, 20)
    for number in (1, 3, 4):  # ordinary sentences
        play(recording("other", number))
    assert mode.state == "idle" and not provider.requests
    heard = 0
    for number in range(3):
        play(recording("phrase", number))
        if wait(lambda: mode.state == "active", 3):
            heard += 1
            if heard == 1:
                play(recording("other", 5))
                assert wait(lambda: replies, 15)
        mode.finish()
        assert wait(lambda: mode.state == "idle" and mode.microphone, 5)
    print(f"heard {heard} of 3 phrases through the sound system")
    assert heard == 3
    mode.mute()
    count = len(provider.requests)
    play(recording("phrase", 0))
    time.sleep(0.5)
    assert mode.state == "muted" and not mode.microphone and len(provider.requests) == count
    began = time.perf_counter()
    mode.stop()
    print(f"stopped in {(time.perf_counter() - began) * 1000:.0f} ms")
    assert mode.state == "off"


@pytest.mark.tid("T-53")
def test_local_mode(make_app, provider):
    provider.reset()
    app = make_app(audio=SoundDevices())
    app.set_mode(Mode.LOCAL)
    app.voice_mode.start()
    assert wait(lambda: app.voice_mode.microphone, 20)
    play(recording("phrase", 0))
    assert wait(lambda: app.voice_mode.state == "typing", 5) and wait(lambda: not app.voice_mode.microphone, 3)
    assert not provider.requests and not app.cloud.gate_running
    app.voice_mode.stop()
