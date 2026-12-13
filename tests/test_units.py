"""Unit tests: identifiers, matching, config, conflicts file, logs, state."""

from __future__ import annotations

from pathlib import Path

import pytest

from zotpair import config, conflicts, logs
from zotpair.errors import ConfigError
from zotpair.identifiers import Identifiers, compare, norm_doi, norm_isbns, norm_url
from zotpair.matching import match_items
from zotpair.model import strip_citation_key
from zotpair.state import ConflictRecord, ItemMatch, Session, State


def ids(**data: object) -> Identifiers:
    return Identifiers.of(dict(data))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.1/ABC", "10.1/abc"),
        ("https://doi.org/10.1/ABC", "10.1/abc"),
        ("doi: 10.1/x", "10.1/x"),
        ("not a doi", None),
        ("", None),
    ],
)
def test_norm_doi(raw: str, expected: str | None) -> None:
    assert norm_doi(raw) == expected


def test_norm_url() -> None:
    assert norm_url("HTTPS://Example.ORG/a/?utm_source=x&b=1#frag") == "https://example.org/a?b=1"
    assert norm_url("https://github.com/org/repo?tab=readme-ov-file") == "https://github.com/org/repo"
    assert norm_url("https://other.org/r?tab=x") == "https://other.org/r?tab=x"
    assert norm_url("no scheme") is None


def test_isbn_10_to_13() -> None:
    assert norm_isbns("0-306-40615-2") == {"9780306406157"}
    assert norm_isbns("978-0-306-40615-7, 0306406152") == {"9780306406157"}


def test_identifier_order() -> None:
    preprint = ids(DOI="10.1101/1", title="T", date="2024", creators=[{"lastName": "A"}])
    published = ids(DOI="10.1038/2", title="T", date="2024", creators=[{"lastName": "A"}])
    assert compare(preprint, published) == "different"
    assert compare(ids(url="https://a.org/x"), ids(url="https://a.org/x/")) == "match"
    arxiv_url = ids(url="https://arxiv.org/abs/2101.00001v2")
    arxiv_extra = ids(extra="arXiv: 2101.00001", url="https://x.org/y")
    assert compare(arxiv_url, arxiv_extra) == "match"
    assert compare(ids(extra="PMID: 12"), ids(PMID="12")) == "match"
    same_title = ids(title="A Title!", date="2020-01-01", creators=[{"lastName": "Doe"}])
    assert (
        compare(same_title, ids(title="a title", date="2020", creators=[{"lastName": "DOE"}]))
        == "maybe"
    )
    assert compare(ids(title="A"), ids(title="B")) == "none"


def test_book_section_isbn_ignored() -> None:
    """Chapters share the ISBN of their book: it does not match them (R2-06)."""
    book = {"ISBN": "978-3-16-148410-0", "date": "2020", "creators": [{"lastName": "Smith"}]}
    splicing = ids(**book, itemType="bookSection", title="Splicing")
    decay = ids(**book, itemType="bookSection", title="Decay")
    assert compare(splicing, decay) == "none"
    assert compare(splicing, ids(**book, itemType="book", title="Handbook of RNA")) == "none"
    assert compare(splicing, ids(**book, itemType="bookSection", title="Splicing")) == "maybe"
    result = match_items({"PA": splicing, "PB": decay}, {"GB": decay}, {}, {})
    assert result.pairs == [] and result.personal_duplicates == []
    assert result.identity == [("PB", "GB")] and result.new_personal == ["PA"]


def test_matching_duplicates() -> None:
    result = match_items(
        personal={"P1": ids(DOI="10.1/a"), "P2": ids(DOI="10.1/a"), "P3": ids(DOI="10.1/c")},
        group={"G1": ids(DOI="10.1/a"), "G2": ids(DOI="10.1/A"), "G9": ids(DOI="10.1/z")},
        matched_personal={"P0": ids(DOI="10.1/z")},
        matched_group={},
    )
    assert result.pairs == [("P1", ["G1", "G2"])]
    assert result.personal_duplicates == [("P2", "G1")]
    assert result.new_personal == ["P3"]
    assert result.group_duplicates == [("P0", "G9")]


def test_strip_citation_key() -> None:
    assert strip_citation_key("a: 1\nCitation Key: x\nb: 2") == "a: 1\nb: 2"
    assert strip_citation_key("citation key: x") == ""


def test_config_defaults_and_errors(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(config.render("ABCDEFGH", "x", 5, "g"))
    cfg = config.load(path)
    assert cfg.metadata_update == "fill_empty" and cfg.item_types is None and cfg.group_id == 5
    path.write_text("personal: {collection: A}\ngroup: {id: 1}\nfolder: mirror\n")
    with pytest.raises(ConfigError, match='"folder"'):
        config.load(path)
    path.write_text("personal: {collection: A}\ngroup: {id: 1}\nmetadata_update: always\n")
    with pytest.raises(ConfigError, match="metadata_update"):
        config.load(path)
    path.write_text("personal: {collection: A}\ngroup: {id: yes}\n")
    with pytest.raises(ConfigError, match="group.id"):
        config.load(path)
    path.write_text("personal: {collection: A}\n")
    with pytest.raises(ConfigError, match="group.id"):
        config.load(path)
    path.write_text("personal: {collection: A}\ngroup: {id: 1}\nitem_types: [book, preprint]\n")
    assert config.load(path).item_types == ("book", "preprint")
    # PDF push was removed from v1: an old config that still sets it is refused.
    path.write_text("personal: {collection: A}\ngroup: {id: 1}\nattachments: {push: none}\n")
    with pytest.raises(ConfigError, match='Unknown key "attachments"'):
        config.load(path)


def test_conflicts_file_validation(tmp_path: Path) -> None:
    session = Session(
        id="S1",
        conflicts_file="c.yaml",
        conflicts=[ConflictRecord(1, "location", "location:A:B")],
    )
    path = tmp_path / "c.yaml"
    path.write_text(
        "conflicts:\n  - id: 1\n    type: location\n"
        "    options: [personal, group]\n    choice: group\n"
    )
    assert conflicts.read(path, session).by_fingerprint == {"location:A:B": "group"}
    path.write_text(
        "conflicts:\n  - id: 1\n    type: location\n"
        "    options: [personal, group]\n    choice: null\n"
    )
    assert len(conflicts.read(path, session).open_entries) == 1
    path.write_text("conflicts:\n  - id: 2\n    options: [a]\n    choice: a\n")
    with pytest.raises(ConfigError, match="not a conflict"):
        conflicts.read(path, session)
    path.write_text("conflicts: []\n")
    with pytest.raises(ConfigError, match="missing"):
        conflicts.read(path, session)
    path.write_text("conflicts: [\n")
    with pytest.raises(ConfigError, match="YAML syntax"):
        conflicts.read(path, session)


def test_logs_prune_keeps_open_session(tmp_path: Path) -> None:
    for n in range(5):
        logs.RunLog(tmp_path, f"2026-01-0{n + 1}T000000", 1).event("run_start")
    removed = logs.prune(tmp_path, keep=2, protect="2026-01-01T000000")
    assert sorted(p.stem for p in tmp_path.glob("*.jsonl")) == [
        "2026-01-01T000000",
        "2026-01-04T000000",
        "2026-01-05T000000",
    ]
    assert len(removed) == 2
    with pytest.raises(ValueError, match="unknown"):
        logs.RunLog(tmp_path, "x", 1).event("nope")


def test_state_round_trip(tmp_path: Path) -> None:
    state = State(zotero_server_id="S", items=[ItemMatch("A", ["B", "C"])])
    path = tmp_path / "state.json"
    state.save(path)
    assert (path.stat().st_mode & 0o777) == 0o600
    again = State.load(path)
    assert again.items == state.items and again.zotero_server_id == "S"
    path.write_text('{"schema": 99}')
    with pytest.raises(ConfigError, match="not valid"):
        State.load(path)


@pytest.mark.parametrize(
    "pending",
    [[], [{"personal_attachment": "A", "group_attachment": "", "filename": "a.pdf"}]],
)
def test_state_ignores_pending_uploads(tmp_path: Path, pending: list[object]) -> None:
    """A state file of the PDF push era loads; its pending uploads are dropped on the next save."""
    import json

    data = json.loads(State(items=[ItemMatch("A", ["B"])]).to_json())
    data["pending_uploads"] = pending
    path = tmp_path / "state.json"
    path.write_text(json.dumps(data))
    state = State.load(path)
    assert state.items == [ItemMatch("A", ["B"])]
    state.save(path)
    assert "pending_uploads" not in json.loads(path.read_text())


BASE = "personal: {collection: A}\ngroup: {id: 1}\n"


@pytest.mark.parametrize("line", ['tags: {prefix: ""}', 'notes: {tag_prefix: ""}'])
def test_empty_prefix_refused(tmp_path: Path, line: str) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(BASE + line + "\n")
    with pytest.raises(ConfigError, match="prefix"):
        config.load(path)


@pytest.mark.parametrize(
    "line",
    [
        'review_folders: {personal: ""}',
        'review_folders: {group: "a/b"}',
        'review_folders: {personal: "same", group: "same"}',
    ],
)
def test_bad_review_names_refused(tmp_path: Path, line: str) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(BASE + line + "\n")
    with pytest.raises(ConfigError, match="review_folders"):
        config.load(path)


def state_with(**matches: object) -> dict[str, object]:
    import json

    data = json.loads(State().to_json())
    data["matches"].update(matches)
    return data  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    ("matches", "word"),
    [
        ({"items": [{"personal": "P1", "group": ["G1"]}, {"personal": "P1", "group": ["G2"]}]}, "P1"),
        ({"items": [{"personal": "P1", "group": ["G1"]}, {"personal": "P2", "group": ["G1"]}]}, "G1"),
        ({"folders": [{"personal": "F1", "group": "H1"}, {"personal": "F1", "group": "H2"}]}, "F1"),
        ({"notes": [{"personal": "N1", "group": "M1"}, {"personal": "N2", "group": "M1"}]}, "M1"),
        ({"items": [{"personal": 5, "group": ["G1"]}]}, "5"),
    ],
)
def test_state_duplicate_keys_refused(tmp_path: Path, matches: dict[str, object], word: str) -> None:
    import json

    path = tmp_path / "state.json"
    path.write_text(json.dumps(state_with(**matches)))
    with pytest.raises(ConfigError, match=word):
        State.load(path)


def test_state_empty_group_refused(tmp_path: Path) -> None:
    import json

    path = tmp_path / "state.json"
    path.write_text(json.dumps(state_with(items=[{"personal": "P1", "group": []}])))
    with pytest.raises(ConfigError, match="P1"):
        State.load(path)


def test_home_and_pairs_mode_0700(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zotpair.paths import home, pair_dir, write_private

    monkeypatch.setenv("ZOTPAIR_HOME", str(tmp_path / "zhome"))
    write_private(pair_dir("p") / "config.yaml", "x")
    for folder in (home(), home() / "pairs", pair_dir("p")):
        assert folder.stat().st_mode & 0o777 == 0o700, folder


def test_unreadable_files_are_config_errors(tmp_path: Path) -> None:
    bad = tmp_path / "config.yaml"
    bad.write_bytes(b"\xff\xfe not utf-8")
    with pytest.raises(ConfigError, match="config.yaml"):
        config.load(bad)
    listed = tmp_path / "state.json"
    listed.write_text("[1, 2]")
    with pytest.raises(ConfigError, match="state.json"):
        State.load(listed)
    folder = tmp_path / "conflicts.yaml"
    folder.mkdir()
    session = Session(id="S", conflicts_file="conflicts.yaml")
    with pytest.raises(ConfigError, match="conflicts.yaml"):
        conflicts.read(folder, session)


def test_render_parses_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(config.render("ABCDEFGH", "x", 5, "g"))
    assert config.load(path) == config.Config(personal_collection="ABCDEFGH", group_id=5)
