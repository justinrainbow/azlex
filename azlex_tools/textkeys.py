"""Small text helpers the server and the index share, with no dependency beyond the standard library, so the
server (``azlex_mcp``) runs without the pipeline's packages (Scrapy, PyMuPDF)."""

from __future__ import annotations

import re
import unicodedata
import zlib


def unaccent(text: str) -> str:
    """Accents off, every other character kept: "Gabaldón" -> "Gabaldon", "Peña" -> "Pena" (NFKD, combining marks
    dropped). The step every name key takes before its own filter; a filter alone deleted the letter ("gabaldn")."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def fold(text: str) -> str:
    """Lower case, accents and punctuation off: "Gabaldón" and "GABALDON" meet."""
    # a curly apostrophe is a straight one: "O’Halleran" keys as "O'Halleran" does, not as "Ohalleran"
    t = unicodedata.normalize("NFKD", text.replace("’", "'").replace("‘", "'")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z\s-]", " ", t)).strip()


def unz(blob: bytes | None) -> str:
    return zlib.decompress(blob).decode("utf-8") if blob else ""
