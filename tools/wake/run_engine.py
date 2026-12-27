"""Runs ULTRON's own phrase finder, exactly as shipped, over the long recordings and keeps every score. python3.14"""

import pathlib
import sys
import time
from array import array

import ultron.voice.wake as W
from tools.wake.common import WORK
from ultron.voice.wake import STEP, WakeEngine

S = WORK / "st"
out = pathlib.Path(sys.argv[1].split("=")[0])
out.mkdir(exist_ok=True)
if len(sys.argv[1].split("=")) > 1:
    head = sys.argv[1].split("=")[1]
    real = W.Head
    W.Head = lambda data: real(pathlib.Path(head).read_bytes())
e = WakeEngine()
for name in sys.argv[2:]:
    d = (S / f"{name}.pcm").read_bytes()
    e.reset()
    t = time.process_time()
    s = array("f")
    rest = 0
    for i in range(0, len(d) - STEP * 2, STEP * 2):
        s.append(e.feed(d[i : i + STEP * 2]))
        rest += e.behind > 0
    (out / f"{name}.f32").write_bytes(s.tobytes())
    sec = len(d) / 32000
    print(name, f"{sec / 60:.1f} min, cpu {(time.process_time() - t) / sec * 100:.1f}%, resting {rest / len(s) * 100:.0f}%", flush=True)
