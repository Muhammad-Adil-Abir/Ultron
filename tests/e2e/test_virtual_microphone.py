"""Real sound path: a virtual sound card plays computer-made speech into ULTRON's real microphone code."""

import os
import shutil
import subprocess
import time

import pytest

from ultron.voice.audio import SoundDevices, read_wav

pytestmark = [pytest.mark.audio, pytest.mark.skipif(shutil.which("pactl") is None or shutil.which("espeak-ng") is None or not os.environ.get("ULTRON_TEST_AUDIO"),
                                                    reason="needs a virtual sound card")]


def sources():
    return subprocess.run(["pactl", "list", "short", "source-outputs"], capture_output=True, text=True, check=True).stdout.strip()


def wait(check, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.tid("T-33", "T-34")
def test_microphone_from_start_to_stop(make_app, provider, tmp_path):
    speech = tmp_path / "speech.wav"
    subprocess.run(["espeak-ng", "-w", str(speech), "-s", "150", "what is the ram usage"], check=True)
    provider.reset()
    app = make_app(audio=SoundDevices())
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "tts_provider", "groq")) and None)
    replies = []
    app.on_voice_turn = lambda text, reply: replies.append(reply.text)
    time.sleep(0.5)
    assert sources() == "", "with voice off, the sound system must show no recording program"
    inputs, outputs = app.audio.devices()
    assert inputs and outputs and sources() == ""
    app.voice.start()
    assert wait(lambda: sources() != ""), "with voice on, the sound system must show ULTRON"
    time.sleep(0.6)
    subprocess.run(["paplay", "--device=speech", str(speech)], check=True)
    assert wait(lambda: replies), "the spoken question must be heard and answered"
    sent = next(r for r in provider.requests if r["path"].endswith("transcriptions"))["form"]["file"]
    pcm, rate, channels = read_wav(sent)
    seconds = len(pcm) / 2 / rate
    print(f"recorded {seconds:.1f} s of speech at {rate} Hz")
    assert (rate, channels) == (16000, 1) and 0.8 < seconds < 5
    assert wait(lambda: any(r["path"].endswith("speech") for r in provider.requests))
    assert wait(app.voice._listening.is_set), "it must listen again after speaking"
    count = len(provider.requests)
    player = subprocess.Popen(["paplay", "--device=speech", str(speech)])
    assert wait(lambda: app.voice.detector.in_speech, 5)
    started = time.perf_counter()
    app.voice.stop()
    took = time.perf_counter() - started
    assert wait(lambda: sources() == "", 2)
    player.wait()
    time.sleep(1)
    print(f"microphone closed in {took * 1000:.0f} ms")
    assert took < 0.2 and len(provider.requests) == count


def phrase_file(tmp_path, number=0):
    import zipfile
    from pathlib import Path

    with zipfile.ZipFile(Path(__file__).resolve().parents[1] / "data" / "wake.zip") as archive:
        name = sorted(n for n in archive.namelist() if n.startswith("phrase/"))[number]
        target = tmp_path / f"phrase-{number}.wav"
        target.write_bytes(archive.read(name))
    return target


@pytest.mark.tid("T-51", "T-52", "T-53", "T-54")
def test_voice_mode_from_the_phrase_to_the_answer(make_app, provider, tmp_path):
    """The real listening process, a real sound system and a spoken phrase."""
    import psutil

    speech = tmp_path / "speech.wav"
    subprocess.run(["espeak-ng", "-w", str(speech), "-s", "150", "what is the ram usage"], check=True)
    provider.reset()
    app = make_app(audio=SoundDevices())
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "tts_provider", "groq"), setattr(s.voice, "follow_up_seconds", 5)) and None)
    replies = []
    app.on_voice_turn = lambda text, reply: replies.append(reply.text)
    mode = app.voice_mode
    assert sources() == "", "with Voice Mode off, the sound system must show no recording program"
    mode.start()
    assert wait(lambda: mode.state == "idle" and mode.microphone) and wait(lambda: sources() != "")
    ear = psutil.Process(mode.listener.process.pid)
    subprocess.run(["paplay", "--device=speech", str(speech)], check=True)  # ordinary speech must not wake it
    time.sleep(1)
    assert mode.state == "idle" and not provider.requests and not ear.net_connections()
    began = time.perf_counter()
    subprocess.run(["paplay", "--device=speech", str(phrase_file(tmp_path))], check=True)
    assert wait(lambda: mode.state == "active", 5), "the spoken phrase must be heard"
    print(f"heard {time.perf_counter() - began:.1f} s after the start of the phrase")
    time.sleep(0.4)
    subprocess.run(["paplay", "--device=speech", str(speech)], check=True)
    assert wait(lambda: replies), "the question after the phrase must be answered"
    sent = [r for r in provider.requests if r["path"].endswith("transcriptions")]
    assert len(sent) == 1
    assert wait(lambda: mode.state == "idle", 20), "after quiet time it must wait for the phrase again"
    count = len(provider.requests)
    subprocess.run(["paplay", "--device=speech", str(speech)], check=True)
    time.sleep(1)
    assert len(provider.requests) == count
    mode.mute()
    assert wait(lambda: sources() == "", 2), "muted means that nobody records"
    mode.unmute()
    assert wait(lambda: sources() != "", 5)
    began = time.perf_counter()
    mode.stop()
    took = time.perf_counter() - began
    assert wait(lambda: sources() == "", 2) and not ear.is_running()
    print(f"stopped in {took * 1000:.0f} ms")
    assert took < 0.5


@pytest.mark.tid("T-53")
def test_the_phrase_in_local_mode_with_a_real_microphone(make_app, provider, tmp_path):
    from ultron.core.types import Mode

    provider.reset()
    app = make_app(audio=SoundDevices())
    app.set_mode(Mode.LOCAL)
    app.voice_mode.start()
    assert wait(lambda: app.voice_mode.microphone)
    subprocess.run(["paplay", "--device=speech", str(phrase_file(tmp_path, 1))], check=True)
    assert wait(lambda: app.voice_mode.state == "typing", 5)
    assert wait(lambda: sources() == "", 3), "nobody listens while the user types"
    assert not provider.requests and not app.cloud.gate_running
    app.voice_mode.stop()


@pytest.mark.tid("T-58")
def test_resources_of_everything_while_waiting(make_app, qtbot, tmp_path):
    """The whole program with its window, in Voice Mode, with a silent microphone and then with room noise."""
    import psutil

    from ultron.interface.main_window import MainWindow

    app = make_app(audio=SoundDevices())
    window = MainWindow(app)
    window.show()
    qtbot.waitExposed(window)
    app.voice_mode.start()
    qtbot.waitUntil(lambda: app.voice_mode.microphone and window.idle_bar.isVisible(), timeout=15000)
    main, ear = psutil.Process(), psutil.Process(app.voice_mode.listener.process.pid)

    def use(seconds):
        def total():
            return [sum(p.cpu_times()[:2]) for p in (main, ear)]

        before, began = total(), time.perf_counter()
        qtbot.wait(int(seconds * 1000))
        took = time.perf_counter() - began
        return [100 * (b - a) / took for a, b in zip(before, total(), strict=True)]

    qtbot.wait(4000)
    silent = use(8)
    noise = tmp_path / "noise.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.02:duration=30", str(noise)], check=True)
    player = subprocess.Popen(["paplay", "--device=speech", str(noise)])
    qtbot.wait(14_000)
    noisy = use(8)
    player.terminate()
    memory = ear.memory_info().rss / 1024**2
    print(f"one processor core: window {silent[0]:.1f}% and listener {silent[1]:.1f}% in silence, {noisy[0]:.1f}% and {noisy[1]:.1f}% with steady noise; listener {memory:.0f} MB")
    assert silent[1] < 3 and noisy[1] < 10 and silent[0] < 5 and memory < 150
    app.voice_mode.stop()
    window.closing = True
    window.idle_bar.hide()
    window.timer.stop()
    window.hide()
    window.deleteLater()


@pytest.mark.tid("T-53")
@pytest.mark.skipif(shutil.which("strace") is None, reason="needs strace")
def test_the_listening_process_connects_only_to_the_sound_system(tmp_path):
    """Linux records every connection attempt of the process, also those of compiled libraries, while it hears the phrase."""
    import json
    import re
    import struct

    from ultron.core.child import python_role

    trace = tmp_path / "trace.txt"
    command = ["strace", "-f", "-qq", "-e", "trace=connect,sendto,sendmsg,openat", "-o", str(trace), *python_role("ultron.voice.ear")]
    ear = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    kinds = []

    def read_until(kind, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            head = ear.stdout.read(5)
            content = ear.stdout.read(struct.unpack("<I", head[1:])[0])
            kinds.append(head[:1])
            if head[:1] == kind and (kind != b"S" or json.loads(content)["state"] == "open"):
                return True
        return False

    ear.stdin.write(b'{"do": "wait"}\n')
    ear.stdin.flush()
    assert read_until(b"S")
    subprocess.Popen(["paplay", "--device=speech", str(phrase_file(tmp_path))])
    assert read_until(b"H"), "it must hear the phrase"
    assert b"A" not in kinds
    ear.stdin.write(b'{"do": "stop"}\n')
    ear.stdin.flush()
    ear.wait(10)
    text = trace.read_text(encoding="utf-8", errors="replace")
    families = set(re.findall(r"sa_family=(AF_\w+)", text))
    written = {name for name in re.findall(r'openat\([^,]+, "([^"]+)", [^)]*O_(?:WRONLY|RDWR)', text) if not name.startswith(("/dev/", "/memfd", "/proc/", "/run/", "/tmp/pulse", "/root/.config/pulse"))}
    print(f"connection families: {sorted(families)}; files opened for writing: {sorted(written)}")
    assert families <= {"AF_UNIX", "AF_LOCAL"} and not written
