"""Makes the synthetic recordings in priority order. Restartable: finished chunks are kept."""

import itertools
import random

import numpy as np
from scipy.signal import resample_poly

from tools.wake.common import WORK
from tools.wake.voices import NAMES, Koko, ipa

OUT = WORK / "syn"
OUT.mkdir(exist_ok=True)
HELD = ["am_michael", "af_nova", "bf_emma", "bm_george", "hf_alpha", "hm_psi", "if_sara", "jm_kumo", "zf_xiaoyi", "pm_alex"]
TRAIN = [n for n in NAMES if n not in HELD and n not in ("am_santa", "em_santa", "pm_santa")]
HEY = ["hˈA", "hA", "hˈA", "hˈeː", "hˈe", "hˈɛ", "hˈAː"]
ULT = [
    "ˈʌltɹɑn",
    "ˈʌltɹɑːn",
    "ˈʌltɹɒn",
    "ˈʌltɹən",
    "ˈʌltɹɔn",
    "ˈʌltɹˌɑn",
    "ˈʌltɹˌɒn",
    "ˈɔltɹɑn",
    "ˈɔltɹɔn",
    "ˈʊltɹɑn",
    "ˈaltɹɔn",
    "ˈaltɾɔn",
    "ˈɐltɹɑn",
    "ˈʌltʃɹɑn".replace("tʃ", "ʧ"),
    "ˈʌltɹoʊn".replace("oʊ", "O"),
    "ʌltɹˈɑn",
    "ˈʌɫtɹɑn".replace("ɫ", "l"),
    "ˈaltɹon",
]


def hey_ultron(r):
    e = r.choice(["", ".", "!", "?", ",", "..."])
    j = r.choice([" ", " ", ", ", " ", ", "])
    return r.choice(HEY) + j + r.choice(ULT) + e


TAIL = [
    "open my notes",
    "what time is it",
    "what is the weather",
    "read my last message",
    "start a new conversation",
    "turn the volume down",
    "can you help me",
    "remember this",
    "are you there",
    "stop",
    "lock the vault",
    "explain this file",
]
NEAR = [
    "ultron",
    "hey",
    "hello",
    "hey you",
    "hey there",
    "hey elton",
    "hey alton",
    "hey electron",
    "electron",
    "the electron",
    "neutron",
    "hey neutron",
    "a neutron star",
    "hey voltron",
    "voltron",
    "hey ultra",
    "ultra",
    "ultraman",
    "hey ultraman",
    "ultimate",
    "the ultimate one",
    "hey walter",
    "hey cauldron",
    "hey children",
    "children",
    "hey brother",
    "hey patron",
    "patron",
    "hey jarvis",
    "ok jarvis",
    "hey siri",
    "hey google",
    "ok google",
    "alexa",
    "hey alexa",
    "computer",
    "hey computer",
    "hey everyone",
    "hey all",
    "hey all come on",
    "hey aaron",
    "hey aldrin",
    "hey andrew",
    "hey alan",
    "hey adam",
    "hey anton",
    "hey tron",
    "tron",
    "hey ultima",
    "say ultron",
    "the ultron",
    "ok ultron",
    "hello ultron",
    "hi ultron",
    "ultron is a film character",
    "i watched age of ultron",
    "open ultron",
    "close ultron",
    "ultron settings",
    "they ultimately won",
    "hay all around",
    "hey old friend",
    "hey out there",
    "hey altogether now",
    "eight children",
    "hey sultan",
    "hey ultrasound",
    "ultrasound",
    "altruism",
    "hey alter it",
    "halt right on",
    "hey hold on",
    "hey come on",
    "hey wait",
    "hey sean",
    "hey ron",
    "hey john",
    "hey ultrawide monitor",
    "play ultra",
    "play all songs",
    "pay altogether",
    "they altered it",
    "day ultra run",
    "hey ulrich",
    "hey ultraviolet",
    "a lot running",
    "hey i'll try on this",
    "they all try on hats",
    "hey altar boy",
    "hey elder",
    "hey oliver",
    "hey albert",
    "hey alfred",
    "hey ultra one",
    "hey al",
    "hey alt",
    "hey else",
]
CORE = [
    "ultron",
    "ultron",
    "ultron",
    "ok ultron",
    "hi ultron",
    "hello ultron",
    "say ultron",
    "the ultron",
    "my ultron",
    "and ultron",
    "where is ultron",
    "hey elton",
    "hey elton",
    "hey alton",
    "hey ultra",
    "hey ultra",
    "ultra",
    "hey voltron",
    "hey neutron",
    "hey electron",
    "the electron beam",
    "hey children",
    "hey walter",
    "hey aldrin",
    "hey anton",
    "hey tron",
    "hey all try on",
    "hey you there",
    "hey now",
    "hey ulta",
    "hey ultima",
    "a neutron",
    "okay all run",
    "hey alter",
    "hey album",
    "hey old tron",
    "say all trains",
]


def sentences() -> list[str]:
    """Everyday sentences, put together from parts written for this test."""
    who = "the train|my brother|our neighbour|the old computer|a small dog|the teacher|the weather|the new printer|this recipe|the garden|her phone|the meeting|the river|that film|the kitchen light|the manager|a yellow bus|the library|his guitar|the project"
    what = "was late again|needs a new battery|looks better today|will open at nine|has been quiet all morning|costs more than I expected|works well enough|stopped in the middle of the road|starts tomorrow afternoon|is waiting outside|broke down on Sunday|made everyone laugh|changed the plan|sounds a little strange|is almost finished"
    end = "and we should talk about it|so please call me later|but nobody noticed|because of the rain|before the end of the week|and that is fine with me|even though it was closed|while we were having lunch|as far as I can tell|and then we went home"
    found = [f"{a} {b} {c}" for a, b, c in itertools.product(who.split("|"), what.split("|"), end.split("|"))]
    random.Random(3).shuffle(found)
    return found[:900]


SENT = sentences()


def pick(r, pool):
    n = r.choice([1, 1, 2, 2, 3])
    v = r.sample(pool, n)
    w = np.array([r.random() + 0.1 for _ in v])
    return v, list(map(float, w / w.sum()))


JOBS = {
    "pos_a": (1300, TRAIN, "pos"),
    "neg_a": (1300, TRAIN, "neg"),
    "tpos": (500, HELD, "pos"),
    "tneg": (700, HELD, "tneg"),
    "glass": (400, TRAIN, "glass"),
    "mirror": (400, TRAIN, "mirror"),
    "pos_b": (1400, TRAIN, "pos"),
    "neg_b": (900, TRAIN, "neg"),
}
if __name__ == "__main__":
    k = Koko(2)
    for name, (n, pool, kind) in JOBS.items():
        if (OUT / f"{name}.npz").exists():
            continue
        r = random.Random("u" + name)
        ph, txt = [], []
        for i in range(n):
            if kind == "pos":
                p = hey_ultron(r)
                t = "hey ultron"
                if name == "tpos" and r.random() < 0.25:
                    s = r.choice(TAIL)
                    p = p.rstrip(".!?,") + ", " + ipa([s])[0]
                    t += " " + s
            elif kind == "glass":
                p = r.choice(["vjˈuː ɡlˈæs", "vjˈu ɡlˈæs", "vjˈuː ɡlˈɑːs", "vjuː ɡlˈas"]) + r.choice(["", ".", "!", "?"])
                t = "view glass"
            elif kind == "mirror":
                p = r.choice(["smˈɑːɹt mˈɪɹəɹ", "smˈɑːt mˈɪɹə", "smˈɑɹt mˈiɹəɹ", "smˈaːɾt mˈɪɾəɾ"]) + r.choice(["", ".", "!", "?"])
                t = "smart mirror"
            else:
                near = r.random() < (0.62 if kind == "neg" else 0.7)
                t = (
                    r.choice(CORE)
                    if name == "neg_b" and r.random() < 0.75
                    else r.choice(NEAR)
                    if near
                    else r.choice(SENT[::2] if kind == "neg" else SENT[1::2])
                )
                p = ipa([t], r.choice(["en-us", "en-gb", "en-us"]))
                p = " ".join(p) + r.choice(["", ".", "!", "?"])
            ph.append(p)
            txt.append(t)
        wav, vs = [], []
        for p in ph:
            v, w = pick(r, pool)
            x = k.say(p, v, w, r.choice([0.75, 0.85, 0.95, 1, 1.05, 1.15, 1.3]))
            x = resample_poly(x, 2, 3)
            m = np.abs(x).max() or 1
            wav.append((x / m * 24000).astype(np.int16))
            vs.append("+".join(v))
        np.savez(
            OUT / f"{name}.npz", a=np.concatenate(wav), n=np.array([len(x) for x in wav]), t=np.array(txt), v=np.array(vs), p=np.array(ph)
        )
        print(name, len(wav), flush=True)
