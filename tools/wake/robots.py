"""Held-out speech from five unrelated speech programs, never used for training."""

import itertools
import pathlib
import subprocess
import tempfile
import wave

import numpy as np

from tools.wake.common import WORK

O = WORK / "syn"
T = pathlib.Path(tempfile.mkdtemp())


def rd(p):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-ar", "16000", "-ac", "1", str(T / "o.wav")], check=True)
    w = wave.open(str(T / "o.wav"))
    return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def espeak(v, s, t):
    subprocess.run(["espeak-ng", "-v", v, "-s", str(s), "-w", str(T / "a.wav"), t], check=True, capture_output=True)
    return rd(T / "a.wav")


def flite(v, s, t):
    subprocess.run(["flite", "-voice", v, "--setf", f"duration_stretch={s}", "-t", t, "-o", str(T / "a.wav")], check=True)
    return rd(T / "a.wav")


def pico(v, s, t):
    subprocess.run(["pico2wave", "-l", v, "-w", str(T / "a.wav"), f'<speed level="{s}">{t}</speed>'], check=True)
    return rd(T / "a.wav")


def fest(v, s, t):
    subprocess.run(
        ["text2wave", "-eval", f"({v})", "-eval", f"(Parameter.set 'Duration_Stretch {s})", "-o", str(T / "a.wav")],
        input=t,
        text=True,
        check=True,
        capture_output=True,
    )
    return rd(T / "a.wav")


V = []
for v in [
    "en-us",
    "en-gb",
    "en-gb-scotland",
    "en-gb-x-rp",
    "en-gb-x-gbcwmd",
    "en-029",
    "en-us+f2",
    "en-gb+f3",
    "en-us+m3",
    "en-gb+m5",
    "mb-us1",
    "mb-us2",
    "mb-us3",
    "mb-en1",
]:
    V += [(espeak, "espeak", v, s) for s in (130, 165)]
for v in ["kal16", "awb", "rms", "slt"]:
    V += [(flite, "flite", v, s) for s in (0.95, 1.25)]
for v in ["en-US", "en-GB"]:
    V += [(pico, "pico", v, s) for s in (85, 110)]
for v in ["voice_kal_diphone", "voice_rab_diphone", "voice_don_diphone", "voice_cmu_us_slt_arctic_hts"]:
    V += [(fest, "festival", v, s) for s in (1, 1.2)]


def make(name, texts):
    a, t, vs = [], [], []
    for (f, e, v, s), x in itertools.product(V, texts):
        try:
            w = f(v, s, x)
        except Exception as ex:
            print("skip", e, v, type(ex).__name__)
            continue
        if len(w) < 3000:
            print("short", e, v)
            continue
        a.append(w)
        t.append(x)
        vs.append(f"{e}:{v}:{s}")
    np.savez(O / f"{name}.npz", a=np.concatenate(a), n=np.array([len(x) for x in a]), t=np.array(t), v=np.array(vs))
    print(name, len(a), sorted({x.split(":")[0] for x in vs}))


make("rpos", ["Hey Ultron", "Hey, Ultron!", "Hey ultron. What time is it?"])
make(
    "rneg",
    [
        "Ultron",
        "Hey Elton",
        "Hey electron",
        "Hey neutron",
        "Hey there",
        "Hey Jarvis",
        "OK Google",
        "Ultra",
        "Hey Walter",
        "The electron beam",
        "Hey children",
        "I will be there at nine",
        "Please open the window",
    ],
)
