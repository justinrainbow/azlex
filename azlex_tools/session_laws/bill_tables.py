"""The Chapter–Bill and Bill–Chapter tables printed at the front of the Session Laws (1981 on), read
from the page images and set against each act's heading.

Every regular session's first volume prints both tables: chapter numbers with the bill each enacted,
and the same pairs ordered by bill. The page OCR reads them badly or not at all (the leaders between
the columns run the numbers together, or the page is taken for a picture), so they are read again
here: the columns are found from the tall strokes of the digits (leaders are flat), each column is
cut out and read alone with the best model and only digits allowed, and the chapter column of a
Chapter–Bill table, which counts up by one, is filled from its readable numbers.

The two tables are independent readings of each pair. A heading's bill number is replaced only when
two readings agree against it: both tables, or one table and the heading read again from its image
(``reread_heading_bill``), and never when that re-read agrees with the heading. A heading with no
bill number is given one on the same terms. The result is written per session as
``chapter-bill-table.md`` (``write_session``) for the index to apply.

The volumes before 1981 print no such tables, only a table of acts (chapter, bill, dates; read by
``act_tables`` into ``table-of-acts.md``). There it is the one printed reading, so a heading's bill is
replaced only where the heading read again agrees with the table of acts against it.

    uv run python -m azlex_tools.session_laws.bill_tables [--root ars] [--year-from 1972] [--workers 8]
"""

from __future__ import annotations

import argparse
import bisect
import collections
import gzip
import json
import re
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.ocr import ocr, strikeout
from azlex_tools.session_laws import act_tables, acts

VERSION = 3
DPI = 300
STROKE = 8  # px: a dark run at least this tall is part of a digit (a leader is ~3 px; a "5" has little more than 8)
GAP = 14  # px: stroke columns closer than this are one column of numbers
MIN_WIDTH = 12  # px: narrower runs of strokes are rules or specks
PADS = (14, 28)  # px past a column's right edge: the narrow cut misses a final "2" or "3", the wide one takes in leaders
LEFT_PAD = 28  # a leading "2" has no tall stroke
ROW = 18  # px: numbers this close vertically are on one row
HEAD = re.compile(r"(CHAPTER|BILL)\W{0,6}(?:BILL|CHAPTER)\s+TABLE")
HEADING_WORDS = ("chapter", "bill", "number", "table", "numbers")
OCR_ROOT = Path("data/azmemory/ocr")
PDF_ROOT = Path("data/azmemory/pdf")
TESSDATA = Path("data/tessdata")
OUT_NAME = "chapter-bill-table.md"


# --- reading a page ------------------------------------------------------------


def table_pages(vol_dir: Path, first: int = 120) -> list[tuple[str, int, str]]:
    """(node id, page, kind) of the volume's table pages, kind "chapter" or "bill" for the column printed first."""
    out = []
    for p in sorted((vol_dir / "pages").glob("p*.md"))[:first]:
        fm, body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))
        m = HEAD.search("\n".join(body.strip().splitlines()[:6]))
        if m and fm.get("node_id"):
            out.append((str(fm["node_id"]), int(fm["page"]), m.group(1).lower()))
    return out


def stroke_profile(samples: bytes, width: int, y0: int, y1: int, thr: int, k: int = STROKE) -> list[int]:
    """For each x, how many pixels in rows y0..y1 lie in a vertical dark run of at least ``k``."""
    rows = [
        int("".join("1" if b <= thr else "0" for b in reversed(samples[y * width : (y + 1) * width])), 2) for y in range(y0, y1)
    ]
    prof = [0] * width
    for i in range(len(rows) - k):
        m = rows[i]
        for j in range(1, k):
            m &= rows[i + j]
            if not m:
                break
        while m:
            low = m & -m
            prof[low.bit_length() - 1] += 1
            m ^= low
    return prof


def number_columns(prof: list[int], gap: int = GAP, min_width: int = MIN_WIDTH) -> list[tuple[int, int]]:
    """x ranges where digits stand, from a stroke profile."""
    runs: list[list[int]] = []
    for x, v in enumerate(prof):
        if not v:
            continue
        if runs and x - runs[-1][1] <= gap:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    return [(a, b) for a, b in runs if b - a >= min_width and sum(prof[a : b + 1]) > 200]


def read_digits(png: bytes, tessdata_dir: Path | str | None) -> list[tuple[float, str]]:
    """(vertical centre, digits) of each word Tesseract reads in a strip, digits only."""
    with tempfile.TemporaryDirectory() as td:
        img = Path(td, "s.png")
        img.write_bytes(png)
        cmd = ["tesseract", str(img), "-", "--psm", "6"] + (["--tessdata-dir", str(tessdata_dir)] if tessdata_dir else [])
        tsv = subprocess.run(cmd + ["-c", "tessedit_char_whitelist=0123456789", "tsv"], capture_output=True, text=True).stdout
    out = []
    for line in tsv.splitlines()[1:]:
        f = line.split("\t")
        if len(f) >= 12 and f[0] == "5" and f[11].strip():
            out.append((int(f[7]) + int(f[9]) / 2, f[11].strip()))
    return out


def kind(numbers: list[str]) -> str | None:
    """ "bill" for a column of four-digit numbers, "chapter" for one of one to three digits."""
    if not numbers:
        return None
    if len(numbers) >= 5 and collections.Counter(numbers).most_common(1)[0][1] > 0.5 * len(numbers):
        return None  # one value all the way down: the "SB"/"HB" before each bill, read as digits
    if sum(len(t) == 4 for t in numbers) >= 0.6 * len(numbers):
        return "bill"
    if sum(1 <= len(t) <= 3 for t in numbers) >= 0.6 * len(numbers):
        return "chapter"
    return None


def body_top(hocr: str | None) -> int | None:
    """Just under the lowest column heading ("Chapter", "Bill", "Number") near the top of the page."""
    if not hocr:
        return None
    ws = [
        w
        for p in strikeout.parse_hocr(hocr)
        for line in p
        for w in line.words
        if w.text.strip(".:,-").lower() in HEADING_WORDS and w.y < 900
    ]
    return max((w.y + w.h for w in ws), default=None)


def read_page(
    page, hocr: str | None, tessdata_dir: Path | str | None = TESSDATA, body: tuple[int, int] | None = None
) -> list[dict]:
    """The number columns of one table page, each read with every cut in ``PADS``:
    [{"pad", "x0", "x1", "kind", "rows": [[y, digits], ...]}]. ``body`` is the rows' vertical extent in
    pixels, found from the headings (and the folio's place) when not given."""
    import pymupdf

    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    top = body_top(hocr)
    y0 = int(top + 8) if top else int(pix.height * 0.12)
    y1 = int(pix.height * 0.93)  # above the folio and the running foot
    if body:
        y0, y1 = body
    prof = stroke_profile(pix.samples, pix.width, y0, y1, strikeout.otsu_threshold(pix.samples))
    out = []
    for a, b in number_columns(prof):
        for pad in PADS:
            x0, x1 = max(0, a - LEFT_PAD), min(pix.width, b + pad)
            clip = pymupdf.Rect(x0 * 72 / DPI, y0 * 72 / DPI, x1 * 72 / DPI, y1 * 72 / DPI)
            strip = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, clip=clip)
            rows = [[y0 + y, t] for y, t in read_digits(strip.tobytes("png"), tessdata_dir)]
            out.append({"pad": pad, "x0": a, "x1": b, "kind": kind([t for _, t in rows]), "rows": rows})
    return out


def cached_page(
    node: str, page_no: int, *, ocr_root: Path = OCR_ROOT, pdf_root: Path = PDF_ROOT, tessdata_dir: Path | str | None = TESSDATA
) -> list[dict]:
    """``read_page`` for one page, kept beside the page's OCR as ``pNNNN.table.json``."""
    cache = Path(ocr_root, node, f"p{page_no:04d}.table.json")
    if cache.exists():
        doc = json.loads(cache.read_text())
        if doc.get("version") == VERSION:
            return doc["columns"]
    import pymupdf

    gz = Path(ocr_root, node, f"p{page_no:04d}.hocr.gz")
    hocr = gzip.open(gz, "rt", encoding="utf-8").read() if gz.exists() else None
    with pymupdf.open(Path(pdf_root, f"{node}.pdf")) as doc:
        cols = read_page(doc[page_no - 1], hocr, tessdata_dir)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"version": VERSION, "columns": cols}))
    return cols


# --- assembling a session ------------------------------------------------------


def _rows(left: list, right: list) -> list[tuple[float, str | None, str | None]]:
    """The two columns of a pair side by side: (y, left digits, right digits), matched by row."""
    rows, taken = [], set()
    for y, t in right:
        near = [k for k, (y2, _) in enumerate(left) if abs(y2 - y) < ROW and k not in taken]
        if near:
            taken.add(near[0])
        rows.append((y, left[near[0]][1] if near else None, t))
    rows += [(y, t, None) for k, (y, t) in enumerate(left) if k not in taken]
    return sorted(rows, key=lambda r: r[0])


def pair_columns(pages: list[tuple[str, list[dict]]], pad: int) -> list[tuple[str, str, list]]:
    """(left kind, right kind, rows) for each pair of columns on the pages, read with cut ``pad``.

    A pair's right column stands a fixed distance from its left one; the distance is learned from
    all the pages of the kind (the commonest gap between neighbours), so that a column missed on a
    page does not pair its partner with the next pair's column."""
    gaps: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for first, cols in pages:
        cs = [c for c in cols if c["pad"] == pad and c["kind"]]
        for a, b in zip(cs, cs[1:]):
            if a["kind"] == first and b["kind"] != first:
                gaps[first][round((b["x1"] - a["x1"]) / 10)] += 1
    out = []
    for first, cols in pages:
        if not gaps[first]:
            continue
        d = gaps[first].most_common(1)[0][0] * 10
        cs = [c for c in cols if c["pad"] == pad and c["kind"]]
        used: set[int] = set()
        for a in cs:
            if a["kind"] != first:
                continue
            near = [
                (b["x1"] - a["x1"], j)
                for j, b in enumerate(cs)
                if b["kind"] != first and j not in used and 0.65 * d <= b["x1"] - a["x1"] <= 1.35 * d
            ]
            if near:
                j = min(near)[1]
                used.add(j)
                out.append((first, cs[j]["kind"], _rows(a["rows"], cs[j]["rows"])))
    return out


def _n4(t: str | None) -> int | None:
    return int(t) if t and len(t) == 4 else None


def _n3(t: str | None) -> int | None:
    return int(t) if t and 1 <= len(t) <= 3 else None


def count_down(rows: list[tuple[float, str | None, str | None]]) -> list[int | None]:
    """The chapter on each row of a Chapter–Bill column. The numbers count up by one a row, so the
    readable ones that agree with their neighbours anchor the rest, which are placed by height
    between the nearest anchors above and below."""
    ys = [r[0] for r in rows]
    gaps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 15]
    if not gaps:
        return [_n3(r[1]) for r in rows]
    pitch = statistics.median(gaps)
    read = cast("list[tuple[float, int]]", [(r[0], _n3(r[1])) for r in rows if _n3(r[1]) is not None])
    anchors = []
    for i, (y, c) in enumerate(read):
        near = read[max(0, i - 4) : i] + read[i + 1 : i + 5]
        if near and sum(abs((c2 - c) - (y2 - y) / pitch) < 0.4 for y2, c2 in near) >= max(1, len(near) // 2):
            anchors.append((y, c))
    ay = [y for y, _ in anchors]
    out: list[int | None] = []
    for y in ys:
        i = bisect.bisect_left(ay, y - 1)
        lo = anchors[i - 1] if i > 0 else None
        hi = anchors[i] if i < len(anchors) else None
        if hi and abs(hi[0] - y) < pitch / 3:
            out.append(hi[1])
        elif lo and abs(lo[0] - y) < pitch / 3:
            out.append(lo[1])
        elif lo and hi:
            out.append(lo[1] + round((y - lo[0]) / ((hi[0] - lo[0]) / max(1, hi[1] - lo[1]))))
        elif lo or hi:
            a = cast("tuple[float, int]", lo or hi)
            k = (y - a[0]) / pitch
            out.append(a[1] + round(k) if abs(k) < 6 else None)
        else:
            out.append(None)
    return out


def readings(pages: list[tuple[str, list[dict]]]) -> dict[int, dict[str, collections.Counter]]:
    """chapter -> {"chapter-bill": Counter(bill), "bill-chapter": Counter(bill)}, from every cut of every page."""
    out: dict[int, dict[str, collections.Counter]] = collections.defaultdict(
        lambda: {"chapter-bill": collections.Counter(), "bill-chapter": collections.Counter()}
    )
    for pad in PADS:
        for left, _, rows in pair_columns(pages, pad):
            if left == "chapter":
                for r, ch in zip(rows, count_down(rows)):
                    if ch and _n4(r[2]):
                        out[ch]["chapter-bill"][_n4(r[2])] += 1
            else:
                for r in rows:
                    if _n4(r[1]) and _n3(r[2]):
                        out[cast(int, _n3(r[2]))]["bill-chapter"][_n4(r[1])] += 1
    return out


def bill_name(n: int) -> str:
    """Senate bills are numbered from 1001, House bills from 2001."""
    return f"{'SB' if n < 2000 else 'HB'}{n}"


def printed_bill(r: dict[str, collections.Counter]) -> tuple[int | None, bool]:
    """The bill the tables give a chapter, and whether both tables give it."""
    votes = r["chapter-bill"] + r["bill-chapter"]
    if not votes:
        return None, False
    b = votes.most_common(1)[0][0]
    return b, b in r["chapter-bill"] and b in r["bill-chapter"]


def resolve(heading: str | None, printed: int | None, both: bool, reread: str | None) -> tuple[str | None, str]:
    """The act's bill number and what it rests on: "heading", "tables" (both printed tables),
    "table+reread" (one table and the heading read again) or "none"."""
    if printed is None:
        return heading, "heading" if heading else "none"
    name = bill_name(printed)
    if heading == name:
        return heading, "heading"
    if heading and heading[2:] == str(printed) and reread == str(printed):
        return name, "table+reread"  # "SB2146": the number agrees, its chamber is misread (2001 on is the House's)
    if reread is not None and heading and reread == heading[2:]:
        return heading, "heading"  # the heading read again agrees with itself: the table is wrong
    if reread == str(printed):
        return name, "table+reread"
    if both:
        return name, "tables"
    return heading, "heading" if heading else "none"


# --- the act headings ------------------------------------------------------------


def reread_heading_bill(page, hocr: str, chapter: int, tessdata_dir: Path | str | None = TESSDATA) -> str | None:
    """The digits after "BILL" (or "S.B."/"H.B.") under the "CHAPTER <chapter>" line, read again from the image."""
    import pymupdf

    lines = [line for p in strikeout.parse_hocr(hocr) for line in p]
    start = next(
        (
            k
            for k, line in enumerate(lines)
            for j, w in enumerate(line.words)
            if w.text.upper().startswith("CHAPTER")
            and j + 1 < len(line.words)
            and re.sub(r"\D", "", line.words[j + 1].text) == str(chapter)
        ),
        None,
    )
    if start is None:
        return None
    for line in lines[start : start + 4]:
        for i, w in enumerate(line.words[:-1]):
            short = re.match(r"^[SH85]{1,2}\W{0,2}B\W?$", w.text.upper())
            n = line.words[i + 1]
            if not (short or w.text.upper().startswith("BILL")) or not re.search(r"\d", n.text):
                continue
            clip = pymupdf.Rect(
                (n.x - 12) * 72 / DPI, (n.y - 10) * 72 / DPI, (n.x + n.w + 30) * 72 / DPI, (n.y + n.h + 10) * 72 / DPI
            )
            png = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, clip=clip).tobytes("png")
            with tempfile.TemporaryDirectory() as td:
                img = Path(td, "b.png")
                img.write_bytes(png)
                cmd = ["tesseract", str(img), "-", "--psm", "7"] + (["--tessdata-dir", str(tessdata_dir)] if tessdata_dir else [])
                got = subprocess.run(
                    cmd + ["-c", "tessedit_char_whitelist=0123456789"], capture_output=True, text=True
                ).stdout.strip()
            return got or None
    return None


def _heading_pages(chapter_md: Path) -> tuple[str | None, list[int]]:
    fm, _ = frontmatter.load(chapter_md.read_text(encoding="utf-8", errors="replace"))
    pages = fm.get("pages") or []
    first = int(pages[0]) if pages else int(fm["page"]) if fm.get("page") else None
    return (str(fm["node_id"]) if fm.get("node_id") else None), ([first, first - 1, first + 1] if first else [])


def reread_job(job: tuple) -> tuple[int, str | None]:
    chapter, chapter_md, ocr_root, pdf_root, tessdata_dir = job
    import pymupdf

    node, pages = _heading_pages(Path(chapter_md))
    if not node:
        return chapter, None
    with pymupdf.open(Path(pdf_root, f"{node}.pdf")) as doc:
        for p in pages:
            if not 1 <= p <= len(doc):
                continue
            gz = Path(ocr_root, node, f"p{p:04d}.hocr.gz")
            if gz.exists():
                hocr = gzip.open(gz, "rt", encoding="utf-8").read()
            else:  # a page the cache keeps no hOCR of (most before 1978): the page read again for its words' places
                png = ocr.render(doc[p - 1], DPI).tobytes("png")
                hocr = str(ocr.run_tesseract(png, "eng", 3, tessdata_dir, hocr=True)[-1])
            got = reread_heading_bill(doc[p - 1], hocr, chapter, tessdata_dir)
            if got:
                return chapter, got
    return chapter, None


# --- a session -----------------------------------------------------------------------


def session_chapters(session_dir: Path) -> dict[int, Path]:
    """chapter -> its chapter.md, over the session's volumes (acts of the first numbering run only)."""
    out = {}
    for md in sorted(session_dir.glob("session-laws*/sections/chapter-*/chapter.md")):
        m = re.fullmatch(r"chapter-(\d+)", md.parent.name)
        if m:
            out.setdefault(int(m.group(1)), md)
    return out


def _page_job(job: tuple) -> tuple[str, int, list[dict]]:
    node, page_no, ocr_root, pdf_root, tessdata_dir = job
    return node, page_no, cached_page(node, page_no, ocr_root=Path(ocr_root), pdf_root=Path(pdf_root), tessdata_dir=tessdata_dir)


_RES_ROW = re.compile(r"\b([HS])\s?\.?\s?([CJ])?\s?\.?\s?([RM])\s?\.?\s?(\d{4})\s+(\d{1,3})\b")  # "HJR 2001 203 ..."


def resolution_rows(session_dir: Path, first: int = 120) -> dict[int, str]:
    """chapter -> "HJR2001" for the resolutions the front matter lists with a chapter ("ORDER OF ACTS": "HJR 2001
    203 private property; ..."). Their numbers run from 1001/2001 like bills', which a digits-only table can't tell
    apart (Laws 2021, ch. 203 is HJR 2001, not HB 2001)."""
    out: dict[int, str] = {}
    for vol in sorted(session_dir.glob("session-laws*")):
        for p in sorted((vol / "pages").glob("p*.md"))[:first]:
            for m in _RES_ROW.finditer(frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))[1]):
                out.setdefault(int(m.group(5)), f"{m.group(1)}{m.group(2) or ''}{m.group(3)}{m.group(4)}")
    return out


def session_table(
    session_dir: Path,
    ex: ProcessPoolExecutor,
    *,
    ocr_root: Path = OCR_ROOT,
    pdf_root: Path = PDF_ROOT,
    tessdata_dir: Path | str | None = TESSDATA,
) -> dict | None:
    """The session's printed tables read and set against its act headings, or None if it prints none."""
    found = [(node, p, first) for vol in sorted(session_dir.glob("session-laws*")) for node, p, first in table_pages(vol)]
    listing = session_dir / act_tables.OUT_NAME
    if found:
        kinds = {(node, p): first for node, p, first in found}
        jobs = [(node, p, str(ocr_root), str(pdf_root), tessdata_dir) for node, p, _ in found]
        pages = [(kinds[node, p], cols) for node, p, cols in ex.map(_page_job, jobs)]
        reads = readings(pages)
        source = [f"{node} p{p}" for node, p in sorted({(node, p) for node, p, _ in found})]
    elif int(session_dir.parent.name) < 1981 and listing.exists():
        reads, source = listing_readings(listing)
    else:
        return None
    chapters = session_chapters(session_dir)
    resolutions = resolution_rows(session_dir)
    rows = {}
    for ch in sorted(set(reads) | set(chapters)):
        heading = None
        if ch in chapters:
            _, body = frontmatter.load(chapters[ch].read_text(encoding="utf-8", errors="replace"))
            heading = acts.parse_heading(acts.strip_struck(body)).bill
        printed, both = printed_bill(reads[ch]) if ch in reads else (None, False)
        rows[ch] = {
            "heading": heading,
            "printed": printed,
            "both": both,
            "votes": dict(reads[ch]["chapter-bill"] + reads[ch]["bill-chapter"]) if ch in reads else {},
        }
    # the heading read again, only where it would decide something
    todo = [ch for ch, r in rows.items() if r["printed"] and ch in chapters and r["heading"] != bill_name(r["printed"])]
    rr = dict(ex.map(reread_job, [(ch, str(chapters[ch]), str(ocr_root), str(pdf_root), tessdata_dir) for ch in todo]))
    for ch, r in rows.items():
        r["reread"] = rr.get(ch)
        r["bill"], r["basis"] = resolve(r["heading"], r["printed"], r["both"], r["reread"])
        res = resolutions.get(ch)
        if res and r["printed"] and res.endswith(str(r["printed"])) and r["bill"] == bill_name(r["printed"]) != r["heading"]:
            r["bill"], r["basis"] = r["heading"], "heading" if r["heading"] else "none"  # a resolution, not a bill
            r["resolution"] = res
        r["indexed"] = ch in chapters
    return {"pages": source, "rows": rows, "listing": not found}


_LISTED = re.compile(r"^\| (\d+) \| ([SH]B)(\d{4}) \|.*\| (\d+) p(\d+) \|$")


def listing_readings(path: Path) -> tuple[dict[int, dict[str, collections.Counter]], list[str]]:
    """The bills a ``table-of-acts.md`` gives its chapters, as one table's readings (the "chapter-bill" one: a single
    printed reading, never "both"), and the pages it was read from. A row whose bill is not a numbered House or Senate
    bill ("HB292", a resolution) is left out."""
    reads: dict[int, dict[str, collections.Counter]] = {}
    pages = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := _LISTED.match(line):
            n = int(m.group(3))
            if bill_name(n)[:2] != m.group(2):  # "SB2041": the chamber misread or the number, no reading to trust
                continue
            r = reads.setdefault(int(m.group(1)), {"chapter-bill": collections.Counter(), "bill-chapter": collections.Counter()})
            r["chapter-bill"][n] += 1
            pages.add((m.group(4), int(m.group(5))))
    return reads, [f"{node} p{p}" for node, p in sorted(pages)]


def render_session(session_dir: Path, table: dict) -> str:
    rows = table["rows"]
    changed = sum(1 for r in rows.values() if r["indexed"] and r["bill"] != r["heading"])
    fm = {
        "kind": "chapter-bill-table",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "source": "the volume's table of acts (table-of-acts.md)" if table.get("listing") else "the chapter and bill tables",
        "source_pages": table["pages"],
        "chapters_printed": sum(1 for r in rows.values() if r["printed"]),
        "chapters_both_tables": sum(1 for r in rows.values() if r["both"]),
        "headings_corrected": sum(1 for r in rows.values() if r["indexed"] and r["heading"] and r["bill"] != r["heading"]),
        "headings_filled": sum(1 for r in rows.values() if r["indexed"] and not r["heading"] and r["bill"]),
        "printed_not_split": sorted(ch for ch, r in rows.items() if r["printed"] and not r["indexed"]),
    }
    lines = [
        frontmatter.dump(fm),
        (
            "The table of acts printed in this session's Session Laws (`table-of-acts.md`), set against the act "
            "headings (`azlex_tools.session_laws.bill_tables`). `printed` is the bill the table gives the chapter (one reading: "
            "`both` stays empty), "
            if table.get("listing")
            else "The chapter and bill tables printed in this session's Session Laws, read again from the page images "
            "(`azlex_tools.session_laws.bill_tables`). `printed` is the bill the tables give the chapter (`both`: the Chapter–Bill "
            "and Bill–Chapter tables agree), "
        )
        + "`heading` the bill read from the act's own heading, `reread` the heading's "
        "number read again from the image where the two differ, and `bill` the number the index uses, with what it "
        f"rests on. {changed} of the session's acts take their bill number from here.",
        "",
        "| chapter | bill | basis | printed | both | heading | reread |",
        "|---:|---|---|---|---|---|---|",
    ]
    for ch, r in sorted(rows.items()):
        lines.append(
            f"| {ch} | {r['bill'] or ''} | {r['basis']} | {bill_name(r['printed']) if r['printed'] else ''} | "
            f"{'yes' if r['both'] else ''} | {r['heading'] or ''} | {r['reread'] or ''} |"
        )
    return "\n".join(lines) + "\n"


_ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([SH]B\d+)?\s*\|\s*([a-z+]+)\s*\|\s*([SH]B\d+)?\s*\|")


def load_session(path: Path) -> dict[int, tuple[str | None, str, str | None]]:
    """chapter -> (bill, basis, printed) from a ``chapter-bill-table.md``: ``printed`` is the bill one or both tables
    give the chapter, for an act whose heading the split has lost (its first page missing from the scan)."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _ROW.match(line)
        if m:
            out[int(m.group(1))] = (m.group(2), m.group(3), m.group(4))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year-from", type=int, default=1972)
    ap.add_argument("--year", type=int, action="append", help="only these years")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--tessdata-dir", type=Path, default=TESSDATA)
    args = ap.parse_args(argv)
    sessions = [
        d
        for d in sorted(args.root.glob("*/*-session"))
        if d.parent.name.isdigit() and int(d.parent.name) >= args.year_from and (not args.year or int(d.parent.name) in args.year)
    ]
    with ProcessPoolExecutor(args.workers) as ex:
        for s in sessions:
            table = session_table(s, ex, tessdata_dir=args.tessdata_dir)
            if table is None:
                continue
            (s / OUT_NAME).write_text(render_session(s, table), encoding="utf-8")
            rows = table["rows"]
            print(
                f"{s.parent.name} {s.name}: {sum(1 for r in rows.values() if r['printed'])} chapters printed, "
                f"{sum(1 for r in rows.values() if r['indexed'] and r['heading'] and r['bill'] != r['heading'])} headings corrected, "
                f"{sum(1 for r in rows.values() if r['indexed'] and not r['heading'] and r['bill'])} filled",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
