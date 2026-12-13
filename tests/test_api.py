"""Error mapping of the local API client."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.conftest import PERSONAL, Env
from zotpair.api import BASE_URL, Library, LocalApi
from zotpair.errors import ApiError, Exit, ZoteroUnavailable

Handler = Callable[[httpx.Request], httpx.Response]


def api_with(handler: Handler) -> LocalApi:
    api = LocalApi(httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler)))
    api.key, api.server_id = "k" * 32, "SERVER000001"
    return api


def answer(status: int, **body: object) -> Handler:
    return lambda _request: httpx.Response(status, json=body or None)


def test_412_on_request() -> None:
    with pytest.raises(ApiError, match="changed in Zotero"):
        api_with(answer(412)).post_objects(Library.personal(), "items", [{"key": "A"}])


def test_other_write_status_is_api_error() -> None:
    with pytest.raises(ApiError, match="HTTP 500"):
        api_with(answer(500)).post_objects(Library.personal(), "items", [{"key": "A"}])


def test_failed_code_other_than_412() -> None:
    handler = answer(200, successful={}, failed={"0": {"code": 400, "message": "bad"}})
    result = api_with(handler).post_objects(Library.personal(), "items", [{"key": "A"}])
    assert result.failed == {0: {"code": 400, "message": "bad"}}


def test_ping_without_server_id() -> None:
    api = api_with(lambda _request: httpx.Response(200, text="Nothing to see here."))
    with pytest.raises(ZoteroUnavailable, match="Zotero 10"):
        api.ping()


def test_read_500_is_api_error() -> None:
    with pytest.raises(ApiError, match="HTTP 500"):
        api_with(answer(500)).get_json(f"{PERSONAL}/collections")


def lost(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadError("Connection lost", request=request)


def slow(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("Read timed out", request=request)


@pytest.mark.parametrize("handler", [lost, slow])
def test_read_lost_after_connect_says_stopped_answering(handler: Handler) -> None:
    # A read changes nothing: a lost answer to a GET is not a lost write, and Zotero is running.
    with pytest.raises(ZoteroUnavailable, match="stopped answering"):
        api_with(handler).get_json(f"{PERSONAL}/collections")


def test_missing_group_exits_5(env: Env) -> None:
    env.configure("id: 111", "id: 999")
    assert env.sync(execute=False) == Exit.MISSING
    assert "group.id" in env.output[-1]


def test_client_ignores_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:9")
    assert LocalApi().client.trust_env is False


def test_unknown_index_is_api_error() -> None:
    handler = answer(200, successful={"0": {"key": "AAAAAAAA", "version": 2}})
    with pytest.raises(ApiError, match="no result for"):
        api_with(handler).post_objects(Library.personal(), "items", [{"a": 1}, {"b": 2}])


def test_create_carries_a_write_token() -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Zotero-Write-Token"))
        return httpx.Response(200, json={"successful": {"0": {"key": "A"}}})

    api = api_with(handler)
    api.post_objects(Library.personal(), "items", [{"title": "x"}], create=True)
    api.post_objects(Library.personal(), "items", [{"key": "A", "version": 1}])
    assert seen[0] is not None and len(seen[0]) == 32 and seen[1] is None


def test_unchanged_not_counted_as_written(tmp_path: Path) -> None:
    from tests.test_guard import LIBS, guard, trees
    from zotpair.api import WriteResult
    from zotpair.apply import Applier
    from zotpair.logs import RunLog
    from zotpair.plan import Plan
    from zotpair.state import State

    class Stub(LocalApi):
        def post_objects(
            self, lib: Library, kind: str, objects: list[dict[str, Any]], create: bool = False
        ) -> WriteResult:
            return WriteResult(successful={0: {"key": "AAAAAAAA"}}, unchanged={1: "BBBBBBBB"})

    applier = Applier(
        Stub(),
        LIBS,
        trees(),
        Plan(items=[], folders=[], notes=[]),
        State(),
        guard(),
        RunLog(tmp_path, "t", 1),
        save=lambda: None,
    )
    applier._post("personal", "items", [{"key": "AAAAAAAA"}, {"key": "BBBBBBBB"}], create=False)
    assert applier.written == 1
    failed = WriteResult(
        successful={0: {"key": "A"}}, unchanged={1: "B"}, failed={2: {"code": 400, "message": "bad"}}
    )
    objects = [{"key": "A"}, {"key": "B"}, {"key": "C"}]
    with pytest.raises(ApiError, match="Zotero wrote 1 of 3 objects"):
        applier._raise_failed("personal", "items", objects, failed)
