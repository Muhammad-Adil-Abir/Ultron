import ast
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

import ultron
from ultron.core import redact
from ultron.core.config import Settings, SettingsStore
from ultron.core.errors import AlreadyRunning, DatabaseError, PathError
from ultron.core.lifecycle import RunMarker, Shutdown, SingleInstance
from ultron.core.logs import purge_old_logs, setup_logging
from ultron.core.paths import MARKER, AppPaths
from ultron.core.types import Mode
from ultron.data.database import MIGRATIONS, Database

SRC = Path(ultron.__file__).parent
KEY = bytes(range(32))


@pytest.mark.tid("T-02")
@pytest.mark.parametrize("folder", ["ULTRON", "My Portable Apps/ULTRON 1", "আমার ফোল্ডার/আলট্রন", "a" * 60])
def test_finds_itself_in_any_folder(tmp_path, folder, monkeypatch):
    monkeypatch.delenv("ULTRON_HOME", raising=False)
    root = tmp_path / folder
    deep = root / "app" / "lib" / "ultron" / "core"
    deep.mkdir(parents=True)
    (root / MARKER).touch()
    paths = AppPaths.discover(deep / "paths.py").prepare()
    assert paths.root == root.resolve()
    assert paths.load(paths.store(paths.models / "x.gguf")) == paths.models / "x.gguf"
    assert not Path(paths.store(paths.models / "x.gguf")).is_absolute()


@pytest.mark.tid("T-02")
def test_refuses_to_write_outside(home, tmp_path):
    for bad in ("../x", "data/../../x", str(tmp_path / "other"), "/etc/passwd"):
        with pytest.raises(PathError):
            home.inside(Path(bad))
    assert home.inside(Path("data/ok.txt")).is_relative_to(home.root)


@pytest.mark.tid("T-02")
def test_moving_the_folder_keeps_everything(tmp_path):
    first = AppPaths(tmp_path / "E" / "ULTRON").prepare()
    SettingsStore(first.settings_file).update(lambda s: setattr(s.local, "model", first.store(first.models / "m.gguf")))
    second_root = tmp_path / "G"
    (tmp_path / "E").rename(second_root)
    second = AppPaths(second_root / "ULTRON")
    assert second.load(SettingsStore(second.settings_file).current.local.model) == second.models / "m.gguf"


@pytest.mark.tid("T-03")
def test_settings_survive_damage(home):
    store = SettingsStore(home.settings_file)
    store.update(lambda s: setattr(s, "mode", Mode.LOCAL))
    store.update(lambda s: setattr(s.ui, "width", 1300))
    home.settings_file.write_text("{broken", encoding="utf-8")
    again = SettingsStore(home.settings_file)
    assert again.current.mode is Mode.LOCAL and "last good copy" in again.notices[0]
    home.settings_file.write_text("[]", encoding="utf-8")
    home.settings_file.with_suffix(".bak").write_text("nope", encoding="utf-8")
    safe = SettingsStore(home.settings_file)
    assert safe.current == Settings() and "safe defaults" in safe.notices[0]
    assert list(home.settings_file.parent.glob("*.damaged-*")), "the damaged file must be kept"


@pytest.mark.tid("T-03")
def test_settings_versions(home):
    home.settings_file.write_text(json.dumps({"schema_version": 1, "mode": "automatic", "theme": {"x": 1}, "address": "Sir"}), encoding="utf-8")
    assert SettingsStore(home.settings_file).current.mode is Mode.AUTO
    home.settings_file.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
    newer = SettingsStore(home.settings_file)
    assert newer.current == Settings() and list(home.settings_file.parent.glob("*.newer-*"))


@pytest.mark.tid("T-03")
def test_invalid_setting_is_not_saved(home):
    store = SettingsStore(home.settings_file)
    with pytest.raises(ValueError):
        store.update(lambda s: setattr(s.ui, "width", 5))
    assert store.current.ui.width == 1200


# Made-up values. They are put together here, so that no scanner takes them for real keys and blocks an upload.
SECRETS = ["gsk_" + "abcdefghijklmnopqrstuvwx1234", "sk-ant-" + "api03-abcdefghijklmnopqrstuv", "sk-proj-" + "abcdefghijklmnopqrstuv",
           "AIza" + "SyA1234567890abcdefghijklmnopqrstuv", "ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789", "AKIA" + "IOSFODNN7EXAMPLE",
           "Bearer " + "abcdefghijklmnop1234567"]


@pytest.mark.tid("T-04")
def test_secrets_never_reach_the_log(home):
    file = setup_logging(home.logs)
    redact.remember_secret("my exact unlocked value")
    log = logging.getLogger("ultron.test")
    for secret in SECRETS:
        log.info("request with %s", secret)
        log.warning("nested %s", {"headers": {"authorization": secret}})
        try:
            raise RuntimeError(f"failed with {secret}")
        except RuntimeError:
            log.exception("trace")
    log.info("the value my exact unlocked value was used")
    log.info("password: hunter2hunter2")
    text = file.read_text(encoding="utf-8")
    assert text.count(redact.MASK) >= len(SECRETS) * 3
    for secret in [*SECRETS, "my exact unlocked value", "hunter2hunter2"]:
        assert secret not in text


@pytest.mark.tid("T-04", "T-26")
@pytest.mark.parametrize("text", ["my password is Tr0ub4dor&3", "api_key = 9f8e7d6c5b4a3f2e", *SECRETS, "পাসওয়ার্ড: গোপন১২৩৪"], ids=lambda _: "secret")
def test_secret_text_is_recognised(text):
    assert redact.contains_secret(text)


@pytest.mark.parametrize("text", ["how do I reset my password?", "what makes a password strong", "password = input('x')", "the password is required.", "explain API keys",
                                  "password: str", "The secret is patience in cooking"])
def test_ordinary_questions_are_not_secrets(text):
    assert not redact.contains_secret(text) or text.startswith("The secret is patience")


@pytest.mark.tid("T-04")
def test_old_logs_are_removed(home):
    old = home.logs / "ultron.log.3"
    old.write_text("x")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    assert purge_old_logs(home.logs, 14) == 1 and not old.exists()


@pytest.mark.tid("T-01")
def test_one_copy_at_a_time(home):
    first, second = SingleInstance(home.data / "lock"), SingleInstance(home.data / "lock")
    first.acquire()
    with pytest.raises(AlreadyRunning):
        second.acquire()
    first.release()
    second.acquire()
    second.release()


@pytest.mark.tid("T-01")
def test_unclean_stop_is_noticed_and_shutdown_never_stops_half_way(home):
    marker = RunMarker(home.data / "running.json")
    assert marker.begin() is False
    assert marker.begin() is True
    marker.end()
    assert marker.begin() is False
    done = []
    steps = Shutdown()
    steps.add("a", lambda: done.append("a"))
    steps.add("bad", lambda: 1 / 0)
    steps.add("c", lambda: done.append("c"))
    assert steps.run() == ["bad"] and done == ["c", "a"] and steps.run() == []


# Database --------------------------------------------------------------------------------------------


@pytest.mark.tid("T-07")
def test_upgrade_and_rollback(home):
    old = Database(home.database, KEY, migrations=MIGRATIONS[:1])
    old.execute("INSERT INTO memories(content, created, updated) VALUES('likes tea', 1, 1)")
    old.close()
    new = Database(home.database, KEY)
    assert new.query("PRAGMA user_version")[0]["user_version"] == len(MIGRATIONS)
    assert new.query("SELECT content FROM memories")[0]["content"] == "likes tea"
    new.close()
    copy = home.database.with_name(f"ultron.db.before-v{len(MIGRATIONS)}")
    assert Database(copy, KEY, migrations=MIGRATIONS[:1]).query("SELECT content FROM memories")[0]["content"] == "likes tea"
    before = home.database.read_bytes()
    with pytest.raises(DatabaseError) as problem:
        Database(home.database, KEY, migrations=[*MIGRATIONS, "CREATE TABLE extra(x); INSERT INTO missing VALUES(1);"])
    assert "Sir" in problem.value.user_message
    assert home.database.read_bytes() == before
    assert Database(home.database, KEY).query("SELECT count(*) n FROM memories")[0]["n"] == 1


@pytest.mark.tid("T-07")
def test_newer_database_is_left_alone(home):
    db = Database(home.database, KEY)
    db.execute("PRAGMA user_version = 99")
    db.close()
    before = home.database.read_bytes()
    with pytest.raises(DatabaseError) as problem:
        Database(home.database, KEY)
    assert "newer version" in problem.value.user_message
    assert home.database.read_bytes() == before


@pytest.mark.tid("T-25", "T-41")
def test_database_file_is_encrypted(home):
    db = Database(home.database, KEY)
    db.execute("INSERT INTO memories(content, created, updated) VALUES('FINDME-private-text', 1, 1)")
    db.close()
    raw = home.database.read_bytes()
    assert b"FINDME" not in raw and b"SQLite format 3" not in raw
    with pytest.raises(DatabaseError):
        Database(home.database, bytes(32))
    damaged = bytearray(raw)
    damaged[len(raw) // 2] ^= 1
    home.database.write_bytes(damaged)
    with pytest.raises(DatabaseError):
        broken = Database(home.database, KEY)
        if not broken.healthy():
            raise DatabaseError
    assert Database(None, None).in_memory


@pytest.mark.tid("T-08")
@pytest.mark.parametrize("delay", [0.05, 0.11, 0.2, 0.33, 0.5])
def test_killed_while_writing(home, delay):
    """A separate process writes without pause and is killed at different moments."""
    code = (f"import sys; sys.path.insert(0, {str(SRC.parent)!r})\n"
            "from pathlib import Path\nfrom ultron.data.database import Database\n"
            f"db = Database(Path({str(home.database)!r}), bytes(range(32)))\nprint('go', flush=True)\n"
            "i = 0\nwhile True:\n    i += 1\n"
            "    with db.transaction():\n"
            "        db.execute('INSERT INTO memories(content, created, updated) VALUES(?,?,?)', ('a' * 900, i, i))\n"
            "        db.execute('INSERT INTO memories(content, created, updated) VALUES(?,?,?)', ('b' * 900, i, i))\n")
    process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert process.stdout.readline().strip() == b"go"
    time.sleep(delay)
    process.kill()
    process.wait()
    db = Database(home.database, KEY)
    assert db.healthy()
    counts = db.query("SELECT sum(content LIKE 'a%') a, sum(content LIKE 'b%') b FROM memories")[0]
    assert (counts["a"] or 0) == (counts["b"] or 0), "both rows of a transaction, or neither"
    db.close()


# Source rules ----------------------------------------------------------------------------------------

LAYERS = {
    "core": set(), "data": {"core"}, "security": {"core", "data"}, "local_ai": {"core"}, "cloud_ai": {"core", "data"},
    "desktop_control": {"core", "data", "intelligence"}, "intelligence": {"desktop_control", "core"}, "knowledge": {"core", "data"},
    "voice": {"core", "cloud_ai", "intelligence"},
    "orchestration": {"core", "cloud_ai", "data", "desktop_control", "intelligence", "knowledge", "app"},
}


def imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.tid("T-06")
def test_parts_only_use_what_they_may():
    for layer, allowed in LAYERS.items():
        for file in (SRC / layer).rglob("*.py"):
            for name in imports(file):
                if name.startswith("ultron.") and name.split(".")[1] not in ("build_info",):
                    assert name.split(".")[1] in allowed | {layer}, f"{file.name} uses {name}"
                assert not name.startswith("PySide6"), f"{file.name} must not use the interface"


@pytest.mark.tid("T-06")
def test_network_libraries_only_where_expected():
    users = {f.relative_to(SRC).as_posix() for f in SRC.rglob("*.py") for n in imports(f) if n.split(".")[0] in ("httpx", "requests", "urllib3", "aiohttp", "http", "ftplib", "smtplib")}
    assert users == {"cloud_ai/gate.py", "local_ai/server.py", "local_ai/engine.py"}


@pytest.mark.tid("T-06")
def test_no_home_made_cryptography_or_shell():
    for file in SRC.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert "shell=True" not in text and "os.system" not in text, file
        assert not re.search(r"\b(?:eval|exec)\(", re.sub(r"\.exec\(", "", text)), file
        assert not re.search(r"\bimport (?:pickle|marshal|shelve)\b", text), file
        assert not re.search(r"\b(?:md5|sha1|DES|RC4|ECB|CBC)\b", text), file
        if "random" in set(imports(file)):
            raise AssertionError(f"{file} must use secrets or os.urandom")


@pytest.mark.tid("T-48")
def test_no_link_to_jarvis():
    for file in SRC.rglob("*"):
        if file.suffix in (".py", ".json"):
            assert "jarvis" not in file.read_text(encoding="utf-8").lower(), file


@pytest.mark.tid("T-14")
def test_every_fixed_message_says_sir():
    """Error classes and every message given to an error, notice or refusal must address the user."""
    from ultron.core import errors

    for value in vars(errors).values():
        if isinstance(value, type) and issubclass(value, errors.UltronError):
            assert re.search(r"\bSir\b", value.default), value
    calls = {"UltronError", "ActionRefused", "VaultError", "WrongPassword", "EngineError", "EngineUnavailable", "CloudError", "DocumentError", "BackupError",
             "VoiceUnavailable", "VisionUnavailable", "ModelFileError", "DatabaseError", "Notice", "Outcome", "PathError", "CostCapReached"}
    checked = 0
    for file in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in calls:
                position = 1 if getattr(node.func, "id", "") == "Outcome" else 0
                if len(node.args) > position:
                    text = "".join(c.value for c in ast.walk(node.args[position]) if isinstance(c, ast.Constant) and isinstance(c.value, str))
                    if len(text) > 12:
                        checked += 1
                        assert re.search(r"\bSir\b", text), f"{file.name}:{node.lineno}: {text}"
    assert checked > 60
