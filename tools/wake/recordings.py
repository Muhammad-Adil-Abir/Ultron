"""Builds long test recordings. Nothing in them was used for training: other voices, other speakers, other noises."""

import glob
import json
import pathlib
import random
import sys

import numpy as np

from tools.wake.sound import W, add_noise, clips, noises, rd, rms, room, trim

S = W / "st"
S.mkdir(exist_ok=True)
N = noises("test")


def save(name, x, marks):
    (S / f"{name}.pcm").write_bytes(np.clip(np.round(x), -32768, 32767).astype("<i2").tobytes())
    json.dump({"seconds": len(x) / 16000, "marks": marks}, open(S / f"{name}.json", "w"))
    print(name, round(len(x) / 16000 / 60, 1), "min", len(marks))


def phrases(name, items, snr, seed, reverb=False):
    r = random.Random(seed)
    out, marks, at = [], [], 0
    for x, t, v in items:
        x = trim(x)
        x = x * (10 ** r.uniform(3.2, 4.0) / np.abs(x).max())
        n = len(x)
        if reverb:
            q = random.Random(r.random())
            y = room(q, x)
        else:
            y = x
        z = np.zeros(int(1.6 * 16000) + len(y) + int(1.7 * 16000), np.float32)
        s = int(1.6 * 16000)
        z[s : s + len(y)] = y
        z = add_noise(r, z, rms(x), N, snr) if snr is not None else z + np.random.default_rng(r.getrandbits(30)).normal(size=len(z)) * 3
        out.append(z)
        marks.append([round((at + s) / 16000, 3), round((at + s + n) / 16000, 3), t, v])
        at += len(z)
    save(name, np.concatenate(out), marks)


def talk(name, items, seed, noise=False):
    r = random.Random(seed)
    marks, at = [], 0
    with open(S / f"{name}.pcm", "wb") as f:
        for x, t, v in items:
            if isinstance(x, str):
                x = rd(x)
            x = x * (10 ** r.uniform(3.2, 4.1) / max(1, np.abs(x).max()))
            z = np.concatenate([x, np.zeros(int(r.uniform(0.2, 0.6) * 16000), np.float32)])
            z = z + np.random.default_rng(r.getrandbits(30)).normal(size=len(z)).astype(np.float32) * 3
            if noise and r.random() < 0.5:
                z = add_noise(r, z, rms(x), N, r.uniform(5, 25))
            f.write(np.clip(np.round(z), -32768, 32767).astype("<i2").tobytes())
            marks.append([round(at / 16000, 3), round((at + len(x)) / 16000, 3), t, v])
            at += len(z)
    json.dump({"seconds": at / 16000, "marks": marks}, open(S / f"{name}.json", "w"))
    print(name, round(at / 16000 / 60, 1), "min", len(marks), flush=True)


if __name__ == "__main__":
    if "phrases" in sys.argv:
        P = [c for c in clips("tpos") if len(c[1].split()) == 2]
        R = [c for c in clips("rpos") if "time" not in c[1]]
        for tag, snr, rev in (
            ("quiet", None, False),
            ("20dB", 20, False),
            ("10dB", 10, False),
            ("5dB", 5, False),
            ("0dB", 0, False),
            ("room", 15, True),
        ):
            phrases(f"pos-voices-{tag}", P, snr, tag + "v", rev)
            phrases(f"pos-robots-{tag}", R, snr, tag + "r", rev)
        phrases("pos-command", [c for c in clips("tpos") if len(c[1].split()) > 2], 20, "cmd")
        talk("neg-near", clips("tneg") + clips("rneg"), "near")
    used = set(json.load(open(W / "fe/real-used.json")))
    talk("neg-people", [(p, "speech", pathlib.Path(p).stem) for p in sorted(glob.glob(str(W / "snsd/clean_test/*.wav")))], "people")
    talk(
        "neg-people2",
        [
            (p, "speech", pathlib.Path(p).stem)
            for p in sorted(glob.glob(str(W / "snsd/clean_train/*.wav")))
            if pathlib.Path(p).name not in used
        ][:3500],
        "people2",
        noise=True,
    )
    talk("neg-otherwords", [(p, pathlib.Path(p).parent.name, "person") for p in sorted(glob.glob(str(W / "pv/audio/*/*.wav")))], "words")
    r = random.Random(5)
    z = []
    for n in sorted(N):
        z.append(N[n] * r.uniform(0.5, 1.5))
    save("neg-noise", np.concatenate(z), [])
    talk(
        "neg-home",
        [
            (p, "sound " + m, "esc")
            for p, m in (
                (str(W / "esc/audio" / l.split(",")[0]), l.split(",")[3]) for l in open(W / "esc/meta/esc50.csv").read().split()[1:]
            )
        ],
        "home",
    )
