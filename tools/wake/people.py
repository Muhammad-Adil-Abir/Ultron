"""Does the training method work for real people? Two other phrases, trained the same way with computer voices, tested with recordings of people."""

import glob
import random
import sys

import numpy as np

from tools.wake.sound import F2, W, add_noise, noises, rd, rms, trim
from tools.wake.train import apply

z = np.load(sys.argv[1])
target = sys.argv[2]
n = len([k for k in z if k[0] == "w"])
p = [(z[f"w{i}"], z[f"b{i}"]) for i in range(n)]
F = F2(1)
N = noises("test")


def best(x, snr=None, seed=0):
    r = random.Random(seed)
    x = x * (9000 / np.abs(x).max())
    y = np.concatenate([np.zeros(30000, np.float32), x, np.zeros(16000, np.float32)])
    y = add_noise(r, y, rms(trim(x)), N, snr) if snr is not None else y + np.random.default_rng(seed).normal(size=len(y)) * 3
    return apply(p, z["mu"], z["sd"], F.stream(y)).max()


for snr in (None, 10):
    s = np.array([best(rd(f), snr, i) for i, f in enumerate(sorted(glob.glob(str(W / f"pv/audio/{target}/*.wav"))))])
    print(target, "people, noise", snr, [(L, round((s >= L).mean() * 100, 1)) for L in (0.4, 0.6, 0.9)], "% of", len(s), flush=True)
o = [f for f in sorted(glob.glob(str(W / "pv/audio/*/*.wav"))) if f"/{target}/" not in f][::3]
s = np.array([best(rd(f), None, i) for i, f in enumerate(o)])
print("other words by people:", [(L, int((s >= L).sum())) for L in (0.4, 0.6, 0.9)], "of", len(s))
