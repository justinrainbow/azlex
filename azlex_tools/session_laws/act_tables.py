"""The table of acts printed at the front of the Session Laws of 1972-1980: for each act its bill, chapter,
short title, approval, filing and effective dates and page, read from the page images and set against each act.

    Bill No.  Chapter  Short Title                                   Page
    SB 1285   174      real property securities; promotional notes   876
                       Approved June 27, 1976
                       Filed June 28, 1976
                       Effective Sept. 23, 1976

The page OCR reads the columns as separate blocks, so the dates cannot be paired with their chapters; read again as
one block of text (Tesseract ``--psm 6``) each entry stays together. The approval line at the end of an act is
often lost in these volumes (italic, with a diagonal rule through the blank space below it: Laws 1976, ch. 11), and
the table fills it. Where both give a date (1972-1980), they agree on 1,389 acts and differ on 12; most of those are
the act's misreadings ("May 8&6, 1976"; "Approved April 19, 1978", filed April 10), but some are the table's, so a
date the act reads is kept.

An entry is used only when it is whole: one approval line (two mean a missed bill line put two entries in one), a
filing date 0 to 3 days after the approval, and a chapter no other entry claims; the index also requires its bill
to be the act's. The rows are written per session as ``table-of-acts.md`` (``write_session``) for the index.

    uv run python -m azlex_tools.session_laws.act_tables [--root ars] [--year 1976]
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.session_laws import acts

OCR_ROOT = Path("data/azmemory/ocr")
PDF_ROOT = Path("data/azmemory/pdf")
OUT_NAME = "table-of-acts.md"
DPI = 300
FRONT = 80  # the table is in the volume's front matter
SOURCE = "the volume's table of acts"

_MONTH = r"((?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*)\.?"
# "SB 1285   174", "HB 2114 . 36", "SB 1064____ 218" (leaders, 1978-80), "$B 1013 151" ("$" for "S")
_ENTRY = re.compile(r"^\W{0,3}([HS$])\.?\s?(B|[CJ][RM])\.?\s*(\d{4})[\s._]+(\d{1,3})(?!\d)")


def _date_line(word: str) -> re.Pattern:
    return re.compile(rf"\b{word}\w*\W+{_MONTH}\s*(\d{{1,2}})\s*[,.;]*\s*(\d{{4}})")


_DATES = {"approved": _date_line("Approved"), "filed": _date_line("Filed"), "effective": _date_line(r"E\w{2}ective")}


def table_pages(node: str, ocr_root: Path = OCR_ROOT) -> list[int]:
    """The front-matter pages from the first with the table's column heads ("Short Title") to the last whose page OCR
    shows an entry's "Approved" line."""
    heads, dated = [], []
    for p in range(1, FRONT + 1):
        f = Path(ocr_root, node, f"p{p:04d}.txt")
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if "Short Title" in text and re.search(r"^\W*Approved\b", text, re.M):
            heads.append(p)
        if len(re.findall(r"^\W*Approved\W+[A-Z]", text, re.M)) >= 2:
            dated.append(p)
    if not heads:
        return []
    return [p for p in range(min(heads), max([p for p in dated if p >= min(heads)] or heads) + 1)]


def read_page(node: str, page_no: int, *, ocr_root: Path = OCR_ROOT, pdf_root: Path = PDF_ROOT) -> str:
    """The page read as one block of text, kept beside the page's OCR as ``pNNNN.psm6.txt``."""
    cache = Path(ocr_root, node, f"p{page_no:04d}.psm6.txt")
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    import pymupdf

    with pymupdf.open(Path(pdf_root, f"{node}.pdf")) as doc, tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp, "page.png")
        doc[page_no - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY).save(png)
        text = subprocess.run(["tesseract", str(png), "-", "--psm", "6"], capture_output=True, text=True, check=True).stdout
    cache.write_text(text, encoding="utf-8")
    return text


def _date(m: re.Match | None) -> dt.date | None:
    return acts.parse_date(f"{m.group(1)} {m.group(2)}, {m.group(3)}") if m else None


def parse(lines: list[tuple[int, str]]) -> list[dict]:
    """Entries from the (page, line) text of the table; each counts its approval lines."""
    rows: list[dict] = []
    cur: dict | None = None
    for page, line in lines:
        if m := _ENTRY.match(line):
            letter = "S" if m.group(1) == "$" else m.group(1)
            cur = {"bill": f"{letter}{m.group(2)}{m.group(3)}", "chapter": int(m.group(4)), "page": page, "approvals": 0}
            rows.append(cur)
            continue
        if cur is None:
            continue
        if re.search(r"\bApproved\b", line):
            cur["approvals"] += 1
        for key, rx in _DATES.items():
            if not cur.get(key) and (d := _date(rx.search(line))):
                cur[key] = d
    return rows


def whole(rows: list[dict]) -> list[dict]:
    """The entries that can be trusted (see the module's docstring)."""
    claims = collections.Counter(r["chapter"] for r in rows)
    return [
        r
        for r in rows
        if r["approvals"] == 1
        and claims[r["chapter"]] == 1
        and r.get("approved")
        and r.get("filed")
        and 0 <= (r["filed"] - r["approved"]).days <= 3
    ]


def write_session(sdir: Path, ocr_root: Path = OCR_ROOT, pdf_root: Path = PDF_ROOT) -> int:
    rows, nodes = [], []
    for readme in sorted(sdir.glob("session-laws*/README.md")):
        node = str(frontmatter.read(readme)[0].get("node_id") or "")
        pages = table_pages(node, ocr_root) if node else []
        if not pages:
            continue
        nodes.append(node)
        lines = [(p, ln) for p in pages for ln in read_page(node, p, ocr_root=ocr_root, pdf_root=pdf_root).splitlines()]
        rows += [{**r, "node": node} for r in whole(parse(lines))]
    out = sdir / OUT_NAME
    if not rows:
        out.unlink(missing_ok=True)
        return 0
    body = ["| chapter | bill | approved | filed | effective | volume page |", "|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: r["chapter"]):
        eff = r.get("effective") or ""
        body.append(f"| {r['chapter']} | {r['bill']} | {r['approved']} | {r['filed']} | {eff} | {r['node']} p{r['page']} |")
    meta = {"source": SOURCE, "read_with": "tesseract --psm 6, 300 dpi grayscale", "nodes": nodes, "rows": len(rows)}
    out.write_text(frontmatter.dump(meta) + "\n".join(body) + "\n", encoding="utf-8")
    return len(rows)


_ROW = re.compile(r"^\| (\d+) \| (\w+) \| (\d{4}-\d\d-\d\d) \| (\d{4}-\d\d-\d\d) \|")


def load_session(path: Path) -> dict[int, tuple[str, dt.date, dt.date]]:
    """chapter -> (bill, approved, filed) from a ``table-of-acts.md``."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := _ROW.match(line):
            out[int(m.group(1))] = (m.group(2), dt.date.fromisoformat(m.group(3)), dt.date.fromisoformat(m.group(4)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    ap.add_argument("--year-from", type=int, default=1970)
    ap.add_argument("--year-to", type=int, default=1990)
    args = ap.parse_args(argv)
    for sdir in sorted(args.root.glob("*/*-session")):
        y = int(sdir.parent.name) if sdir.parent.name.isdigit() else 0
        if (args.year and y not in args.year) or not (args.year or args.year_from <= y <= args.year_to):
            continue
        n = write_session(sdir)
        if n:
            print(f"{sdir.parent.name}/{sdir.name}: {n} entries", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
