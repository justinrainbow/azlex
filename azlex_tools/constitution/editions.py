"""Read the printed editions of the Constitution of the State of Arizona (1912-2015) into per-section text.

The editions are the Arizona Memory scans of the "Constitution of the State of Arizona <year>" pamphlets (Legislative
Council and the Secretary of State), downloaded to ``data/research/council_pdf/<node>.pdf`` with their titles in
``manifest_node335300.tsv``. Each section is written to::

    ars/constitution/<edition>/article-<N>/[part-<P>/]section-<M>.md
    ars/constitution/<edition>/preamble.md

with frontmatter facts (edition, node, pages, article, section, titles, and the amendment dates the edition prints
under the section) and the section's own words as the body.

Only the Constitution's text is kept. The editors' matter is dropped: the table of contents, forewords and historical
notes, the index, footnotes and "NOTE" paragraphs, the 1939 Newsletter's case annotations, the amendment histories
printed under sections (only their dates, kind and proposition numbers are kept, as facts), and anything printed
after the last article (the Enabling Act, the Constitution of the United States, proposed amendments).

Text comes from the PDF's text layer, or from a Tesseract reading laid out as ``<ocr-dir>/<node>/pNNNN.txt``
(1-based PDF page) where the text layer is missing (1956) or reads worse.

    uv run python -I -m azlex_tools.constitution.editions --pdf-dir data/research/council_pdf --root ars \
        [--ocr-dir data/research/council_ocr] [--only 1912,1956]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from azlex_tools import downloads, frontmatter

MANIFEST = "manifest_node335300.tsv"
# where the PDFs are: the research copy, else the maintainer's downloads (AZLEX_DOWNLOADS; named <node>.pdf in both)
PDF_DIRS = tuple(d for d in (Path("data/research/council_pdf"), downloads.files()) if d is not None)


def default_pdf_dir() -> Path:
    return next((d for d in PDF_DIRS if d.is_dir()), PDF_DIRS[0])


# the manifest's titles of the editions (and the 1910 printing), for when the PDFs are read from a folder without it
TITLES: dict[str, str] = {
    "102896": "Constitution of the State of Arizona 1917",
    "181374": "Constitution of the State of Arizona 1925",
    "102897": "Constitution of the State of Arizona 1928",
    "181375": "Constitution of the State of Arizona 1929",
    "181376": "Constitution of the State of Arizona 1939",
    "181377": "Constitution of the State of Arizona 1947",
    "181378": "Constitution of the State of Arizona 1951",
    "102898": "Constitution of the State of Arizona 1956",
    "102899": "Constitution of the State of Arizona 1962",
    "102900": "Constitution of the State of Arizona 1965",
    "102901": "Constitution of the State of Arizona 1975",
    "102902": "Constitution of the State of Arizona 1977",
    "102903": "Constitution of the State of Arizona 1979",
    "102904": "Constitution of the State of Arizona 1981",
    "102905": "Constitution of the State of Arizona 1983",
    "102906": "Constitution of the State of Arizona 1984",
    "102907": "Constitution of the State of Arizona 1986",
    "102908": "Constitution of the State of Arizona 1988",
    "102909": "Constitution of the State of Arizona 1990",
    "102910": "Constitution of the State of Arizona 1992",
    "102911": "Constitution of the State of Arizona 1995",
    "102912": "Constitution of the State of Arizona 1997",
    "102913": "Constitution of the State of Arizona 1998",
    "102914": "Constitution of the State of Arizona 2000",
    "102915": "Constitution of the State of Arizona 2003",
    "102916": "Constitution of the State of Arizona 2005",
    "102917": "Constitution of the State of Arizona 2008",
    "102918": "Constitution of the State of Arizona 2011",
    "321823": "Constitution of the State of Arizona 2012, Copper edition",
    "102919": "Constitution of the State of Arizona 2015",
    "135956": "Constitution of the State of Arizona, 1912",
    "135957": "The Proposed constitution for the State of Arizona adopted by the Constitutional Convention, held at Phoenix, Arizona, from October 10 to December 9, 1910",
}

TITLE_RE = re.compile(r"^Constitution of the State of Arizona,?\s+(\d{4})\b")
# the 1910 convention's proposed constitution: read only as a check on the 1912 text
PROPOSED_1910 = "135957"
# per-node settings: PDF page range read (1-based, inclusive), and whether small type is dropped (case annotations)
NODE_PAGES: dict[str, tuple[int, int]] = {
    # the 1988 PDF binds the December 1988 printing (pp. 1-71) and an October 1990 printing (pp. 72-133)
    "102908": (1, 71),
}
# 1939 Arizona Newsletter: the case annotations are set in 6-7.5 pt under the 8.4-9.1 pt text (and outweigh it)
DROP_SMALL_TYPE: dict[str, float] = {"181376": 7.9}
PREFER_TEXT_LAYER = {"181376"}  # the OCR would read the annotations back in
# Two ways to choose each page's reading, and the edition keeps whichever parses into more sections: the fresh 300
# dpi OCR first (98.8% dictionary words against 97.6% overall; the text layers often run words together), keeping
# the text layer only where its page reads clearly better; or the text layer first, taking the OCR where it reads
# better. (Tesseract drops some list numbers and some text layers lose whole columns, so neither wins everywhere.)
PAGE_CHOICES = {"ocr first": 0.03, "text layer first": -0.02}
# pages bound into the middle of an edition that are not the Constitution
SKIP_PAGES: dict[str, set[int]] = {
    "102898": set(range(27, 35)),  # 1956: the index (C. L. Harkins) between art. IX sec. 2 and the rest
}

ORDINALS = [
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth",
]  # fmt: skip
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
    "nov": 11, "dec": 12,
}  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------
# page text


@dataclass
class Line:
    page: int  # 1-based PDF page
    text: str


@dataclass
class _Unit:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float


def _page_units(page) -> list[_Unit]:
    units: list[_Unit] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                text = span["text"]
                if text.strip():
                    x0, y0, x1, y1 = span["bbox"]
                    units.append(_Unit(x0, y0, x1, y1, text, float(span["size"])))
    return units


def _rows(units: list[_Unit]) -> list[list[_Unit]]:
    """Cluster units into printed rows by their vertical centre."""
    if not units:
        return []
    height = statistics.median(u.y1 - u.y0 for u in units) or 1.0
    rows: list[list[_Unit]] = []
    centres: list[float] = []
    for u in sorted(units, key=lambda u: (u.y0 + u.y1) / 2):
        c = (u.y0 + u.y1) / 2
        if rows and abs(c - centres[-1]) < 0.5 * height:
            rows[-1].append(u)
            n = len(rows[-1])
            centres[-1] = (centres[-1] * (n - 1) + c) / n
        else:
            rows.append([u])
            centres.append(c)
    return [sorted(r, key=lambda u: u.x0) for r in rows]


def _join_units(units: list[_Unit]) -> str:
    out = ""
    prev: _Unit | None = None
    for u in units:
        t = u.text.strip()
        if prev is not None and out:
            tight = u.x0 - prev.x1 < 0.8 and not out.endswith((" ", ".", ",", ";", ":", ")"))
            out += "" if tight else " "
        out += t
        prev = u
    return re.sub(r"\s+", " ", out).strip()


def _gutter(rows: list[list[_Unit]], width: float) -> float | None:
    """The x of a two-column page's gutter, or None for a single column (or a 2-up scan's fold)."""
    if len(rows) < 8:
        return None
    lo, hi = int(width * 0.3), int(width * 0.7)
    diff = [0] * (int(width) + 3)
    for r in rows:
        # each row's covered x-intervals, merged, so a row counts once at any x
        spans = sorted((max(0, int(u.x0 + 1) + 1), min(int(width) + 1, int(u.x1 - 1))) for u in r)
        merged: list[list[int]] = []
        for a0, a1 in spans:
            if a1 < a0:
                continue
            if merged and a0 <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], a1)
            else:
                merged.append([a0, a1])
        for a0, a1 in merged:
            diff[a0] += 1
            diff[a1 + 1] -= 1
    cover = 0
    covers: list[int] = []
    for x in range(hi + 1):
        cover += diff[x]
        covers.append(cover)
    window = covers[lo : hi + 1]
    if not window:
        return None
    crossing = min(window)
    # the middle of the widest run at the least coverage
    best_run = (0, lo)
    run_start = None
    for x in range(lo, hi + 2):
        at_min = x <= hi and covers[x] == crossing
        if at_min and run_start is None:
            run_start = x
        if not at_min and run_start is not None:
            if x - run_start > best_run[0]:
                best_run = (x - run_start, run_start)
            run_start = None
    g = best_run[1] + best_run[0] / 2
    left = sum(1 for r in rows if any(u.x1 <= g + 2 for u in r))
    right = sum(1 for r in rows if any(u.x0 >= g - 2 for u in r))
    if crossing <= 0.15 * len(rows) and left >= 0.25 * len(rows) and right >= 0.25 * len(rows):
        return g
    return None


def pdf_page_lines(page, min_size: float | None = None) -> list[str]:
    """A text-layer page as printed lines in reading order: rows rebuilt from spans, two columns read left then right.

    ``min_size`` drops spans in smaller type (the 1939 annotations)."""
    units = _page_units(page)
    width = float(page.rect.width)
    # a thumb-tab word in the outer margin ("Arizona" on the 2008-2015 pages)
    units = [
        u
        for u in units
        if not ((u.x1 < 0.08 * width or u.x0 > 0.92 * width) and u.x1 - u.x0 < 0.08 * width)
        # a page number at the outer edge of a two-column page, which a row would take in
        and not (re.fullmatch(r"\d{1,3}", u.text.strip()) and (u.x1 < 0.14 * width or u.x0 > 0.86 * width))
    ]
    if min_size is not None:
        units = [u for u in units if u.size >= min_size]
    rows = _rows(units)
    g = _gutter(rows, float(page.rect.width))
    lines: list[str] = []
    if g is None:
        for r in rows:
            # a row split by a wide gap is two printed pieces (a 1939 line broken into blocks): one line still
            lines.append(_join_units(r))
        return [x for x in lines if x]
    band_l: list[str] = []
    band_r: list[str] = []

    def flush() -> None:
        lines.extend(band_l)
        lines.extend(band_r)
        band_l.clear()
        band_r.clear()

    for r in rows:
        if any(u.x0 < g - 1 and u.x1 > g + 1 for u in r):
            flush()
            lines.append(_join_units(r))
            continue
        left = [u for u in r if u.x1 <= g + 1]
        right = [u for u in r if u.x1 > g + 1]
        if left:
            band_l.append(_join_units(left))
        if right:
            band_r.append(_join_units(right))
    flush()
    return [x for x in lines if x]


def ocr_page_lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", x).strip() for x in text.splitlines() if x.strip()]


_GOOD_TOKEN = re.compile(r"""^[("'\[]?(?:[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:[.,]\d+)*|§)[.,;:)"'\]]{0,3}-?$""")


def text_quality(lines: list[str]) -> float:
    """Share of tokens that look like words or numbers (0 for an empty page)."""
    tokens = [t for x in lines for t in x.split()]
    if not tokens:
        return 0.0
    # words run together ("CONSTITUTIONOFTHE", "Peopleofthe") are a text layer that lost its spaces
    return sum(1 for t in tokens if _GOOD_TOKEN.match(t) and len(t) <= 16) / len(tokens)


@dataclass
class EditionText:
    node: str
    year: int
    title: str
    lines: list[Line]
    source: dict[int, str]  # page -> "text layer" | "ocr" | "none"
    quality: dict[int, float]


def read_text_layer(node: str, pdf_dir: Path, cache_dir: Path | None = None) -> dict[int, list[str]]:
    """The text layer's lines per page (1-based), cached as JSON keyed by the PDF's size and mtime."""
    import pymupdf

    pdf = pdf_dir / f"{node}.pdf"
    st = pdf.stat()
    stamp = f"{st.st_size}-{int(st.st_mtime)}-v3"
    memo_key = (str(pdf), stamp)
    if memo_key in _LAYER_MEMO:
        return _LAYER_MEMO[memo_key]
    cache = cache_dir / f"{node}.json" if cache_dir else None
    if cache is not None and cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("stamp") == stamp:
            return {int(k): v for k, v in data["pages"].items()}
    pages: dict[int, list[str]] = {}
    with pymupdf.open(pdf) as doc:
        min_size = DROP_SMALL_TYPE.get(node)
        for i in range(doc.page_count):
            pages[i + 1] = pdf_page_lines(doc[i], min_size)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"stamp": stamp, "pages": pages}), encoding="utf-8")
    _LAYER_MEMO[memo_key] = pages
    return pages


_LAYER_MEMO: dict[tuple[str, str], dict[int, list[str]]] = {}


def read_edition_pages(
    node: str, pdf_dir: Path, ocr_dir: Path | None, cache_dir: Path | None = None, margin: float = 0.03
) -> tuple[list[Line], dict[int, str], dict[int, float]]:
    """The edition's lines, page by page from the OCR or the text layer: the OCR unless the text layer's page reads
    better by more than ``margin`` (a negative margin keeps the text layer unless the OCR reads better)."""

    pages_ocr: dict[int, list[str]] = {}
    if ocr_dir is not None and (ocr_dir / node).is_dir():
        for f in sorted((ocr_dir / node).glob("p[0-9][0-9][0-9][0-9].txt")):
            pages_ocr[int(f.stem[1:])] = ocr_page_lines(f.read_text(encoding="utf-8", errors="replace"))
    lines: list[Line] = []
    source: dict[int, str] = {}
    quality: dict[int, float] = {}
    layer = read_text_layer(node, pdf_dir, cache_dir)
    first, last = NODE_PAGES.get(node, (1, max(layer) if layer else 0))
    for pno in range(first, last + 1):
        if pno in SKIP_PAGES.get(node, set()):
            continue
        tl = layer.get(pno, [])
        ol = pages_ocr.get(pno)
        qt, qo = text_quality(tl), text_quality(ol or [])
        use_ocr = ol is not None and bool(ol) and (not tl or (node not in PREFER_TEXT_LAYER and qo >= qt - margin))
        chosen = ol if use_ocr and ol is not None else tl
        if use_ocr:
            # show-through from the facing page reads as strings of fragments ("J =) and y as prov S WCLCULIVE")
            chosen = [x for x in chosen if len(x.split()) < 4 or text_quality([x]) >= 0.5]
        source[pno] = "ocr" if use_ocr else ("text layer" if tl else "none")
        quality[pno] = round(qo if use_ocr else qt, 3)
        lines.extend(Line(pno, x) for x in chosen)
    return lines, source, quality


# ---------------------------------------------------------------------------------------------------------------
# running heads and page numbers

_PAGE_NO = re.compile(r"^[-–—~=.\s]*\d{1,3}[-–—~=\s]*$|^[ivxl]{1,6}$|^[-–—=]$")
_HEAD_WORDS = re.compile(r"constitution|arizona|newsletter|secretary|department|unitedstates")


def _norm_head(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def strip_running_heads(lines: list[Line]) -> list[Line]:
    """Drop page numbers and the heads/feet repeated across pages ("CONSTITUTION OF THE STATE OF ARIZONA")."""
    pages = {x.page for x in lines}
    seen: dict[str, set[int]] = {}
    for x in lines:
        n = _norm_head(x.text)
        if 5 <= len(n) <= 60 and len(x.text) <= 70:
            seen.setdefault(n, set()).add(x.page)
    floor = max(4, int(0.15 * len(pages)))
    heads = {n for n, ps in seen.items() if len(ps) >= floor and _HEAD_WORDS.search(n)}
    # any other line on a quarter of the pages ("Revised January 2011"), unless it is a heading
    structural = {
        _norm_head(x.text)
        for x in lines
        if SECTION_RE.match(x.text.strip()) or CATCHLINE_RE.match(x.text.strip()) or ARTICLE_RE.match(x.text.strip())
    }
    heads |= {n for n, ps in seen.items() if len(ps) >= max(4, 0.25 * len(pages)) and n not in structural}
    # a short line with a page number at a page's top or foot ("mera 59", "13 Arizona"): a folio read with noise
    edge: set[int] = set()
    by_page: dict[int, list[int]] = {}
    for k, x in enumerate(lines):
        by_page.setdefault(x.page, []).append(k)
    for ks in by_page.values():
        edge.update(ks[:2] + ks[-2:])
    out: list[Line] = []
    for k, x in enumerate(lines):
        t = x.text.strip()
        if _PAGE_NO.match(t):
            continue
        if k in edge and len(t) <= 12 and re.search(r"\d", t) and not re.search(r"[.)]$|^\(", t):
            continue
        n = _norm_head(t)
        if n in heads:
            continue
        if heads and len(t) <= 70 and 5 <= len(n) <= 60 and _HEAD_WORDS.search(n):
            if any(SequenceMatcher(None, n, h).ratio() >= 0.8 for h in heads):
                continue
        out.append(x)
    return out


# ---------------------------------------------------------------------------------------------------------------
# headings

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(s: str) -> int | None:
    s = s.upper()
    if not s or any(c not in _ROMAN for c in s):
        return None
    total = 0
    for i, c in enumerate(s):
        v = _ROMAN[c]
        total += -v if i + 1 < len(s) and _ROMAN[s[i + 1]] > v else v
    return total


def int_to_roman(n: int) -> str:
    out = ""
    for v, r in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out += r
            n -= v
    return out


# OCR reads of I in an article numeral (no article reaches 40, so L is an I as well)
_ROMAN_FIX = str.maketrans(
    {
        "l": "I",
        "1": "I",
        "|": "I",
        "!": "I",
        "J": "I",
        "H": "I",
        "i": "I",
        "T": "I",
        "t": "I",
        "L": "I",
        "v": "V",
        "x": "X",
        "U": "II",
    }
)
ARTICLE_RE = re.compile(
    r"^\W{0,3}(?:ARTICLE|Article|[A-Za-z0-9.'{~]{0,3}?[Tt][Ii1l!][Cc][Ll1I]{1,2}\.?[EeIi]|[A-Z.'{~]{0,4}(?:T~C1E|TIC1E|TICIE|RTICL))"
    r"\s*[.,]?\s*[-–]?(?P<num>[IVXLlJH1|!TtUvxiD¥]{1,7}(?:\s?\.\s?[I1l])?(?=[\s.:,]|$)|\d{1,2}(?:\.1)?(?=[\s.:,]|$))?\s*[.:,]?\s*(?P<rest>.*)$"
)
_ROMAN_ONLY = re.compile(r"^(?P<num>[IVXLlJH1|!TtUvxi]{1,7}(?:\s?\.\s?[I1l])?)\s*\.?$")


def parse_article_number(raw: str) -> tuple[str, str] | None:
    """('6.1', 'VI.I') from 'VI.I'; ('4', 'IV') from 'IV'."""
    raw = re.sub(r"\s", "", raw).rstrip(".")
    if re.fullmatch(r"\d{1,2}(?:\.1)?", raw) and not re.fullmatch(r"[1]+", raw):
        whole, _, tail = raw.partition(".")
        n = int(whole)
        if not 1 <= n <= 30 or (tail and n != 6):
            return None
        return (raw if tail else str(n)), ("VI.I" if tail else int_to_roman(n))
    sub = None
    if "." in raw:
        raw, _, tail = raw.partition(".")
        if roman_to_int(tail.translate(_ROMAN_FIX)) != 1:
            return None
        sub = "1"
    n = roman_to_int(raw.translate(_ROMAN_FIX))
    if sub and n != 6:
        # only art. VI has a ".I" article (VI.I); "XX.I" is XXI with a stray point
        n = roman_to_int((raw + "I").translate(_ROMAN_FIX))
        sub = None
    if n is None or n < 1 or n > 40:
        return None
    printed = int_to_roman(n) + (".I" if sub else "")
    return (f"{n}.{sub}" if sub else str(n)), printed


SECTION_RE = re.compile(
    r"^(?:SECTION|Section|SEC|SEc|[S3s][eocaEu][ecoCua]{0,2}|S\s?E\s?C)\s*[.,]{0,2}\s*"
    r"(?P<num>[0-9OoIlLSZbB~:&]{1,4}(?:\.\d{1,2})?|[A-Z])\s*(?:[.,:]+|(?=\()|\s+(?=[A-Z\x22\u201c(]))\s*(?P<rest>.*)$"
)
CATCHLINE_RE = re.compile(r"^(?:§|\$|&)\s*(?P<num>[0-9OoIlLSZ]{1,3}(?:\.\d{1,2})?)\s*[.,]+\s*(?P<rest>.*)$")
ORDINAL_RE = re.compile(r"^(?P<num>" + "|".join(o.capitalize() for o in ORDINALS) + r")\s*[.:]\s*(?P<rest>.*)$")
PART_RE = re.compile(
    r"^(?:PART|Part)\s*(?P<num>[12]|I{1,2}|ONE|TWO|One|Two)\b\s*[.:\-—]?\s*(?P<rest>.*)$"
    r"|^(?P<num2>[12])\s*\.\s*(?P<rest2>(?:[A-Z][A-Za-z,.'’ -]{4,}))$"
)
PART_TITLE_RE = re.compile(r"initiative|legislature|recall|impeachment", re.IGNORECASE)
PART_ARTICLES = {4, 8}  # art. IV (initiative and referendum; the legislature), art. VIII (recall; impeachment)
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})


def parse_section_number(raw: str) -> str | None:
    """ "14", "2.1"; a numeral OCR garbled ("1l" -> "11", "3Z" -> "32"); None when it cannot be read."""
    raw = raw.strip()
    m = re.fullmatch(r"(\d{1,3})(\.\d{1,2})?", raw)
    if m:
        return m.group(1).lstrip("0") + (m.group(2) or "") or None
    fixed = raw.translate(_DIGIT_FIX)
    m = re.fullmatch(r"(\d{1,3})(\.\d{1,2})?", fixed)
    if m and len(raw) <= 3:
        return m.group(1).lstrip("0") + (m.group(2) or "") or None
    return None


def _base(num: str) -> int:
    m = re.match(r"\d+", num)
    return int(m.group(0)) if m else 0


# ---------------------------------------------------------------------------------------------------------------
# editorial matter and the facts kept from it

_DATE = (
    r"(?P<mon>Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*\s*[.,]*\s*(?P<day>\d{1,2})(?:st|nd|rd|th)?"
    r"\s*[.,]*\s*(?P<year>1[89]\d\d|20\d\d)(?!\d)"
)
ELECTION_DATE_RE = re.compile(
    r"(?:election|elec\s*tion|dection|vote|approved\s+at\s+(?:a\s+)?(?:regular|special|general)\s+\S+)[^0-9;()]{0,40}?" + _DATE,
    re.IGNORECASE,
)
EFFECTIVE_RE = re.compile(r"\s*[;,.]?\s*(?:effective|eff\.)\s*" + _DATE, re.IGNORECASE)
_MON = r"(?P<mon>Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*"
ELECTION_DAY_OF_RE = re.compile(
    r"(?:election|Election)[^0-9;()]{0,30}?(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+da[yv]\s+o[f]?\s+"
    + _MON
    + r"\s*[.,]*\s*(?P<year>1[89]\d\d|20\d\d)",
    re.IGNORECASE,
)
PROP_RE = re.compile(r"Proposition\s+(?:No\.\s*)?(\d{3})", re.IGNORECASE)
_ACTION_RE = re.compile(r"\b(added|amended|amendment|repealed|renumbered|adopted|reenacted)\b", re.IGNORECASE)

PAREN_NOTE_RE = re.compile(
    r"\(\s*(?:Amend-?\s*ments?|Amended|Added|Repealed|Section|Sections|Article|As\s+amended|Initiated|Referred"
    r"|Adopted|Approved|Submitted|Renumbered|This)\b[^()]{0,700}?(?:1[89]\d\d|20\d\d)[^()]{0,80}?(?:\)\.?|$)",
)
TRAILING_HISTORY_RE = re.compile(
    r"(?:(?<=[.;:)\]\"”’'])|^|(?<=\n))\s*(?:"
    r"(?:As\s+amended|Added|Amended|Repealed|Renumbered|Reenacted|Adopted)\s*(?:[,.:;]\s*|\s+(?=by\b|election|General|initiative))"
    r"(?:by\s+|as\s+)?(?:the\s+)?(?:initiative|Initiative|election|elec|dection|General|general|special|Special"
    r"|Proposition|Laws|amendment|referendum|people|Nov|Sept|June|May)"
    r"|(?:Added|Amended)election"
    r"|Amend-?\s*ment\s+(?:approved|referred|initiated|submitted|adopted)"
    r"|NOTE\b|Note\s*[:.\-—]"
    r")",
)
NOTE_LINE_RE = re.compile(
    r"^\(?\s*(?:NOTE\b|Note\s*[:.\-—]|Former\s+(?:Article|Anicle|Section|section|art)|Formerly\b|Editor'?s?\s+note"
    r"|Heading\s+change|Section\s+\d+\S*\s+(?:was\s+)?renumbered|Sections?\s+[\d\s,and-]+(?:were|was)\s)"
)
FOOTNOTE_RE = re.compile(r"^(?:\*|†|‡)\s*[A-Z]")  # a footnote line; "* officers" is a speck on the scan


@dataclass
class Facts:
    added: list[str] = field(default_factory=list)
    amended: list[str] = field(default_factory=list)
    repealed: list[str] = field(default_factory=list)
    renumbered: list[str] = field(default_factory=list)
    by_initiative: list[str] = field(default_factory=list)
    propositions: list[int] = field(default_factory=list)

    def all_dates(self) -> list[str]:
        return sorted(set(self.added + self.amended + self.repealed + self.renumbered))

    def merge(self, other: Facts) -> None:
        for name in ("added", "amended", "repealed", "renumbered", "by_initiative", "propositions"):
            mine = getattr(self, name)
            for v in getattr(other, name):
                if v not in mine:
                    mine.append(v)


def _iso(m: re.Match[str]) -> str | None:
    mon = MONTHS.get(m.group("mon")[:3].lower())
    day, year = int(m.group("day")), int(m.group("year"))
    if mon is None or not 1 <= day <= 31:
        return None
    return f"{year:04d}-{mon:02d}-{day:02d}"


def parse_history(text: str) -> Facts:
    """The facts in an amendment history: election dates by action, initiative or not, proposition numbers."""
    facts = Facts()
    text = re.sub(r"\s+", " ", text)
    action = None
    pos = 0
    initiative_ctx = False
    found = sorted([*ELECTION_DATE_RE.finditer(text), *ELECTION_DAY_OF_RE.finditer(text)], key=lambda m: m.start())
    for m in found:
        before = text[pos : m.start()]
        acts = _ACTION_RE.findall(before)
        if acts:
            a = acts[-1].lower()
            action = {"amendment": "amended", "adopted": "added", "reenacted": "added"}.get(a, a)
        if re.search(r"initiat", before, re.IGNORECASE):
            initiative_ctx = True
        elif acts or re.search(r"referred|legislature", before, re.IGNORECASE):
            initiative_ctx = False
        pos = m.end()
        iso = _iso(m)
        if iso is None:
            continue
        eff = EFFECTIVE_RE.match(text, m.end())
        if eff is not None and (eiso := _iso(eff)) is not None:
            # an election year one OCR'd digit off its effective date's ("November 5, 1963; effective December 4,
            # 1968"): the effective date, weeks after the election, settles it
            ey = int(eiso[:4]) if eiso[5:7] >= iso[5:7] else int(eiso[:4]) - 1
            if ey != int(iso[:4]) and sum(a != b for a, b in zip(str(ey), iso[:4])) == 1:
                iso = f"{ey:04d}{iso[4:]}"
        # an "approved at ... election" note with no action word is an amendment of the section
        bucket = getattr(facts, action or "amended")
        if iso not in bucket:
            bucket.append(iso)
        if initiative_ctx and iso not in facts.by_initiative:
            facts.by_initiative.append(iso)
    for p in PROP_RE.findall(text):
        if int(p) not in facts.propositions:
            facts.propositions.append(int(p))
    return facts


def strip_editorial(body: str) -> tuple[str, str]:
    """Split a section's text into (the Constitution's words, the editorial matter printed with them)."""
    notes: list[str] = []

    def take(m: re.Match[str]) -> str:
        notes.append(m.group(0))
        return " "

    body = PAREN_NOTE_RE.sub(take, body)
    m = TRAILING_HISTORY_RE.search(body)
    if m:
        notes.append(body[m.start() :])
        body = body[: m.start()]
    return body.strip(), "\n".join(notes)


# ---------------------------------------------------------------------------------------------------------------
# sections


@dataclass
class Section:
    article: str  # "4", "6.1", "preamble"
    article_printed: str
    article_title: str
    part: str | None
    part_printed: str | None
    part_title: str | None
    section: str  # "1", "2.1", "14a"; "0" for an article's words before its first section
    section_printed: str | None  # "Section 1." / "Sec. 1" / "§ 1" / "First" as printed; None when unnumbered
    section_title: str = ""
    lines: list[Line] = field(default_factory=list)
    title_lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    repaired_number: bool = False
    repeat: int = 1
    labelled: bool = False  # a "Section N." line seen (under a "§ N." catchline)
    agreement: str | None = None  # the readings that agree on the text ("glm-ocr+deepseek-ocr-2"), where combined
    # filled by finish()
    text: str = ""
    facts: Facts = field(default_factory=Facts)
    status: str = "in force"

    @property
    def pages(self) -> list[int]:
        return sorted({x.page for x in self.lines})

    @property
    def key(self) -> tuple[str, str | None, str]:
        return (self.article, self.part, self.section)

    def relpath(self) -> str:
        if self.article == "preamble":
            return "preamble.md"
        p = f"article-{self.article}/"
        if self.part:
            p += f"part-{self.part}/"
        p += f"section-{self.section}"
        if self.repeat > 1:
            p += f"-printing-{self.repeat}"
        return p + ".md"


@dataclass
class Article:
    number: str
    printed: str
    title: str
    page: int
    notes: list[str] = field(default_factory=list)
    facts: Facts = field(default_factory=Facts)
    repealed: bool = False


@dataclass
class Edition:
    node: str
    year: int
    title: str
    sections: list[Section]
    articles: list[Article]
    pages_read: tuple[int, int] | None
    source: dict[int, str]
    quality: dict[int, float]
    repairs: list[str]
    dropped_notes: int
    end_marker: str | None
    appendix: list[str]
    page_choice: str = ""
    combination: Combination | None = None


_PREAMBLE_TEXT = re.compile(
    r"grateful\s+to\s+Almighty|Almighty\s+God|do\s+ordain\s+this|W[eo]\s*,?\s+the\s+people\s+of\s+the\s+State", re.IGNORECASE
)
_DOT_LEADER = re.compile(r"\.{4,}|·{3,}|(?:\.\s){4,}|…")
END_RE = re.compile(
    r"^(?:THE\s+)?CONSTITUTION\s+OF\s+THE\s+UNITED\s+STATES"
    r"|^Constitution\s+of\s+the\s+United\s+States\s*(?:of\s+America)?\s*$"
    r"|^APPENDIX\b|^INDEX\b|^Index\s+to\b|^GENERAL\s+INDEX|^CONTENTS\s*$|^TABLE\s+OF\s+CONTENTS"
    r"|^(?:THE\s+)?(?:ARIZONA\s+)?ENABLING\s+ACT\b|^Compiled\s+and\s+Published"
    r"|^PROPOSED\s+(?:CONSTITUTIONAL\s+)?AMENDMENTS?|^AMENDMENTS\s+TO\s+(?:THE\s+)?(?:U\.\s?S\.|CONSTITUTION\s+OF\s+THE)"
    r"|^AN\s+ACT\s*$|^Be\s+it\s+enacted|^To\s+enable\s+the\s+people\s+of\s+New\s+Mexico"
    r"|^W[eo],?\s+the\s+People\s+of\s+the\s+United\s+States|^ARTICLE\s+I\.?\s*\[THE\s+LEGISLATIVE"
)
_END_SQUEEZED = ("constitutionoftheunitedstates", "theconstitutionoftheunitedstates", "wethepeopleoftheunitedstates")


def is_end_marker(text: str) -> bool:
    """A line that begins what an edition prints after the Constitution (index, appendix, U.S. Constitution...)."""
    t = text.strip()
    if _DOT_LEADER.search(t):
        return False
    if END_RE.match(t):
        return True
    # the same with the text layer's spaces lost ("CONSTITUTIONOFTHE UNITED STATES", "Wethe People of the United")
    sq = re.sub(r"[^a-z]", "", t.lower())
    if sq.startswith("wethepeopleoftheunitedstates") or "delegateswhoconvenedatthefederal" in sq:
        return True  # the U.S. Constitution, or the 2015 edition's introduction to it
    if "arizonasstatesymbols" in sq and len(t) <= 60:
        return True  # 2015: the state symbols page after art. XXX
    # a heading line, not "The Constitution of the United States is the supreme law" (art. II, sec. 3)
    return sq in ("constitutionoftheunitedstates", "theconstitutionoftheunitedstates", "theunitedstatesconstitution") or (
        sq.startswith(_END_SQUEEZED[:2]) and sq.endswith("ofamerica") and len(sq) <= 45
    )


_APPENDIX_NAMES = [
    # the act's own enacting words, not an index entry or a reference to it
    ("Enabling Act", re.compile(r"To\s+enable\s+the\s+people\s+of\s+New\s+Mexico|^Be\s+it\s+enacted\s+by\s+the\s+Senate", re.I)),
    ("Constitution of the United States", re.compile(r"CONSTITUTION\s+OF\s+THE\s+UNITED\s+STATES\s*$", re.IGNORECASE)),
    ("index", re.compile(r"^INDEX\b|^Index\s+to\b")),
    ("appendix of superseded provisions", re.compile(r"^APPENDIX\b")),
    ("proposed amendments", re.compile(r"^PROPOSED\s+(?:CONSTITUTIONAL\s+)?AMENDMENTS?", re.IGNORECASE)),
]


def find_body(lines: list[Line]) -> tuple[int, int, str | None]:
    """Indices [start, end) of the Constitution's own text: from the Preamble to the end of the last article."""
    start = None
    for i, x in enumerate(lines):
        if _PREAMBLE_TEXT.search(x.text) and not _DOT_LEADER.search(x.text):
            # the Preamble's words, not a contents line; begin at its heading if one is just above
            start = i
            for j in (i - 1, i - 2):
                if j >= 0 and len(lines[j].text) <= 25 and re.search(r"AMB|amb|A1ffi|MBLE", lines[j].text):
                    start = j
                    break
            break
    if start is None:
        for i, x in enumerate(lines):
            m = ARTICLE_RE.match(x.text)
            if m and m.group("num") and parse_article_number(m.group("num")) == ("1", "I"):
                start = i
                break
    if start is None:
        return 0, 0, None
    for i in range(start + 1, len(lines)):
        t = lines[i].text.strip()
        if is_end_marker(t):
            end = i
            # the appendix's own heading lines just above ("PREAMBLE" over the U.S. Preamble)
            while end - 1 > start and end > i - 4 and _is_titleish(lines[end - 1].text) and len(lines[end - 1].text) <= 60:
                if ARTICLE_RE.match(lines[end - 1].text) or SECTION_RE.match(lines[end - 1].text):
                    break
                end -= 1
            return start, end, t
    return start, len(lines), None


def _is_titleish(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    if not letters or len(text) > 90:
        return False
    upper = sum(1 for c in letters if c.isupper()) / len(letters)
    return upper >= 0.7


def _uc_start(text: str) -> bool:
    return bool(text) and text[0].isupper()


def _title_rest_ok(rest: str) -> bool:
    if not rest:
        return True
    if re.match(r"^(?:of|and|or|,|section|Section|Sec\b|Part\b|PART\b|part\b)", rest) or rest[0].islower():
        return False
    if _is_titleish(rest):
        return True
    return len(rest) <= 60 and len(rest.split()) <= 8 and not rest.endswith((",", ";"))


# the articles' titles as the 2015 edition's contents list them (23 and 24 were both prohibition articles, and
# print as "Repeal" once repealed; 6.1 was "Commission on Judicial Qualifications" before 1988)
ARTICLE_TITLES: dict[str, list[str]] = {
    "1": ["State Boundaries"],
    "2": ["Declaration of Rights"],
    "3": ["Distribution of Powers"],
    "4": ["Legislative Department"],
    "5": ["Executive Department"],
    "6": ["Judicial Department"],
    "6.1": ["Commission on Judicial Conduct", "Commission on Judicial Qualifications"],
    "7": ["Suffrage and Elections"],
    "8": ["Removal from Office"],
    "9": ["Public Debt, Revenue, and Taxation"],
    "10": ["State and School Lands"],
    "11": ["Education"],
    "12": ["Counties"],
    "13": ["Municipal Corporations"],
    "14": ["Corporations Other Than Municipal"],
    "15": ["The Corporation Commission"],
    "16": ["Militia"],
    "17": ["Water Rights"],
    "18": ["Labor"],
    "19": ["Mines"],
    "20": ["Ordinance"],
    "21": ["Mode of Amending"],
    "22": ["Schedule and Miscellaneous"],
    "23": ["Prohibition", "Repeal"],
    "24": ["Prohibition", "Receiving or Possessing Intoxicating Liquors", "Repeal"],
    "25": ["Right to Work"],
    "26": ["Right of Licensed Real Estate Brokers and Salesmen to Prepare Instruments Incident to Property Transactions"],
    "27": ["Regulation of Public Health, Safety and Welfare", "Regulation of Health, Safety and Welfare"],
    "28": ["English as the Official Language"],
    "29": ["Public Retirement Systems"],
    "30": ["Marriage"],
}


def title_article(title: str, current: str | None = None) -> str | None:
    """The article a printed title names, read loosely (OCR), or None. Of two articles with the title (23 and 24),
    the first after ``current``."""
    n = _norm_head(title)
    if len(n) < 4:
        return None
    scored: list[tuple[float, float, str]] = []
    for num, names in ARTICLE_TITLES.items():
        r = 0.0
        for name in names:
            h = _norm_head(name)
            # a long title may print over two lines: compare against its opening
            r = max(r, SequenceMatcher(None, n, h[: max(len(n), 12)] if len(n) < len(h) else h).ratio())
        if r >= 0.8:
            scored.append((r, float(num), num))
    if not scored:
        return None
    top = max(r for r, _, _ in scored)
    cands = sorted((f, num) for r, f, num in scored if r >= top - 0.05)
    after = [num for f, num in cands if current is None or f > float(current)]
    return after[0] if after else cands[0][1]


def match_article_heading(
    text: str, next_text: str, current: str | None, current_title: str | None = None
) -> tuple[tuple[str, str], str, int, bool] | None:
    """An article heading: ((number, printed), the title on the same line, lines used past this one, number repaired).

    The number is read from the title where it names an article (OCR garbles numerals far more than words), else
    from the numeral, which must follow the current article (up to three on, for articles a scan lost); a garbled
    numeral in a heading-shaped line is read as the next article."""
    text = re.sub(r"^[\W_]*(?:\d\s+)?", "", text)
    text = re.sub(r"^(\w)\.+(?=[A-Z])", r"\1", text)
    if _DOT_LEADER.search(text) or len(text) > 90:
        return None
    m = ARTICLE_RE.match(text)
    if not m:
        return None
    raw, rest, consumed = m.group("num"), m.group("rest").strip(), 0
    if len(rest) <= 2 and not rest.isalnum():
        rest = ""
    if len(rest) == 1:
        rest = ""
    if not raw and 0 < len(rest) <= 3 and not _title_shaped(rest):
        raw, rest = rest, ""  # "ARTICLE i6": a numeral the class above does not cover
    if not raw:
        nm = _ROMAN_ONLY.match(next_text)
        if nm is not None and not rest:
            raw, consumed = nm.group("num"), 1
        elif not rest and title_article(next_text, current) is not None:
            raw = "?"  # "ARTICLE" alone over "STATE BOUNDARIES": the title names it
        else:
            return None
    if not _title_rest_ok(rest):
        return None
    if text[:1].islower() and text.lower().startswith("article") and rest:
        return None  # "article VI, section 23" in the body
    parsed = parse_article_number(raw)
    cur = _base(current) if current else 0
    expected = cur + 1

    def in_window(p: tuple[str, str]) -> bool:
        b = _base(p[0])
        if current is None:
            return 0 < b <= 31
        return p[0] == f"{cur}.1" or 0 < b - cur <= 3

    title = rest if rest else (next_text if len(next_text) <= 70 else "")
    named = title_article(title, current) if title else None
    if named is not None and (current is None or named == f"{cur}.1" or float(named) > float(current)):
        printed = "VI.I" if named == "6.1" else int_to_roman(int(named))
        return (named, printed), rest, consumed, parsed != (named, printed)
    if named is not None and current is not None and named == current:
        return None  # the article's own title again: a running head
    if parsed is not None and in_window(parsed):
        return parsed, rest, consumed, False
    # a heading's shape: its title on this line or the next
    shaped = len(text) <= 60 and (_title_shaped(rest) if rest else _title_shaped(next_text))
    garbled = re.search(r"[^IVX.\s]", raw) is not None
    if current is not None and cur < 30 and shaped and (parsed is None or garbled):
        return (str(expected), int_to_roman(expected)), rest, consumed, True
    if parsed is None and current is not None and len(text) <= 20 and cur < 30:
        return (str(expected), int_to_roman(expected)), rest, consumed, True
    return None


def _title_shaped(text: str) -> bool:
    """Capitals ("SUFFRAGE AND ELECTIONS.") or title case ("Schedule and Miscellaneous.")."""
    if not text or len(text) > 60:
        return False
    if _is_titleish(text):
        return True
    words = re.findall(r"[A-Za-z]+", text)
    return bool(words) and len(words) <= 8 and all(w[0].isupper() or len(w) <= 3 for w in words)


def catchline_shaped(rest: str, next_text: str, after_next: str = "") -> bool:
    """A compiler's catchline after "Sec. N." rather than the section's first words: short, no verb a sentence of
    the Constitution would open with, and the text starting a fresh sentence on the next line (or on the line after,
    when the catchline wraps)."""
    rest, nxt, nxt2 = rest.strip(), next_text.strip(), after_next.strip()
    verbs = r"\b(?:shall|may|is|are|be|must|hereby|have|has|was|were|not)\b"
    if not rest or len(rest) > 80 or not rest[0].isupper() or not nxt or re.search(verbs, rest):
        return False
    if rest.endswith(","):
        return False
    if nxt[0].isupper() or nxt.startswith(("(", "\u201c", '"')):
        return not rest.endswith("-")
    # a wrapped catchline: a short lowercase tail, then the text
    return len(nxt) <= 45 and not re.search(verbs, nxt) and bool(nxt2) and nxt2[0].isupper()


def parse_edition(lines: list[Line]) -> tuple[list[Section], list[Article], list[str], int]:
    """Segment an edition's body lines into sections. Returns (sections, articles, number repairs, notes dropped)."""
    sections: list[Section] = []
    articles: list[Article] = []
    repairs: list[str] = []
    notes_dropped = 0
    art: Article | None = None
    part: tuple[str, str, str] | None = None  # (number, printed, title)
    cur: Section | None = None
    intro: Section | None = None  # an article's words before its first numbered section
    in_note = False
    catchline_open = False
    prev_num: dict[tuple[str, str | None], int] = {}
    printed_keys: Counter[tuple[str, str | None, str]] = Counter()

    def new_section(num: str, printed: str | None, repaired: bool = False) -> Section:
        assert art is not None
        s = Section(
            art.number, art.printed, art.title,
            part[0] if part else None, part[1] if part else None, part[2] if part else None,
            num, printed, repaired_number=repaired,
        )  # fmt: skip
        printed_keys[s.key] += 1
        s.repeat = printed_keys[s.key]
        sections.append(s)
        return s

    def close_article() -> None:
        nonlocal intro
        if art is None:
            return
        if intro is not None and intro.lines:
            has_numbered = any(s.article == art.number and s.section != "0" for s in sections if s is not intro)
            if not has_numbered:
                intro.section = "1"
                printed_keys[intro.key] += 1
                intro.repeat = printed_keys[intro.key]
            if intro not in sections:
                sections.insert(_intro_index(intro), intro)
        intro = None

    def _intro_index(s: Section) -> int:
        for k, other in enumerate(sections):
            if other.article == s.article:
                return k
        return len(sections)

    preamble = Section("preamble", "", "Preamble", None, None, None, "preamble", None)
    sections.append(preamble)
    cur = preamble
    i = 0
    n = len(lines)
    while i < n:
        x = lines[i]
        t = x.text.strip()
        # --- article heading
        heading = match_article_heading(
            t, lines[i + 1].text.strip() if i + 1 < n else "", art.number if art else None, art.title if art else None
        )
        if heading is not None:
            parsed, rest, consumed, repaired = heading
            if repaired:
                repairs.append(f"p{x.page}: article heading {t!r} read as {parsed[1]}")
            close_article()
            title_parts = [rest.strip(" .-—")] if rest and _is_titleish(rest) else []
            j = i + 1 + consumed
            while j < n and len(title_parts) < 4:
                nt = lines[j].text.strip()
                if (
                    ((am := ARTICLE_RE.match(nt)) is not None and am.group("num"))
                    or SECTION_RE.match(nt)
                    or CATCHLINE_RE.match(nt)
                    or PART_RE.match(nt)
                ):
                    break
                if _is_titleish(nt) or (title_parts and title_parts[-1].endswith(("-", ",", "AND"))):
                    title_parts.append(nt.strip(" .-—"))
                    j += 1
                    continue
                if (
                    not title_parts
                    and len(nt) <= 50
                    and _uc_start(nt)
                    and len(nt.split()) <= 7
                    and (j + 1 < n and (SECTION_RE.match(lines[j + 1].text.strip()) or _uc_start(lines[j + 1].text.strip())))
                    and not nt.endswith((",", ";"))
                ):
                    title_parts.append(nt.strip(" .-—"))
                    j += 1
                break
            title = re.sub(r"\s+", " ", " ".join(title_parts)).strip()
            title = re.sub(r"(\w)- (\w)", r"\1\2", title)
            art = Article(parsed[0], parsed[1], title, x.page)
            if re.search(r"\(?REPEAL", title, re.IGNORECASE):
                art.repealed = True
            articles.append(art)
            part = None
            intro = Section(art.number, art.printed, art.title, None, None, None, "0", None)
            cur = intro
            in_note = False
            catchline_open = False
            i = j
            continue
        if art is None:
            # the Preamble, up to Article I
            if cur is preamble and not (len(t) <= 25 and re.search(r"AMB|amb|A1ffi|MBLE", t) and not preamble.lines):
                preamble.lines.append(x)
            i += 1
            continue
        # --- art. IV parts
        pm = PART_RE.match(t) if _base(art.number) in PART_ARTICLES and art.number.isdigit() else None
        if pm is None and _base(art.number) in PART_ARTICLES and re.fullmatch(r"[12]\s*\.", t) and i + 1 < n:
            if _is_titleish(lines[i + 1].text) or PART_TITLE_RE.search(lines[i + 1].text):
                pm = PART_RE.match(t.replace(" ", "") + " " + lines[i + 1].text.strip())
                if pm is not None:
                    i += 1
        if pm and pm.group("num2"):
            rest2 = pm.group("rest2") or ""
            # "1. INITIATIVE AND REFERENDUM" or "1. Initiative and Referendum." (1917-1951); not a numbered list item
            if not (_is_titleish(rest2) or (_title_shaped(rest2) and PART_TITLE_RE.search(rest2))):
                pm = None
        if pm:
            num = pm.group("num") or pm.group("num2")
            rest = (pm.group("rest") or pm.group("rest2") or "").strip(" .-—")
            pnum = {"I": "1", "II": "2", "ONE": "1", "TWO": "2", "One": "1", "Two": "2"}.get(num, num)
            if not rest and i + 1 < n and _is_titleish(lines[i + 1].text):
                rest = lines[i + 1].text.strip(" .-—")
                i += 1
            if pnum in ("1", "2") and (part is None or part[0] != pnum):
                part = (pnum, t.split(".")[0].strip() if t.upper().startswith("PART") else f"{pnum}.", rest)
                if intro is not None and intro.lines and intro not in sections:
                    sections.append(intro)
                intro = None
                cur = None
                in_note = False
                catchline_open = False
                i += 1
                continue
        # --- section headings
        sm = SECTION_RE.match(t)
        cm = CATCHLINE_RE.match(t)
        om = ORDINAL_RE.match(t) if _base(art.number) == 20 else None
        head = None
        if cm:
            head = ("catch", cm.group("num"), cm.group("rest"), f"§ {cm.group('num')}")
        elif sm:
            head = ("sec", sm.group("num"), sm.group("rest"), t[: sm.start("num")].strip() + " " + sm.group("num"))
        elif om:
            head = ("ord", str(ORDINALS.index(om.group("num").lower()) + 1), om.group("rest"), om.group("num"))
        if head is not None:
            kind, raw, rest, printed = head
            pkey = (art.number, part[0] if part else None)
            prev = prev_num.get(pkey, 0)
            num = parse_section_number(raw) if kind != "ord" else raw
            if (
                part is not None
                and part[0] == "1"
                and num == "1"
                and prev > 1
                and kind != "catch"
                and not (cur is not None and cur.section == "1")
            ):
                # part 2's heading lost to the scan: the numbering starts again
                part = ("2", "", "")
                repairs.append(f"p{x.page}: art. {art.printed} part 2 begins at {printed!r} (heading not read)")
                pkey = (art.number, "2")
                prev = 0
            repaired = False
            accept = True
            if num is None:
                num = str(prev + 1)
                repaired = True
                repairs.append(f"p{x.page}: {printed!r} read as {art.printed}{'/' + part[0] if part else ''} sec. {num}")
            else:
                b = _base(num)
                same = cur is not None and cur.article == art.number and cur.section == num
                if same:
                    pass
                elif b == prev and num != str(prev):
                    pass  # 14a, 2.1 after 2
                elif b == prev and cur is not None and cur.section != num:
                    pass  # a printed repeat of the same number
                elif b > prev and b - prev <= 6:
                    pass
                elif b == 1 and prev > 1:
                    pass  # an article heading lost to the scan: numbering restarts
                elif kind != "ord" and 0 < prev + 1 != b and len(raw) <= 2 and re.search(r"[^0-9]", raw) is None and b > prev:
                    pass
                else:
                    # out of sequence: a reference at a line start ("Sec. 5 of this article"), not a heading
                    accept = False
            if accept and kind == "sec" and not re.match(r"^\s*$|^[A-Z(\"'“0-9]|^[a-z]", rest or " "):
                accept = False
            if accept and kind == "sec" and rest and re.match(r"^(?:of|and|or|to|in|is|shall|thereof)\b", rest):
                accept = False
            if accept:
                in_note = False
                # the "Section N." line under a "§ N. catchline", or an ordinal printed twice (catchline + text):
                # one section
                body_so_far = " ".join(y.text for y in cur.lines).strip() if cur is not None else ""
                unfinished = not re.search(r"[.:]\s*$", body_so_far)
                if (
                    cur is not None
                    and cur.article == art.number
                    and cur.section == num
                    and (cur.part == (part[0] if part else None))
                    and (
                        catchline_open
                        or not body_so_far
                        or (
                            kind == "sec"
                            and (cur.section_printed or "").startswith("§")
                            and not cur.labelled
                            and len(body_so_far) < 250
                            and unfinished
                        )
                        or (kind == "ord" and len(body_so_far) < 90 and unfinished)
                    )
                ):
                    if not catchline_open and cur.lines:
                        cur.title_lines.extend(y.text for y in cur.lines)
                        cur.lines.clear()
                    catchline_open = False
                    if kind != "catch":
                        cur.labelled = True
                        cur.section_printed = printed if cur.section_printed is None else cur.section_printed
                    if rest:
                        cur.lines.append(Line(x.page, rest))
                    i += 1
                    continue
                if intro is not None and intro.lines and intro not in sections:
                    sections.append(intro)
                intro = None
                cur = new_section(num, printed, repaired)
                prev_num[pkey] = max(prev, _base(num))
                if kind == "catch":
                    catchline_open = True
                    if rest:
                        cur.title_lines.append(rest)
                elif (
                    rest
                    and kind == "sec"
                    and catchline_shaped(rest, lines[i + 1].text if i + 1 < n else "", lines[i + 2].text if i + 2 < n else "")
                ):
                    # 1977-1986 print the catchline after the label: "Sec. 2. Political power; purpose of government"
                    cur.title_lines.append(rest)
                    catchline_open = True
                elif rest:
                    cur.lines.append(Line(x.page, rest))
                else:
                    cur.lines.append(Line(x.page, ""))
                i += 1
                continue
        # --- open catchline: continue it while the last line ends mid-phrase
        if catchline_open and cur is not None:
            last = cur.title_lines[-1] if cur.title_lines else ""
            if (
                not cur.title_lines
                or last.endswith(("-", ",", ";", " and", " or", " of", " the"))
                or (t[:1].islower() and len(t) <= 45 and not any(y.text.strip() for y in cur.lines))
            ):
                cur.title_lines.append(t)
                cur.lines.append(Line(x.page, "")) if not cur.lines else None
                i += 1
                continue
            catchline_open = False
        # --- editorial notes and footnotes
        if FOOTNOTE_RE.match(t) and not in_note:
            notes_dropped += 1
            (cur or intro or art).notes.append(t)
            i += 1
            continue
        if NOTE_LINE_RE.match(t):
            in_note = True
        if in_note:
            notes_dropped += 1
            target = cur if cur is not None else intro
            if target is not None:
                target.notes.append(t)
            else:
                art.notes.append(t)
            i += 1
            continue
        target = cur if cur is not None else intro
        if target is None:
            intro = Section(
                art.number, art.printed, art.title,
                part[0] if part else None, part[1] if part else None, part[2] if part else None, "0", None,
            )  # fmt: skip
            target = intro
            cur = intro
        if (
            target is not intro
            and target.section_printed
            and not target.title_lines
            and not any(y.text.strip() for y in target.lines)
            and (
                re.fullmatch(r"\[[^\]]{3,120}\]\.?", t)
                or catchline_shaped(t, lines[i + 1].text if i + 1 < n else "", lines[i + 2].text if i + 2 < n else "")
            )
        ):
            # a catchline on its own line under "Sec. N." (1977-1986; bracketed in art. IV pt. 1)
            target.title_lines.append(t.strip("[]. "))
            catchline_open = not t.startswith("[")
            i += 1
            continue
        target.lines.append(x)
        i += 1
    close_article()
    sections = [s for s in sections if s.lines or s.title_lines or s.notes]
    return sections, articles, repairs, notes_dropped


# ---------------------------------------------------------------------------------------------------------------
# text cleanup


def build_vocab(texts: list[str]) -> Counter[str]:
    vocab: Counter[str] = Counter()
    for t in texts:
        for w in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", t):
            vocab[w.lower()] += 1
    return vocab


_SUBSECTION = re.compile(r"^(?:\(\s*\w{1,4}\s*\)|\d{1,2}\s*\.\s|[A-Z]\.\s|First\.|Second\.|Third\.)")


def reflow(lines: list[str], vocab: Counter[str]) -> str:
    """Join printed lines into paragraphs: hyphenated breaks joined (kept when the corpus prints the compound), a new
    paragraph at a subsection marker or after a short line that ends a sentence."""
    paras: list[str] = []
    cur = ""
    prev_len = 0
    widths = [len(x) for x in lines if x.strip()]
    full = statistics.median(widths) if widths else 60
    for raw in lines:
        x = re.sub(r"\s+", " ", raw).strip()
        if not x:
            continue
        x = re.sub(r"\(\s+(\w{1,4})\s*\)", r"(\1)", x)
        if cur and (_SUBSECTION.match(x) or (prev_len < 0.7 * full and re.search(r"[.:;]\s*$", cur))):
            paras.append(cur)
            cur = ""
        if not cur:
            cur = x
        elif cur.endswith("-") and x[:1].islower():
            m1 = re.search(r"([A-Za-z]+)-$", cur)
            m2 = re.match(r"([a-z]+)", x)
            if m1 and m2:
                joined = (m1.group(1) + m2.group(1)).lower()
                hyph = (m1.group(1) + "-" + m2.group(1)).lower()
                cur = cur[:-1] + x if vocab[joined] >= vocab[hyph] else cur + x
            else:
                cur = cur[:-1] + x
        else:
            cur = cur + " " + x
        prev_len = len(x)
    if cur:
        paras.append(cur)
    return "\n\n".join(paras).strip()


def finish(s: Section, vocab: Counter[str]) -> None:
    """Split the editorial matter from the words, keep its facts, and set the text and status."""
    raw = "\n".join(x.text for x in s.lines)
    body, notes = strip_editorial(raw)
    title = re.sub(r"\s+", " ", " ".join(s.title_lines)).strip()
    title = re.sub(r"(\w)- (\w)", r"\1\2", title)
    tbody, tnotes = strip_editorial(title)
    if tnotes and not tbody:
        title = ""
    s.section_title = title.strip(" .")
    history = "\n".join([notes, tnotes, *s.notes])
    s.facts = parse_history(history)
    s.text = reflow(body.split("\n"), vocab)
    plain = re.sub(r"[^a-z]", "", s.text.lower())
    if (
        not plain
        or len(plain) < 300
        and re.fullmatch(r"(?:sections?[\da-z]*)?(?:and[\da-z]*)?(?:relating\w*)?.{0,80}repealed", plain)
    ) and (s.facts.repealed or re.search(r"repeal", raw + title, re.IGNORECASE)):
        s.status = "repealed"
        s.text = ""
    elif re.match(r"^Repealed\b", s.section_title) and len(plain) < 40:
        s.status = "repealed"
        s.text = ""


# ---------------------------------------------------------------------------------------------------------------
# editions


def read_manifest(pdf_dir: Path) -> dict[str, str]:
    titles: dict[str, str] = {}
    if not (pdf_dir / MANIFEST).exists():
        return dict(TITLES)
    with open(pdf_dir / MANIFEST, encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) >= 2:
                titles[row[0].strip()] = row[1].strip()
    return titles


def edition_nodes(pdf_dir: Path) -> dict[str, tuple[int, str]]:
    """node -> (edition year, title) for the 31 printed editions."""
    out: dict[str, tuple[int, str]] = {}
    for node, title in read_manifest(pdf_dir).items():
        m = TITLE_RE.match(title)
        if m and (pdf_dir / f"{node}.pdf").exists():
            out[node] = (int(m.group(1)), title)
    return dict(sorted(out.items(), key=lambda kv: kv[1][0]))


def appendix_found(lines: list[Line], end: int) -> list[str]:
    names = []
    for name, rx in _APPENDIX_NAMES:
        if any(rx.search(x.text) for x in lines[end:]):
            names.append(name)
    return names


def edition_from_lines(
    node: str, year: int, title: str, raw: list[Line], source: dict[int, str], quality: dict[int, float], choice: str
) -> tuple[Edition, list[Line]]:
    lines = strip_running_heads(raw)
    start, end, marker = find_body(lines)
    body = lines[start:end]
    sections, articles, repairs, dropped = parse_edition(body)
    ed = Edition(
        node, year, title, sections, articles, NODE_PAGES.get(node), source, quality, repairs, dropped, marker,
        appendix_found(lines, end), choice,
    )  # fmt: skip
    return ed, body


def read_edition(
    node: str, year: int, title: str, pdf_dir: Path, ocr_dir: Path | None, cache_dir: Path | None = None
) -> tuple[Edition, list[Line]]:
    best: tuple[int, Edition, list[Line]] | None = None
    for choice, margin in PAGE_CHOICES.items():
        raw, source, quality = read_edition_pages(node, pdf_dir, ocr_dir, cache_dir, margin)
        ed, body = edition_from_lines(node, year, title, raw, source, quality, choice)
        sections = ed.sections
        score = sum(1 for s in sections if s.repeat == 1) - sum(1 for s in sections if s.repeat > 1)
        # the OCR reads the words better: the text layer has to parse into clearly more sections to win
        if best is None or score > best[0] * 1.02 + 2:
            best = (score, ed, body)
        if ocr_dir is None:
            break
    assert best is not None
    return best[1], best[2]


# ---------------------------------------------------------------------------------------------------------------
# vision-model readings (the azlex-vlm-reread rule: a reading is used only where a second reading confirms it)

# reader -> its run directory under --vlm-dir; files are <node>_pNNNN.txt (1-based PDF page)
VLM_RUNS = {
    "glm-ocr": ("glm-ocr-c1", "glm-ocr-c2"),  # c1: 1912 and 1956; c2: 1917-1951
    "deepseek-ocr-2": ("deepseek-ocr-2-c1", "deepseek-ocr-2-c2"),
}
# pages a reader failed on, read by the other model alone
VLM_BAD_PAGES = {
    ("deepseek-ocr-2", "102898", 5),  # DeepSeek looped on a caption (Chinese figure labels, no text)
    ("deepseek-ocr-2", "181375", 50),  # a blank page, read as "1" (GLM gave nothing)
}
AGREE = 0.97  # letters-only similarity at which two readings of a section agree
AGREE_LONE = 0.90  # the lower bar for one model against Tesseract where the other model has no reading of a page


def vlm_page_lines(text: str) -> list[str]:
    """A model's page as lines: grounding tags, HTML and markdown marks dropped."""
    from azlex_tools.ocr.vlm import plain

    text = re.sub(r"<\|ref\|>.*?<\|/ref\|>", "", text, flags=re.S)  # DeepSeek's region labels ("text", "title")
    text = plain(text)
    text = re.sub(r"\*\*|__|`", "", text)
    return [re.sub(r"\s+", " ", x).strip(" |") for x in text.splitlines() if x.strip(" |\t")]


def read_vlm_pages(node: str, vlm_dir: Path, reader: str) -> tuple[list[Line], dict[int, str], dict[int, float]]:
    files = sorted(f for run in VLM_RUNS[reader] for f in (vlm_dir / run).glob(f"{node}_p[0-9][0-9][0-9][0-9].txt"))
    lines: list[Line] = []
    source: dict[int, str] = {}
    quality: dict[int, float] = {}
    first, last = NODE_PAGES.get(node, (1, 9999))
    for f in files:
        pno = int(f.stem.rsplit("_p", 1)[1])
        if not first <= pno <= last or pno in SKIP_PAGES.get(node, set()) or (reader, node, pno) in VLM_BAD_PAGES:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if len(re.findall(r"[\u4e00-\u9fff]", text)) > 0.2 * max(1, len(text)):
            continue  # caption drift: no text of the page
        page = vlm_page_lines(text)
        source[pno] = reader
        quality[pno] = round(text_quality(page), 3)
        lines.extend(Line(pno, x) for x in page)
    return lines, source, quality


def letters_similarity(a: str, b: str) -> float:
    """SequenceMatcher ratio of two texts as letters only, casefolded."""
    sa, sb = re.sub(r"[^a-z]", "", a.lower()), re.sub(r"[^a-z]", "", b.lower())
    if not sa and not sb:
        return 1.0
    m = SequenceMatcher(None, sa, sb, autojunk=False)
    if m.real_quick_ratio() < AGREE_LONE or m.quick_ratio() < AGREE_LONE:
        return min(m.real_quick_ratio(), m.quick_ratio())
    return m.ratio()


@dataclass
class Combination:
    """How an edition's sections came out of its readings: counts by source, and the repaired numbers settled."""

    by_source: Counter[str] = field(default_factory=Counter)
    settled_numbers: list[str] = field(default_factory=list)
    unsettled_numbers: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # sections only the models' structure has (both agreeing)


_CITATION = re.compile(r"\b\d+ Ariz\.|\bAriz\. \d|\bPac\. ?\d|\bP\. ?2d\b| v\. [A-Z]")


def _witness(t: Section, model: Edition) -> Section | None:
    """The model's reading of a Tesseract section: a model section on the same pages with the same number (any
    number, where Tesseract's was repaired), the one reading closest. Matched by page and number, not article: a
    model's layout pass can set a page's headings out of order, so its articles are not to be trusted."""
    pages = set(t.pages)
    cands = [
        m for m in model.sections
        if m.text and set(m.pages) & pages and (t.repaired_number or m.section == t.section)
        and m.article != "preamble" if t.article != "preamble"
    ] if t.article != "preamble" else [m for m in model.sections if m.article == "preamble"]  # fmt: skip
    if not cands:
        return None
    return max(cands, key=lambda m: letters_similarity(m.text, t.text))


def combine_readings(tess: Edition, models: dict[str, Edition]) -> Combination:
    """Replace the text of the Tesseract edition's sections with the vision models' where readings confirm each
    other (the structure, and so the section ids, stay Tesseract's).

    1. The two models agree on a section's text (letters, >= AGREE): the GLM text.
    2. Else the best confirmed pair: a model confirmed by Tesseract (that model's text).
    3. Where a page has only one model's reading, that model is used if it agrees with Tesseract at AGREE_LONE.
    Otherwise the Tesseract text stays (source "tesseract"). A section number Tesseract repaired by sequence is
    settled where both models' readings of it print the same number."""
    out = Combination()
    order = [r for r in ("glm-ocr", "deepseek-ocr-2") if r in models]
    lone_pages = {p for p in tess.source if sum(1 for r in order if p in models[r].source) == 1}
    secs = tess.sections
    strict = tess.node in DROP_SMALL_TYPE

    def neighbours(k: int) -> tuple[int, int]:
        """The numbers of the sections before and after the k-th in its article and part (0 / 999 at the ends)."""
        t = secs[k]
        same = [j for j, o in enumerate(secs) if o.article == t.article and o.part == t.part and o.section != "0"]
        before = [_base(secs[j].section) for j in same if j < k and not secs[j].repaired_number]
        after = [_base(secs[j].section) for j in same if j > k and not secs[j].repaired_number]
        return (before[-1] if before else 0), (after[0] if after else 999)

    for k, t in enumerate(secs):
        # the base reading: Tesseract's, or the text layer where the edition's pages came from it
        base = "text layer" if t.pages and all(tess.source.get(p, "").startswith("text layer") for p in t.pages) else "tesseract"
        if not t.text:
            t.agreement = base
            out.by_source[base] += 1
            continue
        w = {r: _witness(t, models[r]) for r in order}
        g, d = w.get("glm-ocr"), w.get("deepseek-ocr-2")
        chosen: Section | None = None
        agreement = base
        if (
            g is not None
            and d is not None
            and letters_similarity(g.text, d.text) >= AGREE
            # 1939: the models read the small-type case annotations the text layer leaves out, so there a model's
            # text is used only where the text layer itself confirms it (rule 2), and never with a citation in it
            and not strict
        ):
            chosen, agreement = g, "glm-ocr+deepseek-ocr-2"
        else:
            for r in order:
                m = w[r]
                if strict and m is not None and _CITATION.search(m.text) and not _CITATION.search(t.text):
                    continue
                if m is not None and letters_similarity(m.text, t.text) >= AGREE:
                    chosen, agreement = m, f"{base}+{r}"
                    break
            if chosen is None and g is not None and set(t.pages) & lone_pages:
                if letters_similarity(g.text, t.text) >= AGREE_LONE:
                    chosen, agreement = g, f"{base}+glm-ocr"
        if t.repaired_number:
            name = f"art. {t.article_printed}{' pt. ' + t.part if t.part else ''} sec. {t.section} ({t.section_printed})"
            if (
                g is not None and d is not None and agreement == "glm-ocr+deepseek-ocr-2"
                and g.section == d.section and not g.repaired_number and not d.repaired_number
                and neighbours(k)[0] < _base(g.section) < neighbours(k)[1]
            ):  # fmt: skip
                if g.section != t.section:
                    name += f" -> {g.section}"
                    t.section = g.section
                t.section_printed = g.section_printed
                t.repaired_number = False
                out.settled_numbers.append(name)
            else:
                out.unsettled_numbers.append(name)
        if chosen is not None:
            t.text = chosen.text
            t.title_lines = chosen.title_lines
            t.section_title = chosen.section_title or t.section_title
            t.facts.merge(chosen.facts)
            if chosen.status == "repealed":
                t.status = "repealed"
        t.agreement = agreement
        out.by_source[agreement] += 1
    # sections Tesseract's structure lost (a heading misread): added where both models have the same id and agree
    if len(order) == 2 and not strict:
        have = {t.key for t in tess.sections}
        used = [t.text for t in tess.sections if t.agreement not in ("tesseract", "text layer")]
        gk = {s.key: s for s in models["glm-ocr"].sections if s.repeat == 1 and s.text}
        dk = {s.key: s for s in models["deepseek-ocr-2"].sections if s.repeat == 1 and s.text}
        for key in [k for k in gk if k in dk and k not in have and k[0] != "preamble"]:
            g, d = gk[key], dk[key]
            top = max((_base(t.section) for t in tess.sections if t.article == g.article and t.part == g.part), default=-1)
            if top < 0 or _base(g.section) > top + 3:
                continue  # an article Tesseract does not have, or a number past its end: the models' headings slipped
            if letters_similarity(g.text, d.text) < AGREE or any(letters_similarity(g.text, u) >= AGREE_LONE for u in used):
                continue
            g.agreement = "glm-ocr+deepseek-ocr-2"
            name = f"art. {g.article_printed}{' pt. ' + g.part if g.part else ''} sec. {g.section}"
            # Tesseract's misread of the same section (under a heading it could not number): the models' replaces it
            twin = next(
                (
                    j for j, t in enumerate(tess.sections)
                    if t.agreement in ("tesseract", "text layer") and t.article == g.article and t.part == g.part
                    and (t.section == "0" or t.repaired_number)
                    and set(t.pages) & set(g.pages) and t.text and letters_similarity(t.text, g.text) >= 0.6
                ),
                None,
            )  # fmt: skip
            if twin is not None:
                out.by_source[tess.sections[twin].agreement or "tesseract"] -= 1
                out.added.append(f"{name} (in place of Tesseract's sec. {tess.sections[twin].section})")
                tess.sections[twin] = g
                out.by_source[g.agreement] += 1
                continue
            # after the last section of its article and part with a lower number
            at = len(tess.sections)
            for i, t in enumerate(tess.sections):
                if t.article == g.article and t.part == g.part and _base(t.section) < _base(g.section):
                    at = i + 1
            tess.sections.insert(at, g)
            out.added.append(name)
            out.by_source[g.agreement] += 1
    # a settled number can make two sections share an id: number the printings again
    seen: Counter[tuple[str, str | None, str]] = Counter()
    for t in tess.sections:
        seen[t.key] += 1
        t.repeat = seen[t.key]
    return out


def section_record(ed: Edition, s: Section) -> dict:
    rec: dict = {
        "edition": ed.year,
        "node_id": ed.node,
        "pages": s.pages,
        "article": s.article,
        "article_printed": s.article_printed or None,
        "article_title": s.article_title or None,
    }
    if s.part:
        rec.update(part=s.part, part_printed=s.part_printed or None, part_title=s.part_title or None)
    rec.update(section=s.section, section_printed=s.section_printed, section_title=s.section_title or None)
    rec["status"] = s.status
    for name in ("added", "amended", "repealed", "renumbered", "by_initiative", "propositions"):
        v = getattr(s.facts, name)
        if v:
            rec[name] = sorted(v)
    if s.repeat > 1:
        rec["printing"] = s.repeat
    if s.repaired_number:
        rec["number_repaired"] = True
    src = sorted({ed.source.get(p, "none") for p in s.pages})
    rec["source"] = s.agreement or (src[0] if len(src) == 1 else src)
    return rec


def write_edition(ed: Edition, root: Path) -> Path:
    out = root / "constitution" / str(ed.year)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for s in ed.sections:
        path = out / s.relpath()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(frontmatter.dump(section_record(ed, s)) + "\n" + (s.text + "\n" if s.text else ""), encoding="utf-8")
    summary = {
        "edition": ed.year,
        "node_id": ed.node,
        "title": ed.title,
        "pages_read": list(ed.pages_read) if ed.pages_read else None,
        "page_choice": ed.page_choice,
        "readings_combined": None
        if ed.combination is None
        else {
            "sections_by_source": dict(ed.combination.by_source.most_common()),
            "repaired_numbers_settled": ed.combination.settled_numbers,
            "repaired_numbers_unsettled": ed.combination.unsettled_numbers,
            "sections_added_from_the_models": ed.combination.added,
        },
        "end_marker": ed.end_marker,
        "printed_after_the_constitution": ed.appendix,
        "sections": sum(1 for s in ed.sections if s.status == "in force"),
        "repealed_stubs": sum(1 for s in ed.sections if s.status == "repealed"),
        "articles": [
            {
                "article": a.number,
                "printed": a.printed,
                "title": a.title,
                "page": a.page,
                "repealed": a.repealed or None,
                "sections": sum(1 for s in ed.sections if s.article == a.number),
            }
            for a in ed.articles
        ],
        "number_repairs": ed.repairs,
        "editorial_lines_dropped": ed.dropped_notes,
        "page_source": {str(p): v for p, v in sorted(ed.source.items())},
        "page_quality": {str(p): v for p, v in sorted(ed.quality.items())},
    }
    (out / "edition.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    return out


def read_all(
    pdf_dir: Path,
    ocr_dir: Path | None,
    only: set[str] | None = None,
    include_1910: bool = False,
    cache_dir: Path | None = None,
    vlm_dir: Path | None = None,
) -> list[Edition]:
    nodes = edition_nodes(pdf_dir)
    if include_1910 and (pdf_dir / f"{PROPOSED_1910}.pdf").exists():
        nodes[PROPOSED_1910] = (1910, read_manifest(pdf_dir).get(PROPOSED_1910, "Proposed constitution, 1910"))
    eds: list[Edition] = []
    bodies: list[list[Line]] = []
    model_eds: dict[str, dict[str, Edition]] = {}
    for node, (year, title) in nodes.items():
        if only and node not in only and str(year) not in only:
            continue
        ed, body = read_edition(node, year, title, pdf_dir, ocr_dir, cache_dir)
        eds.append(ed)
        bodies.append(body)
        if vlm_dir is None:
            continue
        for reader in VLM_RUNS:
            raw, source, quality = read_vlm_pages(node, vlm_dir, reader)
            if raw:
                med, mbody = edition_from_lines(node, year, title, raw, source, quality, reader)
                model_eds.setdefault(node, {})[reader] = med
                bodies.append(mbody)
    vocab = build_vocab([x.text for body in bodies for x in body])
    for ed in [*eds, *(m for ms in model_eds.values() for m in ms.values())]:
        for s in ed.sections:
            finish(s, vocab)
    for ed in eds:
        if ed.node in model_eds:
            ed.combination = combine_readings(ed, model_eds[ed.node])
            for r, m in model_eds[ed.node].items():
                for p, v in m.source.items():
                    ed.source[p] = ed.source.get(p, "none") + "+" + v if ed.source.get(p) else v
    return eds


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--pdf-dir", type=Path, default=default_pdf_dir())
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--ocr-dir", type=Path, default=None, help="Tesseract pages as <dir>/<node>/pNNNN.txt")
    ap.add_argument("--only", default="", help="comma-separated edition years or node ids")
    ap.add_argument("--dump", type=Path, default=None, help="also write each edition's body lines here (debugging)")
    ap.add_argument("--cache-dir", type=Path, default=None, help="cache the text layer's page lines here")
    ap.add_argument("--vlm-dir", type=Path, default=None, help="vision-model readings: <dir>/<run>/<node>_pNNNN.txt (VLM_RUNS)")
    args = ap.parse_args(argv)
    only = {x.strip() for x in args.only.split(",") if x.strip()} or None
    eds = read_all(args.pdf_dir, args.ocr_dir, only, cache_dir=args.cache_dir, vlm_dir=args.vlm_dir)
    for ed in eds:
        out = write_edition(ed, args.root)
        n_live = sum(1 for s in ed.sections if s.status == "in force")
        n_rep = sum(1 for s in ed.sections if s.status == "repealed")
        srcs = Counter(ed.source.values())
        print(
            f"{ed.year} {ed.node}: {n_live} sections, {n_rep} repealed stubs, {len(ed.articles)} articles,"
            f" {len(ed.repairs)} number repairs, pages {dict(srcs)} -> {out}"
        )
        if ed.combination is not None:
            c = ed.combination
            print(
                f"    readings: {dict(c.by_source.most_common())}; repaired numbers settled {len(c.settled_numbers)},"
                f" unsettled {len(c.unsettled_numbers)}; sections added {len(c.added)}"
            )
        if args.dump:
            args.dump.mkdir(parents=True, exist_ok=True)
            with open(args.dump / f"{ed.year}-{ed.node}.txt", "w", encoding="utf-8") as f:
                for s in ed.sections:
                    f.write(f"\n### {s.relpath()} [{s.section_printed}] {s.section_title!r} p{s.pages} {s.status}\n")
                    f.write(f"    facts={s.facts}\n")
                    f.write(s.text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
