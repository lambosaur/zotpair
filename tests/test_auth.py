"""The local key: where it is stored, what zotpair says about it, and that it never leaks."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, KEY, PAIR, PERSONAL, Env, MemoryKeyring
from tests.fake_zotero import SERVER_ID
from tests.test_acceptance import article
from zotpair.api import LocalApi
from zotpair.auth import KeyStore
from zotpair.errors import Exit


def test_locked_keyring_message(env: Env, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.fail.add("get")
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.ZOTERO
    assert "keyring cannot be read" in env.output[-1]
    assert "No local key is stored" not in env.output[-1]


def test_file_store_by_env(
    env: Env, memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ZOTPAIR_KEY_STORE", "file")
    (env.home / "local_key").unlink()
    env.zot.api_keys.clear()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.authorize_answers.append((200, {"key": "a" * 32, "remember": True}))
    assert env.sync(interactive=True) == Exit.OK, env.output
    assert memory_keyring.store == {}
    assert (env.home / "local_key").read_text() == f"{SERVER_ID} {'a' * 32}\n"
    assert any("ZOTPAIR_KEY_STORE=file" in line for line in env.output)


@pytest.mark.parametrize("revoked", [False, True])
def test_job_without_key_names_the_file_store(
    env: Env, memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch, revoked: bool
) -> None:
    """A job that keeps the key in the file must not send the user to a run that uses the keyring."""
    monkeypatch.setenv("ZOTPAIR_KEY_STORE", "file")
    if revoked:
        env.zot.api_keys.clear()  # the stored key is rejected, then deleted
    else:
        (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.ZOTERO
    assert f"Run `ZOTPAIR_KEY_STORE=file zotpair sync {PAIR} --execute` once" in env.output[-1]


def test_job_without_key_keyring_store(env: Env, memory_keyring: MemoryKeyring) -> None:
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.ZOTERO
    assert f"Run `zotpair sync {PAIR} --execute` once in a terminal" in env.output[-1]


def test_old_fallback_file_with_working_keyring_not_reported_as_no_backend(
    env: Env, memory_keyring: MemoryKeyring
) -> None:
    memory_keyring.store[("zotpair", SERVER_ID)] = KEY
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.OK, env.output
    assert not any("local_key" in line or "No keyring" in line for line in env.output)


def test_two_databases_in_fallback_file(env: Env) -> None:
    (env.home / "local_key").write_text(f"OTHERDB00001 {'o' * 32}\n{SERVER_ID} {KEY}\n")
    assert KeyStore(env.home, SERVER_ID).get() == KEY
    assert KeyStore(env.home, "OTHERDB00001").get() == "o" * 32
    store = KeyStore(env.home, "THIRDDB00001")
    store.set("t" * 32)
    assert KeyStore(env.home, "OTHERDB00001").get() == "o" * 32
    assert KeyStore(env.home, "THIRDDB00001").get() == "t" * 32


def test_single_token_file_migrates(env: Env) -> None:
    (env.home / "local_key").write_text(KEY + "\n")
    assert KeyStore(env.home, SERVER_ID).get() == KEY


def test_failed_delete_stops_retry(env: Env, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.store[("zotpair", SERVER_ID)] = "z" * 32  # rejected by the fake
    memory_keyring.fail.add("delete")
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "could not be removed" in env.output[-1]
    assert env.zot.authorize_answers == []


def test_keyring_round_trip(memory_keyring: MemoryKeyring, tmp_path: object) -> None:
    store = KeyStore(tmp_path, SERVER_ID)  # type: ignore[arg-type]
    assert store.get() is None
    assert store.set("r" * 32) is None
    assert store.get() == "r" * 32
    store.delete()
    assert store.get() is None
    store.delete()  # deleting a missing key is not an error


def test_authorize_429_and_200_without_key(env: Env) -> None:
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.authorize_answers.append((429, {}))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "Too many authorization requests" in env.output[-1]
    env.zot.authorize_answers.append((200, {"remember": True}))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "gave no key" in env.output[-1]


def test_second_401_exits_4(env: Env) -> None:
    class NoAdd(set[str]):
        def add(self, element: str) -> None:
            return None

    env.zot.api_keys = NoAdd()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.authorize_answers.append((200, {"key": "b" * 32, "remember": True}))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "rejected" in env.output[-1]
    assert "Run the sync again in a terminal" in env.output[-1]  # the action, spec 9.1
    assert env.zot.top_items(GROUP) == {}


def test_key_never_printed_or_logged(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    from zotpair import cli

    monkeypatch.setattr(cli, "make_api", lambda: LocalApi(client=env.zot.client()))
    env.zot.add_item(
        PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", tags=[{"tag": "shared:x"}])
    )
    caplog.set_level("DEBUG")
    with pytest.raises(SystemExit):
        cli.main(["sync", PAIR, "--execute", "--verbose"])
    zot = env.zot
    p = next(iter(zot.top_items(PERSONAL)))
    zot.edit(PERSONAL, p, volume="1")
    zot.edit(GROUP, env.group_item(p), volume="2")
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    with pytest.raises(SystemExit):
        cli.main(["sync", PAIR, "--execute", "--verbose"])
    captured = capsys.readouterr()
    texts = [captured.out, captured.err, caplog.text]
    texts += [
        f.read_text() for f in env.pair_dir.rglob("*") if f.is_file() and f.name != "config.yaml"
    ]
    assert any("conflicts_" in str(f) for f in env.pair_dir.iterdir())
    assert all(KEY not in text for text in texts)


def test_status_with_locked_keyring(env: Env, memory_keyring: MemoryKeyring) -> None:
    from zotpair.commands import status
    from zotpair.sync import Console

    memory_keyring.store[("zotpair", SERVER_ID)] = KEY
    (env.home / "local_key").unlink()
    assert env.sync() == Exit.OK, env.output
    memory_keyring.fail.add("get")
    lines: list[str] = []
    assert status(PAIR, Console(say=lines.append)) == Exit.OK
    assert any(line.startswith("Key:") and "cannot be read" in line for line in lines)
