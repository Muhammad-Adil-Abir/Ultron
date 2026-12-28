"""The fixed path of every desktop action.

interpret -> validate target -> check permission -> assess risk -> confirm -> execute -> verify -> report

Success messages are written here, from what was checked on the PC. The AI never writes them.
"""

import difflib
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ultron.core.errors import ActionRefused, Cancelled, UltronError
from ultron.core.types import CancelToken
from ultron.data.audit import AuditLog
from ultron.desktop_control.actions import (
    SETTINGS_PAGES,
    Action,
    CloseApp,
    FindFiles,
    Level,
    OpenApp,
    OpenFile,
    OpenFolder,
    OpenNamed,
    OpenSettings,
    OpenWebsite,
    Origin,
    ShowStatus,
    Unavailable,
    WebSearch,
    describe,
)
from ultron.desktop_control.finder import Found, find_files
from ultron.desktop_control.permissions import PermissionStore, tidy
from ultron.desktop_control.system import AppEntry, DesktopSystem, Window, wait_until
from ultron.desktop_control.targets import Target, check_path, check_website, search_target

log = logging.getLogger(__name__)
VAGUE = {"website", "site", "page", "link", "url", "it", "this", "that", "file", "folder", "app", "program", "something", "project"}
APP_NAMES = {
    "chrome": "google chrome",
    "edge": "microsoft edge",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "word": "word",
    "excel": "excel",
    "explorer": "file explorer",
    "files": "file explorer",
    "calc": "calculator",
    "firefox": "firefox",
    "ps": "adobe photoshop",
}


@dataclass(frozen=True)
class ConfirmRequest:
    """Exactly what the user sees before saying yes. It is also exactly what will be done."""

    title: str
    action: str
    target: Target
    level: Level
    undo: str
    advice: str
    can_remember: bool
    details: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ConfirmReply:
    allow: bool
    remember: bool = False


@dataclass
class Outcome:
    ok: bool
    message: str
    verified: bool = False
    level: Level = Level.LOOK
    found: list[Found] = field(default_factory=list)
    needs: str = ""  # link | search_folder | details : what the interface can offer next
    name: str = ""
    names_files: bool = False  # the message contains the name of a file or folder


Confirm = Callable[[ConfirmRequest], ConfirmReply]


@dataclass
class _Plan:
    target: Target
    level: Level
    run: Callable[[], Any]
    check: Callable[[Any], bool]
    done: str
    unchecked: str
    undo: str = "Yes. You can simply close it again."
    details: tuple[tuple[str, str], ...] = ()


class ActionPipeline:
    def __init__(
        self,
        system: DesktopSystem,
        permissions: Callable[[], PermissionStore],
        audit: Callable[[], AuditLog],
        status_text: Callable[[], str],
        *,
        verify_seconds: float = 12.0,
    ) -> None:
        self.system = system
        self._permissions = permissions
        self._audit = audit
        self._status_text = status_text
        self.verify_seconds = verify_seconds

    # Public ----------------------------------------------------------------------------------------
    def run(self, action: Action, origin: Origin, confirm: Confirm, cancel: CancelToken | None = None) -> Outcome:
        cancel = cancel or CancelToken()
        if not isinstance(origin, Origin):
            raise ActionRefused(detail="unknown origin")
        text = describe(action)
        try:
            if isinstance(action, ShowStatus):
                return Outcome(True, self._status_text(), True)
            if isinstance(action, Unavailable):
                self._note(text, "", Level.REFUSED, "refused", "not available")
                return Outcome(
                    False,
                    f"{action.what} is something I do not do, Sir. It is left out on purpose, because a mistake could not "
                    "be undone. I can explain how you could do it yourself.",
                    True,
                    Level.REFUSED,
                )
            if isinstance(action, FindFiles):
                return self._find(action, cancel)
            plan = self._plan(action, cancel)
        except Cancelled:
            raise
        except ActionRefused as exc:
            self._note(text, "", Level.REFUSED, "refused", exc.user_message)
            return Outcome(False, exc.user_message, True, Level.REFUSED)
        if isinstance(plan, Outcome):
            return plan
        return self._carry_out(text, plan, origin, confirm, cancel)

    def _carry_out(self, text: str, plan: _Plan, origin: Origin, confirm: Confirm, cancel: CancelToken) -> Outcome:
        decision = "allowed before"
        if plan.level >= Level.NEW:
            request = ConfirmRequest(
                title=self._question(plan),
                action=text,
                target=plan.target,
                level=plan.level,
                undo=plan.undo,
                advice=self._advice(plan),
                can_remember=plan.level is Level.NEW and origin is not Origin.PILOT,
                details=plan.details,
            )
            reply = confirm(request)
            cancel.check()
            if not reply.allow:
                self._note(text, plan.target.value, plan.level, "declined", "not run")
                return Outcome(False, "Understood, Sir. I have not done it.", True, plan.level)
            decision = "approved"
            if reply.remember and request.can_remember:
                self._permissions().allow(plan.target)
                decision = "approved and remembered"
        cancel.check()
        personal = plan.target.kind in ("file", "folder")
        try:
            result = plan.run()
        except (OSError, UltronError) as exc:
            log.warning("action failed: %s", exc)
            self._note(text, plan.target.value, plan.level, decision, "failed")
            reason = exc.user_message if isinstance(exc, UltronError) else f"Windows reported: {str(exc)[:160]}"
            return Outcome(False, f"I could not do that, Sir. {reason}", True, plan.level, names_files=personal)
        verified = plan.check(result)
        self._note(text, plan.target.value, plan.level, decision, "verified" if verified else "started, not verified")
        return Outcome(verified, plan.done if verified else plan.unchecked, verified, plan.level, names_files=personal)

    def _note(self, action: str, target: str, level: Level, decision: str, outcome: str) -> None:
        self._audit().record(action, target, level=int(level), decision=decision, outcome=outcome)

    @staticmethod
    def _question(plan: _Plan) -> str:
        t = plan.target
        if plan.level is Level.SENSITIVE and t.kind == "file":
            return f"Open {t.label}, Sir? This needs care."
        return {
            "app": f"Open {t.label}, Sir?",
            "folder": f"Open the folder {t.label}, Sir?",
            "file": f"Open {t.label}, Sir?",
            "website": f"Open {t.label} in your browser, Sir?",
            "settings": f"{t.label}, Sir?",
        }[t.kind]

    @staticmethod
    def _advice(plan: _Plan) -> str:
        if plan.target.warnings:
            return "I recommend not opening it unless you are sure where it came from."
        if plan.level is Level.SENSITIVE:
            return "I ask about this every time and never remember the answer."
        return "This is the first time. I can remember it if you like."

    # Finding out what a name means --------------------------------------------------------------------
    def find_app(self, name: str) -> AppEntry | None:
        wanted = tidy(name)
        wanted = APP_NAMES.get(wanted, wanted)
        apps = self.system.apps()
        by_name = {a.name.casefold(): a for a in apps}
        if wanted in by_name:
            return by_name[wanted]
        starts = [a for a in apps if a.name.casefold().startswith(wanted) or Path(a.path).stem.casefold() == wanted]
        if starts:
            return min(starts, key=lambda a: len(a.name))
        words = set(wanted.split())
        inside = [a for a in apps if words <= set(re.findall(r"\w+", a.name.casefold()))]
        if inside:
            return min(inside, key=lambda a: len(a.name))
        close = difflib.get_close_matches(wanted, list(by_name), n=1, cutoff=0.86)
        return by_name[close[0]] if close else None

    def _plan(self, action: Action, cancel: CancelToken) -> _Plan | Outcome:
        match action:
            case OpenNamed(name=name):
                return self._named(name)
            case OpenApp(name=name):
                app = self.find_app(name)
                return self._app(app) if app else self._unknown(name)
            case OpenFolder(path=path):
                return self._path(check_path(path))
            case OpenFile(path=path):
                return self._file(Path(path).expanduser(), path)
            case OpenWebsite(address=address):
                return self._site(check_website(address))
            case WebSearch():
                return self._site(search_target(action))
            case OpenSettings(page=page):
                if page not in SETTINGS_PAGES:
                    raise ActionRefused("I do not know that settings page, Sir.")
                label = f"Open Windows settings{f', {page}' if page else ''}"
                target = Target("settings", SETTINGS_PAGES[page], label, "settings:" + page)
                return _Plan(
                    target,
                    Level.SENSITIVE,
                    lambda: self.system.open_url(SETTINGS_PAGES[page]),
                    lambda _: self._title_seen("settings"),
                    "Windows settings is open, Sir. I have not changed anything.",
                    "I asked Windows to open Settings, Sir, but I have not seen the window yet.",
                    "Opening the page changes nothing.",
                )
            case CloseApp(name=name):
                return self._close(name)
        raise ActionRefused()

    def _named(self, name: str) -> _Plan | Outcome:
        if name.strip().casefold() in VAGUE:
            return Outcome(
                False, f"Which {name.strip().lower()} do you mean, Sir? Please give me its name or address.", True, needs="details"
            )
        if link := self._permissions().linked(name):
            if link["kind"] == "website":
                return self._site(check_website(link["target"]))
            if link["kind"] == "file":
                return self._file(Path(link["target"]), link["target"])
            return self._path(check_path(link["target"]))
        if app := self.find_app(name):
            return self._app(app)
        return self._unknown(name)

    @staticmethod
    def _unknown(name: str) -> Outcome:
        return Outcome(
            False,
            f"I do not know “{name}” yet, Sir. If it is a project or folder, I can link that name to it.",
            True,
            needs="link",
            name=name,
        )

    # One plan for each kind of target -----------------------------------------------------------------
    def _app(self, app: AppEntry) -> _Plan:
        target = Target("app", app.path, app.name, "app:" + app.path.casefold())
        before = {w.handle for w in self.system.windows()}
        exe = Path(app.path).name.casefold()

        def shown(pid: int | None) -> bool:
            def seen() -> bool:
                for window in self.system.windows():
                    program = Path(self.system.program_of(window.pid)).name.casefold()
                    if window.pid == pid or program == exe or (window.handle not in before and self._title_matches(window, app.name)):
                        return True
                return False

            return wait_until(seen, self.verify_seconds)

        return _Plan(
            target,
            self._permissions().level(target),
            lambda: self.system.launch_app(app),
            shown,
            f"{app.name} is open, Sir.",
            f"I started {app.name}, Sir, but I have not seen its window yet.",
            details=(("Program", app.path), ("Publisher", self.system.signature(Path(app.path)))),
        )

    @staticmethod
    def _title_matches(window: Window, name: str) -> bool:
        return name.casefold().split()[-1] in window.title.casefold()

    def _title_seen(self, text: str) -> bool:
        return wait_until(lambda: any(text.casefold() in w.title.casefold() for w in self.system.windows()), self.verify_seconds)

    def _path(self, target: Target) -> _Plan:
        if target.kind == "file":
            return self._file(Path(target.value), target.value)
        return _Plan(
            target,
            self._permissions().level(target),
            lambda: self.system.open_path(target.value),
            lambda _: self._title_seen(target.label),
            f"The {target.label} folder is open, Sir.",
            f"I asked Windows to open the {target.label} folder, Sir, but I have not seen the window yet.",
            details=(("Folder", target.value),),
        )

    def _file(self, path: Path, typed: str) -> _Plan:
        real = self.system.resolve_link(path) if path.exists() else path
        if real is None:
            raise ActionRefused("That shortcut hides extra instructions or a missing target, Sir, so I refused it.")
        target = check_path(typed, resolved=real)
        if target.kind == "folder":
            return self._path(target)
        details = [("File", target.value)]
        if target.sensitive:
            details.append(("Publisher", self.system.signature(Path(target.value))))
        details += [("Warning", w) for w in target.warnings]
        stem = Path(target.value).stem
        return _Plan(
            target,
            self._permissions().level(target),
            lambda: self.system.open_path(target.value),
            lambda _: self._title_seen(stem),
            f"{target.label} is open, Sir.",
            f"I asked Windows to open {target.label}, Sir, but I have not seen its window yet.",
            "No. It could change this PC." if target.sensitive else "Yes. You can simply close it again.",
            tuple(details),
        )

    def _site(self, target: Target) -> _Plan:
        where = target.label
        return _Plan(
            target,
            self._permissions().level(target),
            lambda: self.system.open_url(target.value),
            bool,
            f"I have sent {where} to your browser, Sir.",
            f"Windows did not accept the address {where}, Sir.",
            details=(("Address", target.value), *(("Warning", w) for w in target.warnings)),
        )

    def _close(self, name: str) -> _Plan | Outcome:
        wanted = APP_NAMES.get(tidy(name), tidy(name))
        app = self.find_app(name)
        exe = Path(app.path).name.casefold() if app else ""

        def matching() -> list[Window]:
            return [
                w
                for w in self.system.windows()
                if (exe and Path(self.system.program_of(w.pid)).name.casefold() == exe) or w.title.casefold().endswith(wanted)
            ]

        windows = matching()
        if not windows:
            return Outcome(False, f"I do not see {name} open, Sir.", True)
        label = app.name if app else name
        target = Target("settings", windows[0].title, f"Close {label}", "close:" + wanted)

        def close() -> None:
            for window in windows:
                self.system.close_window(window)

        return _Plan(
            target,
            Level.SENSITIVE,
            close,
            lambda _: wait_until(lambda: not matching(), min(self.verify_seconds, 5)),
            f"{label} is closed, Sir.",
            f"I asked {label} to close, Sir, but it is still open. It may be asking you to save your work.",
            "It may have unsaved work. The program will ask you to save, as usual.",
            (("Windows", ", ".join(w.title for w in windows[:4])),),
        )

    def _find(self, action: FindFiles, cancel: CancelToken) -> Outcome:
        folders = self._permissions().search_folders()
        if not folders:
            return Outcome(
                False,
                "I may only search folders that you have approved, Sir, and there are none yet. Shall we choose one?",
                True,
                needs="search_folder",
            )
        started = time.monotonic()
        found = find_files(action.query, folders, newest=action.newest, cancel=cancel)
        self._note(describe(action), f"{len(folders)} approved folders", Level.LOOK, "allowed before", f"{len(found)} found")
        if not found:
            return Outcome(True, f"I found nothing matching “{action.query}” in your approved folders, Sir.", True)
        best = found[0]
        when = time.strftime("%d %B %Y at %H:%M", time.localtime(best.modified))
        lead = "The newest match is" if action.newest else "The best match is"
        more = f" I found {len(found)} in total." if len(found) > 1 else ""
        log.info("file search took %.1f s", time.monotonic() - started)
        return Outcome(
            True, f"{lead} {best.path.name}, Sir, changed on {when}.{more} I have not opened anything.", True, found=found, names_files=True
        )
