"""Mid-term member changes from the footnotes of the House's and Senate's journals' rosters (azleg.gov, 2007 on).

Each journal opens with its chamber's and the other chamber's members, a changed seat starred, and a footnote under
the table says what happened:

- the House's, 2014 on: "Charlene Fernandez resigned from the House on November 15, 2021, Brian Fernandez was
  appointed by the Yuma County Board of Supervisors November 22, 2021 and was sworn in as Representative on November
  23, 2021 to fill the vacancy in Legislative District 4." (also "passed away", "was expelled");
- the Senate's, 2007 on: "*****Sworn in December 9, 2021 to replace Randall Friese who resigned November 15, 2021.",
  the successor the roster's row with as many stars ("MATHIS, Christopher****").

The changes are written as ``data/member_changes/azleg_journals.tsv``, in the columns of the 1912-1996 journals'
(``azlex_tools.journals.member_changes``), which the index joins with the other sources.

    uv run python -m azlex_tools.journals.journal_footnotes [--journals data/research/journals]  # from the main checkout
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

from azlex_tools.journals import member_changes as mc

OUT = mc.SOURCES_DIR / "azleg_journals.tsv"
JOURNALS = Path("data/research/journals")
FRONT = 14  # the rosters stand in a journal's first pages

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH},?\s+[\dIl]{{1,2}}\s?,?\s*\d{{4}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}})"
_NAME = r"[A-ZÀ-Þ][\w'’.\"“”À-ÿ -]+?"
_HOW = r"(?P<how>resigned|passed away|died|was expelled|vacated (?:the |her |his )?seat)"
# the House's: who left, how, when; who was appointed, when; sworn in when; the district
_HOUSE = re.compile(
    rf"^\W*(?:(?:Senator|Representative|Rep\.|Sen\.)\s+)?(?P<left>{_NAME})\s+{_HOW}\b"
    rf"(?:[^0-9]*?(?P<left_date>{_DATE}))?.*?"
    rf"(?:\.\s+|,?\s+and\s+|,\s+)(?P<succ>{_NAME})\s+was\s+appointed\b(?P<rest>.*)$",
    re.S,
)
# the Senate's: sworn in when, to replace whom, who left how and when
_SENATE = re.compile(
    rf"^\W*Sworn\s+in\s+(?:on\s+)?(?P<seated>{_DATE})\s+to\s+replace[d]?\s+(?:(?:Senator|Representative)\s+)?"
    rf"(?P<left>{_NAME})\s+(?:who|woo)\s+(?P<how>resigned|passed away|died|was expelled|vacated seat|did not take)"
    rf"(?:[^0-9]*?(?P<left_date>{_DATE}))?",
    re.S,
)
_STARRED = re.compile(r"^\s*(?P<name>[A-ZÀ-Þ][A-ZÀ-Þ'’ .-]+,\s*[^*\n]+?)\s*(?P<stars>\*+)\s*$", re.M)
_FOOTNOTE = re.compile(r"^\s*(?P<stars>\*+)\s*(?P<text>(?:.|\n(?!\s*\*))+)", re.M)


def _date(printed: str | None, year: int) -> str:
    if not printed:
        return ""
    p = re.sub(r"(?<=\d)[Il]|[Il](?=\d)", "1", printed.replace(" ,", ","))
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", p.strip())
    if m:
        y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        return f"{y:04d}-{int(m[1]):02d}-{int(m[2]):02d}"
    m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2})\s?,?\s*(\d{4})", p.strip())
    if not m:
        return ""
    month = next((i for i, x in enumerate(mc.MONTHS, 1) if x.lower().startswith(m[1].lower()[:3])), None)
    return f"{int(m[3]):04d}-{month:02d}-{int(m[2]):02d}" if month else ""


def _how(word: str) -> str:
    w = word.lower()
    return "died" if "pass" in w or "died" in w else "expelled" if "expel" in w else "resigned"


def _session(year: int) -> str:
    leg = (year - 1913) // 2 + 1
    suffix = "th" if 10 <= leg % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(leg % 10, "th")
    return f"{leg}{suffix}-legislature-{'1st' if year % 2 else '2nd'}-regular-session"


def _chamber(text: str, own: str | None) -> str | None:
    if re.search(r"\bSenate (?:vacancy|seat)|vacancy in the Senate|as Senator\b|from the Senate", text):
        return "senate"
    if re.search(r"\bHouse (?:vacancy|seat)|vacancy in the House|as Representative\b|from the House", text):
        return "house"
    return own


def page_chamber(text: str) -> str | None:
    """The chamber a roster page lists: its heading ("MEMBERS OF THE HOUSE OF REPRESENTATIVES"), else its member
    column's ("REPRESENTATIVE", "SENATOR"); None for a page that names neither."""
    head = text[:400]
    if m := re.search(r"MEMBERS\s+OF\s+THE\s+(SENATE|HOUSE)", head):
        return "senate" if m[1] == "SENATE" else "house"
    if m := re.search(r"^\s*(SENATORS?|REPRESENTATIVES?)\s*$", head, re.M):
        return "senate" if m[1].startswith("SENATOR") else "house"
    return None


def _given_first(name: str) -> str:
    """ "MATHIS, Christopher" as "Christopher Mathis"."""
    sur, _, given = name.partition(",")
    return f"{given.strip()} {sur.strip().title()}" if given.strip() else name.strip()


def page_changes(text: str, year: int, own: str, page: int, node: str) -> list[dict]:
    """The changes a journal page's footnotes give."""
    starred = {m["stars"]: _given_first(m["name"]) for m in _STARRED.finditer(text)}
    out = []
    for f in _FOOTNOTE.finditer(text):
        body = " ".join(f["text"].split())
        s_form, after = False, ""
        row = {"county": "", "where": "", "appointed_date": "", "node_id": node, "pages": str(page), "certainty": "journal"}
        if h := _HOUSE.match(body):
            rest = after = h["rest"]
            appointed = re.search(rf"(?:on\s+)?({_DATE})", rest)
            sworn = re.search(rf"(?:sworn in|Oath of Office)[^0-9]*?(?:on\s+)?({_DATE})", rest, re.I)
            dist = re.search(r"Legislative\s+District\s+(\d{1,2})", body)
            row |= {
                "left": mc.clean_name(h["left"]),
                "how": _how(h["how"]),
                "left_date": _date(h["left_date"], year),
                "successor": mc.clean_name(h["succ"]),
                "appointed_date": _date(appointed[1], year) if appointed and appointed.start() < 80 else "",
                "seated_date": _date(sworn[1], year) if sworn else "",
                "where": f"District {dist[1]}" if dist else "",
            }
        elif (s := _SENATE.match(body)) and (succ := starred.get(f["stars"])):
            if s["how"] == "did not take":
                continue  # a member-elect who never sat: no change of a member
            s_form = True
            row |= {
                "left": mc.clean_name(s["left"]),
                "how": _how(s["how"]),
                "left_date": _date(s["left_date"], year),
                "successor": mc.clean_name(succ),
                "seated_date": _date(s["seated"], year),
            }
        else:
            continue
        if row["left_date"] and row["seated_date"] and row["left_date"] > row["seated_date"]:
            row["left_date"] = ""  # a misprinted year ("resigned December 12, 2022", seated January 10, 2022)
        # the Senate's form: the roster table the starred row is in; the House's: the seat the successor filled ("to
        # fill the vacancy in the Senate" before it is the leaver's new seat: Stahl Hamilton's, 2021)
        chamber = own if s_form else (_chamber(after, None) or _chamber(body, None) or own)
        out.append({"session_slug": _session(year), "chamber": chamber, **row})
    return out


def read_all(folder: Path = JOURNALS) -> list[dict]:
    """Every held journal's footnoted changes (2007 on), one row per seat change (the first journal's and page's)."""
    import pymupdf

    out, seen = [], set()
    for path in sorted(folder.glob("*.pdf")):
        m = re.fullmatch(r"(house|senate)-(\d{4})\.pdf", path.name)
        if not m:
            continue
        year = int(m[2])
        with pymupdf.open(path) as doc:
            here = m[1]
            for i in range(min(FRONT, len(doc))):
                text = str(doc[i].get_text())
                here = page_chamber(text) or here  # a roster's later pages go on with its chamber
                for r in page_changes(text, year, here, i + 1, path.stem):
                    key = (
                        mc.legislature_of(r["session_slug"]),
                        r["chamber"],
                        mc.fold_name(r["left"]),
                        mc.fold_name(r["successor"]),
                    )
                    if key not in seen:
                        seen.add(key)
                        out.append(r)
    return out


HEADER = """# Mid-term member changes, 2007 on, from the footnotes under the rosters at the front of the House's and Senate's
# journals (azleg.gov's journal PDFs, held in data/research/journals) by azlex_tools.journals.journal_footnotes: facts
# and pages only. Columns as journals.tsv; node_id = the journal ("house-2022": the House's of 2022), pages = its page.
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--journals", type=Path, default=JOURNALS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    rows = read_all(args.journals)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        f.write(HEADER)
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(mc.TRACKED_COLUMNS)
        for r in rows:
            w.writerow([r.get(c, "") for c in mc.TRACKED_COLUMNS])
    print(f"{args.out}: {len(rows)} changes", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
