"""zotpair: two-way sync of one Zotero collection with one Zotero group library."""

__all__ = ["__version__"]

try:
    from zotpair._version import __version__
except ImportError:  # pragma: no cover - a source tree without build
    from importlib.metadata import PackageNotFoundError, version

    try:
        __version__ = version("zotpair")
    except PackageNotFoundError:
        __version__ = "0.0.0+unknown"
