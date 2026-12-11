"""Identifiers of a document and their normalization (spec section 6.3)."""

from __future__ import annotations

import re
import string
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

Verdict = Literal["match", "different", "maybe", "none"]

# The identifiers, in the order of comparison. A difference in a strong identifier means
# two different documents. A difference in URL does not: the same paper has many URLs.
ORDER = ("doi", "url", "isbn", "arxiv", "pmid")
STRONG = {"doi", "isbn", "arxiv", "pmid"}

_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)
_DOI_IN_TEXT = re.compile(r"\b(10\.\d{4,9}/\S+)", re.I)
_ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/([a-z\-.]+/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?", re.I)
_ARXIV_TEXT = re.compile(r"arxiv:\s*([a-z\-.]+/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?", re.I)
_PMID_EXTRA = re.compile(r"^\s*PMID:\s*(\d+)\s*$", re.I | re.M)
_DOI_EXTRA = re.compile(r"^\s*DOI:\s*(\S+)\s*$", re.I | re.M)
_YEAR = re.compile(r"\b(\d{4})\b")
_PUNCT = str.maketrans("", "", string.punctuation + "‘’“”–—…")


def norm_doi(value: str | None) -> str | None:
    """Lowercase a DOI and remove `https://doi.org/` and `doi:`."""
    if not value:
        return None
    doi = _DOI_PREFIX.sub("", value.strip()).strip().lower()
    return doi if doi.startswith("10.") else None


def norm_url(value: str | None) -> str | None:
    """Lowercase scheme and host; remove fragment, trailing `/`, `utm_*` and GitHub `tab`."""
    if not value or "://" not in value:
        return None
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:  # a malformed port or IPv6 host: no usable URL
        return None
    host = (parts.hostname or "").lower()
    if port:
        host = f"{host}:{port}"
    params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and not (host.endswith("github.com") and k == "tab")
    ]
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(params), ""))


def _isbn13(digits: str) -> str | None:
    if len(digits) == 13 and digits.isdigit():
        return digits
    if len(digits) == 10 and digits[:9].isdigit():
        core = "978" + digits[:9]
        total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(core))
        return core + str((10 - total % 10) % 10)
    return None


def norm_isbns(value: str | None) -> frozenset[str]:
    """Return the ISBN-13 forms of all ISBNs in a field (digits only)."""
    if not value:
        return frozenset()
    found = set()
    for token in re.split(r"[\s,;]+", value):
        digits = re.sub(r"[^0-9Xx]", "", token).upper()
        isbn = _isbn13(digits)
        if isbn:
            found.add(isbn)
    return frozenset(found)


def arxiv_id(data: dict[str, Any]) -> str | None:
    """Return the arXiv ID without version, from the URL, `Archive ID`, `Extra` or `number`."""
    for text in (data.get("url"), data.get("archiveID"), data.get("extra"), data.get("number")):
        if not text:
            continue
        match = _ARXIV_URL.search(text) or _ARXIV_TEXT.search(text)
        if match:
            return match.group(1).lower()
    return None


def pmid(data: dict[str, Any]) -> str | None:
    """Return the PMID, from the `PMID` field or a `PMID: ...` line of `Extra`."""
    value = str(data.get("PMID") or "").strip()
    if value.isdigit():
        return value
    match = _PMID_EXTRA.search(data.get("extra") or "")
    return match.group(1) if match else None


def doi(data: dict[str, Any]) -> str | None:
    """Return the DOI, from the `DOI` field, a `DOI: ...` line of `Extra`, or a doi.org URL."""
    value = norm_doi(data.get("DOI"))
    if value:
        return value
    match = _DOI_EXTRA.search(data.get("extra") or "")
    if match:
        return norm_doi(match.group(1))
    url = data.get("url") or ""
    if "doi.org/" in url.lower():
        found = _DOI_IN_TEXT.search(url)
        return norm_doi(found.group(1)) if found else None
    return None


def title_key(data: dict[str, Any]) -> tuple[str, str, str] | None:
    """Return (title, year, first creator last name), normalized, or None if one is missing."""
    title = data.get("title") or ""
    folded = unicodedata.normalize("NFKC", title).casefold().translate(_PUNCT)
    folded = " ".join(folded.split())
    year_match = _YEAR.search(str(data.get("date") or ""))
    creators = data.get("creators") or []
    if not folded or not year_match or not creators:
        return None
    first = creators[0]
    last = first.get("lastName") or first.get("name") or ""
    last = " ".join(unicodedata.normalize("NFKC", last).casefold().split())
    if not last:
        return None
    return (folded, year_match.group(1), last)


@dataclass(frozen=True)
class Identifiers:
    """The normalized identifiers of one item."""

    doi: str | None = None
    url: str | None = None
    isbn: frozenset[str] = frozenset()
    arxiv: str | None = None
    pmid: str | None = None
    title: tuple[str, str, str] | None = None

    @classmethod
    def of(cls, data: dict[str, Any]) -> Identifiers:
        """Return the identifiers of an item from its data.

        A book section has no ISBN here: it holds the ISBN of its book, shared by all chapters.
        """
        chapter = data.get("itemType") == "bookSection"
        return cls(
            doi=doi(data),
            url=norm_url(data.get("url")),
            isbn=frozenset() if chapter else norm_isbns(data.get("ISBN")),
            arxiv=arxiv_id(data),
            pmid=pmid(data),
            title=title_key(data),
        )

    def values(self, kind: str) -> frozenset[str]:
        """Return the values of one identifier kind (several for ISBN)."""
        value = getattr(self, kind)
        if isinstance(value, frozenset):
            return value
        return frozenset([value]) if value else frozenset()


def compare(a: Identifiers, b: Identifiers) -> Verdict:
    """Compare two items: same document, different documents, possibly the same, or no clue."""
    for kind in ORDER:
        va, vb = a.values(kind), b.values(kind)
        if va and vb:
            if va & vb:
                return "match"
            if kind in STRONG:
                return "different"
    if a.title is not None and a.title == b.title:
        return "maybe"
    return "none"
