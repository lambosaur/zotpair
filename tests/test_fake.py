"""Tests of the fake local API itself: the behaviours that zotpair tests rely on."""

from __future__ import annotations

from typing import Any

from tests.conftest import GROUP, KEY, PERSONAL
from tests.fake_zotero import SERVER_ID, FakeZotero

WRITE = {"Zotero-API-Key": KEY, "Zotero-Server-ID": SERVER_ID}


def fake() -> FakeZotero:
    zot = FakeZotero()
    zot.api_keys.add(KEY)
    return zot


def test_partial_batch_applies_others() -> None:
    zot = fake()

    def reject(prefix: str, index: int, obj: dict[str, Any]) -> int | None:
        return 409 if index == 1 else None

    zot.reject = reject
    objects = [{"itemType": "journalArticle", "title": t} for t in ("a", "b", "c")]
    answer = zot.client().post(f"{GROUP}/items", json=objects, headers=WRITE).json()
    assert sorted(answer["successful"]) == ["0", "2"]
    assert answer["failed"]["1"]["code"] == 409
    titles = sorted(d["title"] for d in zot.top_items(GROUP).values())
    assert titles == ["a", "c"]


def test_partial_batch_version_conflict_applies_others() -> None:
    zot = fake()
    a = zot.add_item(GROUP, [], title="a")
    b = zot.add_item(GROUP, [], title="b")
    version_a = zot.lib(GROUP).items[a]["version"]
    zot.edit(GROUP, b, title="b2")
    objects = [
        {"key": a, "version": version_a, "title": "a-new"},
        {"key": b, "version": 1, "title": "b-new"},
    ]
    answer = zot.client().post(f"{GROUP}/items", json=objects, headers=WRITE).json()
    assert list(answer["successful"]) == ["0"]
    assert answer["failed"]["1"]["code"] == 412
    assert zot.lib(GROUP).items[a]["title"] == "a-new"
    assert zot.lib(GROUP).items[b]["title"] == "b2"


def test_relative_upload_url() -> None:
    zot = fake()
    zot.relative_upload_url = True
    item = zot.add_item(GROUP, [], itemType="attachment", linkMode="imported_file")
    form = {"md5": "0" * 32, "filename": "a.pdf", "filesize": "1", "mtime": "1"}
    answer = zot.client().post(
        f"{GROUP}/items/{item}/file", data=form, headers={**WRITE, "If-None-Match": "*"}
    )
    assert answer.json()["url"].startswith("/api/local/uploads/")


def test_upload_status() -> None:
    zot = fake()
    zot.upload_status = 403
    response = zot.client().post("local/uploads/UP000001", content=b"x")
    assert response.status_code == 403


def test_children_endpoint() -> None:
    zot = fake()
    parent = zot.add_item(PERSONAL, [], title="p")
    note = zot.add_note(PERSONAL, parent, "<p>n</p>")
    gone = zot.add_note(PERSONAL, parent, "<p>gone</p>")
    zot.trash(PERSONAL, gone)
    client = zot.client()
    live = client.get(f"{PERSONAL}/items/{parent}/children").json()
    assert [o["key"] for o in live] == [note]
    every = client.get(f"{PERSONAL}/items/{parent}/children?includeTrashed=1").json()
    assert sorted(o["key"] for o in every) == sorted([note, gone])


def test_item_types_endpoint() -> None:
    types = fake().client().get("itemTypes").json()
    names = {t["itemType"] for t in types}
    assert {"journalArticle", "book", "note", "attachment"} <= names
    assert all("localized" in t for t in types)


def test_local_api_disabled() -> None:
    zot = fake()
    zot.local_api_enabled = False
    response = zot.client().get("")
    assert response.status_code == 403
