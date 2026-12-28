"""The vault.

A random master key protects everything. It is stored twice, wrapped once by the password (Argon2id) and
once by the printed recovery key. Separate keys for the database, cloud keys, audit seals and backups are
derived from it. AES-256-GCM is used throughout, so any change to a file is detected.
"""

import base64
import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ultron.core.errors import VaultError, VaultLocked, WrongPassword
from ultron.core.files import write_atomic
from ultron.core.redact import forget_secrets, remember_secret

log = logging.getLogger(__name__)
FORMAT = 1
MIN_PASSWORD = 10
MEMORY_KIB = 64 * 1024
LANES = 4
LIMITS = {"memory_kib": (19 * 1024, 1024 * 1024), "iterations": (2, 64), "lanes": (1, 16)}
COMMON = {
    "password",
    "password1",
    "password12",
    "password123",
    "1234567890",
    "12345678910",
    "qwertyuiop",
    "iloveyou12",
    "administrator",
    "letmein123",
    "welcome123",
    "abcdefghij",
    "ultron1234",
    "bangladesh",
}


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _raw(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)


def derive(master: bytes, purpose: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"ultron/{purpose}/v1".encode()).derive(master)


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Please use at least {MIN_PASSWORD} characters, Sir."
    if password.lower() in COMMON or len(set(password)) < 5:
        return "That password is too easy to guess, Sir. Several unrelated words work well."
    return None


def _password_key(password: str, kdf: dict[str, Any]) -> bytes:
    return Argon2id(
        salt=_raw(kdf["salt"]), length=32, iterations=kdf["iterations"], lanes=kdf["lanes"], memory_cost=kdf["memory_kib"]
    ).derive(password.encode("utf-8"))


def calibrate(target_seconds: float = 1.0) -> int:
    """Pick the number of Argon2id passes that takes about one second on this PC, never fewer than three."""
    start = time.perf_counter()
    Argon2id(salt=os.urandom(16), length=32, iterations=3, lanes=LANES, memory_cost=MEMORY_KIB).derive(b"calibration")
    per_pass = max((time.perf_counter() - start) / 3, 0.001)
    return max(3, min(20, round(target_seconds / per_pass)))


def new_recovery_key() -> str:
    raw = os.urandom(20)
    text = base64.b32encode(raw + hashlib.sha256(raw).digest()[:5]).decode("ascii")
    return "-".join(text[i : i + 5] for i in range(0, len(text), 5))


def _recovery_bytes(text: str) -> bytes:
    clean = "".join(ch for ch in text.upper() if ch.isalnum()).replace("0", "O").replace("1", "I").replace("8", "B")
    try:
        data = base64.b32decode(clean)
    except ValueError as exc:
        raise WrongPassword("That recovery key has a typing mistake, Sir. Please check it again.") from exc
    if len(data) != 25 or hashlib.sha256(data[:20]).digest()[:5] != data[20:]:
        raise WrongPassword("That recovery key has a typing mistake, Sir. Please check it again.")
    return data[:20]


def _recovery_wrap_key(text: str, salt: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"ultron/recovery/v1").derive(_recovery_bytes(text))


def _seal(key: bytes, plain: bytes, bound: bytes) -> dict[str, str]:
    nonce = os.urandom(12)
    return {"nonce": _b64(nonce), "data": _b64(AESGCM(key).encrypt(nonce, plain, bound))}


def _open(key: bytes, box: dict[str, str], bound: bytes) -> bytes:
    return AESGCM(key).decrypt(_raw(box["nonce"]), _raw(box["data"]), bound)


def _password_bound(header: dict[str, Any]) -> bytes:
    """The settings of the password slot are part of the seal, so they cannot be weakened unnoticed."""
    return json.dumps(["password", header["format"], header["id"], header["kdf"]], sort_keys=True).encode()


def _recovery_bound(header: dict[str, Any]) -> bytes:
    return json.dumps(["recovery", header["format"], header["id"], header["recovery"]["salt"]], sort_keys=True).encode()


def check_header(header: Any) -> dict[str, Any]:
    try:
        if not isinstance(header, dict) or int(header["format"]) > FORMAT:
            raise VaultError("This vault was made by a newer version of me, Sir. Nothing was changed.")
        if int(header["format"]) < FORMAT:
            raise VaultError("This vault file uses an old, unsafe format, Sir, so I refused it.")
        for name, (low, high) in LIMITS.items():
            if not low <= int(header["kdf"][name]) <= high:
                raise VaultError("The vault's protection settings were altered, Sir, so I refused it.", detail=name)
        _raw(header["kdf"]["salt"])
        for slot in ("password", "recovery"):
            _raw(header[slot]["nonce"])
            _raw(header[slot]["data"])
        _raw(header["recovery"]["salt"])
        str(header["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise VaultError("The vault file is damaged, Sir. A backup may help.", detail=type(exc).__name__) from exc
    return header


def unwrap_master(header: dict[str, Any], *, password: str | None = None, recovery: str | None = None) -> bytes:
    check_header(header)
    try:
        if password is not None:
            return _open(_password_key(password, header["kdf"]), header["password"], _password_bound(header))
        if recovery is not None:
            key = _recovery_wrap_key(recovery, _raw(header["recovery"]["salt"]))
            return _open(key, header["recovery"], _recovery_bound(header))
    except InvalidTag as exc:
        raise WrongPassword(None if password is not None else "That recovery key did not open the vault, Sir.") from exc
    raise VaultError(detail="no password or recovery key given")


class Vault:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.header_file = folder / "vault.json"
        self.secrets_file = folder / "encrypted" / "secrets.bin"
        self._master: bytes | None = None
        self._lock = threading.RLock()
        self.failed_attempts = 0
        self._wait_until = 0.0

    @property
    def exists(self) -> bool:
        return self.header_file.is_file()

    @property
    def unlocked(self) -> bool:
        return self._master is not None

    def _need_master(self) -> bytes:
        if self._master is None:
            raise VaultLocked()
        return self._master

    def header(self) -> dict[str, Any]:
        try:
            return check_header(json.loads(self.header_file.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise VaultError("The vault file is damaged, Sir. A backup may help.", detail=type(exc).__name__) from exc

    def create(self, password: str, *, iterations: int | None = None) -> str:
        """Create a new vault and return the recovery key, which is shown once and never stored."""
        if self.exists:
            raise VaultError("A vault already exists, Sir. I will not replace it.")
        if problem := password_problem(password):
            raise VaultError(problem)
        master, recovery = os.urandom(32), new_recovery_key()
        header: dict[str, Any] = {
            "format": FORMAT,
            "id": _b64(os.urandom(12)),
            "created": time.time(),
            "recovery": {"salt": _b64(os.urandom(16))},
        }
        self._set_password_slot(header, master, password, iterations)
        key = _recovery_wrap_key(recovery, _raw(header["recovery"]["salt"]))
        header["recovery"].update(_seal(key, master, _recovery_bound(header)))
        self._write_header(header)
        self._master = master
        self._write_secrets({}, 1)
        return recovery

    def _set_password_slot(self, header: dict[str, Any], master: bytes, password: str, iterations: int | None) -> None:
        header["kdf"] = {
            "name": "argon2id",
            "memory_kib": MEMORY_KIB,
            "lanes": LANES,
            "salt": _b64(os.urandom(16)),
            "iterations": iterations or calibrate(),
        }
        header["password"] = _seal(_password_key(password, header["kdf"]), master, _password_bound(header))

    def _write_header(self, header: dict[str, Any]) -> None:
        write_atomic(self.header_file, json.dumps(header, indent=1).encode("utf-8"))

    def unlock(self, password: str) -> None:
        with self._lock:
            remaining = self._wait_until - time.monotonic()
            if remaining > 0:
                raise WrongPassword(f"Too many wrong passwords, Sir. Please wait {remaining:.0f} seconds.")
            try:
                self._master = unwrap_master(self.header(), password=password)
            except WrongPassword:
                self.failed_attempts += 1
                if self.failed_attempts >= 5:
                    self._wait_until = time.monotonic() + min(300, 5 * 2 ** (self.failed_attempts - 5))
                raise
            self.failed_attempts = 0
            try:
                self._read_secrets()
            except VaultError:
                self._master = None
                raise

    def unlock_with_recovery(self, recovery: str, new_password: str) -> None:
        """Open with the printed key and set a new password at the same time."""
        if problem := password_problem(new_password):
            raise VaultError(problem)
        with self._lock:
            header = self.header()
            master = unwrap_master(header, recovery=recovery)
            self._set_password_slot(header, master, new_password, None)
            self._write_header(header)
            self._master = master
            self.failed_attempts, self._wait_until = 0, 0.0

    def change_password(self, old: str, new: str) -> None:
        if problem := password_problem(new):
            raise VaultError(problem)
        with self._lock:
            header = self.header()
            master = unwrap_master(header, password=old)
            self._set_password_slot(header, master, new, None)
            self._write_header(header)

    def lock(self) -> None:
        with self._lock:
            self._master = None
            forget_secrets()

    def key(self, purpose: str) -> bytes:
        return derive(self._need_master(), purpose)

    # Cloud keys ----------------------------------------------------------------------------------
    def _bound(self, generation: int) -> bytes:
        return f"ultron-secrets|{self.header()['id']}|{generation}".encode()

    def _read_secrets(self) -> tuple[dict[str, str], int]:
        if not self.secrets_file.is_file():
            raise VaultError("The file with your cloud keys is missing, Sir. A backup may help.")
        try:
            raw = self.secrets_file.read_bytes()
            generation = int.from_bytes(raw[:8], "big")
            plain = AESGCM(self.key("secrets")).decrypt(raw[8:20], raw[20:], self._bound(generation))
            return json.loads(plain), generation
        except (InvalidTag, ValueError, OSError) as exc:
            raise VaultError(
                "The file with your cloud keys was changed or damaged, Sir, so I refused it.", detail=type(exc).__name__
            ) from exc

    def _write_secrets(self, values: dict[str, str], generation: int) -> None:
        nonce = os.urandom(12)
        body = AESGCM(self.key("secrets")).encrypt(nonce, json.dumps(values).encode(), self._bound(generation))
        write_atomic(self.secrets_file, generation.to_bytes(8, "big") + nonce + body)

    @property
    def generation(self) -> int:
        with self._lock:
            return self._read_secrets()[1]

    def secret(self, name: str) -> str | None:
        with self._lock:
            value = self._read_secrets()[0].get(name)
        if value:
            remember_secret(value)
        return value

    def set_secret(self, name: str, value: str) -> None:
        with self._lock:
            values, generation = self._read_secrets()
            values[name] = value.strip()
            self._write_secrets(values, generation + 1)
        remember_secret(value.strip())

    def delete_secret(self, name: str) -> None:
        with self._lock:
            values, generation = self._read_secrets()
            if values.pop(name, None) is not None:
                self._write_secrets(values, generation + 1)

    def secret_names(self) -> list[str]:
        with self._lock:
            return sorted(self._read_secrets()[0])
