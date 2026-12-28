"""Settings. Every control changes real behaviour at once and is saved."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ultron import __version__, build_info
from ultron.app import Application
from ultron.cloud_ai.providers import CHECKED, PROVIDERS
from ultron.core.config import Settings
from ultron.core.errors import UltronError
from ultron.core.files import human_size, write_atomic
from ultron.core.types import Mode
from ultron.interface import theme
from ultron.interface.dialogs import Password, TextDialog, YesNoDialog
from ultron.interface.managers import AuditViewer, PermissionManager, WorkflowManager, day
from ultron.interface.widgets import button, column, label, row, scrolling
from ultron.interface.workers import Job
from ultron.local_ai.benchmark import BenchmarkReport, run_benchmark
from ultron.local_ai.models import CatalogItem, ModelRecord
from ultron.security.backup import list_backups


class Page(QWidget):
    """One tab: headed groups of rows, each with a name, a control and a short note."""

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.stack = QVBoxLayout(self)
        self.stack.setContentsMargins(4, 20, 16, 20)
        self.stack.setSpacing(12)

    def section(self, text: str, note: str = "") -> None:
        if self.stack.count():
            self.stack.addSpacing(16)
        self.stack.addWidget(label(text, "section"))
        if note:
            self.stack.addWidget(label(note, "quiet"))

    def line(self, name: str, control: QWidget, note: str = "") -> None:
        control.setAccessibleName(name)
        control.setAccessibleDescription(note)
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setColumnMinimumWidth(1, 280)
        grid.setHorizontalSpacing(24)
        grid.addLayout(column(label(name), *([label(note, "small")] if note else []), spacing=2), 0, 0)
        grid.addWidget(control, 0, 1, Qt.AlignmentFlag.AlignVCenter)
        self.stack.addLayout(grid)

    def save(self, change: Callable[[Settings], None]) -> None:
        try:
            self.app.settings.update(change)
        except (UltronError, ValueError) as exc:
            YesNoDialog(self, "That setting could not be saved, Sir", str(getattr(exc, "user_message", exc))[:300], "Close", "Close").exec()

    def check(self, name: str, value: bool, change: Callable[[Settings, bool], None], note: str = "") -> QCheckBox:
        box = QCheckBox(name)
        box.setChecked(value)
        box.setAccessibleDescription(note)
        box.toggled.connect(lambda on: self.save(lambda s: change(s, on)))
        self.stack.addWidget(box)
        if note:
            self.stack.addWidget(label(note, "small"))
        return box

    def number(
        self,
        name: str,
        value: int,
        low: int,
        high: int,
        change: Callable[[Settings, int], None],
        note: str = "",
        suffix: str = "",
        step: int = 1,
    ) -> QSpinBox:
        box = QSpinBox()
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setSuffix(suffix)
        box.setValue(value)
        box.setKeyboardTracking(False)
        box.valueChanged.connect(lambda v: self.save(lambda s: change(s, v)))
        self.line(name, box, note)
        return box

    def choice(
        self, name: str, options: list[tuple[str, str]], value: str, change: Callable[[Settings, str], None], note: str = ""
    ) -> QComboBox:
        box = QComboBox()
        for key, text in options:
            box.addItem(text, key)
        box.setCurrentIndex(max(0, box.findData(value)))
        box.currentIndexChanged.connect(lambda _i: self.save(lambda s: change(s, box.currentData())))
        self.line(name, box, note)
        return box


def _set(path: str) -> Callable[[Settings, Any], None]:
    """Makes a function that sets one nested setting, such as 'voice.speak_replies'."""

    def change(settings: Settings, value: Any) -> None:
        target: Any = settings
        *parents, last = path.split(".")
        for name in parents:
            target = getattr(target, name)
        setattr(target, last, value)

    return change


class GeneralPage(Page):
    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current
        self.section("How I speak")
        self.address = QLineEdit(s.address)
        self.address.setMaxLength(24)
        self.address.editingFinished.connect(lambda: self.save(lambda c: _set("address")(c, self.address.text().strip() or "Sir")))
        self.line("How I address you", self.address, "The default is Sir.")
        self.check("Offer suggestions when they help", s.suggestions, _set("suggestions"))
        self.section("Look")
        themes, refused = theme.find(app.paths.themes)
        note = "Applies at once. More themes can be put in the folder data/themes. The manual explains how."
        if refused:
            note += f" I could not use: {', '.join(refused[:3])}."
        self.theme = self.choice("Theme", [(key, t.name) for key, t in themes.items()], s.ui.theme, _set("ui.theme"), note)
        self.section("Window")
        self.check("Keep ULTRON above other windows", s.ui.always_on_top, _set("ui.always_on_top"))
        self.choice(
            "Movement of the core",
            [("system", "Follow Windows"), ("on", "Always reduced"), ("off", "Always full")],
            s.ui.reduced_motion,
            _set("ui.reduced_motion"),
            "Reduced movement keeps the core still. Its light and the words still change.",
        )
        self.number("Text size", s.ui.text_scale, 100, 200, _set("ui.text_scale"), "Applies at once.", " %", 10)
        self.stack.addStretch(1)


class ModelsPage(Page):
    changed = Signal()

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current.local
        self.job: Job | None = None
        self.section(
            "Models on this PC", "Only models that you approve can run. Approving reads the whole file and records its fingerprint."
        )
        self.list = QListWidget()
        self.list.setMinimumHeight(190)
        self.list.setWordWrap(True)
        self.list.setAccessibleName("Models on this PC")
        self.stack.addWidget(self.list)
        self.approve_button = button("Approve", self._approve, "primary")
        self.stack.addLayout(row(self.approve_button, button("Use this one", self._use), button("Remove approval", self._forget), 1))
        self.stack.addLayout(row(button("Add a model file", self._add_file), button("Look in another folder", self._add_folder), 1))
        self.section(
            "Get a model",
            "Downloaded straight from the model site, then checked against its published fingerprint. Nothing about you is sent.",
        )
        self.catalog = QComboBox()
        self.catalog.setAccessibleName("Model to download")
        for item in app.models.catalog:
            self.catalog.addItem(f"{item.name}, {human_size(item.size)}", item)
        self.catalog_note = label("", "small")
        self.catalog.currentIndexChanged.connect(lambda _i: self._catalog_text())
        self.stack.addWidget(self.catalog)
        self.stack.addWidget(self.catalog_note)
        self.download_button = button("Download", self._download, "primary")
        self.stop_button = button("Stop", self._stop)
        self.stop_button.setEnabled(False)
        self.stack.addLayout(row(self.download_button, self.stop_button, 1))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.message = label("", "quiet")
        self.message.setAccessibleName("Model message")
        self.stack.addWidget(self.bar)
        self.stack.addWidget(self.message)
        self.section("Speed test", "Measures this model on this PC. It takes a few minutes and uses the whole processor.")
        self.bench_button = button("Run the speed test", self._benchmark)
        self.stack.addLayout(row(self.bench_button, 1))
        self.results = label("", "", selectable=True)
        self.stack.addWidget(self.results)
        self.section("Performance")
        self.number(
            "Context size",
            s.context_tokens,
            1024,
            32768,
            _set("local.context_tokens"),
            "How much text the model sees at once. More needs more memory.",
            " tokens",
            1024,
        )
        self.threads = self.number(
            "Processor threads",
            s.threads,
            0,
            128,
            _set("local.threads"),
            "0 chooses automatically. The speed test suggests the best value.",
        )
        self.number(
            "Unload after quiet time",
            s.idle_unload_minutes,
            0,
            240,
            _set("local.idle_unload_minutes"),
            "Frees memory. 0 keeps the model loaded.",
            " min",
        )
        self.number("Longest answer", s.max_answer_tokens, 64, 8192, _set("local.max_answer_tokens"), "", " tokens", 128)
        self.number(
            "Memory to leave free",
            s.min_free_ram_mb,
            256,
            16000,
            _set("local.min_free_ram_mb"),
            "I refuse to load a model that would leave less.",
            " MB",
            256,
        )
        self.stack.addStretch(1)
        self._catalog_text()
        self.refresh()

    def _catalog_text(self) -> None:
        item: CatalogItem = self.catalog.currentData()
        self.catalog_note.setText(f"{item.note} Made by {item.maker}. Licence {item.licence}. From {item.source}.")

    def refresh(self) -> None:
        current = self.app.models.chat_model()
        s = self.app.settings.current.local
        self.list.clear()
        for r in self.app.models.scan():
            stored = self.app.paths.store(r.path)
            use = (
                "In use"
                if (r.kind == "chat" and current and r.path == current.path) or stored in (s.vision_addon, s.embedding_model)
                else ""
            )
            state = r.problem or ("Approved" if r.approved else "Not approved yet")
            kind = {"chat": "Chat", "vision": "Vision add-on", "embedding": "Search by meaning"}[r.kind]
            text = f"{r.name}{'  •  ' + use if use else ''}\n{kind}, {human_size(r.size)}, {r.quantization or 'unknown type'}, licence {r.licence}. {state}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, r)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.message.setText("There are no models here yet, Sir. Download one below, or add a file.")
        self.changed.emit()

    def _selected(self) -> ModelRecord | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _busy(self, on: bool) -> None:
        for item in (self.approve_button, self.download_button, self.bench_button):
            item.setEnabled(not on)
        self.stop_button.setEnabled(on)
        self.bar.setVisible(on)

    def _run(self, work: Callable[[Job], Any], done: Callable[[Any], None], total: int = 0) -> None:
        job = Job(work)
        self.job = job
        self._busy(True)
        self.bar.setRange(0, 1000 if total else 0)

        def progress(value: object) -> None:
            if isinstance(value, int) and total:
                self.bar.setValue(int(value * 1000 / total))
                self.message.setText(f"{human_size(value)} of {human_size(total)}")
            elif isinstance(value, str):
                self.message.setText(value)

        job.progress.connect(progress)
        job.done.connect(done)
        job.failed.connect(self.message.setText)
        job.ended.connect(lambda: self._busy(False))
        job.start()

    def _stop(self) -> None:
        if self.job:
            self.job.cancel.cancel()

    def _approve(self) -> None:
        if (record := self._selected()) is None:
            return

        def done(result: ModelRecord) -> None:
            known = " It matches the catalogue." if any(c.sha256 == result.sha256 for c in self.app.models.catalog) else ""
            self.refresh()
            self.message.setText(f"{result.name} is approved, Sir.{known} Fingerprint {result.sha256[:16]}.")
            if result.kind == "vision":
                self._apply(result)

        self._run(lambda job: self.app.models.approve(record.path, job.progress.emit, lambda: job.cancel.cancelled), done, record.size)

    def _apply(self, record: ModelRecord) -> None:
        field = {"chat": "local.model", "vision": "local.vision_addon", "embedding": "local.embedding_model"}[record.kind]
        self.save(lambda s: _set(field)(s, self.app.paths.store(record.path)))
        self.app.local.unload()
        self.refresh()

    def _use(self) -> None:
        record = self._selected()
        if record is None:
            return
        if not record.approved:
            self.message.setText("Please approve this model first, Sir.")
            return
        self._apply(record)
        self.message.setText(f"I will use {record.name}, Sir.")

    def _forget(self) -> None:
        if record := self._selected():
            self.app.local.unload()
            self.app.models.forget(record.path)
            self.refresh()

    def _add_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Choose a model file", "", "GGUF models (*.gguf)")
        if name:
            path = Path(name)

            def done(record: ModelRecord) -> None:
                self.refresh()
                self.message.setText(f"{record.name} was copied and approved, Sir.")

            self._run(
                lambda job: self.app.models.add_file(path, job.progress.emit, lambda: job.cancel.cancelled), done, path.stat().st_size
            )

    def _add_folder(self) -> None:
        if folder := QFileDialog.getExistingDirectory(self, "Folder with GGUF models"):
            self.save(lambda s: s.local.extra_folders.append(folder) if folder not in s.local.extra_folders else None)
            self.refresh()

    def _download(self) -> None:
        item: CatalogItem = self.catalog.currentData()
        if self.app.settings.current.mode is Mode.LOCAL:
            self.message.setText("Local AI mode is on, Sir. Please switch to Automatic to download a model.")
            return
        ask = YesNoDialog(
            self,
            f"Download {item.name}, Sir?",
            f"{human_size(item.size)} from {item.source} into my models folder. Licence {item.licence}. "
            "You can stop at any time and continue later.",
            "Download",
            "Not now",
        )
        if ask.exec() != QDialog.DialogCode.Accepted:
            return

        def done(result: ModelRecord) -> None:
            self._apply(result)
            self.message.setText(f"{result.name} is ready, Sir. Its fingerprint matches.")

        self._run(lambda job: self.app.download(item, job.cancel, job.progress.emit), done, item.size)

    def _benchmark(self) -> None:
        def done(report: BenchmarkReport) -> None:
            self.results.setText(report.text())
            folder = self.app.paths.reports
            folder.mkdir(parents=True, exist_ok=True)
            name = folder / f"benchmark-{report.facts['date'].replace(':', '')}.json"
            write_atomic(name, json.dumps(report, default=vars, indent=1).encode())
            self.message.setText(
                f"Finished, Sir. The full numbers are in {name.name} in docs, test-reports. The best thread setting here is {report.best_threads}."
            )

        self._run(lambda job: run_benchmark(self.app.local, job.cancel, job.progress.emit), done)


class CloudPage(Page):
    changed = Signal()

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current.cloud
        self.section("Provider", "Keys are encrypted in the vault. I use them only with their own provider.")
        self.provider = QComboBox()
        for p in PROVIDERS.values():
            self.provider.addItem(p.name, p.id)
        self.provider.setCurrentIndex(max(0, self.provider.findData(s.provider)))
        self.provider.currentIndexChanged.connect(lambda _i: self._switch())
        self.line("Main provider", self.provider)
        self.note = label("", "small")
        self.stack.addWidget(self.note)
        self.key = Password("Paste the key here")
        self.line("Key", self.key, "It is hidden, stored encrypted and never written to a log.")
        self.free = QCheckBox("This key is on a free plan")
        self.stack.addWidget(self.free)
        self.save_button = button("Save key", self._save_key, "primary")
        self.remove_button = button("Remove key", self._remove_key, "risky")
        self.test_button = button("Test and list models", self._test)
        self.stack.addLayout(row(self.save_button, self.test_button, self.remove_button, 1))
        self.message = label("", "quiet")
        self.stack.addWidget(self.message)
        self.section("Models", f"Built-in names and prices were checked on {CHECKED}. Use the test button to read the live list.")
        self.models: dict[str, QComboBox] = {}
        for purpose, title in (
            ("chat", "Conversation"),
            ("vision", "Pictures"),
            ("stt", "Speech to text"),
            ("tts", "Speech output"),
            ("voice", "Voice name"),
        ):
            box = QComboBox()
            box.setEditable(True)
            if (edit := box.lineEdit()) is not None:
                edit.setAccessibleName(title)
                edit.editingFinished.connect(lambda p=purpose, b=box: self._pick(p, b.currentText()))
            box.activated.connect(lambda _i, p=purpose, b=box: self._pick(p, b.currentText()))
            self.models[purpose] = box
            self.line(title, box)
        self.section("Cost and privacy")
        self.cap = QDoubleSpinBox()
        self.cap.setRange(0, 1000)
        self.cap.setDecimals(2)
        self.cap.setPrefix("$ ")
        self.cap.setValue(s.monthly_cap_usd)
        self.cap.setKeyboardTracking(False)
        self.cap.valueChanged.connect(lambda v: self.save(lambda c: _set("cloud.monthly_cap_usd")(c, v)))
        self.line("Monthly limit", self.cap, "I stop using paid plans before this is reached. 0 means free plans only.")
        self.usage = label("", "small")
        self.stack.addWidget(self.usage)
        self.fallback = self.choice(
            "Second provider",
            [("", "None"), *((p.id, p.name) for p in PROVIDERS.values())],
            s.fallback_provider,
            _set("cloud.fallback_provider"),
            "Tried in Automatic mode when the main one fails. General content only.",
        )
        self.check(
            "Personal content may go online without asking",
            s.allow_personal,
            _set("cloud.allow_personal"),
            "This covers memory marked “may go online” and spoken answers about it. Documents and pictures always ask.",
        )
        self.stack.addStretch(1)
        self._switch(save=False)

    @property
    def current(self) -> str:
        return str(self.provider.currentData())

    def _switch(self, *, save: bool = True) -> None:
        spec = PROVIDERS[self.current]
        if save:
            self.save(lambda s: _set("cloud.provider")(s, spec.id))
        self.note.setText(f"{spec.data_note} Create a key at {spec.key_page}")
        self.note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.free.setChecked(self.app.cloud.on_free_plan(spec.id))
        self.key.clear()
        for purpose, box in self.models.items():
            chosen = self.app.settings.current.cloud.models.get(f"{spec.id}:{purpose}", "")
            standard = (
                spec.tts_voice
                if purpose == "voice"
                else {"chat": spec.chat_model, "vision": spec.vision_model, "stt": spec.stt_model, "tts": spec.tts_model}[purpose]
            )
            box.clear()
            names = list(dict.fromkeys(n for n in (chosen, standard, *(spec.prices if purpose == "chat" else ())) if n))
            box.addItems(names)
            box.setEnabled(bool(standard))
            box.setPlaceholderText("Not offered by this provider")
        self.refresh()

    def refresh(self) -> None:
        unlocked = self.app.vault.unlocked
        has = unlocked and bool(self.app.cloud.key(self.current))
        for item in (self.key, self.free, self.save_button):
            item.setEnabled(unlocked)
        self.remove_button.setEnabled(has)
        self.test_button.setEnabled(has)
        self.key.setPlaceholderText("A key is saved. Paste a new one to replace it" if has else "Paste the key here")
        if not unlocked:
            self.message.setText("Please unlock or create the vault first, Sir. Keys are never stored without it.")
        used = self.app.ledger.month()
        self.usage.setText(
            f"This month: {used.input_tokens + used.output_tokens:,} tokens, ${used.cost_usd:.4f}. Costs are my own calculation; your provider's bill is final."
        )
        self.changed.emit()

    def _pick(self, purpose: str, name: str) -> None:
        name = name.strip()
        if name:
            self.save(lambda s: s.cloud.models.__setitem__(f"{self.current}:{purpose}", name))

    def _save_key(self) -> None:
        key = self.key.text().strip()
        if len(key) < 12 or any(ch.isspace() for ch in key):
            self.message.setText("That does not look like a complete key, Sir.")
            return
        try:
            self.app.set_cloud_key(self.current, key, self.free.isChecked())
        except UltronError as exc:
            self.message.setText(exc.user_message)
            return
        self.key.clear()
        self.refresh()
        self.message.setText("The key is saved in your vault, Sir. You can test it now.")

    def _remove_key(self) -> None:
        self.app.remove_cloud_key(self.current)
        self.refresh()
        self.message.setText("The key is removed, Sir. You may also want to cancel it on the provider's site.")

    def _test(self) -> None:
        provider = self.current
        self.test_button.setEnabled(False)
        self.message.setText("Asking the provider.")

        def done(names: list[str]) -> None:
            for purpose, box in self.models.items():
                if purpose == "voice" or not box.isEnabled():
                    continue
                now = box.currentText()
                wanted = [
                    n
                    for n in names
                    if ("whisper" in n or "transcribe" in n) == (purpose == "stt") and ("tts" in n or "orpheus" in n) == (purpose == "tts")
                ]
                box.clear()
                box.addItems(list(dict.fromkeys([now, *wanted])))
                box.setCurrentText(now)
            self.message.setText(f"The key works, Sir. {len(names)} models are available.")

        job = Job(lambda j: self.app.cloud.list_models(provider, j.cancel))
        job.done.connect(done)
        job.failed.connect(self.message.setText)
        job.ended.connect(lambda: self.test_button.setEnabled(True))
        job.start()


class VoicePage(Page):
    level = Signal(object)  # from the listening thread

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current.voice
        self.section(
            "Voice Mode",
            "Voice Mode is off until you press Hands-Free, and always off when I start. While it is on, a small part of me listens on "
            "this PC for “Hey, ULTRON”. That sound is never sent, saved or shown. What you say after the phrase goes to the speech "
            "service below, except in Local AI mode, where you type instead.",
        )
        self.choice(
            "How easily I hear my name",
            [("low", "Careful: fewer false starts"), ("normal", "Normal"), ("high", "Easily: for quiet voices")],
            s.wake_sensitivity,
            _set("voice.wake_sensitivity"),
        )
        self.number(
            "Close the popup after quiet time",
            s.follow_up_seconds,
            5,
            120,
            _set("voice.follow_up_seconds"),
            "Then I wait for the phrase again.",
            " s",
            5,
        )
        self.check(
            "Keep the vault open while Voice Mode is on",
            s.keep_vault_open,
            _set("voice.keep_vault_open"),
            "Anyone in the room could then ask about your saved memory and files. Leave this off if other people are near.",
        )
        self.test_button = button("Test the phrase", self._test)
        self.test_level = QProgressBar()
        self.test_level.setRange(0, 100)
        self.test_level.setTextVisible(False)
        self.test_level.setAccessibleName("How sure I am that I heard the phrase")
        self.test_level.hide()
        self.test_text = label("The test opens the microphone for one minute. It keeps nothing.", "small")
        self.stack.addLayout(row(self.test_button, 1))
        self.stack.addWidget(self.test_level)
        self.stack.addWidget(self.test_text)
        self.count = 0
        self.level.connect(self._level)
        self.test_end = QTimer(self)
        self.test_end.setSingleShot(True)
        self.test_end.timeout.connect(self.end_test)
        self.section("Speech service")
        self.choice(
            "Speech to text", [(p.id, p.name) for p in PROVIDERS.values() if p.stt_model], s.stt_provider, _set("voice.stt_provider")
        )
        self.choice(
            "Speech output",
            [
                (p.id, p.name + (" (English, Bangla)" if "bn" in p.tts_languages else " (English)"))
                for p in PROVIDERS.values()
                if p.tts_model
            ],
            s.tts_provider,
            _set("voice.tts_provider"),
        )
        self.choice(
            "Language I listen for", [("auto", "Detect it"), ("en", "English"), ("bn", "Bangla")], s.language, _set("voice.language")
        )
        self.check(
            "Read answers aloud",
            s.speak_replies,
            _set("voice.speak_replies"),
            "Private answers are shown on the screen and never read aloud.",
        )
        self.number(
            "Talk now: switch off after quiet time",
            s.auto_off_minutes,
            1,
            60,
            _set("voice.auto_off_minutes"),
            "For the microphone button in the command bar.",
            " min",
        )
        self.section("Devices")
        self.inputs, self.outputs = QComboBox(), QComboBox()
        for box, path in ((self.inputs, "voice.input_device"), (self.outputs, "voice.output_device")):
            box.addItem("Windows default", "")
            box.currentIndexChanged.connect(lambda _i, b=box, p=path: self.save(lambda c: _set(p)(c, b.currentData() or "")))
        self.line("Microphone", self.inputs)
        self.line("Speaker", self.outputs)
        self.message = label("", "quiet")
        self.stack.addLayout(row(button("Find my devices", self._find), 1))
        self.stack.addWidget(self.message)
        self.stack.addStretch(1)

    def _test(self) -> None:
        mode = self.app.voice_mode
        if mode.state == "testing":
            self.end_test()
            return
        if mode.on or self.app.voice.active:
            self.test_text.setText("Please turn voice off first, Sir.")
            return
        try:
            mode.start(test=self.level.emit)
        except UltronError as exc:
            self.test_text.setText(exc.user_message)
            return
        self.count = 0
        self.test_button.setText("Stop the test")
        self.test_level.show()
        self.test_text.setText("Microphone is on. Please say “Hey, ULTRON” a few times, Sir.")
        self.test_end.start(60_000)

    def _level(self, found: dict[str, Any]) -> None:
        if self.app.voice_mode.state != "testing":
            return
        self.test_level.setValue(round(float(found["score"]) * 100))
        if found["heard"]:
            self.count += 1
        quiet = " I hear almost nothing. Is the right microphone chosen?" if float(found["loud"]) < 0.002 and not self.count else ""
        times = "once" if self.count == 1 else f"{self.count} times"
        self.test_text.setText(f"Microphone is on. Heard the phrase {times}, Sir.{quiet}")

    def end_test(self) -> None:
        self.test_end.stop()
        if self.app.voice_mode.state == "testing":
            self.app.voice_mode.stop()
            self.test_text.setText(f"The test is over and the microphone is closed. I heard the phrase {self.count} times, Sir.")
        self.test_button.setText("Test the phrase")
        self.test_level.hide()

    def _find(self) -> None:
        finder = getattr(self.app.audio, "devices", None)
        if finder is None:
            self.message.setText("No sound devices are available, Sir.")
            return
        try:
            inputs, outputs = finder()
        except UltronError as exc:
            self.message.setText(exc.user_message)
            return
        s = self.app.settings.current.voice
        for box, names, now in ((self.inputs, inputs, s.input_device), (self.outputs, outputs, s.output_device)):
            box.blockSignals(True)
            box.clear()
            box.addItem("Windows default", "")
            for name in dict.fromkeys(names):
                box.addItem(name, name)
            box.setCurrentIndex(max(0, box.findData(now)))
            box.blockSignals(False)
        self.message.setText(f"I found {len(inputs)} microphones and {len(outputs)} speakers, Sir. The microphone was not opened.")


class SecurityPage(Page):
    changed = Signal()

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current.privacy
        self.section("What I keep")
        self.check(
            "Save conversations",
            s.save_history,
            _set("privacy.save_history"),
            "Encrypted on your drive. With this off, they are forgotten when I close.",
        )
        self.number(
            "Delete conversations after",
            s.history_days,
            0,
            3650,
            _set("privacy.history_days"),
            "0 keeps them until you delete them.",
            " days",
        )
        self.check(
            "Suggest things to remember",
            s.suggest_memories,
            _set("privacy.suggest_memories"),
            "Nothing is remembered until you approve it.",
        )
        self.section("Vault")
        self.number("Lock after quiet time", s.auto_lock_minutes, 1, 240, _set("privacy.auto_lock_minutes"), "", " min")
        self.old, self.new = Password("Current password"), Password("New password")
        self.stack.addLayout(row(self.old, self.new))
        self.change_button = button("Change password", self._change)
        self.stack.addLayout(row(self.change_button, 1))
        self.message = label("", "quiet")
        self.stack.addWidget(self.message)
        self.section("Permissions and records")
        self.stack.addLayout(
            row(
                button("Permissions", lambda: PermissionManager(self, app).exec()),
                button("Record of actions", lambda: AuditViewer(self, app).exec()),
                1,
            )
        )
        self.section("Program check", "Compares my program files with the list made when this version was built.")
        self.quick, self.full = button("Quick check", lambda: self._check(False)), button("Check every file", lambda: self._check(True))
        self.stack.addLayout(row(self.quick, self.full, 1))
        self.result = label("", "quiet")
        self.stack.addWidget(self.result)
        self.section("Traces on Windows")
        self.stack.addWidget(
            label(
                "I keep my files in my own folder, but I cannot promise zero traces. Windows and your antivirus may record that this drive was connected, "
                "that I ran, and files that were opened.",
                "quiet",
            )
        )
        self.stack.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        for item in (self.old, self.new, self.change_button):
            item.setEnabled(self.app.vault.unlocked)

    def _change(self) -> None:
        old, new = self.old.text(), self.new.text()
        self.change_button.setEnabled(False)
        self.message.setText("Changing the password.")
        job = Job(lambda _j: self.app.vault.change_password(old, new))
        job.done.connect(lambda _r: self.message.setText("The password is changed, Sir. Your recovery key stays the same."))
        job.failed.connect(self.message.setText)
        job.ended.connect(lambda: (self.old.clear(), self.new.clear(), self.change_button.setEnabled(True)))
        job.start()

    def _check(self, full: bool) -> None:
        self.quick.setEnabled(False)
        self.full.setEnabled(False)
        job = Job(lambda j: self.app.check_files(full=full, progress=lambda i, n: j.progress.emit(f"Checked {i} of {n} files")))

        def done(report: Any) -> None:
            if not report.available:
                self.result.setText("This copy has no file list, Sir, so it cannot be checked. Released packages include one.")
            elif report.ok:
                self.result.setText(f"All {report.checked} files match, Sir.")
            else:
                names = ", ".join([*report.changed, *report.missing, *report.unexpected][:6])
                self.result.setText(f"Some program files do not match, Sir: {names}. Please replace this copy with a fresh one.")

        job.progress.connect(self.result.setText)
        job.done.connect(done)
        job.failed.connect(self.result.setText)
        job.ended.connect(lambda: (self.quick.setEnabled(True), self.full.setEnabled(True)))
        job.start()


class PilotPage(Page):
    changed = Signal()
    run_plan = Signal(object)

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        s = app.settings.current.pilot
        self.section(
            "Pilot",
            "Runs a short plan of steps that you approve as a whole. It can open things, close apps and search the web. It cannot type, click, delete, "
            "install or change settings.",
        )
        self.enable = self.check("Allow Pilot", s.enabled and app.pilot.released(), _set("pilot.enabled"))
        self.enable.setEnabled(app.pilot.released())
        self.enable.toggled.connect(lambda _on: self.changed.emit())
        if not app.pilot.released():
            self.stack.addWidget(label("Pilot is locked in this build, because its safety tests have not been recorded as passed.", "warn"))
        self.number("Most steps in a plan", s.max_steps, 1, 10, _set("pilot.max_steps"))
        self.number("Time limit", s.max_seconds, 10, 300, _set("pilot.max_seconds"), "", " s", 10)
        self.stack.addLayout(row(button("Saved plans", self._plans), 1))
        self.stack.addWidget(label("You can also type: “Pilot: open Notepad, then open github.com”.", "small"))
        self.stack.addStretch(1)

    def _plans(self) -> None:
        manager = WorkflowManager(self, self.app)
        manager.run_plan.connect(self.run_plan)
        manager.exec()


class BackupPage(Page):
    restored = Signal()

    def __init__(self, app: Application) -> None:
        super().__init__(app)
        self.section(
            "Backup",
            "One encrypted file with your conversations, memory, document index, cloud keys and settings. Models are not included. "
            "It opens with your vault password or recovery key.",
        )
        self.make = button("Back up now", self._make, "primary")
        self.other = button("Back up to another place", self._elsewhere)
        self.stack.addLayout(row(self.make, self.other, 1))
        self.message = label("", "quiet")
        self.stack.addWidget(self.message)
        self.section("My backups", "The newest seven in my folder are kept. Please keep one copy on another device as well.")
        self.list = QListWidget()
        self.list.setMinimumHeight(180)
        self.list.setAccessibleName("My backups")
        self.stack.addWidget(self.list)
        self.section("Restore", "The backup is checked completely first. Your current data is moved aside, not deleted.")
        self.stack.addLayout(
            row(
                button("Restore the selected one", self._restore_selected, "risky"),
                button("Restore from a file", self._restore_file, "risky"),
                1,
            )
        )
        self.stack.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        for item in list_backups(self.app.paths.backups):
            entry = QListWidgetItem(f"{day(item.created)}, {human_size(item.size)}, version {item.version}")
            entry.setData(Qt.ItemDataRole.UserRole, item.path)
            self.list.addItem(entry)
        self.make.setEnabled(self.app.vault.unlocked)
        self.other.setEnabled(self.app.vault.unlocked)
        if not self.app.vault.unlocked:
            self.message.setText("Please unlock the vault to make a backup, Sir.")

    def _start(self, folder: Path | None) -> None:
        self.make.setEnabled(False)
        self.message.setText("Making the backup.")
        job = Job(lambda _j: self.app.backup(folder))
        job.done.connect(
            lambda info: (self.refresh(), self.message.setText(f"Backup {info.path.name} is written and was read back completely, Sir."))
        )
        job.failed.connect(self.message.setText)
        job.ended.connect(lambda: self.make.setEnabled(self.app.vault.unlocked))
        job.start()

    def _make(self) -> None:
        self._start(None)

    def _elsewhere(self) -> None:
        if folder := QFileDialog.getExistingDirectory(self, "Where should the backup go?"):
            self._start(Path(folder))

    def _restore_selected(self) -> None:
        if item := self.list.currentItem():
            self._restore(item.data(Qt.ItemDataRole.UserRole))

    def _restore_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Choose a backup", "", "ULTRON backups (*.ubk)")
        if name:
            self._restore(Path(name))

    def _restore(self, path: Path) -> None:
        ask = TextDialog(
            self,
            "Password or recovery key",
            "Use the password that was set when this backup was made, or the printed recovery key.",
            ok="Check and restore",
            secret=True,
        )
        if not ask.exec() or not ask.value():
            return
        value = ask.value()
        recovery = value if len(value) >= 40 and "-" in value else None
        self.message.setText("Checking the backup.")
        job = Job(lambda _j: self.app.restore(path, password=None if recovery else value, recovery=recovery))
        job.done.connect(
            lambda aside: (
                self.message.setText(f"Restored, Sir. Your earlier data is in {aside.name}. Please unlock the vault again."),
                self.restored.emit(),
            )
        )
        job.failed.connect(self.message.setText)
        job.start()


class AboutPage(Page):
    def __init__(self, app: Application) -> None:
        super().__init__(app)
        self.section(f"ULTRON {__version__}", f"Built {build_info.BUILD_DATE}. Local AI engine llama.cpp {build_info.ENGINE_BUILD}.")
        self.stack.addWidget(label("ULTRON is independent. It shares no memory with any other assistant.", "quiet"))
        self.section("Facts for troubleshooting", "This holds no conversation, document, key or personal folder name.")
        self.facts = label("", "", selectable=True)
        self.stack.addWidget(self.facts)
        self.stack.addLayout(row(button("Show", self._show, "primary"), button("Copy", self._copy), 1))
        self.section("Licences")
        self.stack.addWidget(
            label(
                "Built with Python, Qt for Python (LGPL-3.0), llama.cpp (MIT), SQLCipher, pypdfium2, python-docx, cryptography, HTTPX, Pydantic, Pillow, "
                "psutil and sounddevice. Fonts: Barlow and Noto Sans Bengali (SIL OFL 1.1). Full texts are in docs, licenses.",
                "quiet",
            )
        )
        self.stack.addStretch(1)

    def _show(self) -> None:
        self.facts.setText("\n".join(f"{k.replace('_', ' ')}: {v}" for k, v in self.app.diagnostics().items()))

    def _copy(self) -> None:
        self._show()
        QGuiApplication.clipboard().setText(self.facts.text())


class SettingsWindow(QDialog):
    vault_wanted = Signal()
    lock_wanted = Signal()
    data_replaced = Signal()
    run_plan = Signal(object)

    def __init__(self, parent: QWidget | None, app: Application, tab: str = "General") -> None:
        super().__init__(parent)
        self.setWindowTitle("ULTRON settings")
        self.resize(900, 720)
        self.app = app
        self.general, self.models, self.cloud = GeneralPage(app), ModelsPage(app), CloudPage(app)
        self.voice, self.security, self.pilot = VoicePage(app), SecurityPage(app), PilotPage(app)
        self.backup, self.about = BackupPage(app), AboutPage(app)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Settings sections")
        for name, page in (
            ("General", self.general),
            ("AI models", self.models),
            ("Cloud", self.cloud),
            ("Voice", self.voice),
            ("Security", self.security),
            ("Pilot", self.pilot),
            ("Backup", self.backup),
            ("About", self.about),
        ):
            self.tabs.addTab(scrolling(page), name)
            if name == tab:
                self.tabs.setCurrentIndex(self.tabs.count() - 1)
        self.vault_button = button("", self._vault)
        self.backup.restored.connect(self.data_replaced)
        self.pilot.run_plan.connect(lambda plan: (self.accept(), self.run_plan.emit(plan)))
        self.setLayout(
            column(self.tabs, row(self.vault_button, 1, button("Close", self.accept, "primary")), spacing=12, margins=(24, 16, 24, 20))
        )
        self.finished.connect(lambda _r: self.voice.end_test())
        self.refresh()

    def refresh(self) -> None:
        self.vault_button.setText(
            "Lock the vault" if self.app.vault.unlocked else ("Unlock the vault" if self.app.vault.exists else "Create a vault")
        )
        self.cloud.refresh()
        self.security.refresh()
        self.backup.refresh()

    def _vault(self) -> None:
        (self.lock_wanted if self.app.vault.unlocked else self.vault_wanted).emit()
        self.refresh()
