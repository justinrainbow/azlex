"""Maricopa County's own official canvasses (``scripts/spiders/maricopa_canvass_wayback.py``): the county's votes for
each candidate in each state race, read from the text layer of its Board of Supervisors summary report. A second
witness for the Maricopa column of a scanned statewide canvass, and the whole result of a district inside the county.

Two layouts. The election-management summary ("FINAL OFFICIAL RESULTS / MRC_20180828_E", 2016 and 2018) prints a
contest's heading ("REP - State Rep Dst 13 (vote for 2)") after its precinct count ("29/29 100.00%"), then each
candidate on three lines, name, votes and percent, to "Total ...". The 2020 summary prints the same three lines per
candidate, and the contest's heading after them, on the line after "Precincts Reported: 16 of 16 (100.00%)".
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import cast

from azlex_tools.elections.county_detail import by_surname, race_of

ROOT = Path("data/research/maricopa/canvass")
# the canvasses read, by election ("2018 Primary"); a file's name gives its date
FILES = {
    "2012 Primary": "08-28-2012 Final Summary Report.pdf",
    "2012 General": "11-06-2012 Final Summary Report.pdf",
    "2016 Primary": "08-30-2016 1 Canvass BOS SUMMARY AUG 2016.pdf",
    "2016 General": "11-08-2016 1 Canvass BOS SUMMARY NOV 2016.pdf",
    "2018 Primary": "08-28-2018 Final Summary Report.pdf",
    "2018 General": "11-06-2018 Final Official Summary Report NOV 2018.pdf",
    "2020 Primary": "08-04-2020 -0 Canvass BOS SUMMARY AUG2020.pdf",
    "2020 General": "11-03-2020-0 Canvass BOS SUMMARY NOV2020-two-sided print.pdf",
    "2024 Primary": "07-30-2024-2a Final SOV and Official Canvass Report.pdf",
}
SOV = {"2024 Primary"}  # a statement of votes, precinct by precinct (``sov_candidates``)
_VOTES = re.compile(r"^\d{1,3}(?:,\d{3})*$")
_PCT = re.compile(r"^\d{1,3}\.\d{2}%$")
# "29/29 100.00%" before an MRC heading; 2012's primary prints "100.00%" then "18/18"
_PRECINCTS = re.compile(r"^\d+/\d+(?:\s+\d{1,3}\.\d{2}%)?$")
_REPORTED = re.compile(r"^Precincts Reported:")  # before a 2020 heading
_PARTY = re.compile(r"^(REP|DEM|LBT|LIB|GRN|IND|NON|NPA)\b\s*-?\s*")
_NOT_A_NAME = re.compile(r"(?i)^(?:write-?in|total\b|under ?votes|over ?votes|no candidate|times cast|candidate$)")


def _heading(line: str) -> tuple[str | None, tuple[str, int | None] | None]:
    """A contest's heading as its party (a primary's) and race: "REP - State Rep Dst 13 (vote for 2)   (cont'd"."""
    line = re.sub(r"\s*\(cont\b.*$", "", line).strip()  # "(cont'd...)", "(cont"
    party = (m := _PARTY.match(line)) and m[1]
    return party, race_of(_PARTY.sub("", line))


def candidates(lines: list[str]) -> list[dict]:
    """Every candidate in a canvass's text, with its contest's party and race (``race_of``; None for a contest the
    statewide canvass does not print)."""
    after = any(_REPORTED.match(x) for x in lines)  # the 2020 layout: the heading follows its candidates
    out: list[dict] = []
    pending: list[dict] = []
    party, race = None, None
    for i, line in enumerate(lines):
        if not after and i and _PRECINCTS.match(lines[i - 1]):
            party, race = _heading(line)
            continue
        if after and i and _REPORTED.match(lines[i - 1]):
            p, r = _heading(line)
            out += [{**c, "party": p, "race": r} for c in pending]
            pending = []
            continue
        # name, votes, percent; 2012's primary prints name, percent, votes
        if (
            i + 2 < len(lines)
            and (
                (_VOTES.match(lines[i + 1]) and _PCT.match(lines[i + 2]))
                or (_PCT.match(lines[i + 1]) and _VOTES.match(lines[i + 2]))
            )
            and re.search(r"[A-Za-z]", line)
            and not _NOT_A_NAME.match(line)
        ):
            votes = lines[i + 1] if _VOTES.match(lines[i + 1]) else lines[i + 2]
            # a name run onto a second line: "MCCARTHY, DANIEL" / ""DEMAND DANIEL"", "FOKSZANSKY-CONTI," / "HELEN"
            prev = lines[i - 1] if i else ""
            if prev.endswith((",", "-")) or (line.startswith(('"', "''")) and re.search(r"[A-Za-z]", prev)):
                line = f"{prev}{'' if prev.endswith('-') else ' '}{line}"
            # a general's candidate carries its party: "REP - MESNARD, J.D."
            name_party = (m := _PARTY.match(line)) and m[1]
            c = {"name": _PARTY.sub("", line).strip(), "votes": int(votes.replace(",", "")), "name_party": name_party}
            if after:
                pending.append(c)
            else:
                out.append({**c, "party": party, "race": race})
    return out


# any contest's heading, a party's or not ("Mayor City of Mesa (Vote for  1)"): a heading that is no state race ends one
_SOV_HEADING = re.compile(r"^(?:(REP|DEM|LBT|LIB|GRN)\s+)?(.+\(Vote for\s+\d+\))\s*$")
_SOV_MARK = re.compile(r"^\((REP|DEM|LBT|LIB|GRN|IND|NON|NPA)\)$")
# the first line after a page's column names: a precinct ("0001 ACACIA"), a group label, or the totals' rows
_SOV_ROW = re.compile(
    r"^\d{4} \S|^(?:County|Electionwide|Cumulative|EARLY VOTE|Electionwide - Total|Cumulative - Total|County - Total)$"
)


def sov_candidates(pages: list[list[str]]) -> list[dict]:
    """The candidates of a statement of votes (2024's primary: 10,316 pages, precinct by precinct): a contest's
    heading ("REP State Senator Dist-2 (Vote for  1)") on its first page; each page's columns named between
    "Precinct" and its first row, a candidate's name over one or two lines and closed by its party ("(REP)");
    the contest's figures on its last page, after "County - Total", a candidate's votes and percent in column order."""
    out: list[dict] = []
    party, race = None, None
    for lines in pages:
        for x in lines:
            if m := _SOV_HEADING.match(x):
                party, race = m[1], race_of(m[2])
        if "County - Total" not in lines or "Precinct" not in lines:
            continue
        # a page may hold the end of one column group and the start of the next: read each group in turn
        i = 0
        while (i := _index(lines, "Precinct", i)) is not None:
            names, cur, j = [], [], i + 1
            while j < len(lines) and not _SOV_ROW.match(lines[j]):
                if mark := _SOV_MARK.match(lines[j]):
                    names.append((" ".join(cur), mark[1]))
                    cur = []
                elif lines[j] not in ("Times Cast", "Registered", "Voters", "Undervotes", "Overvotes"):
                    cur.append(lines[j])
                j += 1
            k = _index(lines, "County - Total", j)
            nxt = _index(lines, "Precinct", j)
            if names and k is not None and (nxt is None or k < nxt):
                vals = lines[k + 1 : k + 1 + 2 * len(names)]
                if len(vals) == 2 * len(names) and all(_VOTES.match(v) and _PCT.match(p) for v, p in zip(vals[::2], vals[1::2])):
                    for (name, _), v in zip(names, vals[::2]):
                        out.append(
                            {"name": name, "votes": int(v.replace(",", "")), "name_party": None, "party": party, "race": race}
                        )
            i = j
    return out


def _index(lines: list[str], what: str, start: int) -> int | None:
    try:
        return lines.index(what, start)
    except ValueError:
        return None


@functools.cache
def read(election: str, root: Path = ROOT) -> list[dict]:
    """The candidates of one election's canvass, by its text layer: read once a run, and kept beside the canvasses
    (``cache/<election>.json``, keyed by the PDF's size and time and this module's own) for the next run, since the
    text layers take two minutes (2024's 10,000-page statement of votes most of it)."""
    import json

    pdf = root / FILES[election]
    st, me = pdf.stat(), Path(__file__).stat()
    stamp = [st.st_size, st.st_mtime_ns, me.st_size, me.st_mtime_ns]
    cache = root / "cache" / f"{election}.json"
    if cache.is_file():
        try:
            got = json.loads(cache.read_text())
            if got.get("stamp") == stamp:
                return [{**c, "race": tuple(c["race"]) if c["race"] else c["race"]} for c in got["candidates"]]
        except (ValueError, KeyError):
            pass
    import pymupdf

    doc = pymupdf.open(pdf)
    if election in SOV:
        out = sov_candidates([[x.strip() for x in cast(str, page.get_text()).splitlines() if x.strip()] for page in doc])
    else:
        out = candidates([x.strip() for page in doc for x in cast(str, page.get_text()).splitlines() if x.strip()])
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"stamp": stamp, "candidates": out}))
    except OSError:
        pass
    return out


def totals(election: str, root: Path = ROOT) -> dict[tuple, dict[str, int]]:
    """(party or None, office, district) -> surname -> Maricopa's votes, for the races the statewide canvass prints;
    a surname twice in one race is dropped (it could be either)."""
    if not (root / FILES.get(election, "")).is_file():
        return {}
    return by_surname(((c["party"], *c["race"]), c["name"], c["votes"]) for c in read(election, root) if c["race"])
