"""The command line: `zotpair init | sync | status`."""

from __future__ import annotations

import logging
import sys
import traceback
from collections.abc import Callable
from typing import Any

import click

from zotpair import __version__
from zotpair.api import LocalApi
from zotpair.commands import init_pair, status
from zotpair.errors import Exit, InternalError, ZotpairError
from zotpair.sync import Console, run_sync


def make_api() -> LocalApi:
    """Return the client of the local API. Tests replace this function."""
    return LocalApi()


def _prompt(text: str, **options: Any) -> Any:  # noqa: ANN401 - the value of click.prompt
    """Ask the user. Ctrl-C or end of input (click.Abort) stops the run as an interrupt."""
    try:
        return click.prompt(text, **options)
    except click.Abort:
        raise KeyboardInterrupt from None


def _wait() -> None:
    _prompt("Press Enter to continue", default="", show_default=False)


# Colour by the first word of a line; click drops the codes when stdout is not a terminal.
_COLORS = {
    "Warning:": "yellow",
    "Error:": "red",
    "Internal error:": "red",
    "Note:": "cyan",
    "Done:": "green",
}


def style(line: str) -> str:
    """Return the line with the colour of its kind: warnings yellow, errors red, the plan bold."""
    for prefix, color in _COLORS.items():
        if line.startswith(prefix):
            return click.style(line, fg=color)
    if line.startswith("Plan:"):
        return click.style(line, bold=True)
    return line


def _console() -> Console:
    return Console(
        say=lambda line: click.echo(style(line)),
        interactive=sys.stdin.isatty(),
        wait=_wait,
    )


def _choose(label: str, options: list[str]) -> int:
    click.echo(f"{label}:")
    for number, option in enumerate(options, start=1):
        click.echo(f"  {number:>3}  {option}")
    number = _prompt(f"{label} number", type=click.IntRange(1, len(options)))
    return int(number) - 1


def _run(verbose: bool, action: Callable[[Console], Exit]) -> int:
    if verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(name)s: %(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        return int(action(_console()))
    except ZotpairError as exc:
        if verbose and isinstance(exc, InternalError) and exc.__cause__ is not None:
            click.echo("".join(traceback.format_exception(exc.__cause__)), err=True, nl=False)
        click.echo(style(f"Error: {exc}"), err=True)
        return int(exc.exit_code)
    except KeyboardInterrupt:
        click.echo("Interrupted.", err=True)
        return int(Exit.ERROR)
    except Exception as exc:  # noqa: BLE001 - the last net: a message and exit 1, not a traceback
        if verbose:
            click.echo(traceback.format_exc(), err=True, nl=False)
        click.echo(style(f"Internal error: {type(exc).__name__}: {exc}"), err=True)
        return int(Exit.ERROR)


verbose_option = click.option(
    "--verbose",
    is_flag=True,
    help="Print each request to Zotero, and the traceback of an internal error.",
)


@click.group(context_settings={"help_option_names": ["--help"]})
@click.version_option(__version__, "--version", prog_name="zotpair")
def cli() -> None:
    """Keep one personal Zotero collection in two-way sync with one Zotero group library."""


@cli.command()
@click.argument("pair")
@verbose_option
def init(pair: str, verbose: bool) -> int:
    """Create the config of PAIR interactively.

    Asks Zotero for a write key if none is stored. Writes nothing to the libraries.
    """
    return _run(verbose, lambda c: init_pair(pair, make_api(), c, _choose))


@cli.command()
@click.argument("pair")
@click.option("--execute", is_flag=True, help="Write to Zotero. Without it, print the plan only.")
@verbose_option
def sync(pair: str, execute: bool, verbose: bool) -> int:
    """Sync PAIR.

    A dry run by default: it prints the plan and writes its log, but nothing to Zotero.
    """
    return _run(verbose, lambda c: run_sync(pair, execute, make_api(), c))


@cli.command(name="status")
@click.argument("pair")
@verbose_option
def status_command(pair: str, verbose: bool) -> int:
    """Print a read-only summary of PAIR."""
    return _run(verbose, lambda c: status(pair, c))


def main(argv: list[str] | None = None) -> None:
    """Run the CLI and exit with the exit code of `errors.Exit`."""
    try:
        result: Any = cli.main(args=argv, prog_name="zotpair", standalone_mode=False)
    except click.UsageError as exc:
        exc.show()
        sys.exit(int(Exit.ERROR))
    except click.Abort:
        click.echo("Aborted.", err=True)
        sys.exit(int(Exit.ERROR))
    sys.exit(int(result or 0))
