"""Pilot: runs a short plan of listed actions that the user approved as a whole.

A plan is frozen when it is approved. Nothing found while it runs, on screen or in a file, can add a step.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ultron import build_info
from ultron.core.config import SettingsStore
from ultron.core.errors import ActionRefused, Cancelled, UltronError
from ultron.core.types import CancelToken
from ultron.data.database import Database
from ultron.desktop_control.actions import ACTIONS, PILOT_KINDS, Action, Origin, describe
from ultron.desktop_control.pipeline import ActionPipeline, Confirm, ConfirmReply, ConfirmRequest
from ultron.intelligence.commands import parse

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Plan:
    name: str
    steps: tuple[Action, ...]

    @property
    def seal(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    def to_json(self) -> str:
        return json.dumps([s.model_dump() for s in self.steps], ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, name: str, text: str) -> Plan:
        return cls(name, tuple(ACTIONS.validate_python(item) for item in json.loads(text)))


@dataclass(frozen=True)
class StepReport:
    number: int
    text: str
    ok: bool
    message: str


@dataclass
class PilotReport:
    finished: bool
    message: str
    steps: list[StepReport]


class WorkflowStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, plan: Plan) -> None:
        self.db.execute(
            "INSERT INTO workflows(name, plan, created) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET plan=excluded.plan",
            (plan.name[:80], plan.to_json(), time.time()),
        )

    def all(self) -> list[Plan]:
        return [Plan.from_json(r["name"], r["plan"]) for r in self.db.query("SELECT * FROM workflows ORDER BY name")]

    def delete(self, name: str) -> None:
        self.db.execute("DELETE FROM workflows WHERE name=?", (name,))


class Pilot:
    def __init__(self, pipeline: ActionPipeline, settings: SettingsStore) -> None:
        self.pipeline = pipeline
        self.settings = settings
        self.current = 0
        self.running = False

    @staticmethod
    def released() -> bool:
        """True only in builds whose Pilot safety tests passed."""
        return build_info.PILOT_GATE_PASSED

    @property
    def enabled(self) -> bool:
        return self.released() and self.settings.current.pilot.enabled

    def plan_from_steps(self, name: str, steps: tuple[str, ...]) -> Plan:
        """Turn the user's own sentences into listed actions. One unclear step stops the whole plan."""
        limit = self.settings.current.pilot.max_steps
        if not steps:
            raise UltronError("Please tell me the steps, Sir, for example: “Pilot: open Notepad, then open github.com”.")
        if len(steps) > limit:
            raise UltronError(f"A Pilot plan can have at most {limit} steps, Sir.")
        actions = []
        for number, step in enumerate(steps, 1):
            command = parse(step)
            if command is None or getattr(command, "kind", "") not in PILOT_KINDS:
                raise UltronError(
                    f"I cannot use step {number}, “{step}”, in a Pilot plan, Sir. Pilot can open and close things and search the web."
                )
            actions.append(ACTIONS.validate_python(command))
        return Plan(name or "Pilot plan", tuple(actions))

    def run(
        self,
        plan: Plan,
        approve: Callable[[Plan], bool],
        confirm: Confirm,
        cancel: CancelToken,
        progress: Callable[[int, int, str], None] = lambda *_: None,
    ) -> PilotReport:
        if not self.enabled:
            raise ActionRefused("Pilot is switched off, Sir. You can turn it on in Settings.")
        limits = self.settings.current.pilot
        if not 0 < len(plan.steps) <= limits.max_steps or any(s.kind not in PILOT_KINDS for s in plan.steps):
            raise ActionRefused("That plan is outside Pilot's limits, Sir.")
        audit = self.pipeline._audit()
        if not approve(plan):
            audit.record("Pilot plan", plan.name, level=3, decision="declined", outcome="not run")
            return PilotReport(False, "Understood, Sir. Nothing was run.", [])
        steps, seal = plan.steps, plan.seal
        audit.record("Pilot plan", plan.name, level=3, decision="approved", outcome=f"{len(steps)} steps, seal {seal[:16]}")
        end = time.monotonic() + limits.max_seconds
        reports: list[StepReport] = []
        self.running = True

        def ask(request: ConfirmRequest) -> ConfirmReply:
            """The approved plan covers ordinary steps. Sensitive ones still ask, one by one."""
            if request.level.value >= 3:
                return confirm(request)
            return ConfirmReply(True)

        def finish(done: bool, message: str) -> PilotReport:
            audit.record(
                "Pilot plan", plan.name, level=3, decision="ended", outcome="finished" if done else f"stopped after {len(reports)}"
            )
            return PilotReport(done, message, reports)

        try:
            for number, step in enumerate(steps, 1):
                if cancel.cancelled:
                    return finish(False, f"Stopped, Sir. {len(reports)} of {len(steps)} steps were done.")
                if time.monotonic() > end:
                    return finish(False, "I stopped the plan because it reached its time limit, Sir.")
                if Plan(plan.name, steps).seal != seal:
                    return finish(False, "The plan changed while it was running, Sir, so I stopped it.")
                self.current = number
                progress(number, len(steps), describe(step))
                try:
                    outcome = self.pipeline.run(step, Origin.PILOT, ask, cancel)
                except Cancelled:
                    return finish(False, f"Stopped, Sir. {len(reports)} of {len(steps)} steps were done.")
                reports.append(StepReport(number, describe(step), outcome.ok, outcome.message))
                if not outcome.ok:
                    return finish(False, f"I stopped at step {number}, Sir. {outcome.message}")
            return finish(True, f"All {len(steps)} steps are done, Sir.")
        finally:
            self.running = False
            self.current = 0


def describe_plan(plan: Plan) -> list[dict[str, Any]]:
    return [{"number": i, "text": describe(s), "kind": s.kind, "asks_again": s.kind == "close_app"} for i, s in enumerate(plan.steps, 1)]
