"""The candidates who filed for each election, from the Secretary of State's election information files
(``data/research/sos/info/<year>/<election>/``, ``scripts/spiders/sos_election_info.py``): ``candidates.csv`` (2002
on: office, party, the filing's type and status, the date filed), the write-in candidates' page and the withdrawn or
removed candidates' page (1998 on).

Only what says who ran for what is kept: office, party, name, kind (nomination petition, write-in, independent),
status (active, withdrawn, removed, with its date) and the date filed. The candidates' mailing addresses, telephone
numbers and committee contacts the files also print are personal details and are never copied out.

    uv run python -m azlex_tools.elections.sos_candidates            # writes data/research/sos/candidates.jsonl
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
from pathlib import Path

ROOT = Path("data/research/sos/info")
OUT = Path("data/research/sos/candidates.jsonl")
_OFFICE = re.compile(
    r"(?i)^(U\.?\s*S\.?|United States|Governor|Secretary of State|Attorney General|State Treasurer|Treasurer|"
    r"Superintendent|State Mine|Mine Inspector|Corporation Commissioner|State Senator|State Representative|"
    r"Justice|Judge|President|Presidential|Superintendent)"
)
_NAME = re.compile(r"^[A-Z][A-Z'`.\- ]+,\s*[A-Z][A-Za-z'`.\-\"() ]*$")
_STATUS = re.compile(r"(?i)^(Withdrawn|Removed|Deceased|Disqualified)\b")
_DATE = re.compile(r"\(Date:\s*(\d{1,2}/\d{1,2}/\d{4})\)")
# a party's cell: words only (a cell's last line with a name, a date or a filer number is not one)
_PARTY_CELL = re.compile(r"^[A-Za-z][A-Za-z.' -]*$")


def display(last: str, first: str, suffix: str = "", nickname: str = "") -> str:
    """ "GLASSMAN", "RODNEY" -> "Rodney Glassman"; a nickname in quotes after the first name, a suffix last."""

    def cap(s: str) -> str:
        return re.sub(r"(?<![A-Za-z'])([a-z])", lambda m: m[1].upper(), s.strip().lower()) if s.isupper() else s.strip()

    def stray(s: str) -> str:
        # a doubled quote is one; a quote left without its pair is not part of the name, but a nickname the page
        # itself quotes keeps its quotes ('WM. "BROOM"', 1998 general write-ins)
        s = re.sub(r'"{2,}', '"', s)
        return (s.replace('"', "") if s.count('"') % 2 else s).strip()

    # the Secretary of State's CSVs print some nicknames with doubled quotes (2002 general: ""DENNY"", read as
    # 'DENNY""'), and a 2012 write-in page leaves them after the first name ("ROSS C. ROCKY\"\"")
    # a nickname the file already brackets ("(TOM)") is quoted once, not around its brackets
    first, last, nickname = stray(first), stray(last), nickname.replace('"', "").strip().strip("()").strip()
    parts = [cap(first)]
    if nickname:
        parts.append(f'"{cap(nickname)}"')
    parts.append(re.sub(r"\bMc([a-z])", lambda m: "Mc" + m[1].upper(), cap(last)))
    if suffix.strip():
        parts.append(suffix.strip().title().replace("Iii", "III").replace("Ii", "II"))
    return " ".join(p for p in parts if p)


def _text_lines(path: Path) -> list[str]:
    t = path.read_text(errors="replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", "", t)
    t = re.sub(r"(?i)</t[dh]>", " |", t)
    t = re.sub(r"(?i)</tr>|<br\s*/?>|</p>|</div>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return [re.sub(r"\s+", " ", l).strip() for l in t.splitlines() if l.strip() and l.strip() != "|"]


def from_page(path: Path, kind: str) -> list[dict]:
    """A write-in or withdrawn page's candidates: an office cell, a party cell, then each "LAST, FIRST" under them,
    with a "Withdrawn (Date:9/10/2010)" after a withdrawn one. One office's cell can hold several parties' candidates,
    each party's cell above its own ("State Representative - District No. 3", "Democratic", names, "Republican",
    names): every party cell under the office sets the party of the names below it. A bare "Justice" cell is the
    Justice Party's (2012 general, under the presidential electors), not an office."""
    out: list[dict] = []
    office = party = None
    for line in _text_lines(path):
        cell = line.rstrip(" |").strip()
        if line.endswith("|") and _OFFICE.match(cell) and cell.lower() != "justice":
            office, party = cell, None
            continue
        if office and line.endswith("|") and _PARTY_CELL.match(cell) and cell.lower() != "election information":
            party = None if cell.lower() in ("none", "") else cell
            continue
        if office and _NAME.match(cell) and not cell.startswith("TELEPHONE"):
            last, _, first = cell.partition(",")
            out.append({"office": office, "party": party, "name": display(last, first), "name_printed": cell,
                        "kind": kind, "status": "active" if kind != "withdrawn" else None})  # fmt: skip
            continue
        if out and (m := _STATUS.match(cell)) and out[-1]["status"] in (None, "active"):
            out[-1]["status"] = m[1].lower()
            if d := _DATE.search(line):
                out[-1]["status_date"] = d[1]
        elif out and (d := _DATE.search(line)) and out[-1].get("status") and not out[-1].get("status_date"):
            out[-1]["status_date"] = d[1]
    return out


def from_csv(path: Path) -> list[dict]:
    out = []
    text = path.read_bytes().decode("utf-8", errors="replace")
    for r in csv.DictReader(io.StringIO(text)):
        r = {k.strip().upper(): (v or "").strip() for k, v in r.items() if k}
        if not r.get("LASTNAME"):
            continue
        out.append({"office": r.get("OFFICENAME"), "party": r.get("PARTYNAME") or None,
                    "name": display(r["LASTNAME"], r.get("FIRSTNAME", ""), r.get("SUFFIX", ""), r.get("NICKNAME", "")),
                    "name_printed": f"{r['LASTNAME']}, {r.get('FIRSTNAME', '')}".strip(", "),
                    "kind": (r.get("CANDIDATETYPE") or "").lower() or None,
                    "status": (r.get("CANDIDATESTATUS") or "").lower() or None,
                    "filed": r.get("DATEFILED") or None, "sos_candidate_id": r.get("CANDIDATEID") or None})  # fmt: skip
    return out


# azsos.gov's candidate lists (2024 on, ``scripts/spiders/azsos_candidates_wayback.py``): file -> (year, election,
# the list's kind); of the three 2024 filing lists only the latest is read, the others being earlier states of it
AZSOS = Path("data/research/sos/azsos")
AZSOS_FILES = {
    "2024_CadidatesFiled_web_list_20240411.pdf": (2024, "primary", "nomination"),
    "Primary_Candidate_List_Write-Ins_20240621.pdf": (2024, "primary", "write-in"),
    "2024_General_Candidates-Write-In_and_Withdrawn_Candidates-20240927.pdf": (2024, "general", "write-in"),
    "Candidate-List-Write-In-Withdrawn-Candidates.pdf": (2025, "special_primary", "write-in"),
    "2026-Candidate-Nominations-and-Petitions-Filed-0330.pdf": (2026, "primary", "nomination"),
}
_PARTY_CODES = {"REP": "Republican", "DEM": "Democratic", "LBT": "Libertarian", "GRN": "Green", "IND": "Independent",
                "NON": "No Party", "UAT": "Unity", "NLB": "No Labels", "PSL": "Party for Socialism and Liberation",
                "CON": "Constitution"}  # fmt: skip


def from_azsos(path: Path, kind: str) -> list[dict]:
    """An azsos.gov candidate list: rows of name, contest and party set apart by wide gaps, under a WRITE-IN or
    WITHDRAWN heading where the list has them. Presidential electors' rows (a ticket, its electors' names below) are
    left out. A "Last, First" name (the 2026 list) is turned round."""
    import subprocess

    text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True).stdout
    out = []
    for line in text.splitlines():
        head = line.strip().upper()
        if head.startswith("WRITE-IN CANDIDATES"):
            kind = "write-in"
            continue
        if head.startswith("WITHDRAWN CANDIDATES"):
            kind = "withdrawn"
            continue
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip()) if c.strip()]
        if len(cells) < 3 or not _OFFICE.match(cells[1]) or re.search(r"(?i)elector", cells[1]):
            continue
        name, contest, party = cells[0], cells[1], cells[2]
        if "," in name and not re.search(r"(?i),\s*(?:jr|sr|ii|iii|iv)\.?$", name):
            last, _, first = name.partition(",")
            name = f"{first.strip()} {last.strip()}"
        out.append({"office": contest, "party": _PARTY_CODES.get(party.upper(), party), "name": name,
                    "name_printed": cells[0], "kind": kind,
                    "status": "withdrawn" if kind == "withdrawn" else "active"})  # fmt: skip
    return out


# apps.arizona.vote's election information pages (2018-2022: primaries, generals, the 2018 specials, the 2020
# presidential preference election), read in a human reviewer's own browser (Cloudflare challenges code) on 2026-11-09 and
# saved as one table; its election numbers are the site's
ARIZONA_VOTE = AZSOS / "arizona-vote-candidates-2018-2022.tsv"
_ELECTIONS = {"Primary Election": "primary", "General Election": "general", "Special Primary Election": "special_primary",
              "Special General Election": "special_general", "Presidential Preference Election": "ppe"}  # fmt: skip


def from_arizona_vote(path: Path = ARIZONA_VOTE) -> list[dict]:
    """Each candidate card of the saved table: office (a primary's party suffix taken off), party, name ("LAST,
    FIRST" turned round), and whether the card says write-in or withdrawn."""
    out = []
    lines = path.read_text().splitlines()
    for line in lines[1:]:
        eid, title, date, _tab, office, name, party, write_in, withdrawn = (line.split("\t") + [""] * 9)[:9]
        year = int(title[:4])
        election = _ELECTIONS.get(title[5:].strip(), title[5:].strip().lower())
        office = re.sub(r"\s*\((?:REP|DEM|LBT|GRN|IND|NON|NLB)\)$", "", office).strip()
        last, _, rest = name.partition(",")
        suffix = ""
        if re.search(r"(?i),\s*(jr|sr|ii|iii|iv)\.?$", rest):
            rest, _, suffix = rest.rpartition(",")
        disp = display(last, rest, suffix.strip()) if rest.strip() else name.title()
        out.append({"year": year, "election": election, "office": office, "party": _PARTY_CODES.get(party, party) or None,
                    "name": disp, "name_printed": name, "kind": "write-in" if write_in == "1" else "nomination",
                    "status": "withdrawn" if withdrawn == "1" else "active",
                    "source_url": f"https://apps.arizona.vote/electioninfo/election/{eid}"})  # fmt: skip
    return out


def collect(root: Path = ROOT, log: Path | None = None) -> list[dict]:
    urls = {}
    log = log or root / "info.jsonl"
    if log.is_file():
        for line in log.read_text().splitlines():
            r = json.loads(line)
            urls[r["file"]] = r["url"]
    rows = []
    for d in sorted(p for p in root.glob("*/*") if p.is_dir()):
        year, election = int(d.parent.name), d.name
        files = {f.name.lower(): f for f in d.iterdir()}
        got = []
        if "candidates.csv" in files:
            got += [(r, files["candidates.csv"]) for r in from_csv(files["candidates.csv"])]
        for name, kind in (("writeincandidates.htm", "write-in"), ("withdrawnremovedcandidates.htm", "withdrawn")):
            if name in files:
                got += [(r, files[name]) for r in from_page(files[name], kind)]
        # one filing printed in the CSV and again on the write-in or withdrawn page: the CSV's row, with the page's
        # status date (and its write-in or withdrawn status where the CSV has none)
        merged: dict[tuple, dict] = {}
        for r, f in got:
            # by the name as displayed, which agrees where the printed one does not: a page prints the nickname the CSV
            # leaves out ('TALBOW, L.D. "DENNY"' beside "TALBOW, L.D.", 2002 general)
            key = (re.sub(r"\W", "", (r["office"] or "").lower()), re.sub(r"\W", "", (r["name"] or r["name_printed"]).lower()))
            row = {"year": year, "election": election, **r, "source_url": urls.get(str(f))}
            if key not in merged:
                merged[key] = row
                continue
            have = merged[key]
            for k in ("status_date", "party"):
                if row.get(k) and not have.get(k):
                    have[k] = row[k]
            if have.get("status") in (None, "active") and row.get("status") not in (None, "active"):
                have["status"] = row["status"]
            if r["kind"] == "write-in":
                have["kind"] = "write-in"
        rows += list(merged.values())
    urls = {}
    if (AZSOS / "files.jsonl").is_file():
        for line in (AZSOS / "files.jsonl").read_text().splitlines():
            r = json.loads(line)
            urls[r["path"]] = r["url"]
    for name, (year, election, kind) in AZSOS_FILES.items():
        if (AZSOS / name).is_file():
            rows += [{"year": year, "election": election, **r, "source_url": urls.get(name)}
                     for r in from_azsos(AZSOS / name, kind)]  # fmt: skip
    if ARIZONA_VOTE.is_file():
        rows += from_arizona_vote()
    return fold_withdrawals(rows)


def fold_withdrawals(rows: list[dict]) -> list[dict]:
    """A withdrawn list's row of a candidate whose filing another file of the same election lists for the same office
    (2024 primary: Joshua Abbott filed for LD27 Senate, and the write-in and withdrawn list has him withdrawn) is that
    filing's status, not a second candidate: the filing keeps its row and takes the withdrawal's status and date."""

    def key(r: dict) -> tuple:
        return (r["year"], r["election"], re.sub(r"\W", "", (r.get("office") or "").lower()),
                re.sub(r"\W", "", (r.get("name") or "").lower()))  # fmt: skip

    filed: dict[tuple, list[dict]] = {}
    for r in rows:
        if r.get("kind") != "withdrawn":
            filed.setdefault(key(r), []).append(r)
    out = []
    for r in rows:
        if r.get("kind") == "withdrawn" and len(have := filed.get(key(r), [])) == 1:
            if have[0].get("status") in (None, "active"):
                have[0]["status"] = r.get("status") or "withdrawn"
            if r.get("status_date") and not have[0].get("status_date"):
                have[0]["status_date"] = r["status_date"]
            continue
        out.append(r)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    rows = collect(args.root)
    args.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{args.out}: {len(rows)} candidates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
