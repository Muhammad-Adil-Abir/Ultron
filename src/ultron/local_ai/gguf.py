"""Reads GGUF headers with strict limits, before the file is ever given to llama.cpp.

Model files are untrusted. Published llama.cpp flaws were triggered by absurd sizes and counts in the
header, so anything outside sensible limits is refused here first.
"""

import mmap
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ultron.core.errors import UltronError

MAX_KEYS = 4096
MAX_TENSORS = 65536
MAX_STRING = 8 * 1024 * 1024
MAX_ARRAY = 4_000_000
MAX_DIMS = 4
SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
CODES = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
STRING, ARRAY = 8, 9
QUANT = {
    0: "F32",
    1: "F16",
    2: "Q4_0",
    3: "Q4_1",
    7: "Q8_0",
    8: "Q5_0",
    9: "Q5_1",
    10: "Q2_K",
    11: "Q3_K_S",
    12: "Q3_K_M",
    13: "Q3_K_L",
    14: "Q4_K_S",
    15: "Q4_K_M",
    16: "Q5_K_S",
    17: "Q5_K_M",
    18: "Q6_K",
    24: "IQ1_S",
    30: "IQ4_XS",
    31: "IQ1_M",
    32: "BF16",
}


class ModelFileError(UltronError):
    default = "That model file is damaged or unsafe, Sir, so I refused it."


@dataclass(frozen=True)
class GgufInfo:
    architecture: str
    name: str
    kind: str  # chat | vision | embedding
    context: int
    layers: int
    quantization: str
    tensors: int
    metadata: dict[str, Any] = field(default_factory=dict, compare=False)


class _Reader:
    def __init__(self, data: mmap.mmap) -> None:
        self.data = data
        self.size = len(data)
        self.at = 0

    def skip(self, count: int) -> int:
        start = self.at
        if count < 0 or start + count > self.size:
            raise ModelFileError(detail="header runs past the end of the file")
        self.at = start + count
        return start

    def number(self, code: str) -> Any:
        return struct.unpack_from(code, self.data, self.skip(struct.calcsize(code)))[0]

    def string(self) -> str:
        length = self.number("<Q")
        if length > MAX_STRING:
            raise ModelFileError(detail=f"text of {length} bytes")
        start = self.skip(length)
        return self.data[start : start + length].decode("utf-8", "replace")

    def value(self, kind: int, *, keep: bool = True) -> Any:
        if kind in SIZES:
            return self.number(CODES[kind])
        if kind == STRING:
            return self.string()
        if kind == ARRAY:
            inner, count = self.number("<I"), self.number("<Q")
            if count > MAX_ARRAY:
                raise ModelFileError(detail=f"list of {count} items")
            if inner in SIZES:
                self.skip(SIZES[inner] * count)
            elif inner == STRING:
                for _ in range(count):
                    length = self.number("<Q")
                    if length > MAX_STRING:
                        raise ModelFileError(detail="text too long in list")
                    self.skip(length)
            else:
                raise ModelFileError(detail=f"list type {inner}")
            return f"[{count} items]" if keep else None
        raise ModelFileError(detail=f"value type {kind}")


def read_gguf(path: Path) -> GgufInfo:
    try:
        size = path.stat().st_size
        if size < 32:
            raise ModelFileError(detail="file too small")
        with path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return _parse(_Reader(data))
    except (OSError, ValueError, struct.error) as exc:
        raise ModelFileError(detail=type(exc).__name__) from exc


def _parse(r: _Reader) -> GgufInfo:
    if r.data[r.skip(4) : 4] != b"GGUF":
        raise ModelFileError("That is not a GGUF model file, Sir.")
    if r.number("<I") not in (2, 3):
        raise ModelFileError(detail="unknown version")
    tensors, keys = r.number("<Q"), r.number("<Q")
    if tensors > MAX_TENSORS or keys > MAX_KEYS:
        raise ModelFileError(detail=f"{tensors} tensors, {keys} keys")
    meta: dict[str, Any] = {}
    for _ in range(keys):
        key = r.string()
        if len(key) > 256 or key in meta:
            raise ModelFileError(detail="bad or repeated key")
        meta[key] = r.value(r.number("<I"))
    alignment = meta.get("general.alignment", 32)
    if not isinstance(alignment, int) or not 8 <= alignment <= 4096 or alignment & (alignment - 1):
        raise ModelFileError(detail="bad alignment")
    last = 0
    for _ in range(tensors):
        if len(r.string()) > 512:
            raise ModelFileError(detail="tensor name too long")
        dims = r.number("<I")
        if not 1 <= dims <= MAX_DIMS:
            raise ModelFileError(detail=f"{dims} dimensions")
        count = 1
        for _ in range(dims):
            side = r.number("<Q")
            if not 0 < side < 2**40:
                raise ModelFileError(detail="bad tensor side")
            count *= side
        if count >= 2**44:
            raise ModelFileError(detail="tensor too large")
        if r.number("<I") > 64:
            raise ModelFileError(detail="unknown tensor type")
        offset = r.number("<Q")
        if offset % alignment or offset >= r.size:
            raise ModelFileError(detail="tensor outside the file")
        last = max(last, offset)
    start = (r.at + alignment - 1) // alignment * alignment
    if tensors and start + last >= r.size:
        raise ModelFileError("That model file is incomplete, Sir. Please download it again.", detail="data cut short")

    arch = str(meta.get("general.architecture", "")) or "unknown"
    kind = "chat"
    if arch == "clip" or "clip.projector_type" in meta or meta.get("general.type") == "mmproj":
        kind = "vision"
    elif "bert" in arch or f"{arch}.pooling_type" in meta or "embedding" in arch:
        kind = "embedding"
    return GgufInfo(
        architecture=arch,
        name=str(meta.get("general.name", ""))[:120],
        kind=kind,
        context=int(meta.get(f"{arch}.context_length", 0) or 0),
        layers=int(meta.get(f"{arch}.block_count", 0) or 0),
        quantization=QUANT.get(int(meta.get("general.file_type", -1)), "other"),
        tensors=tensors,
        metadata={k: v for k, v in meta.items() if not str(v).startswith("[") and len(str(v)) < 200},
    )
