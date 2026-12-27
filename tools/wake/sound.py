"""Mixes phrases with rooms and noise, and turns the result into features exactly as the running program sees them."""

import glob
import pathlib
import wave

import numpy as np
import onnxruntime as ort
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

from tools.wake.common import WORK

R = WORK / "openwakeword" / "resources" / "models"


class Feat:
    def __init__(s, threads=2):
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        s.mel = ort.InferenceSession(str(R / "melspectrogram.onnx"), o)
        s.emb = ort.InferenceSession(str(R / "embedding_model.onnx"), o)

    def __call__(s, pcm):  # int16-range float or int16, 1D  -> (n,96), one row per 80 ms
        m = s.mel.run(None, {"input": pcm.astype(np.float32)[None]})[0].reshape(-1, 32) / 10 + 2
        n = (len(m) - 76) // 8 + 1
        if n < 1:
            return np.zeros((0, 96), np.float32)
        w = np.lib.stride_tricks.sliding_window_view(m, (76, 32))[::8, 0][:n]
        out = [s.emb.run(None, {"input_1": w[i : i + 64, ..., None].astype(np.float32)})[0].reshape(-1, 96) for i in range(0, n, 64)]
        return np.concatenate(out)


W = WORK


def rd(p):
    w = wave.open(str(p))
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    r = w.getframerate()
    c = w.getnchannels()
    if c > 1:
        x = x.reshape(-1, c).mean(1)
    if r != 16000:
        g = np.gcd(r, 16000)
        x = resample_poly(x, 16000 // g, r // g)
    return x.astype(np.float32)


def clips(name):
    z = np.load(W / f"syn/{name}.npz")
    a, n, ts, vs = z["a"], z["n"], z["t"], z["v"]
    e = np.cumsum(n)
    return [(a[b - k : b].astype(np.float32), str(t), str(v)) for b, k, t, v in zip(e, n, ts, vs)]


class F2(Feat):
    def stream(s, x):  # one call for every 80 ms, as at run time
        w = np.lib.stride_tricks.sliding_window_view(x.astype(np.float32), 1760)[::1280]
        m = np.concatenate([s.mel.run(None, {"input": v[None]})[0].reshape(-1, 32) for v in w]) / 10 + 2
        n = (len(m) - 76) // 8 + 1
        if n < 1:
            return np.zeros((0, 96), np.float32)
        v = np.lib.stride_tricks.sliding_window_view(m, (76, 32))[::8, 0][:n]
        return np.concatenate(
            [s.emb.run(None, {"input_1": v[i : i + 64, ..., None].astype(np.float32)})[0].reshape(-1, 96) for i in range(0, n, 64)]
        )


END = lambda i: (76 + 8 * i) * 160 + 240  # sample at which step i has heard everything it uses


def trim(x):
    f = 160
    e = np.sqrt(np.add.reduceat(x**2, np.arange(0, len(x), f)) / f + 1)
    on = np.where(e > max(e.max() * 0.03, 40))[0]
    return x[on[0] * f : (on[-1] + 1) * f]


def room(r, x):
    t = r.uniform(0.08, 0.6)
    n = int(16000 * t)
    ir = np.random.default_rng(r.getrandbits(32)).normal(size=n) * np.exp(-6.9 * np.arange(n) / n)
    ir[: int(r.uniform(16, 200))] = 0
    ir *= r.uniform(0.15, 0.9) / np.sqrt((ir**2).sum())
    ir[0] = 1
    return fftconvolve(x, ir)[: len(x) + min(n, 3200)].astype(np.float32)


def colour(r, x):
    lo, hi = r.uniform(40, 260), r.uniform(3200, 7600)
    y = sosfilt(butter(1, [lo, hi], "band", fs=16000, output="sos"), x)
    return ((1 - (a := r.random())) * x + a * y).astype(np.float32)


def speed(r, x):
    d = r.choice([88, 92, 95, 98, 100, 102, 105, 108, 113])
    return resample_poly(x, 100, d).astype(np.float32)


def noises(split):
    return {pathlib.Path(p).stem: rd(p) for p in sorted(glob.glob(str(W / f"snsd/noise_{split}/*.wav")))}


def seg(r, pool, n):
    x = pool[r.choice(sorted(pool))]
    if len(x) < n + 1:
        x = np.tile(x, n // len(x) + 2)
    s = r.randrange(len(x) - n)
    return x[s : s + n]


def rms(x):
    return float(np.sqrt((x**2).mean() + 1e-3))


def add_noise(r, x, ref, pool, snr):
    n = seg(r, pool, len(x))
    return x + n * (ref / rms(n) / 10 ** (snr / 20))


def finish(r, x, level=None):
    level = level or 10 ** r.uniform(2.5, 4.4)
    x = x * (level / max(1, np.abs(x).max()))
    x = x + np.random.default_rng(r.getrandbits(32)).normal(size=len(x)) * r.choice([0, 0.5, 2, 6])
    return np.clip(np.round(x), -32768, 32767)
