"""Shared fixtures: a fake Zotero, a zotpair home folder, a pair, and small PDFs."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import keyring
import keyring.backend
import keyring.errors
import pikepdf
import pytest
from keyring.backends import fail

from tests.fake_zotero import GROUP_ID, FakeZotero
from zotpair import config
from zotpair.api import LocalApi
from zotpair.errors import Exit, ZotpairError
from zotpair.paths import write_private
from zotpair.state import State
from zotpair.sync import Console, run_sync

PERSONAL = "users/0"
GROUP = f"groups/{GROUP_ID}"
KEY = "k" * 32
PAIR = "test"


def make_pdf(path: Path, annotations: tuple[str, ...] = ("/Link", "/Highlight")) -> Path:
    """Write a one-page PDF with annotations of the given subtypes (a widget without a form)."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    annots = pikepdf.Array(
        [
            pdf.make_indirect(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot,
                    Subtype=pikepdf.Name(subtype),
                    Rect=[0, 0, 10, 10],
                )
            )
            for subtype in annotations
        ]
    )
    pdf.pages[0].obj["/Annots"] = annots
    pdf.save(path)
    return path


@dataclass
class Env:
    """A fake Zotero with a personal tree, an empty group, and a configured pair."""

    zot: FakeZotero
    home: Path
    root: str  # personal tree root (PANORAMA)
    folders: dict[str, str]  # personal subfolder name -> key
    outside: str  # a personal collection outside the tree
    output: list[str] = field(default_factory=list)
    answers: int = 0

    @property
    def pair_dir(self) -> Path:
        return self.home / "pairs" / PAIR

    def configure(self, old: str, new: str) -> None:
        """Change one line of the config of the pair."""
        path = self.pair_dir / "config.yaml"
        text = path.read_text()
        assert old in text
        path.write_text(text.replace(old, new))

    def state(self) -> State:
        return State.load(self.pair_dir / "state.json")

    def sync(self, execute: bool = True, interactive: bool = False) -> Exit:
        """Run `zotpair sync test`, and return its exit code."""
        self.output.clear()
        api = LocalApi(client=self.zot.client())
        console = Console(say=self.output.append, interactive=interactive)
        try:
            return run_sync(PAIR, execute, api, console)
        except ZotpairError as exc:
            self.output.append(f"Error: {exc}")
            return exc.exit_code

    def conflicts_file(self) -> Path:
        files = sorted(self.pair_dir.glob("conflicts_*.yaml"))
        assert len(files) == 1, files
        return files[0]

    def choose(self, choices: dict[int, str]) -> None:
        """Set choices in the conflicts file, as the user would."""
        path = self.conflicts_file()
        lines = path.read_text().splitlines()
        current: int | None = None
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("- id:"):
                current = int(stripped.split(":")[1])
            if stripped.startswith("choice:") and current in choices:
                lines[index] = line.replace("null", choices[current])
        path.write_text("\n".join(lines) + "\n")

    def log_events(self) -> list[dict[str, Any]]:
        events = []
        for file in sorted((self.pair_dir / "logs").glob("*.jsonl")):
            events += [json.loads(line) for line in file.read_text().splitlines()]
        return events

    def group_item(self, source: str) -> str:
        """Return the group key matched with a personal key."""
        for match in self.state().items:
            if match.personal == source:
                return match.group[0]
        raise KeyError(source)

    def personal_item(self, source: str) -> str:
        """Return the personal key matched with a group key."""
        for match in self.state().items:
            if source in match.group:
                return match.personal
        raise KeyError(source)


class MemoryKeyring(keyring.backend.KeyringBackend):
    """An OS keyring in memory. `fail` makes get, set or delete raise like a locked keyring."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]
        self.store: dict[tuple[str, str], str] = {}
        self.fail: set[str] = set()

    def _check(self, operation: str) -> None:
        if operation in self.fail:
            raise keyring.errors.KeyringLocked(f"{operation} refused: keyring locked")

    def get_password(self, service: str, username: str) -> str | None:
        self._check("get")
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._check("set")
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self._check("delete")
        if (service, username) not in self.store:
            raise keyring.errors.PasswordDeleteError("no such password")
        del self.store[(service, username)]


@pytest.fixture
def memory_keyring() -> MemoryKeyring:
    """Use an in-memory OS keyring for one test."""
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    return backend


@pytest.fixture(autouse=True)
def no_keyring() -> Iterator[None]:
    """Use no OS keyring in tests: the key goes to the fallback file."""
    previous = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())  # type: ignore[no-untyped-call]
    yield
    keyring.set_keyring(previous)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    home = tmp_path / "home"
    monkeypatch.setenv("ZOTPAIR_HOME", str(home))
    zot = FakeZotero()
    zot.api_keys.add(KEY)
    projects = zot.add_collection(PERSONAL, "00_all_projects")
    root = zot.add_collection(PERSONAL, "PANORAMA", projects)
    folders = {
        "models": zot.add_collection(PERSONAL, "models", root),
        "benchmarks": zot.add_collection(PERSONAL, "benchmarks", root),
    }
    outside = zot.add_collection(PERSONAL, "OTHER", projects)
    text = config.render("00_all_projects/PANORAMA", "test", GROUP_ID, "Test group")
    write_private(home / "pairs" / PAIR / "config.yaml", text)
    write_private(home / "local_key", KEY + "\n")
    return Env(zot=zot, home=home, root=root, folders=folders, outside=outside)
