"""Kokoro speech from phonemes, for making training and test recordings."""

import functools
import subprocess

import numpy as np
import onnxruntime as ort

from tools.wake.common import WORK

R = WORK / "kok"
V = {
    ";": 1,
    ":": 2,
    ",": 3,
    ".": 4,
    "!": 5,
    "?": 6,
    "—": 9,
    "…": 10,
    " ": 16,
    "A": 24,
    "I": 25,
    "O": 31,
    "Q": 33,
    "S": 35,
    "T": 36,
    "W": 39,
    "Y": 41,
    "ᵊ": 42,
    "a": 43,
    "b": 44,
    "c": 45,
    "d": 46,
    "e": 47,
    "f": 48,
    "h": 50,
    "i": 51,
    "j": 52,
    "k": 53,
    "l": 54,
    "m": 55,
    "n": 56,
    "o": 57,
    "p": 58,
    "q": 59,
    "r": 60,
    "s": 61,
    "t": 62,
    "u": 63,
    "v": 64,
    "w": 65,
    "x": 66,
    "y": 67,
    "z": 68,
    "ɑ": 69,
    "ɐ": 70,
    "ɒ": 71,
    "æ": 72,
    "β": 75,
    "ɔ": 76,
    "ɕ": 77,
    "ç": 78,
    "ɖ": 80,
    "ð": 81,
    "ʤ": 82,
    "ə": 83,
    "ɚ": 85,
    "ɛ": 86,
    "ɜ": 87,
    "ɟ": 90,
    "ɡ": 92,
    "ɥ": 99,
    "ɨ": 101,
    "ɪ": 102,
    "ʝ": 103,
    "ɯ": 110,
    "ŋ": 112,
    "ɳ": 113,
    "ɲ": 114,
    "ø": 116,
    "ɸ": 118,
    "θ": 119,
    "œ": 120,
    "ɹ": 123,
    "ɾ": 125,
    "ɻ": 126,
    "ʁ": 128,
    "ɽ": 129,
    "ʂ": 130,
    "ʃ": 131,
    "ʈ": 132,
    "ʧ": 133,
    "ʊ": 135,
    "ʋ": 136,
    "ʌ": 138,
    "ɣ": 139,
    "ʎ": 143,
    "ʒ": 147,
    "ʔ": 148,
    "ˈ": 156,
    "ˌ": 157,
    "ː": 158,
    "ʰ": 162,
    "ʲ": 164,
    "ᵻ": 177,
}
NAMES = sorted(p.stem for p in (R / "package/voices").glob("*.bin"))


@functools.lru_cache(None)
def voice(n):
    return np.fromfile(R / f"package/voices/{n}.bin", np.float32).reshape(-1, 256)


class Koko:
    def __init__(self, threads=2):
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        self.s = ort.InferenceSession(str(R / "kokoro-q8.onnx"), o, providers=["CPUExecutionProvider"])

    def say(self, ph, voices, weights=None, speed=1.0):
        t = [V[c] for c in ph if c in V]
        w = weights or [1 / len(voices)] * len(voices)
        st = sum(voice(v)[min(len(t), 509)] * x for v, x in zip(voices, w)).reshape(1, 256).astype(np.float32)
        return self.s.run(None, {"input_ids": np.array([[0, *t, 0]], np.int64), "style": st, "speed": np.array([speed], np.float32)})[
            0
        ].ravel()


def ipa(texts, v="en-us"):
    out = subprocess.run(["espeak-ng", "-q", "--ipa=3", "-v", v], input="\n".join(texts), capture_output=True, text=True, check=True).stdout
    r = []
    for l in out.splitlines():
        l = l.strip().replace("\u200d", "").replace("_", "")
        if not l:
            continue
        for a, b in (
            ("dʒ", "ʤ"),
            ("tʃ", "ʧ"),
            ("eɪ", "A"),
            ("aɪ", "I"),
            ("aʊ", "W"),
            ("oʊ", "O"),
            ("əʊ", "Q"),
            ("ɔɪ", "Y"),
            ("r", "ɹ"),
            ("ɚ", "əɹ"),
            ("ɝ", "ɜɹ"),
            ("ɬ", "l"),
        ):
            l = l.replace(a, b)
        r.append(l)
    return r
