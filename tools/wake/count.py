"""Counts hits and false alarms from saved scores. An alarm needs one score over the limit; then two seconds of rest, as in the program."""

import collections
import json
import pathlib
import sys

import numpy as np

from tools.wake.common import WORK

S = WORK / "st"
STEP = 0.08


def events(s, limit, rest=25):
    out = []

    idx = np.where(s >= limit)[0]
    last = -(10**9)
    for k in idx:
        if k - last >= rest:
            out.append((k + 1) * STEP)
            last = k
    return out


def positives(d, name, limit):
    s = np.fromfile(d / f"{name}.f32", "<f4")
    m = json.load(open(S / f"{name}.json"))["marks"]
    hit = 0
    late = []
    by = collections.defaultdict(lambda: [0, 0])
    for a, b, t, v in m:
        i, j = int((a + 0.25) / STEP), int((b + 1.0) / STEP) + 1
        w = np.where(s[i:j] >= limit)[0]
        ok = len(w) > 0
        hit += ok
        g = v.split(":")[0] if ":" in v else v.split("+")[0][:2]
        by[g][0] += ok
        by[g][1] += 1
        if ok:
            late.append((i + w[0] + 1) * STEP - b)
    return hit, len(m), late, by


def negatives(d, name, limit):
    s = np.fromfile(d / f"{name}.f32", "<f4")
    j = json.load(open(S / f"{name}.json"))
    ev = events(s, limit)
    who = collections.Counter()
    for t in ev:
        for a, b, x, v in j["marks"]:
            if a + 0.2 <= t <= b + 0.6:
                who[x] += 1
                break
    return len(ev), j["seconds"] / 3600, who


if __name__ == "__main__":
    d = pathlib.Path(sys.argv[1])
    names = sorted(p.stem for p in d.glob("*.f32"))
    for L in map(float, sys.argv[2].split(",")):
        print("--- limit", L)
        for n in names:
            if n.startswith("pos"):
                h, k, late, by = positives(d, n, L)
                print(
                    f"{n:22s} found {h}/{k} = {h / k * 100:.1f}%  after the phrase: median {np.median(late) if late else 0:.2f} s",
                    dict(by) if "v" in sys.argv else "",
                )
            else:
                c, hr, who = negatives(d, n, L)
                print(f"{n:22s} {c} false in {hr:.2f} h = {c / hr:.2f}/h", who.most_common(12))
