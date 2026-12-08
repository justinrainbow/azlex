"""Ballot measure results from Legislative Council's election results memo.

After each general election Council publishes a memo (``www.azleg.gov/alisPDFs/council/2024_election_results_memo.pdf``,
fetched by ``scripts/spiders/council_memos.py``) listing every measure since statehood with its year, subject,
proposition number, and aye and nay votes, by kind: constitutional amendments, initiatives, referendums. The memo does
stars a measure that was on a special election ("* special election"): its election is written "<year> Special", the
others the year alone (the memo does not name the general).

Each year's measures are written as ``ballot-measures-council.md`` in the session whose volume would print them (the
next year's regular session); ``azlex_tools.elections.elections`` uses them after the volume's reading and the canvass
(``fill_from_council``).

    uv run python -m azlex_tools.elections.council_elections data/research/council/2024_election_results_memo.pdf --root ars \\
        --url https://www.azleg.gov/alisPDFs/council/2024_election_results_memo.pdf
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools.elections import elections
from azlex_tools.session_laws import tosa

OUT_NAME = "ballot-measures-council.md"
# a subject never runs over a year: the next year's heading ("2024 Death benefit; ...") must start it again. The
# early measures took a pair of numbers ("Delinquent taxes (Prop. 310-311)"), the first of which is the measure's. A
# year heading is a line of its own (``_mark_lines`` writes it ⟪1952⟫), so a year inside a subject ("Graduated net income
# tax, ch. 39, Laws 1933, repealed by ch. 8, 1st special session, June, 1933 (Prop. 302-303)") does not start one. A
# subject starts with a capital or with "1%" / "1st" ("1% property tax limitation* (Prop. 106)", 1980; "1st or 2nd
# conviction ... (Prop. 301)", 1998), and may hold a short lowercase aside ("Watercraft (boats) license tax", 1966).
# A measure has its votes, or a note in the votes' column instead (``_mark_lines`` writes it ⟦...⟧: "Ruled off ballot").
_ENTRY = re.compile(
    r"⟪(\d{4})⟫|((?:[A-Z]|\d{1,2}(?:%|st|nd|rd|th)\s)(?:(?!⟪|\((?:continued|Props?\.?\s*\d))(?:[^()⟦⟧]|\([a-z]{1,12}\))){2,400}?)\s*"
    r"\(Props?\.?\s*(\d{1,3})(?:-\d{1,3})?\)\s*[*∗]?\s*(?:(?:X\s*)*([\d,]{3,})\s+([\d,]{3,})|⟦([^⟧]*)⟧)"
)
# a year heading: a line holding only the year
_YEAR_LINE = re.compile(r"^\s*((?:19|20)\d{2})\s*$")
# a measure's number ending its line ("Excise taxation; production (Prop. 308-309)"), the note beside it in the votes'
# column after a run of spaces ("... Not on ballot"), or on a line of its own set far in ("            Not on ballot –
# See Adams v. Bolin, 74 Ariz. 2", 1952)
_NUMBER_END = re.compile(r"^(.*\(Props?\.?\s*\d{1,3}(?:-\d{1,3})?\)[*∗]?)(?:\s{3,}(\S.*?))?\s*$")
_NOTE_LINE = re.compile(r"^\s{8,}(?![X\d])(\S.*?)\s*$")  # the votes' column: a note, not "X 859,675 1,502,368"


# the memo's sections, in its order: what kind of measure each one under them is
_SECTIONS = [
    (
        re.compile(r"CONSTITUTIONAL AMENDMENTS\s+Referred by the Legislature"),
        "constitutional amendment, referred by the Legislature",
    ),
    (re.compile(r"Initiated by Petition"), "constitutional amendment, initiated by petition"),
    (re.compile(r"INITIATIVE MEASURES(?!\s+\d)"), "initiative"),
    (re.compile(r"REFERENDUM MEASURES\s+Referred by the Legislature"), "referendum, referred by the Legislature"),
    (re.compile(r"(?<!Legislature )Referred by Petition(?!\s+\d)"), "referendum, referred by petition"),
    (re.compile(r"SALARY COMMISSION RECOMMENDATIONS(?!\s+\d)"), "salary commission recommendation"),
]
# a subject over two lines whose votes print beside its first ("Initiative and referendum measures; prohibitions; X
# 476,770 435,520 requirements (Prop. 105)"): the votes moved after the number
_WRAPPED = re.compile(
    # the votes after an unfinished subject (a word, a semicolon or a star before them, not a closing "(Prop. N)"), its
    # second line a lowercase word or a capitalized one ("Raise the minimum wage for working X 987,347 523,070 Arizona act
    # (Prop. 202)"), the number alone ("Exempt household goods from personal property tax X 319,595 80,088 (Prop. 102)",
    # 1968), or after "(continued)" where the subject runs on to the next page ("Mobile homes taxed ad valorem property
    # tax X 293,813 106,660 (continued) (Prop. 103)"; "... for counties, cities X 206,817 40,595 (continued) and towns∗
    # (Prop. 108)", 1980), no year in it
    r"(?<=[A-Za-z;,*∗] )((?:X\s+)+)([\d,]{3,})\s+([\d,]{3,})\s+(?:\(continued\)\s*)?"
    r"((?:[A-Za-z](?:(?!⟪)[^()⟦⟧]){0,400}?)?)\s*(\(Props?\.?\s*\d{1,3}(?:-\d{1,3})?\))"
)


def unwrap(flat: str) -> str:
    """The flat memo text with each wrapped subject's votes moved after its number (``_WRAPPED``)."""
    return _WRAPPED.sub(lambda m: f"{m[4]}{' ' if m[4] else ''}{m[5]} {m[1]}{m[2]} {m[3]}", flat)


def _mark_lines(text: str) -> str:
    """The memo's page text with what its layout says marked for the flat reading: a year heading's line as ⟪1952⟫,
    and a note printed in the votes' column of a measure with no votes as ⟦Ruled off ballot⟧ after its number (its
    lines joined), so neither runs into a subject ("Not on ballot – See Adams v. Bolin, 74 Ariz. 2" is 1952 Prop.
    310's note, not the start of Prop. 312's subject "Labor organizations")."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if y := _YEAR_LINE.match(line):
            out.append(f"⟪{y[1]}⟫")
            continue
        m = _NUMBER_END.match(line)
        if not m:
            out.append(line)
            continue
        note = [m[2]] if m[2] and not re.match(r"[X\d]", m[2]) else []
        j = i
        while j < len(lines):  # the note's lines below, set as far in (blank lines between them)
            if not lines[j].strip():
                j += 1
                continue
            n = _NOTE_LINE.match(lines[j])
            if not n or "(Prop" in lines[j]:
                break
            note.append(n[1])
            j += 1
            i = j
        out.append(f"{m[1]} ⟦{' '.join(note)}⟧" if note else line)
    return "\n".join(out)


def measures(pdf: Path) -> list[dict]:
    """(year, number, subject, aye, nay, kind) for every measure the memo lists; the kind is the memo's section."""
    text = "\n".join(cast(str, p.get_text()) for p in pymupdf.open(pdf))
    flat = re.sub(r"\s+", " ", _mark_lines(text))
    flat = unwrap(flat)
    # each section's start: its heading's last appearance before its first measure (the contents page names them all)
    marks: list[tuple[int, str]] = []
    for pattern, kind in _SECTIONS:
        hits = [m.start() for m in pattern.finditer(flat)]
        after = [h for h in hits if not marks or h > marks[-1][0]]
        if after:
            marks.append((after[0] if len(after) == 1 else after[1] if after[0] < 2000 else after[0], kind))
    out, year = [], None
    for m in _ENTRY.finditer(flat):
        if m.group(1):
            year = int(m.group(1))
        elif year:
            # the memo stars a measure put to a special election ("Legislature; membership* (Prop. 100-101)", 1950;
            # its footnote: "* special election"), as "*" or "∗"
            special = m.group(2).rstrip().endswith(("*", "∗"))
            subject = re.sub(r"^(?:X\s+)+|\s+X$", "", m.group(2).strip(" ,;*∗")).strip()
            subject = re.sub(r"^(?:[\d,]{3,}\s+)+", "", subject)  # the row before's votes run in ("211,433 36,495 Property ...")
            kind = next((k for pos, k in reversed(marks) if pos < m.start()), None)
            out.append(
                {
                    "year": year,
                    "number": int(m.group(3)),
                    "description": subject,
                    "yes": int(m.group(4).replace(",", "")) if m.group(4) else None,
                    "no": int(m.group(5).replace(",", "")) if m.group(5) else None,
                    # the memo's note for a measure with no votes ("Ruled off ballot", "Not on ballot – See Adams
                    # v. Bolin, 74 Ariz. 2")
                    "note": m.group(6).strip() if m.group(6) is not None else None,
                    "kind": kind,
                    "special": special,
                }
            )
    return out


def measure_key(number: int, election: str | None) -> str:
    """A memo measure's key in ``measure_kinds`` and ``measure_notes``: its number, and " Special" after it for one on a
    special election (1950's Prop. 102 on the general and on the special are two measures)."""
    return f"{number} Special" if "Special" in str(election or "") else str(number)


def session_dir(root: Path, year: int) -> Path | None:
    """The regular session whose volume prints the election before it; before 1927 a legislature's one regular
    session is named without its ordinal ("7th-legislature-regular-session", 1925)."""
    exact = sorted(root.glob(f"{year}/{tosa.regular_slug(year)}"))
    return (exact or sorted(root.glob(f"{year}/*-legislature-regular-session")) or [None])[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--url", required=True)
    args = ap.parse_args(argv)
    by_year: dict[int, list[dict]] = {}
    for m in measures(args.pdf):
        by_year.setdefault(m["year"], []).append(m)
    for year, ms in sorted(by_year.items()):
        session = session_dir(args.root, year + 1)
        if session is None:
            print(f"{year}: no session directory for {tosa.regular_slug(year + 1)}", file=sys.stderr)
            continue
        rows = [
            {
                "number": m["number"],
                "election": f"{year} Special" if m.get("special") else str(year),
                "yes": m["yes"],
                "no": m["no"],
                "passed": m["yes"] > m["no"] if m["yes"] is not None and m["no"] is not None else None,
                "votes_from": f"Legislative Council's election results memo {args.url}",
                "description": m["description"],
                "pages": [],
            }
            for m in ms
        ]
        # each measure's kind, the memo's section it is under, and the note the memo prints for one with no votes
        # (``measure_kinds`` and ``measure_notes``, as JSON: ``measure_key`` -> kind or note)
        kinds = json.dumps(
            {measure_key(m["number"], r["election"]): m["kind"] for m, r in zip(ms, rows) if m.get("kind")}, sort_keys=True
        )
        notes = {measure_key(m["number"], r["election"]): m["note"] for m, r in zip(ms, rows) if m.get("note")}
        extra = {"measure_kinds": kinds, **({"measure_notes": json.dumps(notes, sort_keys=True)} if notes else {})}
        text = elections.render(session, rows, extra).replace(
            "as the session's Session Laws print the election results, from the pages' OCR (`azlex_tools.elections.elections`)",
            f"as Legislative Council's election results memo lists the {year} measures (`azlex_tools.elections.council_elections`); "
            'a measure the memo stars was on a special election (its election reads "<year> Special"); the memo does not name the others\' election',
        )
        (session / OUT_NAME).write_text(text, encoding="utf-8")
    print(f"{sum(len(v) for v in by_year.values())} measures over {len(by_year)} years", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
