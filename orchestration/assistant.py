"""One conversation turn from start to finish. This module has no interface code, so all of it can be tested."""

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

from ultron.cloud_ai.client import CloudEngine
from ultron.cloud_ai.providers import PROVIDERS, cost, estimate_tokens
from ultron.core.errors import Cancelled, CloudError, ConsentDeclined, EngineUnavailable, SecretBlocked, UltronError
from ultron.core.events import Notice, StateChanged
from ultron.core.redact import contains_secret
from ultron.core.types import CancelToken, Engine, EngineKind, EngineResult, GenerateOptions, ImagePart, Message, Mode, Privacy
from ultron.desktop_control.actions import Origin
from ultron.desktop_control.pilot import PilotReport, Plan
from ultron.desktop_control.pipeline import ConfirmReply, ConfirmRequest, Outcome
from ultron.intelligence import commands
from ultron.knowledge.library import Passage, as_context
from ultron.orchestration.router import Route, decide

if TYPE_CHECKING:
    from ultron.app import Application

log = logging.getLogger(__name__)
SUMMARY = re.compile(r"\b(?:summar\w+|overview|main points?|key points?|what is this|about this|tl;?dr|explain this)\b|সারাংশ|সারসংক্ষেপ", re.I)
PERSONAL_FACT = re.compile(
    r"\b(?:my name is|call me|i prefer|i like|i love|i hate|i work (?:at|as|on|with)|i(?:'m| am) (?:a|an|studying|learning|working)|i live in|"
    r"i study|my (?:project|company|business|favourite|favorite|birthday|goal|job|main)\b.{0,40}\bis)\b",
    re.I,
)
RECALL = re.compile(r"^(?:what do you (?:remember|know) about me|show (?:me )?my memor(?:y|ies)|what have you remembered)\b", re.I)
PRIVATE_NOTE = "Earlier private messages were left out of this request."
SMALL_MODEL = 700_000_000


@dataclass(frozen=True)
class TextAttachment:
    name: str
    text: str


@dataclass(frozen=True)
class ConsentRequest:
    """`messages` is exactly what will be sent. The preview is drawn from it, so the two cannot differ."""

    provider: str
    model: str
    messages: tuple[Message, ...]
    estimated_cost: float
    free_plan: bool
    data_note: str

    def items(self) -> list[tuple[str, str]]:
        names = {"system": "Instructions to the AI", "user": "From you", "assistant": "Earlier reply"}
        return [
            (names[m.role] + (f", with {len(m.images)} picture{'s' if len(m.images) > 1 else ''}" if m.images else ""), m.content)
            for m in self.messages
        ]

    @property
    def images(self) -> list[ImagePart]:
        return [i for m in self.messages for i in m.images]


class TurnUi(Protocol):
    """What a turn may ask of the interface. Every answer comes from the user."""

    def on_text(self, piece: str) -> None: ...

    def confirm(self, request: ConfirmRequest) -> ConfirmReply: ...

    def consent(self, request: ConsentRequest) -> bool: ...

    def approve_plan(self, plan: Plan) -> bool: ...

    def on_step(self, number: int, total: int, text: str) -> None: ...


class SilentUi:
    """Says no to everything. Used where nobody can answer."""

    def on_text(self, piece: str) -> None: ...

    def confirm(self, request: ConfirmRequest) -> ConfirmReply:
        return ConfirmReply(False)

    def consent(self, request: ConsentRequest) -> bool:
        return False

    def approve_plan(self, plan: Plan) -> bool:
        return False

    def on_step(self, number: int, total: int, text: str) -> None: ...


@dataclass
class Turn:
    text: str
    origin: Origin = Origin.TYPED
    images: tuple[ImagePart, ...] = ()
    files: tuple[TextAttachment, ...] = ()
    use_documents: bool = False
    documents: tuple[int, ...] = ()
    ask_cloud: bool = False  # the user pressed "Ask the cloud instead"
    ask_local: bool = False  # the user pressed "Use the local AI"; the mode stays as it is


@dataclass
class Reply:
    text: str
    engine: EngineKind
    model: str = ""
    privacy: Privacy = Privacy.GENERAL
    sources: list[Passage] = field(default_factory=list)
    outcome: Outcome | None = None
    pilot: PilotReport | None = None
    memory_suggestion: str = ""
    memory_request: str = ""
    offer_cloud: bool = False
    offer_local: bool = False
    internal: str = ""
    error: bool = False
    cost_usd: float = 0.0
    seconds: float = 0.0
    timings: dict[str, float] = field(default_factory=dict)
    message_id: int = 0


class Assistant:
    def __init__(self, app: Application) -> None:
        self.app = app
        self.turns: list[Message] = []
        self.conversation: int | None = None
        self.last_turn: Turn | None = None

    # Conversation state ------------------------------------------------------------------------------
    def new_conversation(self) -> None:
        self.turns = []
        self.conversation = None
        self.last_turn = None

    def resume(self, conversation: int) -> None:
        stored = self.app.history.messages(conversation)
        self.turns = [m.as_message() for m in stored if m.role in ("user", "assistant")]
        self.conversation = conversation

    def forget_turns_of(self, conversation: int | None) -> None:
        if conversation is None or conversation == self.conversation:
            self.new_conversation()

    def _store(self, role: str, text: str, privacy: Privacy, engine: EngineKind | str = "", meta: dict[str, object] | None = None) -> int:
        self.turns.append(Message(role, text, privacy))
        if not self.app.settings.current.privacy.save_history:
            return 0
        if self.conversation is None:
            title = re.sub(r"\s+", " ", text).strip()
            self.conversation = self.app.history.start(title[:60] or "Conversation")
        return self.app.history.add(self.conversation, role, text, engine=engine, privacy=privacy, meta=dict(meta or {}))

    # The turn ----------------------------------------------------------------------------------------
    def handle(self, turn: Turn, ui: TurnUi, cancel: CancelToken) -> Reply:
        started = time.perf_counter()
        self.last_turn = turn
        stored = False
        try:
            if contains_secret(turn.text) or any(contains_secret(f.text) for f in turn.files):
                raise SecretBlocked()
            reply = self._device_reply(turn, ui, cancel)
            if reply is None:
                privacy = self._own_privacy(turn)
                self._store("user", self._shown_text(turn), privacy)
                stored = True
                reply = self._ai_reply(turn, ui, cancel)
        except Cancelled:
            reply = Reply("Stopped, Sir.", EngineKind.DEVICE, error=True)
        except ConsentDeclined as exc:
            reply = Reply(exc.user_message, EngineKind.DEVICE, offer_local=self.app.local.ready())
        except UltronError as exc:
            log.warning("turn failed: %s %s", type(exc).__name__, exc.detail)
            local_help = isinstance(exc, CloudError | EngineUnavailable) and self.app.local.ready()
            reply = Reply(exc.user_message, EngineKind.DEVICE, error=True, offer_local=local_help and not isinstance(exc, SecretBlocked))
        reply.text = self.app.personality.localise(reply.text) if reply.engine is EngineKind.DEVICE else reply.text
        reply.text = self.app.personality.ensure_address(reply.text)
        reply.seconds = time.perf_counter() - started
        if stored and not reply.error:
            meta: dict[str, object] = {"model": reply.model}
            if reply.sources:
                meta["sources"] = [{"place": s.place, "text": s.text[:400]} for s in reply.sources]
            reply.message_id = self._store("assistant", reply.text, reply.privacy, reply.engine, meta)
        elif stored and self.turns and self.turns[-1].role == "user":
            self.turns.pop()  # an unanswered message must not confuse the next one
        self.app.bus.publish(StateChanged("ready", "Ready, Sir."))
        return reply

    @staticmethod
    def _shown_text(turn: Turn) -> str:
        names = [i.name for i in turn.images] + [f.name for f in turn.files]
        return turn.text + (f"\n\n[Attached: {', '.join(names)}]" if names else "")

    @staticmethod
    def _own_privacy(turn: Turn) -> Privacy:
        return Privacy.PRIVATE if turn.images or turn.files or turn.use_documents or turn.documents else Privacy.GENERAL

    # Requests that need no AI --------------------------------------------------------------------------
    def _device_reply(self, turn: Turn, ui: TurnUi, cancel: CancelToken) -> Reply | None:
        if turn.images or turn.files or turn.ask_cloud or turn.ask_local:
            return None
        if RECALL.match(commands.clean(turn.text)):
            return self._recall()
        command = commands.parse(turn.text)
        if isinstance(command, commands.Remember):
            return Reply(
                "I can remember that, Sir. Please approve it below, or change the wording first.",
                EngineKind.DEVICE,
                memory_request=command.text,
            )
        if isinstance(command, commands.Internal):
            return self._internal(command.name)
        if isinstance(command, commands.PilotRequest):
            return self._pilot(command, ui, cancel)
        if command is None and turn.origin is not Origin.PILOT and commands.might_be_action(turn.text) and not turn.use_documents:
            command = self._ask_intent(turn.text, cancel)
        if command is None:
            return None
        self.app.bus.publish(StateChanged("acting", "Working on it, Sir."))

        def confirm(request: ConfirmRequest) -> ConfirmReply:
            self.app.bus.publish(StateChanged("approval", "I need your approval, Sir."))
            answer = ui.confirm(request)
            self.app.bus.publish(StateChanged("acting", "Working on it, Sir."))
            return answer

        outcome = self.app.actions.run(command, turn.origin, confirm, cancel)
        privacy = Privacy.PERSONAL if outcome.names_files else Privacy.GENERAL
        return Reply(outcome.message, EngineKind.DEVICE, outcome=outcome, privacy=privacy)

    def _recall(self) -> Reply:
        items = self.app.memories.all()
        if not items:
            return Reply(
                "I do not remember anything about you yet, Sir. I only keep what you approve.", EngineKind.DEVICE, privacy=Privacy.PERSONAL
            )
        text = (
            "This is everything I remember, Sir:\n\n"
            + "\n".join(f"- {m['content']}" for m in items)
            + "\n\nYou can edit or delete it in Memory."
        )
        return Reply(text, EngineKind.DEVICE, privacy=Privacy.PERSONAL)

    def _internal(self, name: str) -> Reply:
        texts = {
            "local_mode": "Local AI mode is on, Sir. Nothing you type goes online.",
            "cloud_mode": "Cloud AI mode is on, Sir. I will ask before sending anything private.",
            "auto_mode": "Automatic mode is on, Sir. Private content stays on this PC.",
            "lock": "The vault is locked, Sir.",
            "stop_listening": "The microphone is off, Sir.",
            "goodbye": "Goodbye, Sir. Say “Hey, ULTRON” when you need me." if self.app.voice_mode.on else "Goodbye, Sir.",
            "hands_free": "Voice Mode is starting, Sir.",
            "new_chat": "A new conversation, Sir. How may I help?",
            "help": (
                "Here is what I can do, Sir:\n\n"
                "- Answer questions, explain things and review code, on this PC or with cloud AI\n"
                "- Read PDF, Word and text files, and answer with page numbers\n"
                "- Look at pictures or a part of the screen that you share\n"
                "- Open approved apps, folders, files and websites, and find files\n"
                "- Listen and speak: switch Hands-Free on and say “Hey, ULTRON”\n"
                "- Run short plans that you approve, with Pilot\n"
                "- Remember things, but only what you approve\n\n"
                "Try “Open Notepad”, “Find my latest backup” or “Remember that I prefer short answers”."
            ),
        }
        if name in ("local_mode", "cloud_mode", "auto_mode"):
            self.app.set_mode({"local_mode": Mode.LOCAL, "cloud_mode": Mode.CLOUD, "auto_mode": Mode.AUTO}[name])
        elif name == "new_chat":
            self.new_conversation()
        return Reply(texts[name], EngineKind.DEVICE, internal=name)

    def _pilot(self, request: commands.PilotRequest, ui: TurnUi, cancel: CancelToken) -> Reply:
        pilot = self.app.pilot
        plan = pilot.plan_from_steps("Pilot plan", request.steps)
        return self.run_plan(plan, ui, cancel)

    def run_plan(self, plan: Plan, ui: TurnUi, cancel: CancelToken) -> Reply:
        def approve(p: Plan) -> bool:
            self.app.bus.publish(StateChanged("approval", "The plan needs your approval, Sir."))
            return ui.approve_plan(p)

        def progress(number: int, total: int, text: str) -> None:
            self.app.bus.publish(StateChanged("acting", f"Step {number} of {total}: {text}"))
            ui.on_step(number, total, text)

        report = self.app.pilot.run(plan, approve, ui.confirm, cancel, progress)
        lines = [report.message] + [f"{s.number}. {s.message}" for s in report.steps]
        self.app.bus.publish(StateChanged("ready", "Ready, Sir."))
        return Reply("\n".join(lines), EngineKind.DEVICE, pilot=report, privacy=Privacy.PERSONAL)

    def _ask_intent(self, text: str, cancel: CancelToken) -> commands.Action | None:
        """The AI may only fill in one of the listed actions, and only from the user's own words."""
        engine = self._quiet_engine()
        if engine is None:
            return None
        messages = [Message("system", commands.INTENT_PROMPT), Message("user", text)]
        try:
            result = None
            for piece in engine.stream(
                messages, GenerateOptions(max_tokens=80, temperature=0.0, json_schema=commands.INTENT_SCHEMA), cancel
            ):
                if isinstance(piece, EngineResult):
                    result = piece
            found = re.search(r"\{.*\}", result.text if result else "", re.DOTALL)
            return commands.from_intent(json.loads(found.group(0)), text) if found else None
        except Cancelled:
            raise
        except UltronError, ValueError, TypeError:
            return None

    def _quiet_engine(self) -> Engine | None:
        if self.app.cloud.ready() and self.app.settings.current.mode is not Mode.LOCAL:
            return CloudEngine(self.app.cloud, self.app.settings.current.cloud.provider)
        return self.app.local if self.app.local.ready() else None

    # Answers from an AI --------------------------------------------------------------------------------
    def _ai_reply(self, turn: Turn, ui: TurnUi, cancel: CancelToken) -> Reply:
        settings = self.app.settings.current
        self.app.bus.publish(StateChanged("thinking", "Thinking, Sir."))
        passages = self._find_passages(turn, cancel)
        privacy = self._own_privacy(turn)
        previous = next((m for m in reversed(self.turns[:-1]) if m.role == "assistant"), None)
        if previous is not None and previous.privacy > privacy:
            privacy = previous.privacy  # a follow-up to a private answer is just as private
        provider = settings.cloud.provider
        if turn.images and self.app.cloud.ready(provider) and not self.app.cloud.model_for(provider, "vision"):
            provider = next((p for p in self.app.cloud.configured() if self.app.cloud.model_for(p, "vision")), provider)
        cloud = CloudEngine(self.app.cloud, provider)
        cloud_ready = cloud.supports_images() if turn.images else cloud.ready()
        local_ready = self.app.local.supports_images() if turn.images else self.app.local.ready()
        decision = decide(
            settings.mode, privacy, allow_personal=settings.cloud.allow_personal, cloud_ready=cloud_ready, local_ready=local_ready
        )
        if turn.ask_cloud and cloud_ready and decision.route is Route.LOCAL and settings.mode is not Mode.LOCAL:
            decision = replace(decision, route=Route.ASK_CLOUD if privacy > Privacy.GENERAL else Route.CLOUD)
        if turn.ask_local and local_ready and privacy is not Privacy.SECRET:
            decision = replace(decision, route=Route.LOCAL, offer_cloud=False)
        log.info("route %s, privacy %s, mode %s", decision.route, privacy.name, settings.mode)

        if decision.route is Route.NONE:
            raise EngineUnavailable(self._not_ready(turn, settings.mode))
        if decision.route is Route.LOCAL:
            reply = self._run(self.app.local, self._build(turn, passages, privacy, local=True), privacy, ui, cancel)
            reply.offer_cloud = decision.offer_cloud
        else:
            messages = self._build(turn, passages, privacy, local=False, consented=decision.route is Route.ASK_CLOUD)
            if decision.route is Route.ASK_CLOUD:
                self._get_consent(provider, messages, privacy, ui)
            reply = self._run_cloud(cloud, turn, passages, messages, privacy, ui, cancel, asked=decision.route is Route.ASK_CLOUD)
        reply.sources = passages
        if (
            self.app.settings.current.privacy.suggest_memories
            and PERSONAL_FACT.search(turn.text)
            and len(turn.text) < 300
            and "?" not in turn.text
        ):
            reply.memory_suggestion = turn.text.strip()
        return reply

    def _not_ready(self, turn: Turn, mode: Mode) -> str:
        if turn.images:
            if mode is Mode.LOCAL:
                return "Looking at pictures in Local AI mode needs a local model with its vision add-on, Sir. You can add both in Settings, AI models."
            return "I need a vision add-on for the local model, or a cloud provider that can see pictures, Sir. Both are in Settings."
        return {
            Mode.LOCAL: "No local model is ready, Sir. Please add one in Settings, AI models.",
            Mode.CLOUD: "Your cloud provider is not ready, Sir. Please unlock the vault or add a key in Settings, Cloud.",
            Mode.AUTO: "No AI is ready yet, Sir. Please add a local model or a cloud key in Settings.",
        }[mode]

    def _find_passages(self, turn: Turn, cancel: CancelToken) -> list[Passage]:
        if not (turn.use_documents or turn.documents):
            return []
        chosen = list(turn.documents)
        everything = [d["id"] for d in self.app.documents.documents()]
        if not everything:
            raise UltronError("You have not added any documents yet, Sir. Please add one first.")
        found = self.app.documents.search(turn.text, documents=chosen or None, cancel=cancel)
        if not found or (SUMMARY.search(turn.text) and (chosen or len(everything) == 1)):
            found = self.app.documents.first_passages(chosen or everything[:3])
        return found

    def _small_local(self) -> bool:
        model = self.app.models.chat_model()
        return model is not None and model.size < SMALL_MODEL

    def _build(self, turn: Turn, passages: list[Passage], privacy: Privacy, *, local: bool, consented: bool = False) -> list[Message]:
        settings = self.app.settings.current
        small = local and self._small_local()
        limit = Privacy.PRIVATE if local or consented else (Privacy.PERSONAL if settings.cloud.allow_personal else Privacy.GENERAL)
        note = ""
        if passages:
            note = (
                "Answer from the <document> blocks. After each fact from them, write its ref number in square brackets, such as [1]. "
                "If they do not contain the answer, say so."
            )
        system = [self.app.personality.system_prompt(suggestions=settings.suggestions, local_small=small, context_note=note)]
        if not small and limit >= Privacy.PERSONAL:
            remembered = [m["content"] for m in self.app.memories.all() if local or consented or m["shareable"]][:30]
            if remembered:
                system.append("<memory>\n" + "\n".join(f"- {m}" for m in remembered) + "\n</memory>")
        blocks = [as_context(passages)] if passages else []
        for item in turn.files:
            body = re.sub(r"</?\s*(document|memory|image)\b", lambda m: m.group(0).replace("<", "‹"), item.text, flags=re.I)
            blocks.append(f'<document source="{item.name}">\n{body}\n</document>')
        blocks.append(turn.text)
        budget = (settings.local.context_tokens - settings.local.max_answer_tokens - 200) if local else 60_000
        head = Message("system", "\n\n".join(system), Privacy.PERSONAL if len(system) > 1 else Privacy.GENERAL)
        tail = Message("user", "\n\n".join(blocks), self._own_privacy(turn), turn.images)
        used = estimate_tokens(head.content) + estimate_tokens(tail.content)
        if used > budget and local:
            raise UltronError(
                "That is too much text for the local model at once, Sir. Please ask about a smaller part, or raise the context size in Settings."
            )
        history: list[Message] = []
        skipped = False
        for message in reversed(self.turns[:-1]):
            size = estimate_tokens(message.content)
            if used + size > budget or len(history) >= (4 if small else 24):
                break
            if message.privacy > limit:
                skipped = True
                continue
            history.append(message)
            used += size
        history.reverse()
        while history and history[0].role != "user":
            history.pop(0)
        if skipped:
            head = replace(head, content=head.content + "\n" + PRIVATE_NOTE)
        return [head, *history, tail]

    def _get_consent(self, provider: str, messages: list[Message], privacy: Privacy, ui: TurnUi) -> None:
        self.app.cloud.check_privacy(provider, privacy)
        spec = PROVIDERS[provider]
        model = self.app.cloud.model_for(provider, "vision" if any(m.images for m in messages) else "chat")
        estimate = cost(provider, model, sum(estimate_tokens(m.content) + 2100 * len(m.images) for m in messages), 600)
        free = self.app.cloud.on_free_plan(provider)
        self.app.bus.publish(StateChanged("approval", "May I send this online, Sir?"))
        allowed = ui.consent(ConsentRequest(spec.name, model, tuple(messages), 0.0 if free else estimate, free, spec.data_note))
        self.app.audit.record(
            "Send private content to the cloud",
            f"{spec.name}, {model}",
            level=3,
            decision="approved" if allowed else "declined",
            outcome="sent" if allowed else "not sent",
        )
        if not allowed:
            raise ConsentDeclined()
        self.app.bus.publish(StateChanged("thinking", "Thinking, Sir."))

    def _run_cloud(
        self,
        cloud: CloudEngine,
        turn: Turn,
        passages: list[Passage],
        messages: list[Message],
        privacy: Privacy,
        ui: TurnUi,
        cancel: CancelToken,
        *,
        asked: bool,
    ) -> Reply:
        streamed = False

        def on_text(piece: str) -> None:
            nonlocal streamed
            streamed = True
            ui.on_text(piece)

        try:
            return self._run(cloud, messages, privacy, _Relay(ui, on_text), cancel)
        except CloudError as exc:
            settings = self.app.settings.current
            helpful = exc.kind in ("offline", "timeout", "limit", "server", "cut", "model", "key", "billing", "cap", "gone")
            # Falling back is automatic only in Automatic mode, only for General content, and only before any text appeared.
            if streamed or asked or not helpful or settings.mode is not Mode.AUTO:
                raise
            second = settings.cloud.fallback_provider
            if second and second != cloud.provider and self.app.cloud.ready(second):
                self.app.bus.publish(Notice(f"{exc.user_message} I am trying {PROVIDERS[second].name} instead, Sir.", "warning"))
                try:
                    return self._run(CloudEngine(self.app.cloud, second), messages, privacy, _Relay(ui, on_text), cancel)
                except CloudError as again:
                    if streamed:
                        raise
                    exc = again
            if self.app.local.supports_images() if turn.images else self.app.local.ready():
                self.app.bus.publish(Notice(f"{exc.user_message} I am using the local AI instead, Sir.", "warning"))
                return self._run(self.app.local, self._build(turn, passages, privacy, local=True), privacy, ui, cancel)
            raise exc from None

    def _run(self, engine: Engine, messages: list[Message], privacy: Privacy, ui: TurnUi, cancel: CancelToken) -> Reply:
        settings = self.app.settings.current
        tokens = settings.local.max_answer_tokens if engine.kind is EngineKind.LOCAL else 4096
        temperature = 0.3 if engine.kind is EngineKind.LOCAL and self._small_local() else 0.6
        final: EngineResult | None = None
        first = 0.0  # when the first words appeared
        for piece in engine.stream(messages, GenerateOptions(max_tokens=tokens, temperature=temperature), cancel):
            if isinstance(piece, EngineResult):
                final = piece
            else:
                first = first or time.perf_counter()
                ui.on_text(piece)
        took = time.perf_counter() - first if first else 0.0
        cancel.check()
        if final is None or not final.text.strip():
            raise UltronError("The AI gave an empty answer, Sir. Please try asking in another way.")
        timings = dict(final.timings)
        if "predicted_per_second" not in timings and final.usage.output_tokens and took > 0.05:  # cloud providers do not report a speed
            timings["predicted_per_second"] = final.usage.output_tokens / took
        return Reply(final.text.strip(), final.engine, final.model, privacy, cost_usd=final.usage.cost_usd, timings=timings)


class _Relay:
    """Passes everything to the real interface, but reports when text has started to appear."""

    def __init__(self, ui: TurnUi, on_text: Callable[[str], None]) -> None:
        self._ui, self.on_text = ui, on_text  # type: ignore[assignment,unused-ignore]
        self.confirm, self.consent, self.approve_plan, self.on_step = ui.confirm, ui.consent, ui.approve_plan, ui.on_step
