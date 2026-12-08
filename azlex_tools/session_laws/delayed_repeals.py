"""Sections set to repeal on a later date, from Legislative Council's "Statutory Delayed Repeals".

Council's yearly book (``www.azleg.gov/alisPDFs/council/2024_Statutory_Delayed_Repeals.pdf``, fetched by
``scripts/spiders/council_memos.py``) lists, as of the session it is updated through, every A.R.S. section, article
or chapter an act has repealed from and after a date not yet reached, or on a condition (part I), and every statute
that takes effect only once a condition is met (part III, with the deadline for it). Both are by citation, in three
columns:

    43-1086                      January 1, 2027      L08, Ch. 243, sec. 6, as amended
    (Credit for donation to the                       by L12, Ch. 281, sec. 2, L18 &
    military family relief fund)                      Ch.199, sec. 3
    Title 31, Ch. 2, Art. 7      July 1, 2026         L22, Ch. 44, sec. 14
    (31-281 et seq.)

From 2025 the book is ``<year>_Statutory_Repeals.pdf`` and a scan, read here by tesseract; ``--carry`` the previous
file to keep the repeals the new book drops because their date has come.

Written as ``ars/statutory-delayed-repeals.md``; ``get_section`` warns of a repeal still to come. A later act can
move the date (the book is a year's snapshot), so the warning names the book's edition.

    uv run python -m azlex_tools.session_laws.delayed_repeals data/research/council/2025_Statutory_Repeals.pdf --root ars \\
        --carry <the previous ars/statutory-delayed-repeals.md> \\
        --url https://www.azleg.gov/alisPDFs/council/2025_Statutory_Repeals.pdf
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools import frontmatter

OUT_NAME = "statutory-delayed-repeals.md"
FIELDS = ["kind", "citation", "sections", "et_seq", "date", "condition", "act_citation", "subject", "page"]
CARRIED = ["source", "source_url", "through"]  # a row an earlier book lists, when it is not the frontmatter's
_SECTION = r"\d{1,2}-\d+(?:\.\d+)?[A-Z]?"
_START = re.compile(rf"^(?:{_SECTION}\b|Title\s+\d+)")
_DATE = re.compile(r"^([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})$")
_DATE_X, _CITE_X = 230, 375  # the columns' left edges, in points


def _date(text: str) -> str | None:
    m = _DATE.match(text)
    if not m:
        return None
    try:
        return dt.datetime.strptime(" ".join(m.groups()), "%B %d %Y").date().isoformat()
    except ValueError:
        return None


def _lines(page: pymupdf.Page) -> list[tuple[float, list[str]]]:
    """(top, [citation column, date column, repeal-citation column]) for each line of words on the page."""
    rows: dict[float, list[tuple]] = {}
    tp = None if cast(str, page.get_text()).strip() else page.get_textpage_ocr(dpi=300, full=True)  # the 2025 book is a scan
    words = cast("list[tuple[float, float, float, float, str, int, int, int]]", page.get_text("words", textpage=tp))
    for x0, y0, _x1, _y1, word, *_ in sorted(words, key=lambda w: w[1]):
        top = next((y for y in rows if abs(y - y0) <= 2), y0)  # a column's word set a point lower is the same line
        rows.setdefault(top, []).append((x0, word))
    out = []
    for y in sorted(rows):
        cols = [[], [], []]
        for x, w in sorted(rows[y]):
            cols[0 if x < _DATE_X else 1 if x < _CITE_X else 2].append(w)
        out.append((y, [_unscan(" ".join(c)) for c in cols]))
    return out


_YEAR_OCR = str.maketrans("OIl", "011")


def _unscan(text: str) -> str:
    """Undo the OCR misreadings of the scanned 2025 book: "Ch," and "sec," for "Ch." and "sec.", "LO7" and "LI9" for L07
    and L19, "ISS" for 1SS, "sec. |" for sec. 1, braces for parentheses. Born-digital books have none of these."""
    text = re.sub(r"\b(Ch|sec),", r"\1.", text)
    text = re.sub(r"(Ch\. \d+)\. sec", r"\1, sec", text)
    text = re.sub(r"\bL([0-9OIl]{2})[.,]+(?=\s)", lambda m: f"L{m.group(1).translate(_YEAR_OCR)},", text)
    text = re.sub(r"\b(?:[Il]SS|18S)\b", "1SS", text)
    text = re.sub(r"(sec\.) \|", r"\1 1", text)
    text = re.sub(r"(\d-\d+),(\d)", r"\1.\2", text)  # "(36-2999,51 et seq.)"
    text = re.sub(r"(?:^|\s+)[|l.,]$", "", text.replace("{", "(").replace("}", ")"))
    return text


# "III. CONDITIONALLY", not the contents' "III. Conditionally"; the words, not the numeral, name the part, since the
# 2025 book is a scan whose OCR reads "III." as "II." and "II." as "Il."
_PART = re.compile(r"^[IVl1|]{1,4}\.\s+(STATUTORY|CONDITIONALLY|CONFLICTING)\b")
KINDS = {"STATUTORY": "repeal", "CONDITIONALLY": "conditional"}  # parts I and III; V has its own layout


def rows(pdf: Path) -> list[dict]:
    """Part I's delayed and conditional repeals and part III's conditionally effective statutes, in the book's order."""
    out, kind, cur = [], None, None
    for n, page in enumerate(cast("Iterable[pymupdf.Page]", pymupdf.open(pdf)), 1):
        for _, (cite, date, rep) in _lines(page):
            if m := _PART.match(cite):  # II and IV list the same entries "BY YEAR"
                kind, cur = None if "BY YEAR" in f"{date} {rep}" else KINDS.get(m.group(1)), None
                continue
            if f"{cite} {date} {rep}".split() == ["BY", "YEAR"]:
                kind, cur = None, None
                continue
            if not kind or cite in ("A.R.S. CITATION", "BY A.R.S. CITATION") or re.fullmatch(r"\d+", cite + date + rep):
                continue
            if cur and cite and re.match(_SECTION, cite) and cur["citation"].endswith(","):
                cur["citation"] = f"{cur['citation']} {cite}"  # "37-1401, 37-1402, 37-1403," runs on
                cite = ""
            elif cite and _START.match(cite) and (date or rep):
                cur = {
                    "kind": kind,
                    "citation": cite,
                    "sections": "",
                    "et_seq": "",
                    "date": None,
                    "condition": "",
                    "act_citation": rep,
                    "subject": "",
                    "page": n,
                }
                if iso := _date(date):
                    cur["date"] = iso
                else:
                    cur["condition"] = date
                out.append(cur)
                continue
            if cur is None:
                continue
            if (
                cite
                and date
                and not date.startswith("(")
                and not _date(date)
                and f"{cur['subject']} {cite}".count("(") > f"{cur['subject']} {cite}".count(")")
            ):
                cite, date = f"{cite} {date}", ""  # a long subject's line runs into the date column (2026, 36-2517.02)
            if rep:
                cur["act_citation"] = f"{cur['act_citation']} {rep}".strip()
            if date:
                cur["condition"] = f"{cur['condition']} {date}".strip()
            if m := re.fullmatch(rf"\(({_SECTION})( et seq\.)?\)", cite):  # an article's "(31-281 et seq.)" or "(31-291)"
                cur["sections"], cur["et_seq"] = m.group(1), "yes" if m.group(2) else ""
            elif cite:
                cur["subject"] = f"{cur['subject']} {cite}".strip()
    return _sections(out)


def _sections(found: list[dict]) -> list[dict]:
    for r in found:
        if not r["citation"].startswith("Title"):
            r["sections"] = " ".join(re.findall(_SECTION, r["citation"]))
    return found


def _subject(text: str) -> str:
    return re.sub(r"^\((.*)\)$", r"\1", text.strip())


def through(found: list[dict], edition: int) -> int | None:
    """The newest session the book cites: the 2024 book (May 2024) reads through 2023's acts."""
    years = [
        2000 + int(y) if 2000 + int(y) <= edition else 1900 + int(y)
        for r in found
        for y in re.findall(r"\bL(\d{2}),", r["act_citation"] or "")
    ]
    return max(years, default=None)


def render(found: list[dict], source: str, url: str | None, through_year: int | None = None) -> str:
    fm = {"kind": "statutory-delayed-repeals", "source": source, "source_url": url, "through": through_year, "rows": len(found)}
    out = [
        frontmatter.dump(fm),
        "A.R.S. sections, articles and chapters repealed from and after a later date or on a condition (`repeal`, part "
        "I), and statutes in effect only once a condition is met (`conditional`, part III, with its deadline), as "
        "Legislative Council's Statutory Delayed Repeals lists them (`azlex_tools.session_laws.delayed_repeals`). `sections` are "
        "the sections, or the first of an article or chapter (`et_seq`). A later act may have moved a date.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "---|" * len(FIELDS),
    ]
    if any(r.get(k) for r in found for k in CARRIED):
        out[-2:] = ["| " + " | ".join(FIELDS + CARRIED) + " |", "|" + "---|" * len(FIELDS + CARRIED)]
        out.insert(
            -2,
            "Rows naming a `source` are repeals an earlier book listed whose date had passed by this one's "
            "(the book drops a repeal once it takes effect).\n",
        )
    keys = FIELDS + (CARRIED if any(r.get(k) for r in found for k in CARRIED) else [])
    for r in found:
        r = {**r, "subject": _subject(r["subject"] or "")}
        out.append("| " + " | ".join(str(r.get(k) if r.get(k) is not None else "").replace("|", " ") for k in keys) + " |")
    return "\n".join(out) + "\n"


def carry(old: list[dict], old_fm: dict, new: list[dict], edition: int) -> list[dict]:
    """The repeals of an earlier book that this one no longer lists because their date had come (by January 1 of its
    edition year): still worth a warning on the text of a year before. A repeal dropped while its date is still ahead
    was undone or moved by a later act, so it is not carried."""
    held = {(r["kind"], r["citation"]) for r in new}
    return [
        {**r, **{k: r.get(k) or old_fm.get(k) for k in CARRIED}}
        for r in old
        if r["kind"] == "repeal" and (r["kind"], r["citation"]) not in held and r["date"] and r["date"] <= f"{edition}-01-01"
    ]


def load(path: Path) -> list[dict]:
    got = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if (
            line.startswith("|")
            and len(cells) in (len(FIELDS), len(FIELDS + CARRIED))
            and cells[0] != "kind"
            and not set(cells[0]) <= set("-")
        ):
            got.append({k: v or None for k, v in zip(FIELDS + CARRIED, cells)})
    return got


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--url", help="where the book was published")
    ap.add_argument(
        "--carry",
        type=Path,
        help="an earlier book's file (ars/statutory-delayed-repeals.md): its repeals whose date has passed are kept",
    )
    args = ap.parse_args(argv)
    found = rows(args.pdf)
    cover = pymupdf.open(args.pdf)[0]
    year = re.search(
        r"\b(\d{4})\b", cast(str, cover.get_text() or cover.get_text(textpage=cover.get_textpage_ocr(dpi=300, full=True)))
    )
    source = "Legislative Council, Statutory Delayed Repeals" + (f", {year.group(1)}" if year else "")
    edition = int(year.group(1)) if year else dt.date.today().year
    if args.carry:
        old = load(args.carry)
        subjects = {(r["kind"], r["citation"]): r["subject"] for r in old}
        for r in found:  # a line the scan's OCR lost
            r["subject"] = r["subject"] or subjects.get((r["kind"], r["citation"])) or ""
        found += carry(old, frontmatter.read(args.carry)[0], found, edition)
    (args.root / OUT_NAME).write_text(render(found, source, args.url, through(found, edition)), encoding="utf-8")
    print(f"{len(found)} rows, {sum(1 for r in found if r['kind'] == 'conditional')} conditionally effective", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
