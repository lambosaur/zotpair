"""Error mapping of the local API client."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from tests.conftest import PERSONAL, Env
from zotpair.api import BASE_URL, Library, LocalApi
from zotpair.errors import ApiError, Exit, PreconditionFailed, ZoteroUnavailable

Handler = Callable[[httpx.Request], httpx.Response]


def api_with(handler: Handler) -> LocalApi:
    api = LocalApi(httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler)))
    api.key, api.server_id = "k" * 32, "SERVER000001"
    return api


def answer(status: int, **body: object) -> Handler:
    return lambda _request: httpx.Response(status, json=body or None)


def test_412_on_request() -> None:
    with pytest.raises(PreconditionFailed):
        api_with(answer(412)).post_objects(Library.personal(), "items", [{"key": "A"}])


def test_other_write_status_is_api_error() -> None:
    with pytest.raises(ApiError, match="HTTP 500"):
        api_with(answer(500)).post_objects(Library.personal(), "items", [{"key": "A"}])


def test_failed_code_other_than_412() -> None:
    handler = answer(200, successful={}, failed={"0": {"code": 400, "message": "bad"}})
    with pytest.raises(ApiError, match="code 400"):
        api_with(handler).post_objects(Library.personal(), "items", [{"key": "A"}])


def test_ping_without_server_id() -> None:
    api = api_with(lambda _request: httpx.Response(200, text="Nothing to see here."))
    with pytest.raises(ZoteroUnavailable, match="Zotero 10"):
        api.ping()


def test_read_500_is_api_error() -> None:
    with pytest.raises(ApiError, match="HTTP 500"):
        api_with(answer(500)).get_json(f"{PERSONAL}/collections")


def test_missing_group_exits_5(env: Env) -> None:
    env.configure("id: 111", "id: 999")
    assert env.sync(execute=False) == Exit.MISSING
    assert "group.id" in env.output[-1]


def test_client_ignores_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:9")
    assert LocalApi().client.trust_env is False
