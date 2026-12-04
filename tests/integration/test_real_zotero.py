"""Checks against a real Zotero 10: the open points of docs/zotero-local-api.md.

They run only with `pixi run pytest -m integration` and the variables of
tests/integration/README.md. They write only in the test group, and move what they create
to the trash (items) or delete it (collections).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import make_pdf
from zotpair.api import Library, LocalApi
from zotpair.auth import KeyStore
from zotpair.paths import DEFAULT_HOME

pytestmark = pytest.mark.integration


@dataclass
class Real:
    """The real local API, the test group, and what the test created there."""

    api: LocalApi
    group: Library
    items: list[str] = field(default_factory=list)
    collections: list[str] = field(default_factory=list)

    def create(self, kind: str, obj: dict[str, Any]) -> str:
        result = self.api.post_objects(self.group, kind, [obj])
        assert not result.failed, result.failed
        key = str(result.successful[0]["key"])
        (self.items if kind == "items" else self.collections).append(key)
        return key

    def get(self, key: str) -> dict[str, Any]:
        found: dict[str, Any] = self.api.get_json(f"{self.group.prefix}/items/{key}")
        data: dict[str, Any] = found["data"]
        return data


@pytest.fixture
def real() -> Iterator[Real]:
    group_id = os.environ.get("ZOTPAIR_IT_GROUP")
    if not group_id:
        pytest.skip("set ZOTPAIR_IT_GROUP (see tests/integration/README.md)")
    api = LocalApi()
    server_id = api.ping()
    home = Path(os.environ.get("ZOTPAIR_HOME") or DEFAULT_HOME).expanduser()
    key = os.environ.get("ZOTPAIR_IT_KEY") or KeyStore(home, server_id).get()
    if not key:
        pytest.skip("no stored key: run `zotpair init` once and click Always Allow")
    api.key = key
    session = Real(api, Library.group(int(group_id)))
    yield session
    for item in session.items:
        data = session.get(item)
        session.api.post_objects(
            session.group, "items", [{"key": item, "version": data["version"], "deleted": 1}]
        )
    for collection in reversed(session.collections):
        listed = {c["key"]: c for c in session.api.collections(session.group)}
        if collection in listed:
            session.api.delete_collection(session.group, collection, listed[collection]["version"])


def article(title: str) -> dict[str, Any]:
    return {"itemType": "journalArticle", "title": title, "volume": "7", "tags": []}


def test_partial_post_patches(real: Real) -> None:
    key = real.create("items", article("zotpair it: partial update"))
    version = real.get(key)["version"]
    real.api.post_objects(real.group, "items", [{"key": key, "version": version, "pages": "1-2"}])
    data = real.get(key)
    assert (data["title"], data["volume"], data["pages"]) == (
        "zotpair it: partial update",
        "7",
        "1-2",
    )


def test_failed_412_in_batch(real: Real) -> None:
    first = real.create("items", article("zotpair it: 412 a"))
    second = real.create("items", article("zotpair it: 412 b"))
    current = real.get(first)["version"]
    result = real.api.post_objects(
        real.group,
        "items",
        [
            {"key": first, "version": current, "pages": "1"},
            {"key": second, "version": 1, "pages": "2"},
        ],
    )
    assert 0 in result.successful
    assert result.failed[1]["code"] == 412


def test_deleted_0_restores(real: Real) -> None:
    key = real.create("items", article("zotpair it: restore"))
    version = real.get(key)["version"]
    real.api.post_objects(real.group, "items", [{"key": key, "version": version, "deleted": 1}])
    assert real.get(key).get("deleted")
    version = real.get(key)["version"]
    real.api.post_objects(real.group, "items", [{"key": key, "version": version, "deleted": 0}])
    assert not real.get(key).get("deleted")


def test_upload_url_form(real: Real, tmp_path: Path) -> None:
    parent = real.create("items", article("zotpair it: upload"))
    attachment = real.create(
        "items",
        {
            "itemType": "attachment",
            "parentItem": parent,
            "linkMode": "imported_file",
            "title": "PDF",
            "contentType": "application/pdf",
            "filename": "zotpair-it.pdf",
            "tags": [],
        },
    )
    real.api.upload_file(
        real.group, attachment, make_pdf(tmp_path / "zotpair-it.pdf"), "zotpair-it.pdf"
    )


def test_collection_delete_cascade(real: Real) -> None:
    parent = real.create("collections", {"name": "zotpair it: parent"})
    child = real.create("collections", {"name": "zotpair it: child", "parentCollection": parent})
    version = {c["key"]: c["version"] for c in real.api.collections(real.group)}[parent]
    assert real.api.delete_collection(real.group, parent, version)
    keys = {c["key"] for c in real.api.collections(real.group) if not c["data"].get("deleted")}
    assert parent not in keys and child not in keys


def test_empty_citation_key_filled_by_zotero(real: Real) -> None:
    """zotpair never copies a citation key; Zotero 10 gives the new item a key of its own."""
    key = real.create("items", {**article("zotpair it: citation key"), "citationKey": ""})
    assert real.get(key).get("citationKey")


def test_item_key_lookup_finds_trashed_items(real: Real) -> None:
    """`items?itemKey=` skips trashed items; zotpair reads those one by one."""
    key = real.create("items", article("zotpair it: trashed lookup"))
    version = real.get(key)["version"]
    real.api.post_objects(real.group, "items", [{"key": key, "version": version, "deleted": 1}])
    (found,) = [o for o in real.api.items_by_key(real.group, [key]) if o["key"] == key]
    assert found["data"].get("deleted")


def test_dry_run_reads_real_trees(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zotpair import config
    from zotpair.errors import Exit
    from zotpair.paths import write_private
    from zotpair.sync import Console, run_sync

    group_id = os.environ.get("ZOTPAIR_IT_GROUP")
    collection = os.environ.get("ZOTPAIR_IT_COLLECTION")
    if not group_id or not collection:
        pytest.skip("set ZOTPAIR_IT_GROUP and ZOTPAIR_IT_COLLECTION")
    monkeypatch.setenv("ZOTPAIR_HOME", str(tmp_path))
    text = config.render(collection, "test collection", int(group_id), "test group")
    write_private(tmp_path / "pairs" / "it" / "config.yaml", text)
    lines: list[str] = []
    assert run_sync("it", False, LocalApi(), Console(say=lines.append)) in (Exit.OK, Exit.CONFLICTS)


def test_full_object_update_accepted(real: Real) -> None:
    """zotpair sends the whole item as read (without dateModified), with its changes."""
    key = real.create("items", article("zotpair it: full update"))
    data = real.get(key)
    full = {k: v for k, v in data.items() if k != "dateModified"}
    result = real.api.post_objects(
        real.group, "items", [{**full, "key": key, "version": data["version"], "pages": "3"}]
    )
    assert not result.failed, result.failed
    after = real.get(key)
    assert (after["title"], after["volume"], after["pages"]) == ("zotpair it: full update", "7", "3")


def test_collection_update_name_and_parent(real: Real) -> None:
    """zotpair updates a collection with its name and parent only."""
    key = real.create("collections", {"name": "zotpair it: folder"})
    version = {c["key"]: c["version"] for c in real.api.collections(real.group)}[key]
    result = real.api.post_objects(
        real.group,
        "collections",
        [{"key": key, "version": version, "name": "zotpair it: renamed", "parentCollection": False}],
    )
    assert not result.failed, result.failed
    names = {c["key"]: c["data"]["name"] for c in real.api.collections(real.group)}
    assert names[key] == "zotpair it: renamed"
