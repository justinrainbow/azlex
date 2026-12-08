"""The Secretary of State's 1996 results pages (``data/research/sos/results96/<election>/<page>.htm``, fetched from the
Wayback Machine by ``scripts/spiders/sos_results96_wayback.py``): one race per page, a column per candidate (surname and,
in the general, party), a row per county, and a Total row. The general's pages were last updated 1996-11-25, the date
of the official canvass, so they are a text witness for the scanned 1996 canvasses' figures.

    uv run python -m azlex_tools.elections.sos_results96 data/research/sos/results96 > data/research/sos/results96_rows.jsonl
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path
from typing import cast

COUNTIES = (
    "APACHE", "COCHISE", "COCONINO", "GILA", "GRAHAM", "GREENLEE", "LA PAZ", "MARICOPA", "MOHAVE", "NAVAJO", "PIMA",
    "PINAL", "SANTA CRUZ", "YAVAPAI", "YUMA",
)  # fmt: skip
PARTIES = {"Democratic Party": "DEM", "Republican Party": "REP", "Libertarian Party": "LBT", "Reform Party": "RPA"}
_NOT_CANDIDATE = re.compile(r"^(?:Totals?|Precincts(?: Reporting)?|Percent of Precincts)$", re.I)


def _cells(row: str) -> list[str]:
    out = []
    for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", row):
        c = re.sub(r"(?i)<br\s*/?>", "\n", c)
        c = html.unescape(re.sub(r"<[^>]+>", "", c))
        out.append("\n".join(x.strip() for x in c.splitlines() if x.strip()))
    return out


def _number(s: str) -> int | None:
    s = s.replace(",", "").strip()
    return int(s) if s.isdigit() else None


def parse_page(text: str) -> dict | None:
    """One race page: its title, party (a primary's), updated date and the candidates' county figures."""
    title = re.search(r"(?is)<title>(.*?)</title>", text)
    if not title:
        return None
    title = html.unescape(title[1]).strip()
    party = None
    if m := re.match(r"^(\w+ Party) - (.+)$", title):
        party, title = PARTIES.get(m[1], m[1]), m[2]
    updated = re.search(r"Last Updated on \w+, (\w+ \d+, \d{4})", text)
    rows = [_cells(r) for r in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", text)]
    if not rows:
        return {"race": title, "party": party, "updated": updated and updated[1], "candidates": []}
    head = rows[0]
    cols = [(i, h) for i, h in enumerate(head) if i and h and not _NOT_CANDIDATE.match(h.replace("\n", " "))]
    candidates = []
    for i, h in cols:
        lines = h.split("\n")
        name, cparty = lines[0], (lines[1] if len(lines) > 1 else party)
        counties, total = {}, None
        for r in rows[1:]:
            if len(r) <= i or not r:
                continue
            label = r[0].upper()
            if label in COUNTIES:
                counties[label.title()] = _number(r[i])
            elif label in ("TOTAL", "TOTALS"):
                total = _number(r[i])
        candidates.append({"name": name, "party": cparty, "counties": counties, "votes": total})
    return {"race": title, "party": party, "updated": updated and updated[1], "candidates": candidates}


def candidates(root: Path):
    """Every candidate on every page under ``root/<election>/``, one dict each."""
    for page in sorted(root.glob("*/*.htm")):
        got = parse_page(page.read_text(errors="replace"))
        if not got:
            continue
        election = "1996 General" if "general" in page.parent.name.lower() else "1996 Primary"
        for c in got["candidates"]:
            yield {"election": election, "race": got["race"], "page": str(page), "updated": got["updated"], **c}


GE = "data/research/sos/canvass/1996/files__hist__canvass1996ge.pdf"
PE = "data/research/sos/canvass/1996/files__hist__canvass1996pe.pdf"
_RACE_TEXT = {"U.S. PRESIDENT": "PRESIDENT OF THE UNITED STATES"}


def with_results96(
    rows: list[dict], root: Path = Path("data/research/sos/results96"), names: dict | None = None
) -> tuple[list[dict], int]:
    """The 1996 general's and primary's races from the Secretary of State's results pages (their figures are the
    canvass's: every general page checked against the scan agrees to the vote). A scanned row of the race, party and
    surname takes the pages' figures and is checked by them; a candidate no row has is added under the full name a
    vision reader of the scan gives that surname, race and party (``names``: key -> name), else the pages' surname.
    Returns the rows and how many were settled or added."""
    from azlex_tools.elections.canvass_results import _CANONICAL, _surname, office_of

    if not root.is_dir():
        return rows, 0
    names = reader_names() if names is None else names
    letters = lambda n: re.sub(r"[^a-z]", "", (n or "").lower())  # noqa: E731
    index: dict[tuple, int] = {}
    for i, r in enumerate(rows):
        if r.get("file") in (GE, PE):
            index.setdefault((r["file"], office_of(r.get("race") or ""), r.get("party"), letters(_surname(r["name"]))), i)
    added, n = [], 0
    for c in candidates(root):
        file = GE if c["election"] == "1996 General" else PE
        race = cast(str, _RACE_TEXT.get(c["race"], c["race"]))  # a page's title
        if not any(office_of(race)[0].startswith(k) for k in _CANONICAL.values()):
            continue  # a judge's retention, a proposition: not a candidate race the canvasses' other years hold
        key = (file, office_of(race), c["party"], letters(c["name"].split()[-1]))
        figures = {
            "votes": c["votes"],
            "counties": {k: v for k, v in c["counties"].items() if v},
            "checks": None,
            "witness": f"the Secretary of State's 1996 results page {Path(c['page']).name}",
        }
        if c["votes"] is None or sum(figures["counties"].values()) != c["votes"]:
            continue
        if (i := index.get(key)) is not None:
            r = rows[i]
            if r.get("checks") or r.get("votes") != c["votes"] or (r.get("counties") or {}) != figures["counties"]:
                rows[i] = {**r, **figures, "read": f"{r.get('read') or 'ocr'}+results96"}
            n += 1
            continue
        # the scan's row of this candidate under another race's heading (1996 general, page 14: the readers lost LD23's
        # headings and read Senator Kennedy and Representatives Armstead and Aguirre on under LD22's House race): the
        # same party, surname and votes, under a race the results pages do not give it; it takes the pages' race
        moved = [
            i
            for i, r in enumerate(rows)
            if r.get("file") == file
            and office_of(r.get("race") or "") != office_of(race)
            and r.get("party") == c["party"]
            and letters(_surname(r["name"])) == key[3]
            and r.get("votes") == c["votes"]
        ]
        if len(moved) == 1:
            i = moved[0]
            rows[i] = {**rows[i], **figures, "race": race, "read": f"{rows[i].get('read') or 'ocr'}+results96"}
            n += 1
            continue
        added.append({"file": file, "race": race, "party": c["party"], "name": names.get(key) or c["name"].title(), "write_in": False,
                      "winner": False, "page": None, "read": "results96", **figures})  # fmt: skip
    return rows + added, n + len(added)


def reader_names() -> dict[tuple, str]:
    """(file, office, party, surname letters) -> the full name a vision reader of the 1996 canvass scans gives it."""
    from azlex_tools.elections.canvass_results import _surname, halves_rows, office_of, reading_rows
    from azlex_tools.ocr import vlm

    out: dict[tuple, str] = {}
    for file in (GE, PE):
        node = Path(file).stem
        pages = sorted({int(f.name[1:5]) for f in (vlm.VLM_ROOT / node).glob("p[0-9][0-9][0-9][0-9].*.md")})
        race = None
        for p in pages:
            got = vlm.readings(node, p)
            read = [
                reading_rows(t)
                for (rd, part), (_, t) in sorted(got.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
                if part is None
            ]
            read += [halves_rows(t, got[(rd, "R")][1]) for (rd, part), (_, t) in got.items() if part == "L" and (rd, "R") in got]
            for rows in read:
                last = race
                for r in rows:
                    last = r.get("race") or last
                    name = re.sub(r"\s*\*\s*$", "", r["name"]).strip()
                    if not last or not r.get("party") or len(name.split()) < 2:
                        continue
                    key = (file, office_of(last), r["party"], re.sub(r"[^a-z]", "", _surname(name).lower()))
                    out.setdefault(key, name.title() if name.isupper() else name)
            race = next((r.get("race") for rows in read for r in reversed(rows) if r.get("race")), race)
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for r in candidates(Path(argv[0] if argv else "data/research/sos/results96")):
        print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


if __name__ == "__main__":
    raise SystemExit(main())
