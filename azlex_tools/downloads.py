"""Where the maintainer's own downloads live (Arizona Memory PDFs, the State Library's legislator pages): the
``AZLEX_DOWNLOADS`` environment variable, a folder holding ``files/<node_id>.pdf``, ``people/<library_id>.html`` and
the collections' ``manifest_node<id>.tsv``; and their OCR, ``AZLEX_OCR``. Unset, there is no such folder and a script
that needs one asks for it by option (the index build goes without it)."""

from __future__ import annotations

import os
from pathlib import Path

ENV = "AZLEX_DOWNLOADS"


def root() -> Path | None:
    """The downloads folder, or None when ``AZLEX_DOWNLOADS`` is unset or empty."""
    value = os.environ.get(ENV, "").strip()
    return Path(value) if value else None


def files() -> Path | None:
    """``<downloads>/files``: the Arizona Memory PDFs by node id."""
    r = root()
    return r / "files" if r else None


def people() -> Path | None:
    """``<downloads>/people``: the State Library legislator pages by library id."""
    r = root()
    return r / "people" if r else None


OCR_ENV = "AZLEX_OCR"


def ocr() -> Path | None:
    """The OCR of the downloaded PDFs, ``<ocr>/<node_id>/pNNNN.txt`` (Tesseract's text of each page) beside
    ``pNNNN.json`` (its confidence): the ``AZLEX_OCR`` environment variable, or None when unset or empty."""
    value = os.environ.get(OCR_ENV, "").strip()
    return Path(value) if value else None
