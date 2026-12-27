"""Trains the last network and writes it in ULTRON's own small format. python -m tools.wake.train NAME POS,POS NEG,NEG STEPS"""

import json
import pathlib
import struct
import sys
import time

import jax
import jax.numpy as jnp
import numpy as np
import optax

from tools.wake.common import WORK

O = WORK / "fe"


def load_pos(names):
    P = [np.load(O / f"{n}.npz") for n in names]
    return np.concatenate([p["p"] for p in P]), np.concatenate([p["q"] for p in P])


def load_neg(names):
    E, I, at = [], [], 0
    for n in names:
        z = np.load(O / f"{n}.npz")
        E.append(z["e"])
        for k in z["n"]:
            I.append(np.arange(at + 15, at + k))
            at += k
    return np.concatenate(E), np.concatenate(I)


def init(key, sizes):
    ks = jax.random.split(key, len(sizes))
    return [(jax.random.normal(k, (a, b)) * np.sqrt(2 / a), jnp.zeros(b)) for k, (a, b) in zip(ks, sizes)]


def fwd(p, x, key=None, drop=0.0):
    for i, (w, b) in enumerate(p):
        if key is not None and drop:
            key, k = jax.random.split(key)
            m = jax.random.bernoulli(k, 1 - drop, x.shape)
            x = x * m / (1 - drop)
        x = x @ w + b
        if i < len(p) - 1:
            x = jax.nn.relu(x)
    return x[:, 0]


def train(pos, pre, E, I, hidden=(32, 16), steps=9000, seed=0, neg_weight=6.0, hard=None, log=True):
    rng = np.random.default_rng(seed)
    s = E[rng.choice(len(E), min(len(E), 60000), replace=False)].astype(np.float32)
    mu, sd = s.mean(0), 1 / (s.std(0) + 1e-3)
    sizes = [(1536, hidden[0]), *zip(hidden, hidden[1:]), (hidden[-1], 1)]
    p = init(jax.random.PRNGKey(seed), sizes)
    sched = optax.warmup_cosine_decay_schedule(1e-4, 1.2e-3, 400, steps, 1e-5)
    opt = optax.adamw(sched, weight_decay=2e-2)
    st = opt.init(p)

    @jax.jit
    def step(p, st, x, y, w, k):
        def loss(p):
            z = fwd(p, x, k, 0.25)
            y2 = y * 0.98 + 0.01
            return (w * optax.sigmoid_binary_cross_entropy(z, y2)).sum() / w.sum()

        l, g = jax.value_and_grad(loss)(p)
        u, st = opt.update(g, st, p)
        return optax.apply_updates(p, u), st, l

    score = jax.jit(lambda p, x: fwd(p, x))

    def win(idx):
        return E[idx[:, None] + np.arange(-15, 1)]

    norm = lambda x: ((x.astype(np.float32) - mu) * sd).reshape(len(x), -1)
    hardI = np.array([], int)
    key = jax.random.PRNGKey(seed + 9)
    t = time.time()
    for i in range(steps):
        a = pos[rng.choice(len(pos), 256)]
        b = pre[rng.choice(len(pre), 64)]
        c = win(I[rng.integers(0, len(I), 576)])
        d = win(rng.choice(hardI, 192)) if len(hardI) else win(I[rng.integers(0, len(I), 192)])
        x = norm(np.concatenate([a, b, c, d]))
        x = x + rng.normal(size=x.shape, scale=0.08).astype(np.float32)
        y = np.r_[np.ones(256), np.zeros(64 + 576 + 192)]
        w = np.r_[np.ones(256), np.full(64, 1.0), np.full(576 + 192, neg_weight * 256 / 768)]
        key, k = jax.random.split(key)
        p, st, l = step(p, st, jnp.array(x), jnp.array(y, jnp.float32), jnp.array(w, jnp.float32), k)
        if i in (steps // 5, 2 * steps // 5, 3 * steps // 5, 4 * steps // 5):  # look for the mistakes and practise them
            sc = np.concatenate([np.array(score(p, jnp.array(norm(win(I[j : j + 8192]))))) for j in range(0, len(I), 8192)])
            hardI = I[np.argsort(-sc)[: max(3000, int((sc > 0).sum()))][:40000]]
            if log:
                print(i, float(l), "mistakes", int((sc > 0).sum()), "of", len(I), round(time.time() - t), "s", flush=True)
    return [(np.array(w), np.array(b)) for w, b in p], mu, sd


def write(path, p, mu, sd, about):
    about = {**about, "layers": [[w.shape[0], w.shape[1]] for w, _ in p]}
    h = json.dumps(about).encode()
    h += b" " * ((4 - (8 + len(h)) % 4) % 4)
    body = np.concatenate([mu, sd, *[np.concatenate([w.T.ravel(), b]) for w, b in p]]).astype("<f4").tobytes()
    pathlib.Path(path).write_bytes(b"WAKE" + struct.pack("<I", len(h)) + h + body)


def apply(p, mu, sd, e):  # scores for a feature sequence
    if len(e) < 16:
        return np.zeros(0)
    x = np.lib.stride_tricks.sliding_window_view((e.astype(np.float32) - mu) * sd, (16, 96))[:, 0].reshape(-1, 1536)
    for i, (w, b) in enumerate(p):
        x = x @ w + b
        x = np.maximum(x, 0) if i < len(p) - 1 else x
    return 1 / (1 + np.exp(-np.clip(x[:, 0], -30, 30)))


if __name__ == "__main__":
    name, pos, neg, steps = sys.argv[1:5]
    P, Q = load_pos(pos.split(","))
    E, I = load_neg(neg.split(","))
    network, middle, scale = train(P, Q, E, I, steps=int(steps))
    np.savez(
        WORK / f"{name}.npz",
        mu=middle,
        sd=scale,
        **{f"w{i}": w for i, (w, _) in enumerate(network)},
        **{f"b{i}": b for i, (_, b) in enumerate(network)},
    )
    write(WORK / f"{name}.bin", network, middle, scale, {"phrase": "Hey, ULTRON", "limits": {"low": 0.75, "normal": 0.45, "high": 0.3}})
