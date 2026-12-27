"""Shared fixtures, and the evidence recorder that links every result to a catalogue test ID."""

import json
import os
import platform
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import pytest

if sys.platform != "win32":  # on Windows the real display is used
    os.environ.setdefault("QT_QPA_PLATFORM", f"offscreen:configfile={Path(__file__).resolve().parent / 'ui' / 'screen.json'}")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tests.mock_provider import MockProvider
from ultron.app import Application
from ultron.core.paths import AppPaths
from ultron.core.redact import forget_secrets
from ultron.desktop_control.pipeline import ConfirmReply
from ultron.desktop_control.system import AppEntry, RecordingSystem
from ultron.orchestration.assistant import ConsentRequest

PASSWORD = "correct horse battery"
ENGINE = Path(os.environ.get("ULTRON_TEST_ENGINE", "/nonexistent"))
MODEL = Path(os.environ.get("ULTRON_TEST_MODEL", "/nonexistent"))
_evidence: dict[str, list[dict]] = defaultdict(list)


def pytest_collection_modifyitems(items):
    ready = ENGINE.is_file() and MODEL.is_file()
    for item in items:
        if item.get_closest_marker("engine") and not ready:
            item.add_marker(pytest.mark.skip(reason="no engine and model given"))


def _short(report):
    """The reason only, without folder names of the machine that ran the test."""
    text = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
    root = str(Path(__file__).resolve().parent.parent)
    return text.replace(root + os.sep, "")[-300:]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        for mark in item.iter_markers("tid"):
            for number in mark.args:
                status = {"passed": "PASS", "failed": "FAIL", "skipped": "NOT RUN"}[report.outcome]
                _evidence[number].append({"test": item.nodeid, "status": status, "seconds": round(report.duration, 3),
                                          "note": "" if report.passed else _short(report)})


def pytest_sessionfinish(session):
    target = os.environ.get("ULTRON_EVIDENCE")
    if target and _evidence:
        data = {"date": time.strftime("%Y-%m-%d %H:%M:%S"), "system": platform.platform(), "python": platform.python_version(),
                "qt_platform": os.environ.get("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "native").split(":")[0], "tests": dict(sorted(_evidence.items()))}
        Path(target).write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")


@pytest.fixture(autouse=True)
def _clean_secrets():
    yield
    forget_secrets()


@pytest.fixture
def home(tmp_path):
    root = tmp_path / "ULTRON"
    root.mkdir()
    return AppPaths(root).prepare()


@pytest.fixture
def desktop():
    return RecordingSystem(installed=[
        AppEntry("Google Chrome", "C:/Apps/chrome.exe", "test"), AppEntry("Notepad", "C:/Windows/notepad.exe", "test"),
        AppEntry("Visual Studio Code", "C:/Apps/Code.exe", "test"), AppEntry("Calculator", "C:/Windows/calc.exe", "test"),
    ])


@pytest.fixture
def make_app(home, desktop):
    made = []

    def build(*, unlock=True, audio=None, system=None, engine=False, listener=None):
        if engine:
            home.engine.mkdir(exist_ok=True)
            target = home.engine / ENGINE.name
            if not target.exists():
                shutil.copyfile(ENGINE, target)
                target.chmod(0o755)
                for extra in ENGINE.parent.glob("*.dll"):
                    shutil.copyfile(extra, home.engine / extra.name)
            if not (home.models / MODEL.name).exists():
                shutil.copyfile(MODEL, home.models / MODEL.name)
        app = Application(home, system=system or desktop, audio=audio, **({"listener": listener} if listener else {}))
        app.actions.verify_seconds = 0.2
        made.append(app)
        if unlock:
            app.unlock(PASSWORD) if app.vault.exists else app.create_vault(PASSWORD)
        if engine:
            app.models.approve(home.models / MODEL.name)
            app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 256))
        return app

    yield build
    for app in made:
        app.close()


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture(scope="session")
def provider():
    server = MockProvider()
    yield server
    server.close()


@pytest.fixture
def cloud_app(make_app, provider):
    """An application whose cloud providers all point at a simulated provider on this PC."""
    provider.reset()
    application = make_app()
    urls = {name: f"{provider.url}/{name}" for name in ("groq", "openai", "anthropic")} | {"gemini": f"{provider.url}/gemini/openai"}

    def change(s):
        s.cloud.test_base_urls = urls
        s.cloud.timeout_seconds = 5
        s.cloud.monthly_cap_usd = 5

    application.settings.update(change)
    for name in urls:
        application.set_cloud_key(name, f"test-key-for-{name}-0123456789", free_plan=name in ("groq", "gemini"))
    return application


class Person:
    """Stands in for the user. Records every question and answers as told."""

    def __init__(self, *, confirm=False, remember=False, consent=False, plan=False):
        self.answers = {"confirm": confirm, "remember": remember, "consent": consent, "plan": plan}
        self.confirms, self.consents, self.plans, self.pieces, self.steps = [], [], [], [], []

    def on_text(self, piece):
        self.pieces.append(piece)

    def confirm(self, request):
        self.confirms.append(request)
        answer = self.answers["confirm"]
        return ConfirmReply(answer(request) if callable(answer) else answer, self.answers["remember"])

    def consent(self, request: ConsentRequest):
        self.consents.append(request)
        return self.answers["consent"]

    def approve_plan(self, plan):
        self.plans.append(plan)
        return self.answers["plan"]

    def on_step(self, number, total, text):
        self.steps.append((number, total, text))


@pytest.fixture
def person():
    return Person
