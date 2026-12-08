"""The counties' own official canvasses the Secretary of State posts beside the statewide one
(``scripts/spiders/sos_county_canvass.py``, 2024's primary and general): each county's votes for each candidate in
each state race, a second witness for that county's column of a scanned statewide canvass.

Each county's canvass has its own layout; only those read here are used. Pima's ("Summary Results Report", 2024)
gives the county's totals on its first pages, ahead of the precincts: a contest's name next to its "Vote For N"
line (after it in the general, before it in the primary, where it carries the party: "REP State Senator District
17"), then each candidate's name and the county's total, before its polls, early and provisional figures.
Maricopa's canvasses are read by ``maricopa_canvass``.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import cast

from azlex_tools.elections.county_detail import by_surname, race_of

ROOT = Path("data/research/sos/county_canvass")
# (election, county) -> the canvass, under ROOT
FILES = {
    ("2024 Primary", "Pima"): "2024/pe/Official_2024_Primary_Canvass_Pima_County.pdf",
    ("2024 General", "Pima"): "2024/ge/202411GeneralElectionCanvass-Pima.pdf",
}
_VOTES = re.compile(r"^\d{1,3}(?:,\d{3})*$")
_PARTY = re.compile(r"^(REP|DEM|LBT|LIB|GRN)\s+")
_VOTE_FOR = re.compile(r"^Vote For \d+$")
_NOT_A_NAME = re.compile(
    r"(?i)^(?:write-in|total votes cast|not assigned|overvotes|undervotes|contest totals|total$|polls$|early$|"
    r"provisionals?$|vote for)"
)


def _heading(line: str) -> tuple[str | None, tuple[str, int | None] | None]:
    party = (m := _PARTY.match(line)) and m[1]
    return party, race_of(_PARTY.sub("", line))


def summary_candidates(pages: list[list[str]]) -> list[dict]:
    """The candidates of a "Summary Results Report": its county-wide pages only (a precinct's page names it)."""
    out: list[dict] = []
    for lines in pages:
        head = lines[:12]
        if not any("Summary Results Report" in x for x in head) or any(x.startswith("Precinct ") for x in head):
            continue
        party, race = None, None
        for i, line in enumerate(lines):
            if _VOTE_FOR.match(line):
                # the contest's name before "Vote For" (the primary's) or after it (the general's)
                for h in (lines[i - 1] if i else "", lines[i + 1] if i + 1 < len(lines) else ""):
                    p, r = _heading(h)
                    if r:
                        party, race = p, r
                        break
                else:
                    party, race = None, None
                continue
            if (
                race
                and i + 1 < len(lines)
                and _VOTES.match(lines[i + 1])
                and re.search(r"[A-Za-z]", line)
                and not _NOT_A_NAME.match(line)
                and race_of(_PARTY.sub("", line)) is None  # not the next contest's name
            ):
                out.append({"name": line, "votes": int(lines[i + 1].replace(",", "")), "party": party, "race": race})
    return out


@functools.cache
def read(election: str, county: str, root: Path = ROOT) -> list[dict]:
    """The candidates of one county's canvass of an election, by its text layer."""
    import pymupdf

    doc = pymupdf.open(root / FILES[(election, county)])
    return summary_candidates([[x.strip() for x in cast(str, page.get_text()).splitlines() if x.strip()] for page in doc])


def totals(election: str, county: str, root: Path = ROOT) -> dict[tuple, dict[str, int]]:
    """(party or None, office, district) -> surname -> the county's votes, as ``maricopa_canvass.totals``; a
    surname twice in one race is dropped."""
    if (election, county) not in FILES or not (root / FILES[(election, county)]).is_file():
        return {}
    primary = election.endswith("Primary")
    return by_surname(
        ((c["party"] if primary else None, *c["race"]), c["name"], c["votes"]) for c in read(election, county, root)
    )
