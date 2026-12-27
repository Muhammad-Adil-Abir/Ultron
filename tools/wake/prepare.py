"""Builds the training features. python -m tools.wake.prepare KIND"""

import glob
import json
import multiprocessing as mp
import pathlib
import random
import sys

import numpy as np

from tools.wake.sound import END, F2, W, add_noise, clips, colour, finish, noises, rd, rms, room, seg, speed, trim

O = W / "fe"
O.mkdir(exist_ok=True)


def init():
    global F, N, S
    F = F2(1)
    N = noises("train")
    S = sorted(glob.glob(str(W / "snsd/clean_train/*.wav")))


def positive(job):
    i, x, copies = job
    r = random.Random(f"p{i}")
    out = []
    for c in range(copies):
        y = trim(speed(r, x))
        if r.random() < 0.6:
            y = colour(r, y)
        end = len(y)
        y = room(r, y) if r.random() < 0.6 else y
        ref = rms(y)
        before = int(r.uniform(1.9, 2.4) * 16000)
        after = int(0.6 * 16000)
        z = np.zeros(before + end + after, np.float32)
        z[before : before + len(y)] += y[: len(z) - before]
        if r.random() < 0.35:  # someone was talking before
            s = trim(rd(r.choice(S)))
            s = s[-before:] * (ref / rms(s)) * r.uniform(0.3, 1)
            g = int(r.uniform(0.05, 0.5) * 16000)
            k = min(len(s), before - g)
            z[before - g - k : before - g] += s[-k:]
        if r.random() < 0.4:  # the command follows at once
            s = trim(rd(r.choice(S))) * 1.0
            s *= ref / rms(s) * r.uniform(0.6, 1.2)
            g = before + end + int(r.uniform(0.03, 0.4) * 16000)
            k = min(len(s), len(z) - g)
            if k > 0:
                z[g : g + k] += s[:k]
        if r.random() < 0.85:
            z = add_noise(r, z, ref, N, r.uniform(-2, 30))
        e = F.stream(finish(r, z))
        t = before + end
        good = [j for j in range(15, len(e)) if t - 640 <= END(j) <= t + 4200]
        early = [j for j in range(15, len(e)) if END(j) < t - 0.32 * 16000]
        out.append(
            (
                np.stack([e[j - 15 : j + 1] for j in good]).astype(np.float16),
                np.stack([e[j - 15 : j + 1] for j in early[::3]]).astype(np.float16) if early else np.zeros((0, 16, 96), np.float16),
            )
        )
    return np.concatenate([a for a, _ in out]), np.concatenate([b for _, b in out])


def negative(job):
    i, x = job
    r = random.Random(f"n{i}")
    if isinstance(x, str):
        x = rd(x)
    y = x if str(i).startswith("cut") else trim(speed(r, x)) if rms(x) > 5 else x
    if r.random() < 0.5:
        y = colour(r, y)
    if r.random() < 0.5:
        y = room(r, y)
    ref = rms(y)
    z = np.concatenate([np.zeros(int(r.uniform(1.6, 2.2) * 16000), np.float32), y, np.zeros(9600, np.float32)])
    if r.random() < 0.7:
        z = add_noise(r, z, ref, N, r.uniform(-2, 30))
    return F.stream(finish(r, z)).astype(np.float16)


def cut(job):
    i, x = job
    r = random.Random(f"c{i}")
    y = trim(speed(r, x))
    k = int(len(y) * r.uniform(0.36, 0.55))
    f = np.linspace(0, 1, 160, dtype=np.float32)
    if r.random() < 0.7:
        y = y[k:].copy()
        y[:160] *= f  # the name without "hey"
    else:  # "hey" and then something else
        s = trim(rd(r.choice(S)))
        y = np.concatenate([y[:k], s[: int(r.uniform(0.6, 1.6) * 16000)] * (rms(y) / rms(s))])
    return negative((f"cut{i}", y))


def noise(job):
    r = random.Random(f"z{job}")
    z = seg(r, N, 16000 * 20) * r.uniform(0.2, 2)
    if r.random() < 0.3:
        z = z + seg(r, N, len(z))
    return F.stream(finish(r, z)).astype(np.float16)


if __name__ == "__main__":
    kind = sys.argv[1]
    pool = mp.Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 2, init)
    if kind.startswith("pos") or kind in ("glass", "mirror"):
        c = [a for a, t, _ in clips(kind.removesuffix("_more")) if len(t.split()) == 2]
        P, Q = [], []
        for a, b in pool.imap(positive, [(f"{kind}{i}", x, 3) for i, x in enumerate(c)], 8):
            P.append(a)
            Q.append(b)
        np.savez(O / f"{kind}.npz", p=np.concatenate(P), q=np.concatenate(Q))
        print(kind, len(c), np.concatenate(P).shape, np.concatenate(Q).shape)
    else:
        if kind.startswith("neg"):
            J = [(f"{kind}{i}{c}", x) for i, (x, t, _) in enumerate(clips(kind)) for c in range(2)]
            f = negative
        elif kind.startswith("cut"):
            J = [(f"{kind}{i}{c}", x) for i, (x, t, _) in enumerate(clips("pos" + kind[3:])) if len(t.split()) == 2 for c in range(3)]
            f = cut
        elif kind == "real2":
            old = set(open(O / "first9000.txt").read().split())
            U = [p for p in sorted(glob.glob(str(W / "snsd/clean_train/*.wav"))) if pathlib.Path(p).name not in old]
            random.Random(2).shuffle(U)
            U = U[:12000]
            J = [("r2" + p, p) for p in U]
            f = negative
        elif kind == "real":
            U = sorted(glob.glob(str(W / "snsd/clean_train/*.wav")))
            random.Random(1).shuffle(U)
            U = U[:5000]
            json.dump([pathlib.Path(p).name for p in U], open(O / "real-used.json", "w"))
            J = [(p, p) for p in U]
            f = negative
        else:
            J = list(range(400))
            f = noise
        E = list(pool.imap(f, J, 8))
        np.savez(O / f"{kind}.npz", e=np.concatenate(E), n=np.array([len(x) for x in E]))
        print(kind, len(E), sum(len(x) for x in E) * 0.08 / 3600, "h")
