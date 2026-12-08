"""One party code for each party however a source prints it: the Secretary of State's three-letter codes.

``party`` stays exactly as printed in every table; ``party_code`` beside it is the code this table gives (decided by
the maintainer 2026-11-16). The canvasses' own codes are the common format (REP, DEM, LBT ...), the largest group by
far. Each code's reading rests on the sources named beside it, never on memory:

- a key the canvass prints ("I - Independent", "NPD - No Party Designated", "PBP - People Before Profits", the 1976-1994
  scans as the vision models read them);
- the same candidate's filing for the same election, which names the party in full (candidate_filings: REP beside
  "Republican" 4,192 times, AEL beside "Americans Elect" 29, NOL beside "No Labels" in 2025 and "Arizona Independent
  Party" in 2026, the one party renamed).

A code no source expands keeps itself; a value that is not a party (a
name's fragment, "JOS" for José Peñalosa; UNK; a write-in's "Write-In") has none. A canvass code misread by OCR (BEN,
DEN) has none of its own: the build takes the code of the candidate's own filing that election where it names a party
(``fill``).
"""

from __future__ import annotations

import sqlite3

# printed code (canvasses, rosters) -> code; None: not a party. Codes not listed keep themselves.
CODES: dict[str, str | None] = {
    # rosters print one letter (members, officials)
    "D": "DEM", "R": "REP", "L": "LBT",
    # the canvass key "I - Independent"; filings "Independent" beside IND
    "I": "IND", "IND": "IND",
    # filings "Green" beside GRN 189 times; G is the 1992 canvass's (merged on the maintainer's instruction)
    "G": "GRN", "GRN": "GRN",
    # the canvass key "N - None"; filings "None" beside NONE, "No Party" beside NON
    "N": "NONE", "NON": "NONE", "NONE": "NONE",
    # not parties: OCR misreads of DEM (the filing decides, ``fill``), unknowns, a name's fragment
    "BEN": None, "DEN": None, "UNK": None, "UN1": None, "UN2": None, "JOS": None,
}  # fmt: skip

# a filing's party in full (candidate_filings.party, free text) -> code; only where the text names a party and a
# canvass code for it is known from the same candidates
NAMES: dict[str, str] = {
    "republican": "REP", "democratic": "DEM", "libertarian": "LBT", "green": "GRN", "independent": "IND",
    "none": "NONE", "no party": "NONE", "americans elect": "AEL", "no labels": "NOL", "arizona independent party": "NOL",
    # the 2006 general prints "(REFORM PARTY)" and no code; the 2000 primary's key "Reform (RPA)", the code of the
    # 1996-2000 canvasses
    "reform party": "RPA",
}  # fmt: skip

# the codes the sources expand, with their names (for the report and the tools' descriptions)
EXPANDED: dict[str, str] = {
    "REP": "Republican", "DEM": "Democratic", "LBT": "Libertarian", "GRN": "Green", "IND": "Independent",
    "NONE": "None (no party)", "AEL": "Americans Elect", "NOL": "No Labels (Arizona Independent Party from 2026)",
    "NPD": "No Party Designated", "ND": "No Designation", "PBP": "People Before Profits", "SW": "Socialist Workers",
    "SWP": "Socialist Worker Party", "RPA": "Reform",
}  # fmt: skip


def code(printed: str | None) -> str | None:
    """The code of a printed party code or letter (a roster's "D", a canvass's "LBT"); None for no party."""
    if printed is None or not printed.strip():
        return None
    p = printed.strip().upper()
    if p.lower() in NAMES:  # a party printed in full (the 1911-1966 returns' "(Democratic)" over its candidates)
        return NAMES[p.lower()]
    return CODES[p] if p in CODES else p


def code_of_name(text: str | None) -> str | None:
    """The code of a filing's party as written ("Republican", "Arizona Independent Party"); a code the filing prints
    instead ("ACN", "UPA": the canvass's own) keeps itself; None where the text names no party it knows."""
    if text is None or not text.strip():
        return None
    t = " ".join(text.split())
    if (k := t.lower()) in NAMES:
        return NAMES[k]
    if t.isupper() and 2 <= len(t) <= 4 and t.isalpha():
        return code(t)
    return None


def fill(con: sqlite3.Connection) -> dict[str, int]:
    """``party_code`` in members, officials, election_results and candidate_filings, those of them that have the
    column (an index built before it, refreshed: only the tables the refresh rebuilt); an election result whose code
    is none of its own (a misread) takes its filing's, the same candidate and year. Counts per table filled."""
    con.create_function("party_code", 1, code, deterministic=True)
    con.create_function("party_code_of_name", 1, code_of_name, deterministic=True)
    has = {t for t in ("members", "officials", "election_results", "candidate_filings")
           if "party_code" in {c[1] for c in con.execute(f"PRAGMA table_info({t})")}}  # fmt: skip
    for t in ("members", "officials", "election_results"):
        if t in has:
            con.execute(f"UPDATE {t} SET party_code = party_code(party)")
    if "members" in has:
        # an "L" before the Libertarian Party's founding (1971) is a misread letter (three 1956-1963 roster rows)
        con.execute("UPDATE members SET party_code = NULL WHERE party_code = 'LBT' AND year < 1971")
    if "candidate_filings" in has:
        con.execute("UPDATE candidate_filings SET party_code = party_code_of_name(party)")
    if {"election_results", "candidate_filings"} <= has:
        con.execute(
            # the filings' one code; none where they name two parties
            "UPDATE election_results SET party_code = (SELECT CASE WHEN COUNT(DISTINCT f.party_code) = 1 THEN"
            " MAX(f.party_code) END FROM candidate_filings f WHERE f.year = election_results.election_year AND"
            " lower(f.candidate) = lower(election_results.candidate) AND f.party_code IS NOT NULL)"
            " WHERE party_code IS NULL AND party IS NOT NULL"
        )
    return {t: con.execute(f"SELECT COUNT(*) FROM {t} WHERE party_code IS NOT NULL").fetchone()[0] for t in sorted(has)}
