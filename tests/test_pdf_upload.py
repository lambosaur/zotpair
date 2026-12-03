"""PDF push: the upload flow, its safety rule (no upload when annotations remain) and retries."""

from __future__ import annotations

import tempfile
from pathlib import Path

import httpx
import pikepdf
import pytest

from tests.conftest import GROUP, PERSONAL, Env, make_pdf
from tests.test_acceptance import article, first_sync
from tests.test_api import api_with
from zotpair import pdf
from zotpair.api import Library
from zotpair.errors import ApiError
from zotpair.state import State


@pytest.fixture
def push(env: Env) -> Env:
    env.configure("push: none", "push: stripped_pdf_on_create")
    return env


def item_with_pdf(env: Env, path: Path, filename: str | None = None) -> str:
    p = env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    if filename is None:
        env.zot.add_pdf(PERSONAL, p, path)
    else:
        key = env.zot.add_item(
            PERSONAL,
            itemType="attachment",
            parentItem=p,
            linkMode="imported_file",
            title="PDF",
            contentType="application/pdf",
            filename=filename,
        )
        env.zot.files[(PERSONAL, key)] = path
    return p


def group_attachments(env: Env, p: str) -> list[dict[str, object]]:
    return env.zot.children(GROUP, env.group_item(p), "attachment")


def test_relative_upload_url(push: Env, tmp_path: Path) -> None:
    push.zot.relative_upload_url = True
    p = item_with_pdf(push, make_pdf(tmp_path / "a.pdf"))
    first_sync(push)
    (attachment,) = group_attachments(push, p)
    assert (GROUP, attachment["key"]) in push.zot.uploaded


def test_double_slash_url_refused(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"url": "//evil.example/x", "uploadKey": "U"})

    with pytest.raises(ApiError, match="not on localhost"):
        api_with(handler).upload_file(Library.group(1), "KEY", make_pdf(tmp_path / "a.pdf"), "a.pdf")


def test_failed_check_no_upload(push: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf, "count_annotations", lambda _path: 1)
    p = item_with_pdf(push, make_pdf(tmp_path / "a.pdf"))
    first_sync(push)
    assert group_attachments(push, p) == []
    assert any("not uploaded" in line for line in push.output)


def test_strip_error_no_upload(push: Env, tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    p = item_with_pdf(push, broken)
    first_sync(push)
    assert group_attachments(push, p) == []
    assert any("annotation removal failed" in line for line in push.output)


def test_missing_local_file_warns(push: Env, tmp_path: Path) -> None:
    p = item_with_pdf(push, tmp_path / "gone.pdf")
    first_sync(push)
    assert group_attachments(push, p) == []
    assert any("has no local file" in line for line in push.output)


def test_api_error_on_file_url_is_not_missing_file() -> None:
    assert api_with(lambda _r: httpx.Response(404)).file_path(Library.personal(), "K") is None
    with pytest.raises(ApiError, match="HTTP 500"):
        api_with(lambda _r: httpx.Response(500)).file_path(Library.personal(), "K")


def test_upload_403_pending_and_retried(push: Env, tmp_path: Path) -> None:
    push.zot.upload_status = 403
    p = item_with_pdf(push, make_pdf(tmp_path / "a.pdf"))
    first_sync(push)
    assert any("will retry" in line for line in push.output)
    assert len(push.state().pending_uploads) == 1
    assert push.state().last_run["result"] == "warnings"  # type: ignore[index]
    (attachment,) = group_attachments(push, p)
    assert (GROUP, attachment["key"]) not in push.zot.uploaded
    push.zot.upload_status = 201
    first_sync(push)
    assert (GROUP, attachment["key"]) in push.zot.uploaded
    assert push.state().pending_uploads == []


def test_several_pdfs_one_item(push: Env, tmp_path: Path) -> None:
    p = item_with_pdf(push, make_pdf(tmp_path / "a.pdf"))
    push.zot.add_pdf(PERSONAL, p, make_pdf(tmp_path / "b.pdf"))
    first_sync(push)
    attachments = group_attachments(push, p)
    assert len(attachments) == 2
    assert all((GROUP, a["key"]) in push.zot.uploaded for a in attachments)


def test_acroform_removed_with_widgets(tmp_path: Path) -> None:
    source = make_pdf(tmp_path / "form.pdf", ("/Widget",))
    with pikepdf.open(source, allow_overwriting_input=True) as document:
        document.Root["/AcroForm"] = pikepdf.Dictionary(Fields=pikepdf.Array())
        document.save(source)
    target = tmp_path / "out.pdf"
    assert pdf.strip_annotations(source, target) == 1
    with pikepdf.open(target) as document:
        assert "/AcroForm" not in document.Root


def test_count_annotations_counts_non_links(tmp_path: Path) -> None:
    assert pdf.count_annotations(make_pdf(tmp_path / "a.pdf", ("/Link", "/Highlight", "/Text"))) == 2


def test_unicode_filename_round_trip(push: Env, tmp_path: Path) -> None:
    name = "Ünïcödé 論文 (v2).pdf"
    p = item_with_pdf(push, make_pdf(tmp_path / name))
    first_sync(push)
    (attachment,) = group_attachments(push, p)
    assert attachment["filename"] == name
    assert (GROUP, attachment["key"]) in push.zot.uploaded


def test_filename_with_path_stays_in_temp(
    push: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deep = tmp_path / "tmp" / "deep"
    deep.mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(deep))
    p = item_with_pdf(push, make_pdf(tmp_path / "a.pdf"), filename="../../evil.pdf")
    first_sync(push)
    assert not (tmp_path / "tmp" / "evil.pdf").exists()
    assert not (deep / "evil.pdf").exists()
    (attachment,) = group_attachments(push, p)
    assert attachment["filename"] == "evil.pdf"


def test_pending_uploads_default_empty() -> None:
    assert State().pending_uploads == []
