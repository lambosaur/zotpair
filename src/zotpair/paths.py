"""Locations of the files of zotpair, private file writes, and time stamps (spec section 4)."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from zotpair.errors import ConfigError

DEFAULT_HOME = "~/.config/zotpair"
PAIR_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
DIR_MODE = 0o700
FILE_MODE = 0o600


def home() -> Path:
    """Return the root folder: `$ZOTPAIR_HOME`, or `~/.config/zotpair`."""
    return Path(os.environ.get("ZOTPAIR_HOME") or DEFAULT_HOME).expanduser()


def pair_dir(name: str) -> Path:
    """Return the folder of a pair, after a check of its name."""
    if not PAIR_NAME.match(name):
        raise ConfigError(
            f'Pair name "{name}" is not valid. '
            "Use letters, digits, '.', '_' or '-', and start with a letter or a digit."
        )
    return home() / "pairs" / name


def pair_config(name: str) -> Path:
    """Return the path of `config.yaml` of an existing pair, or stop with exit code 1."""
    path = pair_dir(name) / "config.yaml"
    if not path.is_file():
        raise ConfigError(
            f'Pair "{name}" not found in {path.parent.parent}. Create it with `zotpair init {name}`.'
        )
    return path


def ensure_dir(path: Path) -> Path:
    """Create a folder and its parents, and return it.

    The folder, and every folder between it and `home()`, get mode 0700.
    """
    path.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)
    path.chmod(DIR_MODE)
    root = home()
    for folder in path.parents:
        if folder != root and root not in folder.parents:
            break
        folder.chmod(DIR_MODE)
        if folder == root:
            break
    return path


def write_private(path: Path, text: str) -> None:
    """Write a file atomically with mode 0600: a temporary file, then a rename."""
    ensure_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, FILE_MODE)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def stamp() -> str:
    """Return a local time stamp for file names: `YYYY-MM-DDTHHMMSS`."""
    return datetime.now().strftime("%Y-%m-%dT%H%M%S")


def iso() -> str:
    """Return a local time for file content: `YYYY-MM-DDTHH:MM:SS`."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
