"""Settings: validated, versioned, and able to recover from a missing or damaged file."""

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ultron.core.errors import ConfigError
from ultron.core.files import write_atomic
from ultron.core.types import Mode

log = logging.getLogger(__name__)
SCHEMA_VERSION = 2


class Section(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class UiSettings(Section):
    width: int = Field(1200, ge=900, le=4000)
    height: int = Field(780, ge=600, le=3000)
    always_on_top: bool = False
    reduced_motion: Literal["system", "on", "off"] = "system"
    text_scale: int = Field(100, ge=100, le=200)
    theme: str = Field("neural", pattern=r"^[a-z0-9_-]{1,40}$")


class LocalSettings(Section):
    model: str = ""  # stored path; empty means "first approved model"
    vision_addon: str = ""
    embedding_model: str = ""
    extra_folders: list[str] = Field(default_factory=list)
    context_tokens: int = Field(4096, ge=1024, le=32768)
    threads: int = Field(0, ge=0, le=128)  # 0 = automatic
    idle_unload_minutes: int = Field(10, ge=0, le=240)
    min_free_ram_mb: int = Field(1200, ge=256, le=16000)
    max_answer_tokens: int = Field(1024, ge=64, le=8192)


class CloudSettings(Section):
    provider: str = "groq"
    fallback_provider: str = ""
    models: dict[str, str] = Field(default_factory=dict)
    monthly_cap_usd: float = Field(0.0, ge=0, le=10000)
    allow_personal: bool = False
    timeout_seconds: float = Field(45.0, ge=5, le=300)
    max_retries: int = Field(2, ge=0, le=5)
    test_base_urls: dict[str, str] = Field(default_factory=dict)  # loopback addresses only, for tests


class VoiceSettings(Section):
    stt_provider: str = "groq"
    tts_provider: str = "gemini"
    language: Literal["auto", "en", "bn"] = "auto"
    speak_replies: bool = True
    auto_off_minutes: int = Field(5, ge=1, le=60)  # for the Talk now button
    follow_up_seconds: int = Field(15, ge=5, le=120)  # Voice Mode: quiet time after which the popup closes
    wake_sensitivity: Literal["low", "normal", "high"] = "normal"
    keep_vault_open: bool = False  # Voice Mode: do not lock the vault while waiting for the phrase
    input_device: str = ""
    output_device: str = ""


class PrivacySettings(Section):
    save_history: bool = True
    suggest_memories: bool = True
    history_days: int = Field(0, ge=0, le=3650)  # 0 = keep until deleted
    auto_lock_minutes: int = Field(10, ge=1, le=240)
    log_days: int = Field(14, ge=1, le=90)
    audit_days: int = Field(90, ge=7, le=3650)


class PilotSettings(Section):
    enabled: bool = False
    max_steps: int = Field(10, ge=1, le=10)
    max_seconds: int = Field(300, ge=10, le=300)


class Settings(Section):
    schema_version: int = SCHEMA_VERSION
    address: str = Field("Sir", min_length=1, max_length=24)
    mode: Mode = Mode.AUTO
    suggestions: bool = True
    first_run_done: bool = False
    ui: UiSettings = Field(default_factory=UiSettings)
    local: LocalSettings = Field(default_factory=LocalSettings)
    cloud: CloudSettings = Field(default_factory=CloudSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    pilot: PilotSettings = Field(default_factory=PilotSettings)


def _migrate(raw: dict[str, Any]) -> dict[str, Any]:
    if int(raw.get("schema_version", 1)) < 2:
        # Version 1 stored the mode as "automatic" and had one flat theme block.
        if raw.get("mode") == "automatic":
            raw["mode"] = "auto"
        raw.pop("theme", None)
        raw["schema_version"] = 2
    return raw


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.notices: list[str] = []
        self._lock = threading.RLock()
        self._listeners: list[Callable[[Settings], None]] = []
        self.current = self._load()

    def _load(self) -> Settings:
        for candidate in (self.path, self.path.with_suffix(".bak")):
            if not candidate.is_file():
                continue
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("not an object")
                if int(raw.get("schema_version", 1)) > SCHEMA_VERSION:
                    self._set_aside(candidate, "newer")
                    self.notices.append("Your settings come from a newer version, Sir. I kept that file and started with safe defaults.")
                    return Settings()
                settings = Settings.model_validate(_migrate(raw))
                if candidate != self.path:
                    self.notices.append("Your settings file was damaged, Sir, so I restored the last good copy.")
                return settings
            except (ValueError, ValidationError, OSError) as exc:
                log.warning("settings file %s unreadable: %s", candidate.name, type(exc).__name__)
                self._set_aside(candidate, "damaged")
        if self.path.parent.is_dir() and any(self.path.parent.glob("*.damaged-*")):
            self.notices.append("Your settings could not be read, Sir. I kept the old file and started with safe defaults.")
        return Settings()

    def _set_aside(self, path: Path, reason: str) -> None:
        try:
            path.replace(path.with_name(f"{path.name}.{reason}-{int(time.time())}"))
        except OSError:
            log.warning("could not set aside %s", path.name)

    def on_change(self, listener: Callable[[Settings], None]) -> None:
        self._listeners.append(listener)

    def update(self, change: Callable[[Settings], None]) -> Settings:
        """Apply a change to a copy, validate it, save it, then make it current."""
        with self._lock:
            draft = self.current.model_copy(deep=True)
            change(draft)
            draft = Settings.model_validate(draft.model_dump())
            self._save(draft)
            self.current = draft
        for listener in list(self._listeners):
            listener(draft)
        return draft

    def _save(self, settings: Settings) -> None:
        data = settings.model_dump_json(indent=2).encode("utf-8")
        try:
            if self.path.is_file():
                write_atomic(self.path.with_suffix(".bak"), self.path.read_bytes())
            write_atomic(self.path, data)
        except OSError as exc:
            raise ConfigError(detail=str(exc)) from exc
