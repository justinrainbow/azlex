"""The counties' own results exports (``data/research/sos/county_detail/<year>/general_county/<id>_<county>_detail.txt``, fetched by
``scripts/spiders/sos_county_detail.py``): the fixed-width precinct file every county's tabulation system writes for
the Secretary of State, one line per contest, candidate and precinct.

    0302 001 0006 000084 000037 000038 000009 ...  REP  ... United States Senator ... MCSALLY, MARTHA ... 006 East Plantsite

Maricopa writes a tab-separated export, Coconino a comma-separated one by way of voting and Yavapai its Unisyn
tabulator's (``_reader`` tells
them apart). Fixed-width columns (0-based): contest 0-4, candidate 4-7, precinct 7-11, the precinct's votes 11-17 (then the same votes by
how they were cast), party 101-104, contest name 111-167, candidate name 167-205, precinct name 205 on. Summed over
precincts, a county's votes for a candidate are the figure the statewide canvass prints in that county's column: an
independent witness for a canvass scan's county figures (``canvass_results.with_county_detail``).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path("data/research/sos/county_detail")

_RACES = (
    (re.compile(r"(?i)^(?:u\.?\s?s\.?|united states)\s+senat"), "U.S. Senator"),
    # "U.S. Repr in Congress Dist 2", "US Rep CD 5", "US Rep Dst CD 5" and "US Rep Dist CD-8" (Maricopa's canvasses)
    (
        re.compile(r"(?i)^(?:u\.?\s?s\.?|united states)\s+rep\w*\.?\s+(?:in\s+congress|(?:dst|dist\w*)?\.?\s*cd\b)"),
        "U.S. Representative in Congress",
    ),
    (re.compile(r"(?i)^state\s+senat"), "State Senator"),
    (re.compile(r"(?i)^state\s+rep"), "State Representative"),
    (re.compile(r"(?i)^governor$"), "Governor"),
    (re.compile(r"(?i)^secretary\s+of\s+state$"), "Secretary of State"),
    (re.compile(r"(?i)^attorney\s+general$"), "Attorney General"),
    (re.compile(r"(?i)^state\s+treasurer$"), "State Treasurer"),
    (re.compile(r"(?i)^su\w*\s+of\s+public\s+instruction$"), "Superintendent of Public Instruction"),
    (re.compile(r"(?i)^state\s+mine\s+in\w+$"), "State Mine Inspector"),
    (re.compile(r"(?i)^corporation\s+commission"), "Corporation Commissioner"),
)
_DISTRICT = re.compile(r"(?i)\b(?:dist(?:rict)?|dst|cd|ld)\b\.?\s*(?:no\.?\s*)?(\d+)\.?\s*$")
_NOT_A_CANDIDATE = re.compile(
    r"(?i)^(?:over ?votes|under ?votes|write-?in|registered voters|ballots cast|times (?:cast|counted))"
)


def race_of(contest: str) -> tuple[str, int | None] | None:
    """A contest name as a county spells it ("State Rep Dist. 14", "U.S. Repr in Congress Dist 2") as the canvass's
    office and district; ``None`` for a contest the canvass does not print (judges, propositions, local offices)."""
    # "State Rep Dst 1 (vote 2)", "(vote for 2)", "State Senator Dist-1 (Vote for  1)"
    contest = re.sub(r"(?i)\s*\((?:vote(?: for)?|elect)\s+\d+\)\s*$", "", contest.strip()).replace(",", " ")
    contest = re.sub(r"(?i)\b(dist|cd|ld)-(?=\d)", r"\1 ", contest)
    contest = re.sub(r"\s+", " ", contest).strip()
    for pattern, office in _RACES:
        if pattern.search(contest):
            m = _DISTRICT.search(contest)
            if office in ("U.S. Representative in Congress", "State Senator", "State Representative") and not m:
                return None
            return office, int(m[1]) if m else None
    return None


_SUFFIX = re.compile(r"(?i)^(?:sr|jr|ii|iii|iv|\d+)\.?$")


def _letters(s: str) -> str:
    return re.sub(r"[^A-Z]", "", unicodedata.normalize("NFKD", s).upper())


def by_surname(rows) -> dict[tuple, dict[str, int]]:
    """(race key, candidate name, votes) rows as race key -> surname -> votes; a surname twice in one race is dropped
    (it could be either). The one rule county_canvass.totals and maricopa_canvass.totals share."""
    out: dict[tuple, dict[str, int]] = {}
    twice: dict[tuple, set[str]] = {}
    for key, name, votes in rows:
        k = surname_key(name)
        if k in out.setdefault(key, {}):
            twice.setdefault(key, set()).add(k)
        out[key][k] = votes
    for key, ks in twice.items():
        for k in ks:
            out[key].pop(k, None)
    return out


def surname_key(name: str) -> str:
    """A candidate's surname as letters only: "MCSALLY, MARTHA" and "Martha McSally" both give MCSALLY; a suffix,
    a stray figure and accents are dropped ("David Alger Sr", "Rosanna Gabaldón")."""
    name = re.sub(r"\"[^\"]*\"|\([^)]*\)", " ", name).strip()
    if "," in name:
        return _letters(name.split(",")[0])
    words = name.split()
    while len(words) > 1 and _SUFFIX.match(words[-1]):
        words.pop()
    return _letters(words[-1]) if words else ""


def surname_keys(name: str) -> list[str]:
    """A name as read from a canvass, for looking up in ``totals``: its last word, then its last two words
    (a two-word surname, "Lea Marquez Peterson": MARQUEZPETERSON); a name with a suffix first as its surname and suffix
    run together, as a file keeps two of one surname apart ("Daniel Hernandez Jr.": HERNANDEZJR, then HERNANDEZ)."""
    name = re.sub(r"\"[^\"]*\"|\([^)]*\)", " ", name).strip()
    words = name.split()
    suffixed = []
    while len(words) > 1 and _SUFFIX.match(words[-1]):
        suffixed.insert(0, words.pop())
    keys = [_letters("".join(words[-n:])) for n in (1, 2) if len(words) >= n + (n > 1)]
    if suffixed and words and not suffixed[0].isdigit():
        keys.insert(0, _letters(words[-1] + "".join(suffixed)))
    return keys


def counties(year: int | str, kind: str = "General", root: Path = ROOT) -> set[str]:
    """The counties whose files a year's election has."""
    return {county_of(f) for f in (root / str(year) / f"{kind.lower()}_county").glob("*_detail.txt")}


def county_of(path: Path) -> str:
    """``2018_6957_la_paz_detail.txt`` -> La Paz."""
    return re.sub(r"^\d+_\d+_|_detail$", "", path.stem).replace("_", " ").title()


def _fixed(text: str):
    """The fixed-width file most counties write: (contest id, candidate id, contest, candidate, votes)."""
    for line in text.splitlines():
        if len(line) >= 170 and line[11:17].isdigit():
            yield line[0:4], line[4:7], line[111:167], line[167:205].strip(), int(line[11:17])


def _maricopa(text: str):
    """Maricopa's tab-separated export (a header line, one line a candidate and precinct; the candidate is
    "REP - MCSALLY, MARTHA")."""
    lines = text.splitlines()
    head = lines[0].split("\t")
    i = {
        k: head.index(k)
        for k in ("CANDIDATE_FULL_NAME", "contest_id", "CANDIDATE_ORDER", "CONTEST_FULL_NAME", "TOTAL", "IS_WRITEIN")
    }
    for line in lines[1:]:
        f = line.split("\t")
        if len(f) < len(head) or f[i["IS_WRITEIN"]] == "1" or not f[i["TOTAL"]].isdigit():
            continue
        cand = re.sub(r"^[A-Z]{2,4}\s+-\s+", "", f[i["CANDIDATE_FULL_NAME"]].strip())
        yield f[i["contest_id"]], f[i["CANDIDATE_ORDER"]], f[i["CONTEST_FULL_NAME"]], cand, int(f[i["TOTAL"]])


def _coconino(text: str):
    """Coconino's comma-separated export: one line a candidate, precinct and way of voting (Polling, Early, Prov,
    a vote center...), the votes last. Id 999999 is a total (of a precinct's ways of voting, or the county's
    "Election Total" precinct), and a candidate id from 999990 a race's statistics: all left out."""
    import csv
    import io

    for f in csv.reader(io.StringIO(text)):
        if len(f) < 23 or not f[13].isdigit() or int(f[13]) >= 999990 or not f[22].strip().isdigit():
            continue
        if f[1] == "999999" or f[19] == "999999":
            continue
        yield f[4], f[13], f[5], f[14].strip(), int(f[22])


def _unisyn(text: str):
    """Yavapai's Unisyn tabulator export: ``#`` header lines, then record type 1 lines
    (precinct, contest, vote for, order, contest title, candidate, party, candidate id, votes, vote type E/P/C/A)."""
    import csv
    import io

    for f in csv.reader(io.StringIO(text)):
        if len(f) >= 12 and f[0] == "1" and f[10].strip().isdigit():
            yield f[3], f[9], f[6], f[7].strip(), int(f[10])


def _reader(text: str):
    if text.startswith("#  RecordType,"):
        return _unisyn(text)
    if text.startswith("PRECINCT_NAME\t"):
        return _maricopa(text)
    if text.startswith('"",'):
        return _coconino(text)
    return _fixed(text)


def totals(year: int | str, kind: str = "General", root: Path = ROOT) -> dict[tuple[str, int | None], dict[str, dict[str, int]]]:
    """Every canvass race in a year's county files for one election (``kind``: the SOS folder is
    ``general_county``): (office, district) -> candidate surname -> county -> votes.
    A surname two candidates of one race share is dropped (it cannot say which of them a figure is)."""
    votes: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    names: dict = defaultdict(lambda: defaultdict(set))
    for f in sorted((root / str(year) / f"{kind.lower()}_county").glob("*_detail.txt")):
        county = county_of(f)
        for contest_id, cand_id, contest, cand, n in _reader(f.read_text(errors="replace")):
            race = race_of(contest)
            if race is None or not cand or _NOT_A_CANDIDATE.match(cand):
                continue
            key = surname_key(cand)
            votes[race][key][county] += n
            names[race][key].add((county, contest_id, cand_id))
    out: dict = {}
    for race, by in votes.items():
        keep = {}
        for key, counties in by.items():
            ids = names[race][key]
            if len({c for c, _, _ in ids}) == len(ids):  # one candidate number a county
                keep[key] = dict(counties)
        out[race] = keep
    return out
