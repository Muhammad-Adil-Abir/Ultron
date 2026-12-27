"""Draws the particle core of the Neural Interface theme from mathematics alone.

A sphere of points is stretched, twisted and torn by smooth waves, turned once about its axis, and every picture of that
turn is saved as brightness only. The program adds the colours of the current theme while it runs. Nothing here is traced
or taken from another picture. Needs numpy and Pillow; the finished file is in the repository, so users never run this.

    python tools/make_core.py src/ultron/assets/core.bin
"""

import io
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SIZE, FRAMES, POINTS = 320, 96, 260_000


def waves(points: np.ndarray, rng: np.random.Generator, count: int, low: float, high: float) -> np.ndarray:
    total = np.zeros(len(points), np.float32)
    for _ in range(count):
        way = rng.normal(size=3)
        way *= rng.uniform(low, high) / np.linalg.norm(way)
        total += np.sin(points @ way.astype(np.float32) + rng.uniform(0, 6.28)) / np.linalg.norm(way) ** 0.6
    return total / np.abs(total).max()


def cloud(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    sphere = rng.normal(size=(POINTS, 3)).astype(np.float32)
    sphere /= np.linalg.norm(sphere, axis=1, keepdims=True)
    broad, fine = waves(sphere, rng, 7, 1.2, 2.6), waves(sphere, rng, 16, 4, 9)
    bent = sphere + 0.22 * np.stack([waves(sphere, rng, 9, 3, 6) for _ in range(3)], 1)  # bending the space makes the streaks swirl
    streak = (1 - np.abs(waves(bent, rng, 12, 5, 11)) * 1.6).clip(0, 1) ** 5
    grain = (1 - np.abs(waves(bent, rng, 20, 14, 30)) * 1.7).clip(0, 1) ** 4
    loose = np.where(rng.random(POINTS) < 0.45, rng.normal(size=POINTS) * 0.085, rng.normal(size=POINTS) * 0.012).astype(np.float32)
    radius = 1 + 0.36 * broad + 0.08 * fine + 0.05 * streak + loose
    shell = sphere * radius[:, None] * np.array([0.76, 1.10, 0.62], np.float32)
    twist = 0.9 * shell[:, 1]
    x = shell[:, 0] * np.cos(twist) - shell[:, 2] * np.sin(twist)
    z = shell[:, 0] * np.sin(twist) + shell[:, 2] * np.cos(twist)
    shell[:, 0], shell[:, 2] = x + 0.16 * shell[:, 1] ** 2, z
    tear = 0.75 * waves(sphere, rng, 5, 1.0, 2.2) + 0.25 * fine + 0.05 * rng.normal(size=POINTS)
    rim = np.exp(-(((tear - 0.27) / 0.09) ** 2))  # the torn edge is the hottest part
    light = 0.16 + 0.75 * streak + 0.55 * grain + 0.35 * np.clip(broad, 0, 1) + rim * (0.7 + 2.2 * streak + 1.2 * grain)
    keep = tear < 0.34
    core, bright = shell[keep], light[keep]
    dust = sphere[: POINTS // 16] * (1.05 + 0.35 * rng.random((POINTS // 16, 1), np.float32)) * np.array([0.8, 1.15, 0.7], np.float32)
    return np.concatenate([core, dust]), np.concatenate([bright, np.full(len(dust), 0.12, np.float32)])


def picture(points: np.ndarray, light: np.ndarray, turn: float) -> bytes:
    c, s = np.cos(turn), np.sin(turn)
    x, y, z = points[:, 0] * c + points[:, 2] * s, points[:, 1], points[:, 2] * c - points[:, 0] * s
    lean = 0.52
    x, y = x * np.cos(lean) - y * np.sin(lean), x * np.sin(lean) + y * np.cos(lean)
    depth = 3.4 / (3.4 - z)
    column = (SIZE / 2 + x * depth * SIZE * 0.262).astype(np.int32)
    line = (SIZE / 2 - y * depth * SIZE * 0.262).astype(np.int32)
    inside = (column >= 0) & (column < SIZE) & (line >= 0) & (line < SIZE)
    weight = light[inside] * (0.55 + 0.45 * np.clip(z[inside] + 0.6, 0, 1.4))
    grid = np.bincount(line[inside] * SIZE + column[inside], weight, SIZE * SIZE).reshape(SIZE, SIZE)
    sharp = 1 - np.exp(-grid * 0.12)
    image = Image.fromarray((sharp * 255).astype(np.uint8))
    small = image.resize((SIZE // 2, SIZE // 2), Image.Resampling.BOX)
    near = np.asarray(small.filter(ImageFilter.GaussianBlur(2.2)).resize((SIZE, SIZE), Image.Resampling.BICUBIC), np.float32) / 255
    far = np.asarray(small.filter(ImageFilter.GaussianBlur(13)).resize((SIZE, SIZE), Image.Resampling.BICUBIC), np.float32) / 255
    mixed = np.clip(0.74 * sharp + 0.44 * near + 0.55 * far, 0, 1)
    fade = np.hypot(*np.mgrid[-1 : 1 : SIZE * 1j, -1 : 1 : SIZE * 1j])
    mixed *= np.clip((1 - fade) / 0.12, 0, 1)  # nothing ever touches the edge of the picture
    out = io.BytesIO()
    Image.fromarray((mixed * 255).astype(np.uint8)).save(out, "JPEG", quality=72)
    return out.getvalue()


def main() -> None:
    points, light = cloud(np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 11))
    count = int(sys.argv[3]) if len(sys.argv) > 3 else FRAMES
    pictures = [picture(points, light, 2 * np.pi * i / count) for i in range(count)]
    with Path(sys.argv[1]).open("wb") as file:
        file.write(struct.pack("<4sHH", b"CORE", SIZE, count) + b"".join(struct.pack("<I", len(p)) for p in pictures))
        file.writelines(pictures)
    print(f"{count} pictures, {Path(sys.argv[1]).stat().st_size / 1e6:.2f} MB")  # noqa: T201


if __name__ == "__main__":
    main()
