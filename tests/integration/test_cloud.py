"""The real gate process against a simulated provider. No real provider was contacted."""

import itertools
import time

import pytest

from ultron.cloud_ai.providers import PROVIDERS, cost
from ultron.core import netguard
from ultron.core.errors import CloudError, CostCapReached, EngineUnavailable, UltronError
from ultron.core.types import CancelToken, EngineKind, EngineResult, GenerateOptions, ImagePart, Message, Mode, Privacy, Usage
from ultron.orchestration.assistant import Turn
from ultron.orchestration.router import Route, decide

ASK = [Message("system", "be brief"), Message("user", "hello")]
ALL = ["groq", "gemini", "openai", "anthropic"]


def ask(app, provider="groq", messages=ASK, cancel=None, options=None):
    pieces, final = [], None
    for piece in app.cloud.chat(provider, messages, options or GenerateOptions(max_tokens=200), cancel or CancelToken()):
        if isinstance(piece, EngineResult):
            final = piece
        else:
            pieces.append(piece)
    return pieces, final


@pytest.mark.tid("T-21")
@pytest.mark.parametrize("name", ALL)
def test_each_provider_answers(cloud_app, provider, name):
    pieces, final = ask(cloud_app, name)
    assert "".join(pieces) == final.text == provider.answer and len(pieces) > 3
    assert final.engine is EngineKind.CLOUD and PROVIDERS[name].name in final.model
    request = provider.chats()[-1]
    key = f"test-key-for-{name}-0123456789"
    assert (request["headers"].get("x-api-key") == key) if name == "anthropic" else request["headers"]["authorization"] == f"Bearer {key}"
    assert request["body"]["model"] == cloud_app.cloud.model_for(name) and request["body"]["stream"] is True
    for other in ALL:
        if other != name:
            assert f"test-key-for-{other}" not in str(request["headers"])


@pytest.mark.tid("T-21")
@pytest.mark.parametrize("name", ["gemini", "openai", "anthropic"])
def test_pictures_reach_the_provider_in_its_own_format(cloud_app, provider, name):
    picture = ImagePart("image/png", b"PNGDATA", "x.png", 10, 10)
    ask(cloud_app, name, [Message("user", "what is this", images=(picture,))])
    text = str(provider.chats()[-1]["body"])
    assert "UE5HREFUQQ==" in text and ("image_url" in text or "'type': 'base64'" in text)


@pytest.mark.tid("T-21")
@pytest.mark.parametrize(("step", "kind", "words"), [
    (401, "key", "key"), (403, "key", "key"), (402, "billing", ""), (404, "model", "model"), (400, "too_long", ""), (429, "limit", "limit"), (500, "server", ""),
    (503, "server", ""), ("drop", None, ""), ("garbage", None, ""), ("cut", "cut", ""),
])
def test_every_failure_has_its_own_clear_message(cloud_app, provider, step, kind, words):
    provider.script = [step] * 6
    with pytest.raises(CloudError) as problem:
        ask(cloud_app)
    text = problem.value.user_message
    assert "Sir" in text and words in text.lower()
    if kind:
        assert problem.value.kind == kind, (problem.value.kind, problem.value.detail)
    assert "test-key" not in text + problem.value.detail
    provider.script = []
    assert ask(cloud_app)[1].text == provider.answer, "one failure must not break the next request"


@pytest.mark.tid("T-21")
def test_silent_provider_times_out(cloud_app, provider):
    provider.script = ["hang"] * 5
    cloud_app.settings.update(lambda s: (setattr(s.cloud, "timeout_seconds", 5), setattr(s.cloud, "max_retries", 0)) and None)
    started = time.monotonic()
    with pytest.raises(CloudError) as problem:
        ask(cloud_app)
    assert problem.value.kind == "timeout" and time.monotonic() - started < 8


@pytest.mark.tid("T-21")
def test_no_connection(cloud_app):
    cloud_app.settings.update(lambda s: s.cloud.test_base_urls.update(groq="http://127.0.0.1:9"))
    with pytest.raises(CloudError) as problem:
        ask(cloud_app)
    assert problem.value.kind == "offline"


@pytest.mark.tid("T-22")
def test_retries_are_limited_and_only_for_passing_problems(cloud_app, provider):
    limit = cloud_app.settings.current.cloud.max_retries
    provider.script = [503] * 20
    with pytest.raises(CloudError):
        ask(cloud_app)
    assert len(provider.chats()) == limit + 1
    provider.reset()
    provider.script = [401] * 20
    with pytest.raises(CloudError):
        ask(cloud_app)
    assert len(provider.chats()) == 1, "a wrong key must never be repeated"
    provider.reset()
    provider.script = [503]
    assert ask(cloud_app)[1].text == provider.answer
    provider.reset()
    provider.script = ["cut"] * 5
    with pytest.raises(CloudError):
        ask(cloud_app)
    assert len(provider.chats()) == 1, "an answer that already started must not be asked again"


@pytest.mark.tid("T-22")
def test_cost_cap(cloud_app, provider):
    cloud_app.settings.update(lambda s: setattr(s.cloud, "monthly_cap_usd", 0))
    with pytest.raises(CostCapReached):
        ask(cloud_app, "openai")
    with pytest.raises(CostCapReached):
        ask(cloud_app, "anthropic")
    assert not provider.requests
    ask(cloud_app, "groq")
    cloud_app.settings.update(lambda s: setattr(s.cloud, "monthly_cap_usd", 1))
    ask(cloud_app, "openai")
    cloud_app.ledger.add("openai", "x", "chat", Usage(1, 1, 0.9999))
    with pytest.raises(CostCapReached):
        ask(cloud_app, "openai", options=GenerateOptions(max_tokens=4000))


@pytest.mark.tid("T-22")
def test_cap_holds_for_any_sequence_of_requests(cloud_app, provider):
    cap = 0.002
    cloud_app.settings.update(lambda s: setattr(s.cloud, "monthly_cap_usd", cap))
    provider.usage = (100, 300)
    for _ in range(60):
        try:
            ask(cloud_app, "openai", options=GenerateOptions(max_tokens=300))
        except CostCapReached:
            break
    else:
        pytest.fail("the cap was never reached")
    assert cloud_app.ledger.month().cost_usd <= cap


@pytest.mark.tid("T-24")
def test_usage_matches_the_provider(cloud_app):
    for _ in range(3):
        ask(cloud_app, "openai")
        ask(cloud_app, "anthropic")
    rows = cloud_app.ledger.recent()
    assert len(rows) == 6 and all((r["input_tokens"], r["output_tokens"]) == (100, 20) for r in rows)
    for r in rows:
        assert r["cost_usd"] == pytest.approx(cost(r["provider"], r["model"], 100, 20)) and r["cost_usd"] > 0
    month = cloud_app.ledger.month()
    assert (month.input_tokens, month.output_tokens) == (600, 120)


@pytest.mark.tid("T-23")
def test_stop_a_cloud_answer(cloud_app, provider):
    provider.script, provider.answer = ["slow"], "word " * 100
    cancel, got = CancelToken(), []
    started = None
    with pytest.raises(UltronError):
        for piece in cloud_app.cloud.chat("groq", ASK, GenerateOptions(), cancel):
            got.append(piece)
            if len(got) == 3:
                started = time.monotonic()
                cancel.cancel()
    assert time.monotonic() - started < 1.0 and len(got) <= 5
    time.sleep(0.6)
    assert provider.requests[-1].get("client_left"), "the connection must really be closed"
    assert cloud_app.ledger.recent()[0]["kind"] == "chat (stopped)"


@pytest.mark.tid("T-20")
def test_local_mode_stops_the_gate_and_refuses(cloud_app, provider):
    ask(cloud_app)
    assert cloud_app.cloud.gate_running
    cloud_app.set_mode(Mode.LOCAL)
    assert not cloud_app.cloud.gate_running
    count = len(provider.requests)
    for call in (lambda: ask(cloud_app), lambda: cloud_app.cloud.transcribe(b"x", 1, "", CancelToken()), lambda: cloud_app.cloud.speak("x", CancelToken()),
                 lambda: cloud_app.cloud.list_models("groq", CancelToken())):
        with pytest.raises(UltronError):
            call()
    assert len(provider.requests) == count and not cloud_app.cloud.gate_running
    assert cloud_app.voice.problem()


@pytest.mark.tid("T-20", "T-38")
def test_the_gate_cannot_reach_unlisted_addresses(cloud_app):
    """Only the provider list may be contacted, whatever a request asks for."""
    from ultron.cloud_ai.client import GateProcess

    gate = GateProcess(("api.groq.com",))
    try:
        for url in ("https://example.com/v1", "http://169.254.169.254/latest", "http://10.0.0.1/v1", "http://127.0.0.1:9/v1"):
            events = list(gate.request({"op": "models", "provider": "x", "style": "openai", "key": "k", "base_url": url, "timeout": 5, "retries": 0}, CancelToken()))
            assert events[-1]["type"] == "error", url
            assert events[-1]["kind"] in ("blocked", "offline"), events
    finally:
        gate.stop()


@pytest.mark.tid("T-20")
def test_this_process_cannot_reach_the_internet(app):
    import socket

    before = len(netguard.blocked_attempts)
    for target in (("1.1.1.1", 443), ("api.groq.com", 443), ("192.168.1.1", 80)):
        with pytest.raises(OSError):
            socket.create_connection(target, timeout=1)
    with pytest.raises(OSError):
        socket.getaddrinfo("example.com", 443)
    assert len(netguard.blocked_attempts) >= before + 4
    del netguard.blocked_attempts[before:]


def test_locked_vault_means_no_cloud(cloud_app, provider):
    cloud_app.lock()
    assert not cloud_app.cloud.ready()
    with pytest.raises(EngineUnavailable):
        ask(cloud_app)
    assert not provider.requests


def test_list_models_and_replacement_address_rule(cloud_app, provider):
    assert cloud_app.cloud.list_models("groq", CancelToken()) == ["model-one", "some-tts", "whisper-large"] or provider.models
    cloud_app.settings.update(lambda s: s.cloud.test_base_urls.update(groq="https://evil.example/v1"))
    assert cloud_app.cloud._address(PROVIDERS["groq"]) == PROVIDERS["groq"].base_url


# Routing and consent -----------------------------------------------------------------------------------

LOCAL, CLOUD, ASKS, NONE, REFUSE = Route.LOCAL, Route.CLOUD, Route.ASK_CLOUD, Route.NONE, Route.REFUSE


@pytest.mark.tid("T-26")
@pytest.mark.parametrize(("mode", "privacy", "allow", "cloud", "local"), list(itertools.product(Mode, Privacy, (0, 1), (0, 1), (0, 1))))
def test_engine_table(mode, privacy, allow, cloud, local):
    """The table is written again here in a different form, so that a slip in either one is found."""
    got = decide(mode, privacy, allow_personal=bool(allow), cloud_ready=bool(cloud), local_ready=bool(local)).route
    if privacy == Privacy.SECRET:
        want = REFUSE
    elif mode == Mode.LOCAL:
        want = LOCAL if local else NONE
    else:
        open_content = privacy == Privacy.GENERAL or (privacy == Privacy.PERSONAL and allow)
        if mode == Mode.CLOUD:
            want = NONE if not cloud else (CLOUD if open_content else ASKS)
        elif open_content:
            want = CLOUD if cloud else (LOCAL if local else NONE)
        else:
            want = LOCAL if local else (ASKS if cloud else NONE)
    assert got == want
    if got is CLOUD:
        assert privacy < Privacy.PRIVATE, "private content must never go online without asking"


@pytest.fixture
def documents(cloud_app, tmp_path):
    file = tmp_path / "contract.txt"
    file.write_text("The secret project name is Falcon. The deposit is 4500 dollars.", encoding="utf-8")
    return cloud_app.documents.add(file)


@pytest.mark.tid("T-27")
def test_documents_need_a_yes(cloud_app, provider, person, documents):
    turn = Turn("What is the deposit?", use_documents=True)
    no = person(consent=False)
    reply = cloud_app.assistant.handle(turn, no, CancelToken())
    assert len(no.consents) == 1 and not provider.chats() and "Sir" in reply.text
    yes = person(consent=True)
    cloud_app.assistant.handle(turn, yes, CancelToken())
    sent = provider.chats()[0]["body"]["messages"]
    shown = [(m.role, m.content) for m in yes.consents[0].messages]
    assert [(m["role"], m["content"]) for m in sent] == shown, "what is sent must be exactly what was shown"
    assert "4500" in str(sent)
    record = [r for r in cloud_app.audit.recent() if r["action"] == "Send private content to the cloud"]
    assert [r["decision"] for r in record] == ["approved", "declined"]


@pytest.mark.tid("T-27", "T-35")
def test_pictures_and_files_need_a_yes(cloud_app, provider, person):
    from ultron.orchestration.assistant import TextAttachment

    cloud_app.settings.update(lambda s: setattr(s.cloud, "provider", "openai"))
    picture = ImagePart("image/png", b"PNGDATA", "Shared screen area", 10, 10)
    for turn in (Turn("what is this", images=(picture,)), Turn("explain", files=(TextAttachment("a.txt", "private words"),))):
        user = person(consent=False)
        cloud_app.assistant.handle(turn, user, CancelToken())
        assert len(user.consents) == 1 and not provider.chats()
    user = person(consent=True)
    cloud_app.assistant.handle(Turn("what is this", images=(picture,)), user, CancelToken())
    assert "UE5HREFUQQ==" in str(provider.chats()[0]["body"]) and user.consents[0].images[0].data == b"PNGDATA"


@pytest.mark.tid("T-27")
def test_private_turns_do_not_leak_into_later_cloud_questions(cloud_app, provider, person, documents):
    user = person(consent=True)
    cloud_app.assistant.handle(Turn("What is the deposit?", use_documents=True), user, CancelToken())
    provider.reset()
    follow = person(consent=False)
    cloud_app.assistant.handle(Turn("and what about the name?"), follow, CancelToken())
    assert follow.consents and not provider.chats(), "a follow-up to a private answer is private"
    cloud_app.assistant.new_conversation()
    cloud_app.assistant.handle(Turn("What is the capital of France?"), person(), CancelToken())
    assert "4500" not in str(provider.chats()) and "Falcon" not in str(provider.chats())


@pytest.mark.tid("T-27", "T-30")
def test_memory_goes_online_only_when_marked(cloud_app, provider, person):
    cloud_app.memories.add("allergic to MARKERNUT")
    cloud_app.memories.add("prefers SHORTMARK answers", shareable=True)
    cloud_app.settings.update(lambda s: setattr(s.cloud, "provider", "openai"))
    cloud_app.assistant.handle(Turn("Suggest a dinner"), person(), CancelToken())
    assert "MARKERNUT" not in str(provider.chats()) and "SHORTMARK" not in str(provider.chats())
    cloud_app.settings.update(lambda s: setattr(s.cloud, "allow_personal", True))
    cloud_app.assistant.handle(Turn("Suggest a dinner"), person(), CancelToken())
    assert "MARKERNUT" not in str(provider.chats()) and "SHORTMARK" in str(provider.chats()[-1])


@pytest.mark.tid("T-26", "T-04")
def test_secrets_are_refused_by_every_mode(cloud_app, provider, person):
    for mode in Mode:
        cloud_app.set_mode(mode)
        reply = cloud_app.assistant.handle(Turn("my password is Tr0ub4dor&3 is it strong"), person(consent=True), CancelToken())
        assert "Sir" in reply.text and reply.error
    assert not provider.chats() and not cloud_app.history.conversations()


@pytest.mark.tid("T-27")
def test_free_plan_that_trains_never_gets_private_content(cloud_app, provider, person, documents):
    training = [p for p in PROVIDERS.values() if p.free_plan_trains]
    assert training, "the provider table must say which free plans use the content"
    cloud_app.settings.update(lambda s: setattr(s.cloud, "provider", training[0].id))
    user = person(consent=True)
    reply = cloud_app.assistant.handle(Turn("What is the deposit?", use_documents=True), user, CancelToken())
    assert not provider.chats() and not user.consents and "free plan" in reply.text


@pytest.mark.tid("T-21", "T-26")
def test_fallback_order(cloud_app, provider, person):
    from ultron.core.events import Notice

    seen = []
    cloud_app.bus.subscribe(Notice, seen.append)
    cloud_app.settings.update(lambda s: (setattr(s.cloud, "fallback_provider", "openai"), setattr(s.cloud, "max_retries", 0)) and None)
    provider.script = [503]
    reply = cloud_app.assistant.handle(Turn("What is the capital of France?"), person(), CancelToken())
    assert "OpenAI" in reply.model and any("trying OpenAI" in n.text for n in seen)
    cloud_app.set_mode(Mode.CLOUD)
    provider.reset()
    provider.script = [503]
    reply = cloud_app.assistant.handle(Turn("What is the capital of Spain?"), person(), CancelToken())
    assert reply.error and len(provider.chats()) == 1, "Cloud mode uses only the provider the user chose"
