"""Builds ULTRON from its parts. The interface, the tests and the diagnostics all use this same object."""

import logging
import os
import platform
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ultron import __version__, build_info
from ultron.cloud_ai.client import CloudService, download_model
from ultron.core import netguard
from ultron.core.config import SettingsStore
from ultron.core.errors import BackupError, DatabaseError, UltronError, VaultLocked
from ultron.core.events import EventBus, Notice, VaultChanged
from ultron.core.files import human_size
from ultron.core.lifecycle import RunMarker, Shutdown, SingleInstance
from ultron.core.logs import setup_logging
from ultron.core.paths import AppPaths
from ultron.core.types import CancelToken, Mode
from ultron.data.audit import AuditLog
from ultron.data.database import Database
from ultron.data.stores import HistoryStore, Ledger, MemoryStore
from ultron.desktop_control.actions import Origin
from ultron.desktop_control.permissions import PermissionStore
from ultron.desktop_control.pilot import Pilot, WorkflowStore
from ultron.desktop_control.pipeline import ActionPipeline
from ultron.desktop_control.system import DesktopSystem, current_system
from ultron.intelligence.personality import Personality
from ultron.knowledge.library import DocumentLibrary
from ultron.local_ai.engine import LocalEmbedder, LocalEngine
from ultron.local_ai.gguf import ModelFileError
from ultron.local_ai.models import CatalogItem, ModelLibrary, ModelRecord
from ultron.local_ai.resources import ResourceMonitor
from ultron.orchestration.assistant import Assistant, SilentUi, Turn
from ultron.security.backup import BackupInfo, create_backup, restore_to_folder, switch_to_restored
from ultron.security.integrity import IntegrityReport, check_program
from ultron.security.vault import Vault
from ultron.voice.audio import AudioBackend, SoundDevices
from ultron.voice.mode import EarProcess, Listener, VoiceMode
from ultron.voice.session import SpokenReply, VoiceSession

log = logging.getLogger(__name__)


class Application:
    def __init__(
        self,
        paths: AppPaths | None = None,
        *,
        system: DesktopSystem | None = None,
        audio: AudioBackend | None = None,
        listener: Callable[[], Listener] = EarProcess,
    ) -> None:
        self.paths = (paths or AppPaths.discover()).prepare()
        self.instance = SingleInstance(self.paths.data / "ultron.lock")
        self.instance.acquire()
        self.shutdown = Shutdown()
        self.shutdown.add("instance lock", self.instance.release)
        self.settings = SettingsStore(self.paths.settings_file)
        setup_logging(self.paths.logs, keep_days=self.settings.current.privacy.log_days)
        netguard.install()  # from here on, this process can reach only this PC
        self.marker = RunMarker(self.paths.data / "running.json")
        self.unclean_start = self.marker.begin()
        self.shutdown.add("run marker", self.marker.end)
        self.paths.clear_temp()
        self.shutdown.add("temporary files", self.paths.clear_temp)
        self.started = time.time()
        self.bus = EventBus()
        self.vault = Vault(self.paths.vault)
        self.monitor = ResourceMonitor()
        self.system = system or current_system()
        self.db = Database(None, None)
        self._make_stores(os.urandom(32))
        self.shutdown.add("database", lambda: self.db.close())
        self.models = ModelLibrary(self.paths, self.settings)
        self.local = LocalEngine(self.paths, self.settings, self.models, self.bus)
        self.shutdown.add("local AI", self.local.close)
        self.embedder = LocalEmbedder(self.paths, self.settings, self.models)
        self.shutdown.add("search engine", self.embedder.close)
        self.cloud = CloudService(self.settings, self._secret, lambda: self.ledger)
        self.shutdown.add("network gate", self.cloud.stop)
        self.actions = ActionPipeline(self.system, lambda: self.permissions, lambda: self.audit, self.status_text)
        self.pilot = Pilot(self.actions, self.settings)
        self.assistant = Assistant(self)
        self.audio = audio or SoundDevices()
        self.voice_ui: Callable[[], Any] = SilentUi
        self.on_voice_turn: Callable[[str, Any], None] = lambda *_: None
        self.voice = VoiceSession(self.settings, self.cloud, self.bus, self.audio, self._voice_turn, lambda: self.personality, self._locked)
        self.shutdown.add("voice", self.voice.stop)
        self.voice_mode = VoiceMode(self.settings, self.bus, self.voice, self.audio, listener)
        self.shutdown.add("voice mode", self.voice_mode.stop)
        self.last_activity = time.monotonic()
        self.turn_lock = threading.Lock()
        log.info("ULTRON %s started, unclean previous stop: %s", __version__, self.unclean_start)

    # Storage that depends on the vault -----------------------------------------------------------------
    def _make_stores(self, audit_key: bytes) -> None:
        self.history = HistoryStore(self.db)
        self.memories = MemoryStore(self.db)
        self.ledger = Ledger(self.db)
        self.permissions = PermissionStore(self.db)
        self.workflows = WorkflowStore(self.db)
        self.audit = AuditLog(self.db, audit_key)
        self.documents = DocumentLibrary(self.db, getattr(self, "embedder", None))

    @property
    def personality(self) -> Personality:
        return Personality(self.settings.current.address)

    def _locked(self) -> bool:
        return self.vault.exists and not self.vault.unlocked

    def _secret(self, name: str) -> str | None:
        if not self.vault.unlocked:
            raise VaultLocked()
        return self.vault.secret(name)

    def create_vault(self, password: str) -> str:
        recovery = self.vault.create(password)
        self._open_storage()
        return recovery

    def unlock(self, password: str) -> None:
        self.vault.unlock(password)
        self._open_storage()

    def unlock_with_recovery(self, recovery: str, new_password: str) -> None:
        self.vault.unlock_with_recovery(recovery, new_password)
        self._open_storage()

    def _open_storage(self) -> None:
        try:
            db = Database(self.paths.database, self.vault.key("database"))
        except DatabaseError:
            self.vault.lock()
            raise
        if self.unclean_start and not db.healthy():
            db.close()
            self.vault.lock()
            raise DatabaseError("My database was damaged when I was cut off, Sir. Please restore a backup in Settings, Backup.")
        old, self.db = self.db, db
        self._make_stores(self.vault.key("audit"))
        old.close()
        self.assistant.new_conversation()
        privacy = self.settings.current.privacy
        self.history.purge(privacy.history_days)
        if not self.audit.verify():
            self.bus.publish(
                Notice("The record of actions was changed outside ULTRON, Sir. Please check it in Settings, Security.", "warning")
            )
        else:
            self.audit.purge(privacy.audit_days)
        generation = int((self.db.one("SELECT value FROM meta WHERE key='vault_generation'") or {"value": "0"})["value"])
        if self.vault.generation < generation:
            self.bus.publish(
                Notice("An older copy of your cloud keys was put back, Sir. If you did not do this, please replace your keys.", "warning")
            )
        self._note_generation()
        self.touch()
        self.bus.publish(VaultChanged(True))

    def _note_generation(self) -> None:
        self.db.execute(
            "INSERT INTO meta(key, value) VALUES('vault_generation', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(self.vault.generation),),
        )

    def set_cloud_key(self, provider: str, key: str, free_plan: bool) -> None:
        self.vault.set_secret(f"cloud:{provider}", key)
        self.vault.set_secret(f"plan:{provider}", "free" if free_plan else "paid")
        self._note_generation()
        self.audit.record("Save cloud key", provider, level=2, decision="user", outcome="saved")

    def remove_cloud_key(self, provider: str) -> None:
        self.vault.delete_secret(f"cloud:{provider}")
        self.vault.delete_secret(f"plan:{provider}")
        self._note_generation()
        self.audit.record("Remove cloud key", provider, level=2, decision="user", outcome="removed")

    def lock(self) -> None:
        """Forget everything private at once. ULTRON keeps working with an empty, temporary memory."""
        if not self.vault.unlocked:
            return
        self.voice.stop()
        self.voice_mode.finish()
        self.cloud.stop()
        old = self.db
        self.db = Database(None, None)
        self._make_stores(os.urandom(32))
        self.assistant.new_conversation()
        old.close()
        self.vault.lock()
        self.bus.publish(VaultChanged(False))

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def seconds_to_lock(self) -> float:
        return max(0.0, self.settings.current.privacy.auto_lock_minutes * 60 - (time.monotonic() - self.last_activity))

    def lock_if_idle(self) -> bool:
        waiting = self.voice_mode.on and self.settings.current.voice.keep_vault_open
        busy = waiting or self.voice.active or self.pilot.running or self.turn_lock.locked()
        if self.vault.unlocked and not busy and self.seconds_to_lock() <= 0:
            self.lock()
            self.bus.publish(Notice("I locked the vault after a quiet period, Sir."))
            return True
        return False

    # Modes and voice -----------------------------------------------------------------------------------
    def set_mode(self, mode: Mode) -> None:
        def change(s: Any) -> None:
            s.mode = mode

        self.settings.update(change)

    def _voice_turn(self, text: str, cancel: CancelToken) -> SpokenReply:
        with self.turn_lock:
            self.touch()
            reply = self.assistant.handle(Turn(text, origin=Origin.SPOKEN), self.voice_ui(), cancel)
            self.on_voice_turn(text, reply)
        if reply.outcome is not None and reply.outcome.names_files:  # say how it went, without the names
            return SpokenReply(
                "Done, Sir. The details are on the screen." if reply.outcome.ok else "That did not work, Sir. Please look at the screen."
            )
        if reply.pilot is not None:
            return SpokenReply(
                "The plan is finished, Sir." if reply.pilot.finished else "The plan stopped, Sir. Please look at the screen."
            )
        return SpokenReply(reply.text, reply.privacy)

    # Models --------------------------------------------------------------------------------------------
    def download(self, item: CatalogItem, cancel: CancelToken, progress: Callable[[int], None]) -> ModelRecord:
        if self.settings.current.mode is Mode.LOCAL:
            raise UltronError("Local AI mode is on, Sir. Please switch to Automatic to download a model.")
        target = self.paths.models / item.file
        if not target.exists():
            partial = target.with_suffix(".partial")
            download_model(item.url, partial, item.size, cancel, progress, test_loopback=bool(self.settings.current.cloud.test_base_urls))
            partial.replace(target)
        try:
            record = self.models.approve(target, stop=lambda: cancel.cancelled)
        except InterruptedError:
            cancel.check()
            raise
        except ModelFileError:
            target.unlink(missing_ok=True)
            raise UltronError("The downloaded file is not a usable model, Sir, so I deleted it.") from None
        if record.sha256 != item.sha256:
            self.models.forget(target)
            target.unlink(missing_ok=True)
            raise UltronError("The downloaded file did not match its published fingerprint, Sir, so I deleted it.")
        self.audit.record("Download model", item.source, level=3, decision="approved", outcome="fingerprint matched")
        return record

    # Backup --------------------------------------------------------------------------------------------
    def backup(self, folder: Path | None = None) -> BackupInfo:
        if not self.vault.unlocked:
            raise BackupError("Please unlock the vault first, Sir, so that I can make a backup.")
        info = create_backup(self.paths, self.vault, self.db, folder)
        self.audit.record("Backup", str(info.path), level=0, decision="user", outcome="written and read back")
        return info

    def restore(self, backup: Path, *, password: str | None = None, recovery: str | None = None) -> Path:
        """Check the whole backup first, then swap. ULTRON must be restarted afterwards."""
        staging = self.paths.root / "recovery" / f"restoring-{int(time.time())}"
        restore_to_folder(backup, staging, password=password, recovery=recovery)
        self.lock()
        self.vault.lock()
        self.db.close()
        aside = switch_to_restored(self.paths, staging)
        self.db = Database(None, None)
        self._make_stores(os.urandom(32))
        return aside

    # Reports -------------------------------------------------------------------------------------------
    def check_files(self, *, full: bool = False, progress: Callable[[int, int], None] | None = None) -> IntegrityReport:
        return check_program(self.paths.root, full=full, progress=progress)

    def status_text(self) -> str:
        r = self.monitor.read()
        mode = {"local": "Local AI", "cloud": "Cloud AI", "auto": "Automatic"}[self.settings.current.mode]
        return (
            f"Here is the status, Sir:\n\n- CPU: {r.cpu_percent:.0f}%\n- RAM: {r.ram_used_gb:.1f} of {r.ram_total_gb:.1f} GB\n"
            f"- ULTRON itself: {r.own_ram_mb:.0f} MB\n- Mode: {mode}\n- Local model: {self.local.model_name}, {self.local.status().lower()}\n"
            f"- Voice: {'listening' if self.voice.active else 'waiting for “Hey, ULTRON”' if self.voice_mode.on else 'off'}\n- Vault: {'unlocked' if self.vault.unlocked else 'locked'}"
        )

    def diagnostics(self) -> dict[str, Any]:
        """Facts for troubleshooting. It holds no conversation, document, key or personal path."""
        r = self.monitor.read()
        model = self.models.chat_model()
        return {
            "version": __version__,
            "build": build_info.BUILD_DATE,
            "engine": build_info.ENGINE_BUILD,
            "python": platform.python_version(),
            "windows": platform.platform(),
            "processor": platform.processor(),
            "cpu_percent": r.cpu_percent,
            "ram_total_gb": round(r.ram_total_gb, 1),
            "ram_used_gb": round(r.ram_used_gb, 1),
            "ultron_ram_mb": round(r.own_ram_mb),
            "mode": str(self.settings.current.mode),
            "local_model": model.name if model else None,
            "local_model_size": human_size(model.size) if model else None,
            "engine_status": self.local.status(),
            "vault": "unlocked" if self.vault.unlocked else ("locked" if self.vault.exists else "not created"),
            "cloud_provider": self.settings.current.cloud.provider,
            "gate_running": self.cloud.gate_running,
            "voice_on": self.voice.active,
            "voice_mode": self.voice_mode.state,
            "pilot_available": self.pilot.released(),
            "unclean_previous_stop": self.unclean_start,
        }

    def close(self) -> list[str]:
        return self.shutdown.run()
