"""The local key: where it is stored, what zotpair says about it, and that it never leaks."""

from __future__ import annotations

import io
import logging
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from tests.conftest import GROUP, KEY, PAIR, PERSONAL, Env, MemoryKeyring
from tests.fake_zotero import SERVER_ID, FakeZotero
from tests.test_acceptance import article
from zotpair.api import LocalApi
from zotpair.auth import KeyStore
from zotpair.commands import init_pair
from zotpair.errors import AuthorizationError, Exit
from zotpair.sync import Console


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
    assert f"run `ZOTPAIR_KEY_STORE=file zotpair sync {PAIR} --execute` there once" in env.output[-1]


def test_job_without_key_keyring_store(env: Env, memory_keyring: MemoryKeyring) -> None:
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.ZOTERO
    assert f"run `zotpair sync {PAIR} --execute` there once" in env.output[-1]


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


def test_single_token_line_is_ignored(env: Env) -> None:
    (env.home / "local_key").write_text(KEY + "\n")
    assert KeyStore(env.home, SERVER_ID).get() is None


def test_failed_delete_stops_retry(env: Env, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.store[("zotpair", SERVER_ID)] = "z" * 32  # rejected by the fake
    memory_keyring.fail.add("delete")
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "could not be removed" in env.output[-1]
    assert env.zot.authorize_answers == []


def test_refused_delete_is_reported(env: Env, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.store[("zotpair", SERVER_ID)] = "z" * 32  # rejected by the fake
    memory_keyring.refuse_delete = True
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "could not be removed from the OS keyring" in env.output[-1]
    assert env.zot.authorize_answers == []


def test_init_without_terminal_names_init(env: Env) -> None:
    (env.home / "local_key").unlink()
    console = Console(say=env.output.append, interactive=False)
    api = LocalApi(client=env.zot.client())
    with pytest.raises(AuthorizationError, match="zotpair init fresh` there once"):
        init_pair("fresh", api, console, lambda _label, _options: 0)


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
    last_run = env.state().last_run
    assert last_run is not None and last_run["result"] == "error"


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


@contextmanager
def served(zot: FakeZotero) -> Iterator[str]:
    """Serve the fake on a real localhost socket, so that httpcore runs and logs too."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: object) -> None:
            return None

        def answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            url = f"http://127.0.0.1{self.path}"
            headers = dict(self.headers.items())
            response = zot.handle(httpx.Request(self.command, url, headers=headers, content=body))
            self.send_response(response.status_code)
            for name, value in response.headers.items():
                if name.lower() != "content-length":
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

        do_GET = do_POST = do_DELETE = answer

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/api/"
    finally:
        server.shutdown()
        server.server_close()


def test_new_key_from_authorize_never_printed_or_logged(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The key that arrives in the `local/authorize` answer, then goes into each write."""
    import click

    from zotpair import cli

    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    def press_enter(*_args: object, **_kwargs: object) -> str:
        logging.getLogger("httpx").setLevel(logging.DEBUG)  # --verbose sets WARNING before
        return ""

    new_key = "n" * 32
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.authorize_answers.append((200, {"key": new_key, "remember": True}))
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="httpx")  # restored after the test
    monkeypatch.setattr(sys, "stdin", Terminal())
    monkeypatch.setattr(click, "prompt", press_enter)
    with served(env.zot) as url:
        monkeypatch.setattr(
            cli, "make_api", lambda: LocalApi(httpx.Client(base_url=url, trust_env=False))
        )
        with pytest.raises(SystemExit) as caught:
            cli.main(["sync", PAIR, "--execute", "--verbose"])
    assert caught.value.code == Exit.OK
    assert (env.home / "local_key").read_text() == f"{SERVER_ID} {new_key}\n"
    assert len(env.zot.top_items(GROUP)) == 1  # the writes used the new key
    assert {"httpx", "httpcore.http11"} <= {r.name for r in caplog.records}
    captured = capsys.readouterr()
    texts = [captured.out, captured.err, caplog.text]
    texts += [f.read_text() for f in env.pair_dir.rglob("*") if f.is_file()]
    assert all(new_key not in text for text in texts)
