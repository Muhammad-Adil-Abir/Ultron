"""The real llama.cpp program with a small real model."""

import ctypes
import hashlib
import os
import sys
import time
from dataclasses import replace

import psutil
import pytest

from tests.conftest import MODEL
from ultron.core.errors import Cancelled, EngineError, EngineUnavailable, UltronError
from ultron.core.types import CancelToken, EngineKind, GenerateOptions, Message, Mode
from ultron.local_ai.engine import ThinkFilter, loop_length
from ultron.local_ai.gguf import ModelFileError
from ultron.local_ai.models import CatalogItem
from ultron.orchestration.assistant import Turn

ON_WINE = sys.platform == "win32" and hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")  # Wine does not say which program owns a port
ASK = [Message("system", "You are a helpful assistant."), Message("user", "What is the capital of France?")]


def ask(app, messages=ASK, cancel=None, **options):
    pieces = list(app.local.stream(messages, GenerateOptions(**{"max_tokens": 40, "temperature": 0.0, **options}), cancel or CancelToken()))
    return "".join(p for p in pieces if isinstance(p, str)), pieces[-1]


def own_memory():
    if not ON_WINE:
        return psutil.Process().memory_info().rss
    sizes = (ctypes.c_size_t * 9)()  # PROCESS_MEMORY_COUNTERS; psutil's own way of asking is not supported by Wine
    kernel = ctypes.WinDLL("kernel32")
    kernel.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    assert kernel.K32GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(sizes), 72)
    return sizes[2]


@pytest.mark.engine
@pytest.mark.tid("T-20", "T-28")
def test_answers_offline_and_only_on_this_pc(make_app, person):
    app = make_app(engine=True)
    app.set_mode(Mode.LOCAL)
    text, result = ask(app)
    assert "Paris" in text and result.engine is EngineKind.LOCAL and result.usage.output_tokens > 0
    process = psutil.Process(app.local.server.pid)
    listening = [c for c in process.net_connections() if c.status == "LISTEN"]
    command = process.cmdline()
    assert command[command.index("--host") + 1] == "127.0.0.1" and all(c.laddr.ip == "127.0.0.1" for c in listening)
    assert listening or ON_WINE, "the system must show the engine's own port"
    assert "Bearer" not in " ".join(process.cmdline()) and app.local.server.client.headers["authorization"].split()[1] not in " ".join(process.cmdline())
    import httpx

    port = app.local.server.client.base_url.port
    assert httpx.post(f"http://127.0.0.1:{port}/v1/chat/completions", json={"messages": []}, trust_env=False).status_code == 401, "the key is required"
    reply = app.assistant.handle(Turn("Say hello."), person(), CancelToken())
    assert reply.engine is EngineKind.LOCAL and "Sir" in reply.text and not app.cloud.gate_running


@pytest.mark.engine
@pytest.mark.tid("T-23")
def test_stop_a_local_answer(make_app):
    app = make_app(engine=True)
    ask(app)
    cancel, pieces, started = CancelToken(), 0, 0.0
    with pytest.raises(Cancelled):
        for _ in app.local.stream([Message("user", "Count from one to five hundred in words.")], GenerateOptions(max_tokens=800), cancel):
            pieces += 1
            if pieces == 5:
                started = time.monotonic()
                cancel.cancel()
    assert time.monotonic() - started < 1.0 and pieces <= 6
    time.sleep(0.5)
    process = psutil.Process(app.local.server.pid)
    process.cpu_percent()
    time.sleep(0.5)
    assert process.cpu_percent() < 30, "the engine must really stop working"
    assert "Paris" in ask(app)[0], "the next question must work"


@pytest.mark.engine
@pytest.mark.tid("T-23")
def test_stop_while_loading(make_app):
    app = make_app(engine=True)
    cancel = CancelToken()
    cancel.cancel()
    with pytest.raises(Cancelled):
        ask(app, cancel=cancel)
    assert not app.local.loaded


@pytest.mark.engine
@pytest.mark.tid("T-15")
def test_load_and_unload_twenty_times(make_app):
    app = make_app(engine=True)
    ask(app)
    app.local.unload()
    base = own_memory()
    for _ in range(20):
        assert "Paris" in ask(app, max_tokens=12)[0]
        helper = app.local.server.pid
        app.local.unload()
        assert not psutil.pid_exists(helper), "the engine must be gone"
        assert not app.local.loaded
    grown = (own_memory() - base) / 1024 / 1024
    print(f"memory after 20 cycles: {grown:+.1f} MB")
    assert grown < 25


@pytest.mark.engine
@pytest.mark.tid("T-16")
def test_too_little_memory(make_app, monkeypatch):
    app = make_app(engine=True)
    app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 16000))
    with pytest.raises(EngineUnavailable) as problem:
        ask(app)
    assert "not enough free memory" in problem.value.user_message and "Sir" in problem.value.user_message
    app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 256))
    assert "Paris" in ask(app)[0]


@pytest.mark.engine
@pytest.mark.tid("T-17")
def test_unapproved_and_changed_models(make_app, home):
    app = make_app(engine=True)
    path = home.models / MODEL.name
    app.models.forget(path)
    assert not app.local.ready()
    with pytest.raises(EngineUnavailable):
        ask(app)
    app.models.approve(path)
    with path.open("r+b") as f:
        f.seek(-10, os.SEEK_END)
        f.write(b"tampered")
    assert app.models.inspect(path).problem and not app.models.inspect(path).approved
    with pytest.raises(EngineUnavailable):
        ask(app)


@pytest.mark.tid("T-17")
def test_damaged_model_files(app, home, tmp_path):
    bad = {
        "empty.gguf": b"", "text.gguf": b"hello " * 100, "head.gguf": b"GGUF", "version.gguf": b"GGUF" + (99).to_bytes(4, "little") + bytes(64),
        "counts.gguf": b"GGUF" + (3).to_bytes(4, "little") + b"\xff" * 16, "string.gguf": b"GGUF" + (3).to_bytes(4, "little") + bytes(8) + (1).to_bytes(8, "little") + b"\xff" * 8,
    }
    for name, data in bad.items():
        (home.models / name).write_bytes(data)
        with pytest.raises(ModelFileError) as problem:
            app.models.approve(home.models / name)
        assert "Sir" in problem.value.user_message
    records = app.models.scan()
    assert len(records) == len(bad) and all(r.problem and not r.approved for r in records)


@pytest.mark.engine
@pytest.mark.tid("T-17")
def test_model_cut_short(make_app, home):
    app = make_app(engine=True)
    whole = (home.models / MODEL.name).read_bytes()
    app.models.forget(home.models / MODEL.name)
    (home.models / MODEL.name).unlink()
    short = home.models / "short.gguf"
    short.write_bytes(whole[: len(whole) // 2])
    try:
        app.models.approve(short)
    except ModelFileError:
        return
    with pytest.raises((EngineError, EngineUnavailable)) as problem:
        ask(app)
    assert "Sir" in problem.value.user_message and not app.local.loaded


@pytest.mark.engine
@pytest.mark.tid("T-29")
def test_engine_crash_is_reported_and_recovered(make_app):
    app = make_app(engine=True)
    ask(app)
    with pytest.raises(UltronError) as problem:
        for i, _ in enumerate(app.local.stream([Message("user", "Write a long story.")], GenerateOptions(max_tokens=400), CancelToken())):
            if i == 3:
                psutil.Process(app.local.server.pid).kill()
    assert "Sir" in problem.value.user_message
    assert "Paris" in ask(app)[0]


@pytest.mark.engine
def test_listed_action_format(make_app):
    from ultron.intelligence.commands import INTENT_PROMPT, INTENT_SCHEMA

    app = make_app(engine=True)
    import json

    text, _ = ask(app, [Message("system", INTENT_PROMPT), Message("user", "fire up chrome")], json_schema=INTENT_SCHEMA, max_tokens=80)
    assert json.loads(text)["action"] in INTENT_SCHEMA["properties"]["action"]["enum"]


@pytest.mark.engine
def test_meaning_search_with_the_real_engine(make_app, home, tmp_path):
    """The small chat model stands in for an embedding model, to prove the whole path works."""
    app = make_app(engine=True)
    record = app.models.inspect(home.models / MODEL.name)
    app.models.embedding_model = lambda fresh=False: record
    (tmp_path / "a.txt").write_text("Cats sleep all day.\n\n" + "x " * 500 + "\n\nThe rent is 1200 dollars.")
    app.documents.embedder = app.embedder
    app.documents.add(tmp_path / "a.txt")
    assert app.db.query("SELECT count(*) n FROM embeddings")[0]["n"] >= 2
    assert app.documents.search("rent")


def test_a_stuck_model_is_noticed():
    assert loop_length("Hello there, Sir. " + "The phrase is French. " * 4) == 22
    assert loop_length("one two three " * 4) == 14
    for fine in ("----------------------------------------", "| a | b |\n|---|---|\n| 1 | 2 |", "ha ha ha ha", "Paris is the capital of France. " * 2, "", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"):
        assert loop_length(fine) == 0, fine


@pytest.mark.engine
def test_a_stuck_model_is_stopped(make_app):
    app = make_app(engine=True)
    schema = {"type": "string", "pattern": "^(na na na boom, )+$"}
    text, result = ask(app, [Message("user", "sing")], json_schema=schema, max_tokens=700)
    assert text.count("boom") >= 4 and result.text.count("boom") < 4 and "repeat itself" in result.text and result.usage.output_tokens == 0


def test_thinking_is_hidden_across_pieces():
    for size in (1, 2, 3, 7, 100):
        f, text = ThinkFilter(), "<think>secret plan</think>\n\nThe answer < 5 is <b>yes</b>."
        out = "".join(f.feed(text[i : i + size]) for i in range(0, len(text), size)) + f.finish()
        assert out == "The answer < 5 is <b>yes</b>."


@pytest.mark.engine
@pytest.mark.tid("T-17")
def test_download_resumes_and_checks_the_fingerprint(cloud_app, provider, home):
    provider.file = MODEL.read_bytes()
    good = CatalogItem("x", "X", "x.gguf", "chat", len(provider.file), hashlib.sha256(provider.file).hexdigest(), "MIT", "", "t", "t", f"{provider.url}/files/x.gguf", "")
    provider.script = ["cut"] * 4
    with pytest.raises(UltronError):
        cloud_app.download(good, CancelToken(), lambda _: None)
    assert 0 < (home.models / "x.partial").stat().st_size < len(provider.file) and not (home.models / "x.gguf").exists()
    seen = []
    assert cloud_app.download(good, CancelToken(), seen.append).approved
    assert "range" in provider.requests[-1]["headers"] and (home.models / "x.gguf").stat().st_size == len(provider.file)
    with pytest.raises(UltronError) as problem:
        cloud_app.download(replace(good, sha256="0" * 64, file="y.gguf"), CancelToken(), lambda _: None)
    assert "fingerprint" in problem.value.user_message and not (home.models / "y.gguf").exists()
    provider.file = b"<html>sign in</html>"
    with pytest.raises(UltronError):
        cloud_app.download(replace(good, size=len(provider.file), file="z.gguf"), CancelToken(), lambda _: None)
    assert not (home.models / "z.gguf").exists() and not cloud_app.cloud.gate_running
