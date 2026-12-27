"""Windows for looking after what ULTRON keeps: conversations, memory, documents, permissions and plans."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QWidget

from ultron.app import Application
from ultron.core.errors import UltronError
from ultron.desktop_control.pilot import Plan
from ultron.interface.dialogs import Ask, TextDialog, YesNoDialog
from ultron.interface.widgets import button, column, label, row
from ultron.interface.workers import Job


def day(moment: float) -> str:
    return time.strftime("%d %b %Y, %H:%M", time.localtime(moment))


class Manager(Ask):
    """A list with buttons. Subclasses fill the list and act on the selected item."""

    empty = "Nothing here yet, Sir."

    def __init__(self, parent: QWidget | None, app: Application, title: str, note: str) -> None:
        super().__init__(parent, title, width=820)
        self.app = app
        self.setMinimumHeight(620)
        self.box.addWidget(label(note, "quiet"))
        self.top = QHBoxLayout()
        self.box.addLayout(self.top)
        self.list = QListWidget()
        self.list.setAccessibleName(title)
        self.list.setWordWrap(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.box.addWidget(self.list, 1)
        self.message = label("", "quiet")
        self.box.addWidget(self.message)

    def finish(self, *items: QWidget) -> None:
        self.buttons(*items, button("Close", self.reject))
        self.refresh()

    def selected(self) -> Any:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def fill(self, entries: list[tuple[str, Any]]) -> None:
        self.list.clear()
        for text, data in entries:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, data)
            self.list.addItem(item)
        if entries:
            self.list.setCurrentRow(0)
            self.message.setText("")
        else:
            self.message.setText(self.empty)

    def refresh(self) -> None:
        raise NotImplementedError

    def sure(self, title: str, note: str, yes: str) -> bool:
        return YesNoDialog(self, title, note, yes, "Keep", risky=True).exec() == QDialog.DialogCode.Accepted


class HistoryManager(Manager):
    opened = Signal(int)
    removed = Signal(object)
    empty = "No saved conversations, Sir."

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(parent, app, "Conversations", "Stored encrypted on your drive. Deleting is permanent.")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search in conversations")
        self.search.setAccessibleName("Search in conversations")
        self.search.textChanged.connect(lambda _t: self.refresh())
        self.top.addWidget(self.search)
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        self.finish(
            button("Open", self._open, "primary"),
            button("Rename", self._rename),
            button("Delete", self._delete, "risky"),
            button("Delete all", self._delete_all, "risky"),
        )

    def refresh(self) -> None:
        text = self.search.text().strip()
        if text:
            names = {c["id"]: c["title"] for c in self.app.history.conversations(1000)}
            hits = self.app.history.search(text)
            self.fill([(f"{names.get(h['conversation'], 'Conversation')}\n{h['content'][:160]}", h["conversation"]) for h in hits])
        else:
            self.fill(
                [
                    (f"{c['title']}\n{day(c['updated'])}, {c['messages']} message{'' if c['messages'] == 1 else 's'}", c["id"])
                    for c in self.app.history.conversations()
                ]
            )

    def _open(self) -> None:
        if (item := self.selected()) is not None:
            self.opened.emit(item)
            self.accept()

    def _rename(self) -> None:
        if (item := self.selected()) is None:
            return
        ask = TextDialog(self, "New name", "")
        if ask.exec() and ask.value():
            self.app.history.rename(item, ask.value())
            self.refresh()

    def _delete(self) -> None:
        if (item := self.selected()) is not None and self.sure("Delete this conversation, Sir?", "It cannot be brought back.", "Delete it"):
            self.app.history.delete_conversation(item)
            self.removed.emit(item)
            self.refresh()

    def _delete_all(self) -> None:
        if self.sure("Delete every conversation, Sir?", "None of them can be brought back.", "Delete all"):
            self.app.history.delete_all()
            self.removed.emit(None)
            self.refresh()


class MemoryManager(Manager):
    empty = "I remember nothing about you yet, Sir."

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(
            parent,
            app,
            "Memory",
            "Only what you approved. An item marked “may go online” can be used with cloud AI; the others stay on this PC.",
        )
        self.finish(
            button("Add", self._add, "primary"),
            button("Edit", self._edit),
            button("Delete", self._delete, "risky"),
            button("Delete all", self._delete_all, "risky"),
        )

    def refresh(self) -> None:
        self.fill(
            [
                (f"{m['content']}\n{'May go online' if m['shareable'] else 'Stays on this PC'}, {day(m['updated'])}", m)
                for m in self.app.memories.all()
            ]
        )

    def _ask(self, title: str, text: str = "", shared: bool = False) -> tuple[str, bool] | None:
        ask = TextDialog(self, title, "", text, long=True)
        check = QCheckBox("This may go online with cloud AI")
        check.setChecked(shared)
        ask.box.insertWidget(ask.box.count() - 1, check)
        return (ask.value(), check.isChecked()) if ask.exec() and ask.value() else None

    def _add(self) -> None:
        if answer := self._ask("Remember this"):
            self.app.memories.add(answer[0], shareable=answer[1])
            self.refresh()

    def _edit(self) -> None:
        if (item := self.selected()) and (answer := self._ask("Edit memory", item["content"], bool(item["shareable"]))):
            self.app.memories.edit(item["id"], answer[0], answer[1])
            self.refresh()

    def _delete(self) -> None:
        if item := self.selected():
            self.app.memories.delete(item["id"])
            self.refresh()

    def _delete_all(self) -> None:
        if self.sure("Forget everything, Sir?", "All remembered items will be removed for good.", "Forget everything"):
            self.app.memories.delete_all()
            self.refresh()


class DocumentManager(Manager):
    empty = "No documents yet, Sir. Add a PDF, Word or text file to ask questions about it."
    chosen = Signal(object)

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(
            parent, app, "Documents", "I read them on this PC in a separate, restricted process. The original files are never changed."
        )
        self.setAcceptDrops(True)
        self.add_button = button("Add files", self._add, "primary")
        self.finish(self.add_button, button("Ask about this one", self._choose), button("Remove", self._remove, "risky"))

    def refresh(self) -> None:
        self.fill(
            [
                (f"{d['name']}\n{str(d['pages']) + ' pages, ' if d['pages'] else ''}{d['passages']} passages, added {day(d['added'])}", d)
                for d in self.app.documents.documents()
            ]
        )

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:
        self.add([Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()])

    def _add(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Choose documents", "", "Documents (*.pdf *.docx *.txt *.md *.csv);;All readable text (*.*)"
        )
        self.add([Path(f) for f in files])

    def add(self, files: list[Path]) -> None:
        if not files:
            return
        self.add_button.setEnabled(False)
        problems: list[str] = []

        def work(job: Job) -> int:
            done = 0
            for file in files:
                try:
                    self.app.documents.add(file, job.cancel, lambda t, name=file.name: job.progress.emit(f"{name}: {t}"))  # type: ignore[misc]
                    done += 1
                except UltronError as exc:
                    job.cancel.check()
                    problems.append(exc.user_message)
            return done

        def finished(count: int) -> None:
            self.refresh()
            self.add_button.setEnabled(True)
            self.message.setText(" ".join([f"Added {count} of {len(files)}, Sir.", *problems]))

        job = Job(work)
        job.progress.connect(self.message.setText)
        job.done.connect(finished)
        job.failed.connect(lambda text: (self.message.setText(text), self.add_button.setEnabled(True)))
        self.finished.connect(lambda _r: job.cancel.cancel())
        job.start()

    def _choose(self) -> None:
        if item := self.selected():
            self.chosen.emit(item)
            self.accept()

    def _remove(self) -> None:
        if (item := self.selected()) and self.sure(
            f"Remove {item['name']}, Sir?", "My index of it is deleted. The original file stays where it is.", "Remove"
        ):
            self.app.documents.remove(item["id"])
            self.refresh()


class PermissionManager(Manager):
    empty = "No remembered permissions, Sir."
    KINDS = {"app": "App", "folder": "Folder", "file": "File", "website": "Website", "search": "May search", "settings": "Settings"}

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(
            parent,
            app,
            "Permissions",
            "What I may open without asking again, where I may search, and names you linked. Remove any of them here.",
        )
        self.finish(
            button("Allow searching a folder", self._search_folder, "primary"),
            button("Link a name", self._link),
            button("Remove", self._remove, "risky"),
            button("Remove all", self._remove_all, "risky"),
        )

    def refresh(self) -> None:
        entries: list[tuple[str, Any]] = [
            (f"{self.KINDS.get(g.kind, g.kind)}: {g.label}\n{g.target.removeprefix('app:').removeprefix('site:')}", ("grant", g.id))
            for g in self.app.permissions.grants()
        ]
        entries += [(f"Name: “{n['name']}”\n{n['target']}", ("link", n["name"])) for n in self.app.permissions.links()]
        self.fill(entries)

    def _search_folder(self) -> None:
        if folder := QFileDialog.getExistingDirectory(self, "Choose a folder I may search"):
            self.app.permissions.add_search_folder(Path(folder))
            self.refresh()

    def _link(self) -> None:
        ask = TextDialog(self, "Which name?", "For example: RAWHIDE project")
        if ask.exec() and ask.value() and link_name(self, self.app, ask.value()):
            self.refresh()

    def _remove(self) -> None:
        if item := self.selected():
            kind, key = item
            if kind == "grant":
                self.app.permissions.revoke(key)
            else:
                self.app.permissions.unlink(key)
            self.refresh()

    def _remove_all(self) -> None:
        if self.sure("Remove every permission, Sir?", "I will ask again for each app, folder and website.", "Remove all"):
            self.app.permissions.revoke_all()
            self.refresh()


def link_name(parent: QWidget, app: Application, name: str) -> bool:
    """Connect a spoken name to a folder or a website that the user picks."""
    ask = Ask(parent, f"What is “{name}”, Sir?")
    kind = {"value": ""}

    def pick(value: str) -> Callable[[], None]:
        def choose() -> None:
            kind["value"] = value
            ask.accept()

        return choose

    ask.box.addWidget(label("Choose what I should open when you say this name.", "quiet"))
    ask.buttons(
        button("A folder", pick("folder"), "primary"),
        button("A file", pick("file")),
        button("A website", pick("website")),
        button("Cancel", ask.reject),
    )
    if not ask.exec():
        return False
    target = ""
    if kind["value"] == "folder":
        target = QFileDialog.getExistingDirectory(parent, f"Folder for “{name}”")
    elif kind["value"] == "file":
        target = QFileDialog.getOpenFileName(parent, f"File for “{name}”")[0]
    else:
        address = TextDialog(parent, "Website address", "For example: github.com/yourname")
        target = address.value() if address.exec() else ""
    if target:
        app.permissions.link(name, kind["value"], target)
    return bool(target)


class WorkflowManager(Manager):
    empty = "No saved plans, Sir. Write one step per line, such as “open Notepad”."
    run_plan = Signal(object)

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(
            parent,
            app,
            "Pilot plans",
            "Short lists of steps that you approve before they run. Pilot can open things, close apps and search the web.",
        )
        self.finish(button("Run", self._run, "primary"), button("New plan", self._new), button("Delete", self._delete, "risky"))

    def refresh(self) -> None:
        from ultron.desktop_control.actions import describe

        self.fill([(f"{p.name}\n" + "; ".join(describe(s) for s in p.steps), p) for p in self.app.workflows.all()])

    def _new(self) -> None:
        name = TextDialog(self, "Name of the plan", "For example: Start work")
        if not name.exec() or not name.value():
            return
        steps = TextDialog(
            self, "Steps", "One step per line, for example:\nopen my RAWHIDE project\nopen Visual Studio Code\nopen github.com", long=True
        )
        if steps.exec() and steps.value():
            try:
                lines = tuple(line.strip() for line in steps.value().splitlines() if line.strip())
                self.app.workflows.save(self.app.pilot.plan_from_steps(name.value(), lines))
                self.refresh()
            except UltronError as exc:
                self.message.setText(exc.user_message)

    def _run(self) -> None:
        plan = self.selected()
        if isinstance(plan, Plan):
            self.run_plan.emit(plan)
            self.accept()

    def _delete(self) -> None:
        plan = self.selected()
        if isinstance(plan, Plan):
            self.app.workflows.delete(plan.name)
            self.refresh()


class AuditViewer(Manager):
    empty = "No actions recorded yet, Sir."

    def __init__(self, parent: QWidget | None, app: Application) -> None:
        super().__init__(
            parent, app, "Record of actions", "Each entry is sealed to the one before it, so changes made outside ULTRON are detected."
        )
        self.finish(button("Check the record", self._verify, "primary"))

    def refresh(self) -> None:
        self.fill(
            [
                (f"{e['action']}\n{day(e['created'])}, {e['decision']}, {e['outcome']}\n{e['target'][:120]}", e["id"])
                for e in self.app.audit.recent()
            ]
        )

    def _verify(self) -> None:
        self.message.setText(
            "The record is complete and unchanged, Sir." if self.app.audit.verify() else "The record was changed outside ULTRON, Sir."
        )


__all__ = [
    "AuditViewer",
    "DocumentManager",
    "HistoryManager",
    "MemoryManager",
    "PermissionManager",
    "WorkflowManager",
    "column",
    "link_name",
    "row",
]
