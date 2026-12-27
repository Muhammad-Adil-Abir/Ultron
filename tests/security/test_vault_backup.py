import json
import shutil
import tarfile

import pytest

from tests.conftest import PASSWORD
from ultron.app import Application
from ultron.core.errors import BackupError, UltronError, VaultError, VaultLocked, WrongPassword
from ultron.data.database import Database
from ultron.security import backup as backup_module
from ultron.security.backup import _read_header, _write_encrypted, create_backup, list_backups, restore_to_folder
from ultron.security.vault import Vault, password_problem

FAST = 2


@pytest.fixture
def vault(tmp_path):
    v = Vault(tmp_path / "vault")
    v.recovery = v.create(PASSWORD, iterations=FAST)
    v.set_secret("cloud:groq", "gsk_test_secret_value_123456")
    return v


@pytest.mark.tid("T-41")
def test_right_and_wrong_password(vault):
    again = Vault(vault.folder)
    with pytest.raises(VaultLocked):
        again.secret("cloud:groq")
    with pytest.raises(WrongPassword):
        again.unlock("not the password")
    assert not again.unlocked
    again.unlock(PASSWORD)
    assert again.secret("cloud:groq") == "gsk_test_secret_value_123456"
    again.lock()
    with pytest.raises(VaultLocked):
        again.key("database")


@pytest.mark.tid("T-41")
def test_guessing_is_slowed(vault):
    again = Vault(vault.folder)
    for _ in range(5):
        with pytest.raises(WrongPassword):
            again.unlock("wrong wrong wrong")
    with pytest.raises(WrongPassword) as problem:
        again.unlock(PASSWORD)
    assert "wait" in problem.value.user_message


@pytest.mark.tid("T-41")
def test_every_altered_byte_of_the_secrets_is_noticed(vault):
    raw = vault.secrets_file.read_bytes()
    for position in range(len(raw)):
        changed = bytearray(raw)
        changed[position] ^= 0x01
        vault.secrets_file.write_bytes(changed)
        with pytest.raises(VaultError):
            Vault(vault.folder).unlock(PASSWORD)
    for shorter in (b"", raw[:10], raw[:-1]):
        vault.secrets_file.write_bytes(shorter)
        with pytest.raises(VaultError):
            Vault(vault.folder).unlock(PASSWORD)


@pytest.mark.tid("T-41")
def test_altered_header_is_refused(vault):
    header = json.loads(vault.header_file.read_text())
    changes = [
        lambda h: h["kdf"].update(memory_kib=8), lambda h: h["kdf"].update(iterations=0), lambda h: h["kdf"].update(iterations=10**9),
        lambda h: h["kdf"].update(name="md5"), lambda h: h.update(id="AAAAAAAAAAAAAAAA"), lambda h: h.update(format=999),
        lambda h: h.pop("password"), lambda h: h["password"].update(data="AAAA"), lambda h: h["kdf"].update(salt="AAAAAAAAAAAAAAAAAAAAAA=="),
    ]
    for change in changes:
        bad = json.loads(json.dumps(header))
        change(bad)
        vault.header_file.write_text(json.dumps(bad))
        with pytest.raises(VaultError):
            Vault(vault.folder).unlock(PASSWORD)
    vault.header_file.write_text("not json")
    with pytest.raises(VaultError):
        Vault(vault.folder).unlock(PASSWORD)


@pytest.mark.tid("T-41")
def test_files_swapped_between_vaults_are_refused(vault, tmp_path):
    other = Vault(tmp_path / "other")
    other.create(PASSWORD, iterations=FAST)
    other.set_secret("cloud:groq", "attacker value")
    shutil.copyfile(other.secrets_file, vault.secrets_file)
    with pytest.raises(VaultError):
        Vault(vault.folder).unlock(PASSWORD)


@pytest.mark.tid("T-41")
def test_an_older_secrets_file_is_reported(app, home):
    app.set_cloud_key("groq", "gsk_first_key_value_1234567890", True)
    old = app.vault.secrets_file.read_bytes()
    app.set_cloud_key("groq", "gsk_second_key_value_123456789", True)
    app.lock()
    app.vault.secrets_file.write_bytes(old)
    seen = []
    from ultron.core.events import Notice

    app.bus.subscribe(Notice, seen.append)
    app.unlock(PASSWORD)
    assert any("older copy of your cloud keys" in n.text for n in seen)


@pytest.mark.tid("T-41")
def test_recovery_key(vault):
    again = Vault(vault.folder)
    wrong = vault.recovery[:-1] + ("A" if vault.recovery[-1] != "A" else "B")
    with pytest.raises(VaultError):
        again.unlock_with_recovery(wrong, "a new long password")
    again.unlock_with_recovery(vault.recovery.lower().replace("-", " "), "a new long password")
    assert again.secret("cloud:groq") == "gsk_test_secret_value_123456"
    with pytest.raises(WrongPassword):
        Vault(vault.folder).unlock(PASSWORD)
    Vault(vault.folder).unlock("a new long password")


@pytest.mark.tid("T-41")
def test_passwords(vault):
    for weak in ("", "short", "password", "12345678", "aaaaaaaaaaaaaaa"):
        assert password_problem(weak), weak
    with pytest.raises(VaultError):
        vault.create("another long password")
    vault.change_password(PASSWORD, "changed long password")
    with pytest.raises(WrongPassword):
        Vault(vault.folder).unlock(PASSWORD)
    fresh = Vault(vault.folder)
    fresh.unlock("changed long password")
    assert fresh.key("database") == vault.key("database")


@pytest.mark.tid("T-25", "T-04")
def test_no_secret_or_private_text_on_disk(app, home):
    markers = ["gsk_MARKERKEY0123456789abcdef", "MARKER-memory-text", "MARKER-history-text"]
    app.set_cloud_key("groq", markers[0], True)
    app.memories.add(markers[1])
    c = app.history.start("t")
    app.history.add(c, "user", markers[2])
    app.backup()
    app.assistant.new_conversation()
    app.lock()
    for file in home.root.rglob("*"):
        if file.is_file():
            raw = file.read_bytes()
            for marker in [*markers, PASSWORD]:
                assert marker.encode() not in raw and marker.encode("utf-16-le") not in raw, f"{marker} in {file}"


# Backup ------------------------------------------------------------------------------------------------


def fill(app):
    app.set_cloud_key("groq", "gsk_backup_key_value_123456789", True)
    app.memories.add("likes green tea")
    c = app.history.start("First")
    for i in range(30):
        app.history.add(c, "user" if i % 2 == 0 else "assistant", f"line {i} স্যার")
    app.settings.update(lambda s: setattr(s, "address", "Boss"))


def content(app):
    tables = ("conversations", "messages", "memories", "grants", "aliases", "documents")
    return {t: app.db.query(f"SELECT * FROM {t} ORDER BY 1") for t in tables} | {"key": app.vault.secret("cloud:groq")}


@pytest.mark.tid("T-42")
@pytest.mark.parametrize("way", ["password", "recovery"])
def test_backup_erase_restore(make_app, home, way):
    app = make_app(unlock=False)
    recovery = app.create_vault(PASSWORD)
    fill(app)
    before = content(app)
    info = app.backup()
    app.memories.delete_all()
    app.history.delete_all()
    app.settings.update(lambda s: setattr(s, "address", "Sir"))
    aside = app.restore(info.path, **({"password": PASSWORD} if way == "password" else {"recovery": recovery}))
    assert (aside / "data" / "ultron.db").is_file(), "the replaced data must be kept"
    app.close()
    again = Application(home, system=app.system)
    try:
        again.unlock(PASSWORD)
        assert content(again) == before
        assert again.settings.current.address == "Boss"
        assert again.audit.verify()
    finally:
        again.close()


@pytest.mark.tid("T-42")
def test_restore_on_another_pc(app, tmp_path, desktop):
    from ultron.core.paths import AppPaths

    fill(app)
    before = content(app)
    info = app.backup(tmp_path / "elsewhere")
    other = Application(AppPaths(tmp_path / "new pc").prepare(), system=desktop)
    try:
        other.restore(info.path, password=PASSWORD)
        other.unlock(PASSWORD)
        assert content(other) == before
    finally:
        other.close()


@pytest.mark.tid("T-41", "T-42")
def test_changed_backups_are_refused(app, home, tmp_path):
    fill(app)
    path = app.backup().path
    raw = path.read_bytes()
    before = home.database.read_bytes()
    with pytest.raises(WrongPassword):
        app.restore(path, password="not the password")
    bad = tmp_path / "bad.ubk"
    for position in [*range(0, 900, 37), *range(900, len(raw), max(1, len(raw) // 40)), len(raw) - 1]:
        changed = bytearray(raw)
        changed[position] ^= 0x01
        bad.write_bytes(changed)
        with pytest.raises(UltronError):
            restore_to_folder(bad, tmp_path / "out", password=PASSWORD)
        assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())
    for cut in (0, 3, 50, len(raw) // 2, len(raw) - 1):
        bad.write_bytes(raw[:cut])
        with pytest.raises(UltronError):
            restore_to_folder(bad, tmp_path / "out", password=PASSWORD)
    bad.write_bytes(raw + b"extra")
    with pytest.raises(UltronError):
        restore_to_folder(bad, tmp_path / "out", password=PASSWORD)
    assert home.database.read_bytes() == before and app.vault.unlocked


@pytest.mark.tid("T-41")
def test_backup_cannot_write_outside_its_folder(app, tmp_path):
    import io

    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        entry = tarfile.TarInfo("../../escaped.txt")
        entry.size = 4
        tar.addfile(entry, io.BytesIO(b"evil"))
    crafted = tmp_path / "x" / "crafted.ubk"
    crafted.parent.mkdir()
    _write_encrypted(crafted, packed.getvalue(), app.vault, 1.0)
    with pytest.raises(BackupError):
        restore_to_folder(crafted, tmp_path / "x" / "a" / "b", password=PASSWORD)
    assert not list(tmp_path.rglob("escaped.txt"))


def test_only_seven_backups_are_kept_and_each_has_its_own_key(app, home, monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr("ultron.security.backup.time.time", lambda: now[0])
    salts = set()
    for _ in range(9):
        now[0] += 60
        path = create_backup(home, app.vault, app.db).path
        with path.open("rb") as handle:
            salts.add(_read_header(handle)[0]["salt"])
    assert len(list_backups(home.backups)) == 7 and len(salts) == 9


@pytest.mark.tid("T-43")
def test_drive_disappears_during_backup_and_restore(app, home, monkeypatch, tmp_path):
    fill(app)
    good = app.backup()
    before = home.database.read_bytes()

    def broken(*_a, **_k):
        raise OSError("device not ready")

    monkeypatch.setattr("ultron.security.backup._write_encrypted", broken)
    with pytest.raises(BackupError):
        app.backup()
    assert [b.path for b in list_backups(home.backups)] == [good.path] and not list(home.backups.glob("*.partial"))
    assert not any(home.temp.iterdir())
    monkeypatch.undo()
    calls = []
    real = backup_module.copy_file

    def sometimes(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("drive removed")
        real(src, dst)

    monkeypatch.setattr("ultron.security.backup.copy_file", sometimes)
    with pytest.raises(BackupError) as problem:
        app.restore(good.path, password=PASSWORD)
    assert "put everything back" in problem.value.user_message
    monkeypatch.undo()
    assert home.database.read_bytes() == before
    app.unlock(PASSWORD)
    assert app.memories.all()[0]["content"] == "likes green tea"


@pytest.mark.tid("T-43")
def test_database_works_after_cut_off_write(home):
    """A half-written journal next to the database, as left by a pulled drive."""
    key = bytes(32)
    db = Database(home.database, key)
    db.execute("INSERT INTO memories(content, created, updated) VALUES('safe', 1, 1)")
    db.close()
    for name in ("-wal", "-journal"):
        home.database.with_name(home.database.name + name).write_bytes(b"\x00\x01garbage" * 100)
    again = Database(home.database, key)
    assert again.query("SELECT content FROM memories")[0]["content"] == "safe" and again.healthy()
    again.close()
