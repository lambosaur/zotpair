"""Remove annotations from a copy of a PDF, keep hyperlinks (spec section 7.1)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pikepdf

LINK = pikepdf.Name("/Link")


def _subtype(annot: pikepdf.Object) -> pikepdf.Object | None:
    try:
        return annot.get("/Subtype")
    except (AttributeError, TypeError):
        return None


def count_annotations(path: Path) -> int:
    """Return the number of annotations other than `/Link` in a PDF."""
    with pikepdf.open(path) as pdf:
        return sum(
            1
            for page in pdf.pages
            for annot in (page.obj.get("/Annots") or [])
            if _subtype(annot) != LINK
        )


def strip_annotations(source: Path, target: Path) -> int:
    """Write a copy of `source` to `target` without annotations other than `/Link`.

    The source file is never changed. Return the number of removed annotations.

    Raises:
        ValueError: the check after removal found an annotation other than `/Link`.
    """
    removed = 0
    widgets = False
    work = target.with_name(target.name + ".source")
    shutil.copyfile(source, work)  # work on a copy: the personal file is only read
    with pikepdf.open(work) as pdf:
        for page in pdf.pages:
            annots = page.obj.get("/Annots")
            if annots is None:
                continue
            keep = pikepdf.Array()
            for annot in annots:
                subtype = _subtype(annot)
                if subtype == LINK:
                    keep.append(annot)
                else:
                    removed += 1
                    widgets = widgets or subtype == pikepdf.Name("/Widget")
            if len(keep):
                page.obj["/Annots"] = keep
            else:
                del page.obj["/Annots"]
        if widgets and "/AcroForm" in pdf.Root:
            # The form fields point to the removed widget annotations.
            del pdf.Root["/AcroForm"]
        pdf.save(target)
    work.unlink()
    left = count_annotations(target)
    if left:
        raise ValueError(f"{left} annotations are still in the copy of {source.name}")
    return removed
