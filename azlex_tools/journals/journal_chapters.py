"""Each act's bill number as the journals' histories of bills give it, a reading independent of the Session Laws.

Each chamber's journal closes with a history of the bills it handled (an "INDEX TO HOUSE JOURNAL" before about 1975,
then "HISTORY OF HOUSE BILLS"): the bill's number and sponsors, its actions, and, where it became law, its chapter
on a line of its own after the governor's approval::

    HOUSE BILL 19, by Committee on Judiciary, Suffrage & Elections, repealing conflicting section of law ...
    4-12 Governor approved 747
    Chapter 112.                                                                            (1969)

    BILL 2007, by Representative Evans -- property disposal by public officer
    Governor signed
    CHAPTER 57                                                                              (1985)

A "CHAPTER N" line is the chapter of the entry above it; one naming another act inside a title ("HB 2223, Ch 248")
is not on a line of its own. The pages are read from the Tesseract cache (``azlex_tools.ocr.ocr``), the history's columns
in reading order. The journals before 1963 print no chapter.

The result is written per session as ``journal-bill-chapters.md`` (chapter, bill, the journal and page of each
reading) for the index to weigh with the act's heading and the printed tables.

    uv run python -m azlex_tools.journals.journal_chapters data/research/azmemory_manifest/manifest_2026-11-19.tsv --root ars
"""

from __future__ import annotations

import argparse
import collections
import csv
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter

OUT_NAME = "journal-bill-chapters.md"
OCR_DIR = Path("data/research/azmemory_downloads/ocr")
AZMEMORY = "https://azmemory.azlibrary.gov/nodes/view/{node}"
YEARS = (1957, 1996)

_ORDINAL = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
# the history's opening heading (or the running head of its pages): where a journal's own day-by-day pages end
# ("1078 HOUSE HISTORY OF SENATE BILLS", the House journal's of the Senate's bills, 1988-1996)
_START = re.compile(
    r"^\s*(?:\d{1,4}\s+)?(?:(?:HOUSE|SENATE)\s+)?(?:HISTORY OF (?:HOUSE|SENATE) BILLS|INDEX TO (?:THE )?(?:HOUSE|SENATE) JOURNAL)\b"
)
# a section of the history: the House's bills, or the other chamber's it received ("HISTORY OF SENATE BILLS")
_SECTION = re.compile(r"\b(HOUSE|SENATE)\s+BILLS\b")
# an entry's head: "HOUSE BILL 19, by", "HOUSE BILL NO. 27, by", "BILL 2007, by" (the chamber's word a line above)
# (and, with its chamber named, the other chamber's bill under its title: "HOUSE BILL 2029, state treasurer; pooled
# investment fund", the Senate's history of House bills, 1979-1986)
_HEAD = re.compile(
    r"^(?:(HOUSE|SENATE)\s*)?BILL\s+(?:NO\.?\s*)?(\d{1,4})\s*(?:[,.]?\s*(?:by\b|co-?sponsored\b|$)|(?(1),\s*[a-z*]|(?!)))", re.I
)
# a resolution's or memorial's entry ("SENATE CONCURRENT RESOLUTION 1002, by Senators Hill, ...", "HOUSE MEMORIAL 2001"):
# no bill's, so the lines after it are not the bill's above it
_OTHER_HEAD = re.compile(r"^(HOUSE|SENATE)\s+(?:(CONCURRENT|JOINT)\s+)?(RESOLUTION|MEMORIAL)\s+(?:NO\.?\s*)?(\d{1,4})\b", re.I)


# an entry's first reading: one to an entry, so a second within one is the next entry's, its head lost to the OCR
# ("HOUSE BILL 2194, ... Held in Committees" / "1-1 First Reading--referred to Rules, Env", 1995 House p. 676)
_FIRST_READING = re.compile(
    r"^(?:\d{1,2}[/-]\d{1,2}\s+|[-–—]\s+)?(?:First\s+Reading|Introduction\s+and\s+first\s+reading)\b", re.I
)


def other_measure(m: re.Match) -> str:
    """ "SCR1002" for a resolution's or memorial's head (``_OTHER_HEAD``)."""
    return m.group(1)[0].upper() + (m.group(2) or "")[:1].upper() + m.group(3)[0].upper() + m.group(4)


_CHAMBER_ALONE = re.compile(r"^(HOUSE|SENATE)$")
# a bill's head under its title, its chamber a line of its own or the history's section ("HOUSE" / "3/1" / ... / "HISTORY
# OF HOUSE BILLS" / "BILL 2149, alcohol; child; driver's license suspension", the 1984 Senate's history of House bills,
# its dates' column read between)
_LOOSE_HEAD = re.compile(r"^BILL\s+(?:NO\.?\s*)?(\d{1,4})\s*,\s*[a-z*]", re.I)
# a line of dates or page numbers alone, a column of the history read apart from its entries: not the head's end
_COLUMN = re.compile(r"^[\d/ .,]+$")
# the chapter on a line of its own: "Chapter 112.", "CHAPTER 57", "CHAPTER 12 - Emergency", "Chapter 3. :",
# "CHAPTER 136 — effective 10/1/78", "CHAPTER 149 — in part effective 10/1/78" (1978)
_CHAPTER = re.compile(
    r"^(?:CHAPTER|Chapter)\s+(\d{1,3})\s*(?:[.,:;]\s*)*"
    r"(?:[-–—~]+\s*(?:Emergency|effective|in part|without)\b.*|\(E\))?\s*[.:]?\s*$",
    re.I,
)


def session_slug(year: int, title: str) -> str | None:
    """ "1985, HJ Thirty-Seventh Leg, 1st RS" -> "37th-legislature-1st-regular-session"; None for a title that names no
    session."""
    m = re.search(r"\b(\d)(?:st|nd|rd|th)\s+(RS|SS)\b", title)
    if not m:
        return None
    leg = (year - 1911) // 2
    return f"{_nth(leg)}-legislature-{_nth(int(m.group(1)))}-{'regular' if m.group(2) == 'RS' else 'special'}-session"


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def bill_name(chamber: str | None, number: int, year: int) -> str | None:
    """ "HB19"; from 1971 on a number alone gives its chamber (the Senate's from 1001, the House's from 2001)."""
    if year >= 1971 and number >= 1001:
        return f"{'SB' if number < 2000 else 'HB'}{number}"
    return f"{chamber[0]}B{number}" if chamber else None


def journal_journals(manifest: Path, years: tuple[int, int] = YEARS) -> list[dict]:
    """The manifest's House and Senate journals of ``years``: node, year, chamber, title, session slug."""
    out = []
    with manifest.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            kind, year = row["kind"], int(row["year"])
            if kind not in ("house journal", "senate journal") or not years[0] <= year <= years[1]:
                continue
            slug = session_slug(year, row["title"])
            if slug:
                out.append(
                    {"node": row["node_id"], "year": year, "chamber": kind.split()[0], "title": row["title"], "slug": slug}
                )
    return out


def history_pages(pages: list[tuple[int, str]], gap: int = 15) -> set[int]:
    """The pages of a journal's history of bills: those with its heading or running head ("820 INDEX TO HOUSE
    JOURNAL", "HISTORY OF HOUSE BILLS"), and up to ``gap`` pages between two such where the OCR lost the head. Not
    every page after the first: the 1975-1977 House journals bind the index at the front, their days after it."""
    heads = sorted(p for p, t in pages if any(_START.match(re.sub(r"\s+", " ", x).strip()) for x in t.splitlines()))
    out = set(heads)
    for a, b in zip(heads, heads[1:]):
        if b - a <= gap + 1:
            out.update(range(a, b))
    return out


def readings(pages: list[tuple[int, str]], year: int, journal: str) -> list[dict]:
    """The (bill, chapter, page) each history entry gives, of a journal's pages ((page, text), in order)."""
    out: list[dict] = []
    section, cur, loose = journal.upper(), None, None
    keep = history_pages(pages)
    for page, text in pages:
        if page not in keep:
            cur = None
            continue
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if not line:
                continue
            if (s := _SECTION.search(line)) and "HISTORY" in line.upper() or (s and line.upper() == line and len(line) < 40):
                section = s.group(1)
            if m := _CHAMBER_ALONE.match(line):
                loose = m.group(1)
                continue
            if (m := _HEAD.match(line)) or (m := _LOOSE_HEAD.match(line)):
                chamber = (m.group(1) if m.re is _HEAD else "") or loose or section
                name = bill_name(chamber.upper(), int(m.group(m.re.groups if m.re is _LOOSE_HEAD else 2)), year)
                cur = {"bill": name, "page": page, "read": False} if name else None
                loose = None
                continue
            if cur is not None and _FIRST_READING.match(line):
                if cur["read"]:  # the next entry's, its head lost: no bill's until a head is read
                    cur = None
                    continue
                cur["read"] = True
            if _OTHER_HEAD.match(line):  # a resolution's entry: its chapter line, if any, is not the bill's above
                cur, loose = None, None
                continue
            if not _COLUMN.match(line):
                loose = None
            if cur is not None and (c := _CHAPTER.match(line)):
                out.append({"bill": cur["bill"], "page": cur["page"], "chapter": int(c.group(1)), "chapter_page": page})
                cur = None  # a second chapter line is no longer this entry's
    return out


def history_bills(pages: list[tuple[int, str]], year: int, journal: str) -> set[str]:
    """The measures a journal's history of bills has entries for ("SB46", "HCR2"): its heads (``_HEAD``,
    ``_LOOSE_HEAD``, ``_OTHER_HEAD``), each under its chamber or the history's section."""
    out: set[str] = set()
    section, loose = journal.upper(), None
    keep = history_pages(pages)
    for page, text in pages:
        if page not in keep:
            continue
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if not line:
                continue
            if (s := _SECTION.search(line)) and ("HISTORY" in line.upper() or (line.upper() == line and len(line) < 40)):
                section = s.group(1)
            if m := _CHAMBER_ALONE.match(line):
                loose = m.group(1)
                continue
            if (m := _HEAD.match(line)) or (m := _LOOSE_HEAD.match(line)):
                chamber = (m.group(1) if m.re is _HEAD else "") or loose or section
                name = bill_name(chamber.upper(), int(m.group(m.re.groups if m.re is _LOOSE_HEAD else 2)), year)
                if name:
                    out.add(name)
            elif m := _OTHER_HEAD.match(line):
                out.add(other_measure(m))
            if not _COLUMN.match(line):
                loose = None
    return out


def journal_pages(node: str, ocr_dir: Path = OCR_DIR) -> list[tuple[int, str]]:
    d = ocr_dir / node
    return [(int(p.stem[1:]), p.read_text(encoding="utf-8", errors="replace")) for p in sorted(d.glob("p*.txt"))]


def session_readings(journals: list[dict], ocr_dir: Path = OCR_DIR) -> dict[str, dict[int, list[dict]]]:
    """slug -> chapter -> each journal's reading of it ({bill, journal, node, page})."""
    out: dict[str, dict[int, list[dict]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for j in journals:
        pages = journal_pages(j["node"], ocr_dir)
        if not pages:
            continue
        for r in readings(pages, j["year"], j["chamber"]):
            out[j["slug"]][r["chapter"]].append(
                {"bill": r["bill"], "journal": j["chamber"], "node": j["node"], "page": r["chapter_page"]}
            )
    return out


# a reading the OCR set under the wrong entry, checked by hand: (session, chapter, journal node, bill read) -> (the bill,
# why). The House journal's 1971 index reads "HOUSE BILL 335, by Committee on Appropriations ..., Capital Outlay
# Stabilization Fund established. / Chapter 130." (p. 1257): HB 335 was vetoed (May 25, 1971), and chapter 130 is
# HB 337, as the act's heading prints it ("CHAPTER 130 House Bill 337") and HB 337's bill file holds the act's text
# (house file 306920 p. 1, "pari-mutuel wagering"); the entry between them is lost to the OCR
MISREAD = {
    ("30th-legislature-1st-regular-session", 130, "38768", "HB335"): (
        "HB337",
        "read HB335, the entry above, corrected by the act's heading and HB 337's bill file (house 306920)",
    ),
}


def corrected(slug: str, chapters: dict[int, list[dict]]) -> None:
    """In place: the readings ``MISREAD`` puts right, each with its note."""
    for ch, rows in chapters.items():
        for r in rows:
            if fix := MISREAD.get((slug, ch, str(r["node"]), r["bill"])):
                r["bill"], r["note"] = fix


def journal_bill(rows: list[dict]) -> str | None:
    """The bill a chapter's journal readings give: the one every reading gives, else none (two journals disagreeing,
    or one journal giving two, decide nothing)."""
    bills = {r["bill"] for r in rows}
    return bills.pop() if len(bills) == 1 else None


def render(slug: str, year: int, chapters: dict[int, list[dict]], journals: list[dict]) -> str:
    fm = {
        "kind": "journal-bill-chapters",
        "session": slug,
        "year": year,
        "journals": [f"{j['chamber']} {j['node']}" for j in journals],
        "chapters": len(chapters),
        "chapters_both_journals": sum(1 for rows in chapters.values() if len({r["journal"] for r in rows}) > 1),
    }
    lines = [
        frontmatter.dump(fm),
        "The chapter each bill's entry in the journals' histories of bills ends in (`azlex_tools.journals.journal_chapters`): a "
        "reading of each act's bill independent of the Session Laws. `bill` is the bill every journal's reading gives "
        "(empty where they disagree); `readings` each journal's, with its page.",
        "",
        "| chapter | bill | readings |",
        "|---:|---|---|",
    ]
    for ch in sorted(chapters):
        rows = chapters[ch]
        cites = "; ".join(
            f"{r['bill']} ({r['journal']} {r['node']} p{r['page']}{', ' + r['note'] if r.get('note') else ''})" for r in rows
        )
        lines.append(f"| {ch} | {journal_bill(rows) or ''} | {cites} |")
    return "\n".join(lines) + "\n"


_ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([SH]B\d+)?\s*\|\s*(.*?)\s*\|$")


def load_session(path: Path) -> dict[int, str | None]:
    """chapter -> the bill the journals agree on (None where they disagree), from a ``journal-bill-chapters.md``."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := _ROW.match(line):
            out[int(m.group(1))] = m.group(2)
    return out


def vote(
    journals: str | None,
    bill: str | None,
    table: str | None,
    heading: str | None,
    vlm: str | None,
    reread: str | None = None,
) -> tuple[str, str] | None:
    """(bill, bill_source) where the journals' bill (the one they agree on) and one other reading, the printed table's,
    the heading's, the VLM's or the heading's number read again (``reread``, digits only, from the Chapter-Bill table:
    it reads no chamber, so it counts with the heading's letters), agree against ``bill``, the one chosen from the
    volume; else None. The journals alone overrule nothing (Laws 1975, ch. 71: the table of acts and both journals
    SB 1395, the heading and its re-read 1335)."""
    if not journals or journals == bill:
        return None
    letters = re.match(r"[A-Z]+", heading or "")
    reread_bill = letters[0] + reread if letters and reread else None
    readings = (("table", table), ("heading", heading), ("vlm", vlm), ("reread", reread_bill))
    agreeing = next((name for name, b in readings if b == journals), None)
    return (journals, f"journals+{agreeing}") if agreeing else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--ocr-dir", type=Path, default=OCR_DIR)
    ap.add_argument("--year-from", type=int, default=YEARS[0])
    ap.add_argument("--year-to", type=int, default=YEARS[1])
    args = ap.parse_args(argv)
    journals = journal_journals(args.manifest, (args.year_from, args.year_to))
    by_session = session_readings(journals, args.ocr_dir)
    for slug, chapters in sorted(by_session.items()):
        js = [j for j in journals if j["slug"] == slug]
        year = js[0]["year"]
        sdir = args.root / str(year) / slug
        if not sdir.is_dir():
            print(f"{slug}: no session directory under {args.root}/{year}", file=sys.stderr)
            continue
        corrected(slug, chapters)
        (sdir / OUT_NAME).write_text(render(slug, year, chapters, js), encoding="utf-8")
        print(f"{year} {slug}: {len(chapters)} chapters", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
