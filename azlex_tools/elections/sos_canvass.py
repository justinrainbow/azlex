"""Ballot measure votes from the Secretary of State's official statewide canvass (a scanned PDF).

The Session Laws reprint the canvass the year after the election, so a measure's votes are missing from the index
until that volume is printed, and where its reprint was misread. The canvass itself is on apps.azsos.gov
(``election/2024/ge/canvass/20241105_GeneralCanvass_Signed.pdf``). Each proposition has a YES row and a NO row of
fifteen county figures and a TOTAL. A row is kept only when its county figures sum to its TOTAL; a row with exactly
one unreadable county figure gets it as the TOTAL less the other fourteen where that figure is about the county's share
of the other row (``settle``), and says so in ``votes from``.

    uv run python -m azlex_tools.elections.sos_canvass data/research/sos/2024-general-canvass.pdf --election "2024 General" \\
        --url https://apps.azsos.gov/election/2024/ge/canvass/20241105_GeneralCanvass_Signed.pdf \\
        --session ars/2025/57th-legislature-1st-regular-session

The reading is kept as ``ballot-measures-canvass.md``; ``azlex_tools.elections.elections`` fills the session's
``ballot-measures.md`` from it whenever it rewrites that file.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools.elections import elections

COUNTIES = 15
_PROP = re.compile(r"^PROPOSITION\s+(\d{3})\b", re.M)
_FIGURE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")


def ocr_pages(pdf: Path, dpi: int = 450) -> list[str]:
    """The text of every page: the PDF's own text layer where it has one, else Tesseract's reading (the 2022 and
    2024 canvasses are scans)."""
    out = []
    doc = pymupdf.open(pdf)
    if all(len(cast(str, page.get_text()).strip()) > 200 for page in doc):
        return [cast(str, page.get_text()) for page in doc]
    with tempfile.TemporaryDirectory() as tmp:
        for i, page in enumerate(cast("Iterable[pymupdf.Page]", doc)):
            png = Path(tmp) / f"p{i}.png"
            page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).save(png)
            out.append(subprocess.run(["tesseract", str(png), "-", "--psm", "6"], capture_output=True, text=True).stdout)
    return out


def row_figures(line: str) -> list[int | None]:
    """The figures of a YES/NO row; a token that is no figure ("TIE", "tole") stands for an unreadable one."""
    toks = line.split()
    figs: list[int | None] = []
    for tok in toks:
        tok = tok.strip("*|")
        if not tok:
            continue
        if _FIGURE.fullmatch(tok):
            figs.append(int(tok.replace(",", "")))
        elif re.search(r"\w", tok):
            figs.append(None)
    return figs


_MARICOPA = 7  # the canvass's columns: Apache, Cochise, Coconino, Gila, Graham, Greenlee, La Paz, Maricopa, ...
_PIMA = 10  # ... Mohave, Navajo, Pima: the two counties large enough to hold a misread TOTAL's gap


def settle(figs: list[int | None], other: list[int | None] | None = None) -> tuple[int | None, str | None]:
    """The row's TOTAL and how it was checked, or (None, None) when the county figures do not bear it out. ``other``
    is the measure's other row (NO for YES): where it reads every other county, the figure left for the county this
    row cannot read must be near that county's size against the others there (two-thirds to half again, and a few
    hundred votes' slack for a small county), so a misread TOTAL (1,010,000 read 1,510,000) does not pass because the
    largest county could hold the gap. Where that cannot be weighed and the unread county is Maricopa or Pima, the
    row is not settled: either could hold a doubled TOTAL's gap."""
    if len(figs) != COUNTIES + 1 or figs[-1] is None:
        return None, None
    counties, total = figs[:COUNTIES], figs[-1]
    missing = [i for i, f in enumerate(counties) if f is None]
    if not missing and sum(cast("list[int]", counties)) == total:
        return total, "county sum"
    if len(missing) == 1:
        # the figure the others leave for the unreadable county must be one that county could hold: no more than the
        # largest county read (Maricopa, the 8th column, is the largest: there at least that, under 85% of the TOTAL),
        # else a misread TOTAL passes
        known = [f for f in counties if f is not None]
        left = total - sum(known)
        big = max(known, default=0)
        plausible = 0 <= left <= big if missing[0] != _MARICOPA else big <= left <= 0.85 * total
        c = missing[0]
        # the county's size against the other counties in the other row, applied to this row's readable counties: not
        # to this row's TOTAL, which may be the misread figure (a doubled TOTAL, a leading 1 read 2, passed that way)
        row = other[:COUNTIES] if other and len(other) == COUNTIES + 1 else []
        rest = [f for j, f in enumerate(row) if j != c and f is not None]
        oc = row[c] if row else None
        # every other county read in the other row (a gap there would bend the proportion)
        if plausible and oc is not None and len(rest) == COUNTIES - 1 and sum(rest) > 0:
            expected = sum(known) * oc / sum(rest)
            # a county votes yes and no in near the proportions the rest of the state does: two-thirds to half again
            plausible = expected * 2 / 3 - 500 <= left <= expected * 3 / 2 + 500
        elif c in (_MARICOPA, _PIMA):
            plausible = False  # a large county's figure, unweighed: the TOTAL may be the misread one
        if plausible:
            return total, "county sum, one county figure unreadable"
    return None, None


def parse(texts: list[str]) -> list[dict]:
    """One measure per proposition: number, title, yes, no and how each side was checked."""
    found: dict[int, dict] = {}
    for text in texts:
        for block in re.split(r"\n(?=PROPOSITION\s+\d{3}\b)", text):
            m = _PROP.match(block)
            if not m:
                continue
            lines = block.splitlines()
            measure = found.setdefault(
                int(m.group(1)), {"number": int(m.group(1)), "title": None, "yes": None, "no": None, "checked": {}}
            )
            title = lines[1].strip() if len(lines) > 1 else None
            if not title or re.match(r"(?:YES|NO)\b", title):  # the description printed above the number (2010 special)
                before = text[: text.find(block)] if block in text else ""
                about = re.findall(r"RELATING\s+TO\s+[^\n]*(?:\n[A-Z][^\n]*)?", before)
                title = re.sub(r"\s+", " ", about[-1]).strip() if about else None
            measure["title"] = measure["title"] or title
            rows: dict[str, list | None] = {}
            for side in ("yes", "no"):
                r = re.search(rf"^{side.upper()}\b[ \t]*\*?[ \t]*(.*)$", block, re.M)
                figs = row_figures(r.group(1)) if r else []
                if r and not figs:
                    # a text layer with one figure per line, the TOTAL first (2010 special election)
                    col = []
                    for x in block[r.end() :].split("\n"):
                        f = row_figures(x)
                        if not f:
                            continue
                        if len(f) != 1 or f[0] is None or len(col) == COUNTIES + 1:
                            break  # the next row's label ("NO") or the column's end
                        col.append(f[0])
                    if len(col) == COUNTIES + 1:
                        figs = col[1:] + col[:1]
                rows[side] = figs if r else None
            # each row settled against the other: a county's share of the YES votes is near its share of the NO votes
            for side, other in (("yes", "no"), ("no", "yes")):
                if (figs_side := rows.get(side)) is None:
                    continue
                total, how = settle(figs_side, rows.get(other))
                if total is not None and measure[side] is None:
                    measure[side], measure["checked"][side] = total, how
    return [found[k] for k in sorted(found)]


def merge(readings: list[list[dict]]) -> list[dict]:
    """Each side from the reading that settles it best: a full county sum over one with a derived figure (readings
    at different resolutions misread different cells)."""
    out: dict[int, dict] = {}
    for reading in readings:
        for m in reading:
            cur = out.setdefault(m["number"], {**m, "checked": dict(m["checked"])})
            for side in ("yes", "no"):
                better = cur[side] is None or (
                    cur["checked"].get(side) != "county sum" and m["checked"].get(side) == "county sum"
                )
                if m[side] is not None and better:
                    cur[side], cur["checked"][side] = m[side], m["checked"][side]
    return [out[k] for k in sorted(out)]


def measures(found: list[dict], election: str, url: str) -> list[dict]:
    rows = []
    for m in found:
        checks = sorted({v for v in m["checked"].values()})
        rows.append(
            {
                "number": m["number"],
                "election": election,
                "yes": m["yes"],
                "no": m["no"],
                "passed": None if m["yes"] is None or m["no"] is None else m["yes"] > m["no"],
                "votes_from": f"Secretary of State canvass ({'; '.join(checks) or 'unread'}) {url}",
                "description": (m["title"] or "").title(),
                "pages": [],
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--election", required=True, help='e.g. "2024 General"')
    ap.add_argument("--url", required=True, help="where the canvass was downloaded from")
    ap.add_argument("--session", type=Path, required=True, help="the session directory whose volume will reprint it")
    args = ap.parse_args(argv)
    found = merge([parse(ocr_pages(args.pdf, dpi)) for dpi in (300, 450)])
    rows = measures(found, args.election, args.url)
    unsettled = [f"{m['number']} {side}" for m in rows for side in ("yes", "no") if m[side] is None]
    text = elections.render(args.session, rows).replace(
        "as the session's Session Laws print the election results, from the pages' OCR (`azlex_tools.elections.elections`)",
        f"from the Secretary of State's official canvass of the {args.election} election (`azlex_tools.elections.sos_canvass`); "
        "each total is kept only where the county figures sum to it, or where one county figure is unreadable and the "
        "figure the others leave for it is within half to twice that county's share of the measure's other row (or, "
        "where that row does not read the county either, no more than the largest county read)",
    )
    (args.session / elections.CANVASS_NAME).write_text(text, encoding="utf-8")
    # the session's file: the volume's reading with the canvass's gaps filled, or the canvass alone before a volume
    path = args.session / elections.OUT_NAME
    printed = elections.load_session(path) if path.exists() else []
    path.write_text(elections.render(args.session, elections.fill_from_canvass(printed, rows)), encoding="utf-8")
    print(f"{len(rows)} measures; unsettled: {', '.join(unsettled) or 'none'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
