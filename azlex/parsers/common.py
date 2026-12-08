from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse

_WAYBACK_PREFIX_RE = re.compile(r"^https?://web\.archive\.org/web/\d{4,14}(?:[a-z]{2}_)?/", re.I)
_ARS_PATH_RE = re.compile(r"(/ars/\d{1,2}/[0-9A-Za-z.\-]+?)\.(htm|html|doc|docx)\b", re.I)
_LABEL_NUM_RE = re.compile(r"^\s*(?:Chapter|Article)\s+([0-9]+(?:\.[0-9]+)*[A-Za-z]?)\s*$", re.I)
_TITLE_RE = re.compile(r"Title\s+(\d+)\s*-\s*(.*?)\s*$", re.I | re.S)
_WS_RE = re.compile(r"\s+")
# "13-1204; Version 2" -> ("13-1204", 2); "47-2A101" -> ("47-2A101", None)
_LABEL_RE = re.compile(r"^\s*(\d{1,2}-\d+[A-Za-z]?\d*(?:\.\d{1,3})*)\s*(?:;\s*Version\s*(\d+))?\s*$", re.I)
_STEM_RE = re.compile(r"^(\d+[A-Za-z]?\d*)(.*)$")


def clean(text: str | None) -> str:
    return _WS_RE.sub(" ", text or "").strip()


def label_number(label: str | None) -> str | None:
    """'Chapter 2.1' -> '2.1'; 'Article 1' -> '1'."""
    m = _LABEL_NUM_RE.match(label or "")
    return m.group(1) if m else None


def parse_title_heading(text: str | None) -> tuple[int | None, str | None]:
    """'Title 1 - General Provision' -> (1, 'General Provision')."""
    m = _TITLE_RE.search(clean(text))
    if not m:
        return None, None
    return int(m.group(1)), m.group(2).strip() or None


def normalize_source_path(href: str | None) -> str | None:
    """Reduce any section link style to '/ars/<title>/<file>.htm'.

    Handles:
      /viewdocument/?docName=https://www.azleg.gov/ars/1/00101.htm
      /FormatDocument.asp?inDoc=/ars/1/00101.htm&Title=1&DocType=ARS
      /ars/1/00101.doc  (Word-era listings)
      any of the above wrapped in a web.archive.org/web/<ts>/ prefix
    """
    if not href:
        return None
    href = _WAYBACK_PREFIX_RE.sub("", href.strip())
    parsed = urlparse(href)
    qs = parse_qs(parsed.query)
    for key in ("docName", "docname", "inDoc", "indoc"):
        if key in qs and qs[key]:
            href = unquote(qs[key][0])
            break
    m = _ARS_PATH_RE.search(href)
    if not m:
        return None
    return f"{m.group(1)}.htm"


def split_label(label: str | None) -> tuple[str | None, int | None]:
    """Split a listing label into (section number, version).

    azleg.gov lists alternate texts of one section as '13-1204; Version 2'
    (pointing at 01204.01.htm). Anything that is not a section number at
    all (e.g. the stray 'TEST AND STATUTE' link) yields (None, None).
    """
    m = _LABEL_RE.match(label or "")
    if not m:
        return None, None
    return m.group(1), (int(m.group(2)) if m.group(2) else None)


def derive_version(number: str | None, source_path: str | None) -> int | None:
    """Infer a version from the file name when there is no listing label.

    Decimal sections and versions share the same file-name suffixes:
      /ars/13/00101-01.htm   with heading 13-101.01  -> decimal, version None
      /ars/13/01204.01.htm   with heading 13-1204    -> version 2
      /ars/9/00500-11.01.htm with heading 9-500.11   -> version 2
    A suffix component the heading does not account for is a version.
    """
    if not number or not source_path:
        return None
    stem = source_path.rsplit("/", 1)[-1].rsplit(".htm", 1)[0]
    m = _STEM_RE.match(stem)
    if not m:
        return None
    suffix_parts = re.findall(r"\d+", m.group(2))
    decimal_parts = re.findall(r"\.(\d+)", number)
    if len(suffix_parts) == len(decimal_parts) + 1:
        return int(suffix_parts[-1]) + 1
    return None
