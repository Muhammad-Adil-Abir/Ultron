"""Questions that only the user can answer. The safe choice is always the default."""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImage, QKeyEvent, QPixmap, QShowEvent
from PySide6.QtWidgets import QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from ultron.core.types import ImagePart
from ultron.desktop_control.actions import Level
from ultron.desktop_control.pilot import Plan, describe_plan
from ultron.desktop_control.pipeline import ConfirmReply, ConfirmRequest
from ultron.interface import theme
from ultron.interface.widgets import breakable, button, column, label, row, scrolling
from ultron.interface.workers import Job
from ultron.orchestration.assistant import ConsentRequest
from ultron.security.vault import password_problem


class Ask(QDialog):
    """Base for every question window: title, body, buttons. Escape means no."""

    def __init__(self, parent: QWidget | None, title: str, *, width: int = 620) -> None:
        super().__init__(parent)
        self.working = False
        self.setWindowTitle("ULTRON")
        self.setModal(True)
        self.setMinimumWidth(width)
        self.setAccessibleName(title)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(32, 28, 32, 24)
        self.box.setSpacing(16)
        self.title = label(breakable(title) if len(title) > 60 else title, "title")
        self.box.addWidget(self.title)

    def buttons(self, *items: QWidget) -> None:
        self.box.addSpacing(4)
        self.box.addLayout(row(*items, 1, spacing=12))

    def _grow(self) -> None:
        """Wrapped text needs more height than Qt gives a new window, above all with large text."""
        screen = self.screen().availableGeometry().size()
        wide = min(max(self.width(), self.box.totalMinimumSize().width()), screen.width() - 40)
        need = self.box.totalHeightForWidth(wide) if self.box.hasHeightForWidth() else self.box.totalMinimumSize().height()
        high = min(need, screen.height() - 60)
        if high > self.height() or wide > self.width():
            self.resize(max(wide, self.width()), max(high, self.height()))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._grow()
        QTimer.singleShot(0, self, self._grow)

    def wait_for(self, work: Callable[[], Any], done: Callable[[Any], None], message: QLabel, *controls: QWidget) -> None:
        """Runs slow work, such as opening the vault, without freezing the window. It cannot be closed half-way."""
        self.working = True
        for item in controls:
            item.setEnabled(False)

        def ended() -> None:
            self.working = False
            for item in controls:
                item.setEnabled(True)

        job = Job(lambda _j: work())
        job.failed.connect(message.setText)
        job.failed.connect(lambda _text: ended())
        job.done.connect(lambda _result: ended())
        job.done.connect(done)
        job.start()

    def reject(self) -> None:
        if not self.working:
            super().reject()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focus = self.focusWidget()
            if focus is not None and hasattr(focus, "click"):
                focus.click()
            return  # Enter never approves by accident
        super().keyPressEvent(event)


def facts(pairs: list[tuple[str, str]]) -> QGridLayout:
    grid = QGridLayout()
    grid.setHorizontalSpacing(20)
    grid.setVerticalSpacing(8)
    grid.setColumnStretch(1, 1)
    for index, (name, value) in enumerate(pairs):
        grid.addWidget(label(name, "quiet", wrap=False), index, 0, Qt.AlignmentFlag.AlignTop)
        trusted = value.startswith(("Signed", "Part of Windows"))
        grid.addWidget(label(breakable(value), "warn" if name == "Warning" or (name == "Publisher" and not trusted) else ""), index, 1)
    return grid


class ConfirmDialog(Ask):
    def __init__(self, parent: QWidget | None, request: ConfirmRequest) -> None:
        super().__init__(parent, request.title)
        self.setObjectName("ask")
        self.request = request
        sensitive = request.level is Level.SENSITIVE
        self.box.addLayout(facts([*request.details, ("Can be undone", request.undo)]))
        self.box.addWidget(label(request.advice, "quiet"))
        self.remember = QCheckBox("Remember this and do not ask again")
        self.remember.setVisible(request.can_remember)
        self.box.addWidget(self.remember)
        self.no = button("Do not do it", self.reject, "safe" if sensitive else "")
        self.yes = button("Do it this one time" if sensitive else "Yes, go ahead", self.accept, "risky" if sensitive else "primary")
        self.buttons(*((self.no, self.yes) if sensitive else (self.yes, self.no)))
        (self.no if sensitive else self.yes).setFocus()

    def reply(self) -> ConfirmReply:
        allowed = self.result() == QDialog.DialogCode.Accepted
        return ConfirmReply(allowed, allowed and self.request.can_remember and self.remember.isChecked())


class PilotDialog(Ask):
    def __init__(self, parent: QWidget | None, plan: Plan, max_steps: int, seconds: int) -> None:
        super().__init__(parent, plan.name, width=680)
        self.box.addWidget(label("This is the full plan, Sir. I cannot add steps after you approve it. Nothing has run yet.", "quiet"))
        steps = QVBoxLayout()
        steps.setSpacing(8)
        for step in describe_plan(plan):
            card = QFrame()
            card.setObjectName("card")
            line = QHBoxLayout(card)
            line.setContentsMargins(16, 12, 16, 12)
            line.setSpacing(16)
            line.addWidget(label(str(step["number"]), "section", wrap=False))
            line.addWidget(label(step["text"], "strong"), 1)
            line.addWidget(
                label(
                    "Will ask again" if step["asks_again"] else "Covered by this approval",
                    "warn" if step["asks_again"] else "good",
                    wrap=False,
                )
            )
            steps.addWidget(card)
        self.box.addLayout(steps)
        minutes = f"{seconds // 60} minutes" if seconds >= 120 else f"{seconds} seconds"
        self.box.addWidget(
            label(
                f"{len(plan.steps)} of {max_steps} steps. Time limit {minutes}. It stops at once if any check fails. Stop or Escape ends it.",
                "quiet",
            )
        )
        self.yes = button(f"Approve these {len(plan.steps)} steps", self.accept, "primary")
        self.no = button("Do not run", self.reject)
        self.buttons(self.yes, self.no)
        self.no.setFocus()


class ConsentDialog(Ask):
    """Shows exactly what would leave the PC. It is drawn from the same object that is sent."""

    def __init__(self, parent: QWidget | None, request: ConsentRequest) -> None:
        super().__init__(parent, f"Send this to {request.provider}, Sir?", width=760)
        cost = "Free plan" if request.free_plan else f"About ${request.estimated_cost:.4f}"
        self.box.addLayout(facts([("Goes to", f"{request.provider}, {request.model}"), ("Cost", cost), ("Their rules", request.data_note)]))
        inner = QWidget()
        stack = QVBoxLayout(inner)
        stack.setContentsMargins(0, 0, 8, 0)
        stack.setSpacing(12)
        for who, text in request.items():
            stack.addWidget(label(who, "ember"))
            stack.addWidget(label(text, selectable=True))
        for image in request.images:
            picture = QLabel()
            picture.setAccessibleName(f"Picture {image.name}")
            picture.setPixmap(
                QPixmap.fromImage(QImage.fromData(image.data)).scaled(
                    QSize(640, 360), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            stack.addWidget(picture)
        stack.addStretch(1)
        self.box.addWidget(label("This is everything that will be sent:", "strong"))
        area = scrolling(inner)
        area.setMinimumHeight(300)
        self.box.addWidget(area, 1)
        self.no = button("Keep it on this PC", self.reject, "safe")
        self.yes = button("Send it this one time", self.accept, "risky")
        self.buttons(self.no, self.yes)
        self.no.setFocus()


class PicturePreview(Ask):
    """The captured picture is shown before anything looks at it."""

    def __init__(self, parent: QWidget | None, image: ImagePart, retake: Callable[[], None] | None = None) -> None:
        super().__init__(parent, "Use this picture, Sir?", width=760)
        picture = QLabel()
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        picture.setAccessibleName("Captured picture")
        picture.setPixmap(
            QPixmap.fromImage(QImage.fromData(image.data)).scaled(
                QSize(700, 420), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )
        self.box.addWidget(picture)
        self.box.addWidget(label("Only this one picture was taken. Nothing has looked at it yet.", "quiet"))
        self.again = False
        self.yes = button("Use it", self.accept, "primary")
        items = [self.yes]
        if retake:
            items.append(button("Choose the area again", self._again))
        items.append(button("Cancel", self.reject))
        self.buttons(*items)

    def _again(self) -> None:
        self.again = True
        self.reject()


class Password(QLineEdit):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setPlaceholderText(name)
        self.setAccessibleName(name)
        self.setMaxLength(256)


class CreateVaultDialog(Ask):
    def __init__(self, parent: QWidget | None, create: Callable[[str], str]) -> None:
        super().__init__(parent, "Create your vault, Sir")
        self._create = create
        self.recovery = ""
        self.box.addWidget(
            label(
                "The vault encrypts your conversations, memory, documents and cloud keys on this drive. Without it, I work normally "
                "but forget everything when I close."
            )
        )
        self.first, self.second = Password("New password"), Password("The same password again")
        self.problem = label("Use at least 10 characters. A few unrelated words are easy to remember and hard to guess.", "quiet")
        self.box.addWidget(self.first)
        self.box.addWidget(self.second)
        self.box.addWidget(self.problem)
        self.make = button("Create vault", self._go, "primary")
        self.skip = button("Continue without a vault", self.reject)
        self.buttons(self.make, self.skip)
        self.first.setFocus()

    def _go(self) -> None:
        if problem := password_problem(self.first.text()):
            self.problem.setText(problem)
            return
        if self.first.text() != self.second.text():
            self.problem.setText("The two passwords are different, Sir.")
            return
        password = self.first.text()
        self.first.clear()
        self.second.clear()
        self.problem.setText("Creating the vault, Sir. This takes a moment.")

        def done(key: str) -> None:
            self.recovery = key
            self.accept()

        self.wait_for(lambda: self._create(password), done, self.problem, self.make, self.skip, self.first, self.second)


class RecoveryKeyDialog(Ask):
    """Shown once. The key is not stored anywhere."""

    def __init__(self, parent: QWidget | None, key: str) -> None:
        super().__init__(parent, "Write down your recovery key, Sir")
        self.box.addWidget(
            label(
                "If you forget your password, this key is the only way back in. I do not keep a copy and cannot show it again. "
                "Write it on paper and keep it away from the USB drive."
            )
        )
        shown = label(key, "section", selectable=True)
        shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shown.setAccessibleName("Recovery key")
        card = QFrame()
        card.setObjectName("card")
        card.setLayout(column(shown, margins=(16, 20, 16, 20)))
        self.box.addWidget(card)
        self.check = QCheckBox("I have written it down")
        self.go_on = button("Continue", self.accept, "primary")
        self.go_on.setEnabled(False)
        self.check.toggled.connect(self.go_on.setEnabled)
        self.box.addWidget(self.check)
        self.buttons(self.go_on)

    def reject(self) -> None:
        if self.check.isChecked():
            super().reject()


class UnlockDialog(Ask):
    def __init__(self, parent: QWidget | None, unlock: Callable[[str], None], recover: Callable[[str, str], None]) -> None:
        super().__init__(parent, "Unlock your vault, Sir")
        self._unlock, self._recover = unlock, recover
        self.password = Password("Password")
        self.message = label("", "warn")
        self.box.addWidget(self.password)
        self.box.addWidget(self.message)
        self.recovery_box = QWidget()
        self.recovery_key = QLineEdit()
        self.recovery_key.setPlaceholderText("Recovery key")
        self.recovery_key.setAccessibleName("Recovery key")
        self.new_password = Password("New password")
        self.recovery_box.setLayout(
            column(label("Use your printed recovery key and choose a new password.", "quiet"), self.recovery_key, self.new_password)
        )
        self.recovery_box.hide()
        self.box.addWidget(self.recovery_box)
        self.go = button("Unlock", self._go, "primary")
        self.forgot = button("I forgot my password", self._show_recovery)
        self.skip = button("Not now", self.reject)
        self.buttons(self.go, self.forgot, self.skip)
        self.password.returnPressed.connect(self._go)
        self.password.setFocus()

    def _show_recovery(self) -> None:
        self.recovery_box.show()
        self.password.hide()
        self.forgot.hide()
        self.go.setText("Recover and unlock")
        self.recovery_key.setFocus()

    def _go(self) -> None:
        if self.working:
            return
        self.message.setText("Opening the vault, Sir.")
        recovery, new, password = self.recovery_key.text(), self.new_password.text(), self.password.text()
        with_key = self.recovery_box.isVisible()

        def done(_result: object) -> None:
            for field in (self.password, self.recovery_key, self.new_password):
                field.clear()
            self.accept()

        self.wait_for(
            lambda: self._recover(recovery, new) if with_key else self._unlock(password),
            done,
            self.message,
            self.go,
            self.forgot,
            self.skip,
        )


class TextDialog(Ask):
    """A short question with a text answer."""

    def __init__(
        self, parent: QWidget | None, title: str, note: str, value: str = "", *, long: bool = False, ok: str = "Save", secret: bool = False
    ) -> None:
        super().__init__(parent, title)
        if note:
            self.box.addWidget(label(note, "quiet"))
        self.field: Any
        if long:
            self.field = QPlainTextEdit(value)
            self.field.setMinimumHeight(140)
        else:
            self.field = Password(title) if secret else QLineEdit(value)
            self.field.returnPressed.connect(self.accept)
        self.field.setAccessibleName(title)
        self.box.addWidget(self.field)
        self.buttons(button(ok, self.accept, "primary"), button("Cancel", self.reject))
        self.field.setFocus()

    def value(self) -> str:
        return str(self.field.toPlainText() if isinstance(self.field, QPlainTextEdit) else self.field.text()).strip()


class YesNoDialog(Ask):
    def __init__(self, parent: QWidget | None, title: str, note: str, yes: str, no: str = "Cancel", *, risky: bool = False) -> None:
        super().__init__(parent, title)
        self.box.addWidget(label(note))
        accept, refuse = button(yes, self.accept, "risky" if risky else "primary"), button(no, self.reject, "safe" if risky else "")
        self.buttons(*((refuse, accept) if risky else (accept, refuse)))
        (refuse if risky else accept).setFocus()


__all__ = [
    "Ask",
    "ConfirmDialog",
    "ConsentDialog",
    "CreateVaultDialog",
    "Password",
    "PicturePreview",
    "PilotDialog",
    "RecoveryKeyDialog",
    "TextDialog",
    "UnlockDialog",
    "YesNoDialog",
    "facts",
    "theme",
]
