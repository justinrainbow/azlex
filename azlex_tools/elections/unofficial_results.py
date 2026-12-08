"""Unofficial results of an election the Secretary of State has not canvassed yet.

Between election night and the official canvass (the third Monday after a general election, A.R.S. 16-648) the only statewide count
is the Secretary of State's results site (results.arizona.vote, which opens the vendor's page,
app.enhancedvoting.com/results/public/Arizona/elections/...). It sits behind Cloudflare, so it is never fetched by
code: it is read in a human reviewer's own browser (approved 2026-11-12, ADR 0004) and the reading saved as JSON under
``data/research/sos_unofficial/``. This module writes that reading beside the session as
``election-results-unofficial.md`` and ``ballot-measures-unofficial.md``.

The index takes these rows only while the election has no canvass rows (``status = 'unofficial'``), never marks a
winner from them and never calls a measure passed: the canvass replaces them the day it is read.

    uv run python -m azlex_tools.elections.unofficial_results data/research/sos_unofficial/2026_general_20261112.json --root ars

Left out: the two write-in tallies no candidate owns ("Unofficial Write-in", "Unassigned Write-in") and the judicial
retention questions (the index holds none from any canvass).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from azlex_tools import frontmatter
from azlex_tools.elections import canvass_results
from azlex_tools.session_laws import tosa

OUT_NAME = "election-results-unofficial.md"
MEASURES_NAME = "ballot-measures-unofficial.md"
FIELDS = [*canvass_results.FIELDS, "candidate_printed", "as_of"]  # as_of: the row's own count (civicAPI's race)
STATUS = "unofficial"
SOURCE = "unofficial results"  # how a measure's ``votes_source`` begins: what marks the row unofficial in the index

_PARTY = {"LIB": "LBT"}  # the results site's code for the Libertarian party, as the canvasses print it
_NOBODY = re.compile(r"(?i)^(?:unofficial|unassigned) write-?in$")
TICKET = re.compile(r"^(?P<first>.+?)\s*\((?P<p1>[A-Z]{2,4})\)\s*/\s*(?P<second>.+?)\s*\((?P<p2>[A-Z]{2,4})\)$")
_KIND = (
    (r"(?i)amendment to the (?:arizona )?constitution by the legislature", "constitutional amendment, referred by the Legislature"),
    (r"(?i)amendment to the (?:arizona )?constitution by (?:the )?initiative", "constitutional amendment, initiated by petition"),
    (r"(?i)referred to the people by the legislature", "referendum, referred by the Legislature"),
    (r"(?i)referendum\b.*\bpetition", "referendum, referred by petition"),
    (r"(?i)by (?:the )?initiative", "initiative"),
)  # fmt: skip


def as_of(reading: dict) -> tuple[str, str]:
    """When the count was current, in Arizona's time (what a reader's "as of Nov 12" means): as the index stores it
    (ISO, with the offset) and as a note says it."""
    t = dt.datetime.fromisoformat(re.sub(r"(\.\d{6})\d*", r"\1", reading["as_of"]).replace("Z", "+00:00"))
    local = t.astimezone(ZoneInfo("America/Phoenix")).replace(microsecond=0)
    return local.isoformat(), f"{local:%Y-%m-%d %H:%M} MST"


def ballots_left(reading: dict) -> tuple[int, list[str]]:
    """The ballots the counties estimated they had yet to count, and the counties that had any (the "Estimated total"
    group is empty on the site, so the three groups it totals are summed)."""
    n, counties = 0, set()
    for g in reading.get("ballot_progress") or []:
        if re.search(r"(?i)^estimated (?!total)", g.get("name") or ""):
            for county, value, *_ in g.get("children") or []:
                if value:
                    n += value
                    counties.add(re.sub(r"\s+County$", "", county))
    return n, sorted(counties)


def note(reading: dict) -> str:
    """What every row says of itself: unofficial, as of when, and how much was left to count."""
    _, local = as_of(reading)
    n, counties = ballots_left(reading)
    left = f"; the counties estimated {n:,} ballots left to count ({', '.join(counties)})" if n else ""
    return f"unofficial count as of {local}, not canvassed{left}"


def election_of(reading: dict) -> str:
    """ "2026 General" from the results page's address (``.../elections/110326GeneralElection``)."""
    m = re.search(r"[/-](\d{2})(\d{2})(\d{2})(\w+?)Election\b", reading["source_url"])  # the page, or its export
    if not m:
        raise SystemExit(f"no election in {reading['source_url']}")
    kind = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m[4])  # "SpecialPrimary"
    return f"20{m[3]} {kind}"


def kind_of(text: str, number: int) -> str | None:
    """A measure's kind from the ballot's own wording, in the words Council's memo uses."""
    k = next((k for pat, k in _KIND if re.search(pat, text or "")), None)
    if k == "initiative" and number < 200:  # the 100s amend the constitution
        return "constitutional amendment, initiated by petition"
    return k


def rows_of(reading: dict) -> list[dict]:
    """The candidates of every federal, statewide and legislative race, as the index's election rows. A contest
    merged from civicAPI (``azlex_tools.elections.civicapi_results``) carries its own source, reader and time."""
    from azlex_tools.elections import civicapi_results

    election, why = election_of(reading), note(reading)
    stamp, _ = as_of(reading)
    out = []
    for c in reading["contests"]:
        if c["type"] != "Candidate":
            continue
        own, row_why, row_stamp = c.get("read") == civicapi_results.READ, why, stamp
        if own:
            row_stamp, local = as_of({"as_of": c["as_of"]})
            row_why = f"unofficial count as of {local} from {civicapi_results.ATTRIBUTION}, not canvassed"
        office, district = canvass_results.office_of(c["name"])
        if re.search(r"(?i)lieutenant governor", c["name"]):
            office = "Governor and Lieutenant Governor"  # one ticket, one vote (the first such race: 2026)
        for o in c["options"]:
            name = re.sub(r"\s+", " ", o["name"]).strip()
            if _NOBODY.match(name):
                continue
            printed = None
            if t := TICKET.match(name):  # "Katie Hobbs (DEM) / John Giles (PND)": the row is the first named
                name, printed = t["first"], name
            out.append(
                {
                    "election": election,
                    "office": office,
                    "district": district,
                    "party": _PARTY.get(o["party"], o["party"]),
                    "candidate": name,
                    "write_in": bool(o["write_in"]),
                    "winner": False,  # the site marks none, and a lead is not a result
                    "votes": o["votes"],
                    "counties": {},
                    "checked": False,
                    "checks": row_why,
                    "page": None,
                    "read": civicapi_results.READ if own else reading.get("row_read") or "results site",
                    "source_url": c["source_url"] if own else reading["source_url"],
                    "candidate_printed": printed,
                    "as_of": row_stamp,
                }
            )
    return out


def measures_of(reading: dict) -> tuple[list[dict], dict[str, str]]:
    """The propositions with the yes and no counted so far (``passed`` left unset), and each one's kind."""
    election = election_of(reading)
    _, local = as_of(reading)
    name = reading.get("source_name") or "Secretary of State's results site"
    source = f"{SOURCE}: {name} as of {local}, not canvassed {reading['source_url']}"
    out, kinds = [], {}
    for c in reading["contests"]:
        m = re.match(r"(?i)^PROPOSITION\s+(\d{3})$", c["name"].strip())
        if not m:
            continue
        votes = {o["name"].strip().upper(): o["votes"] for o in c["options"]}
        number = int(m[1])
        text = re.sub(r"\s+", " ", c.get("text") or "").strip()
        out.append(
            {
                "number": number,
                "election": election,
                "yes": votes.get("YES"),
                "no": votes.get("NO"),
                "passed": None,
                "votes_from": source,
                "description": text.title() if text.isupper() else text,
                "pages": [],
            }
        )
        if k := kind_of(text, number):
            kinds[str(number)] = k
    return sorted(out, key=lambda r: r["number"]), kinds


def render(slug: str, year: int, rows: list[dict], reading: dict) -> str:
    stamp = max([r["as_of"] for r in rows if r.get("as_of")] or [as_of(reading)[0]])  # the latest race's
    n, counties = ballots_left(reading)
    fm = {
        "kind": "election-results-unofficial",
        "session": slug,
        "year": year,
        "version": 1,
        "official": False,
        "elections": sorted({r["election"] for r in rows}),
        "candidates": len(rows),
        "as_of": stamp,
        "source": reading["source_url"],
        "ballots_left": n,
        "ballots_left_in": counties,
    }
    if reading.get("row_read"):  # the SoS's own export (azlex_tools.elections.sos_results_export)
        how = (
            "The count of an election not yet canvassed, as the Secretary of State's results export gives it "
            "(`azlex_tools.elections.sos_results_export`, then `azlex_tools.elections.unofficial_results`; the file its results site links, "
            f"`read` {reading['row_read']})."
        )
    else:
        how = (
            "The count of an election not yet canvassed, as the Secretary of State's results site showed it "
            "(`azlex_tools.elections.unofficial_results`; read in a human reviewer's browser, never fetched by code), or civicAPI "
            "(civicapi.org; attribution required) where it counted a race later (`read` civicAPI, its own `as_of`)."
        )
    lines = [
        frontmatter.dump(fm),
        how + " Nothing here is official: "
        "no winner is marked, no county figures are held, and the index drops these rows once the election's canvass is "
        "read. The site's two write-in tallies that belong to no candidate are left out.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "|".join("---" for _ in FIELDS) + "|",
    ]
    for r in rows:
        cells = []
        for f in FIELDS:
            v = r.get(f)
            if f == "counties":
                v = ""
            elif isinstance(v, bool):
                v = "yes" if v else ""
            cells.append("" if v is None else str(v).replace("|", "/"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """The rows as ``canvass_results.load_session`` gives a canvass's, each with ``candidate_printed``."""
    fm, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| election |"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) == len(FIELDS) - 1:
            cells.append("")  # a file written before the as_of column
        if len(cells) != len(FIELDS):
            continue
        r: dict = dict(zip(FIELDS, cells))
        r["district"] = int(r["district"]) if r["district"] else None
        r["votes"] = int(r["votes"]) if r["votes"] else None
        r["page"] = None
        r["write_in"] = r["write_in"] == "yes"
        r["winner"] = r["checked"] = False  # whatever the file says: an unofficial count marks no one and checks nothing
        r["counties"] = {}
        r["candidate_printed"] = r["candidate_printed"] or None
        r["as_of"] = r.get("as_of") or None
        rows.append(r)
    return fm, rows


def render_measures(session_dir: Path, measures: list[dict], kinds: dict[str, str], reading: dict) -> str:
    from azlex_tools.elections import elections

    stamp, _ = as_of(reading)
    text = elections.render(
        session_dir,
        measures,
        {"official": False, "as_of": stamp, "source": reading["source_url"], "measure_kinds": json.dumps(kinds)},
    )
    head, _, table = text.partition("| measure |")
    fm = head.split("---\n", 2)
    intro = (
        "Ballot measures of an election not yet canvassed, with the yes and no votes counted so far as the Secretary of "
        "State's results site showed them (`azlex_tools.elections.unofficial_results`). Nothing here is official: `passed` is left "
        "empty, and the index drops these rows once the canvass or Council's memo gives the measure's votes.\n\n"
    )
    return (
        "---\n"
        + fm[1].replace('kind: "ballot-measures"', 'kind: "ballot-measures-unofficial"')
        + "---\n\n"
        + intro
        + "| measure |"
        + table
    )


def session_dir(root: Path, election_year: int) -> Path | None:
    """The folder of the session the election chose; while that session has none, the election year's own (as
    ``canvass_results.write_sessions`` files a canvass)."""
    for y, slug in (canvass_results.session_for(election_year), (election_year, tosa.regular_slug(election_year))):
        if (root / str(y) / slug).is_dir():
            return root / str(y) / slug
    return None


def write(reading: dict, root: Path) -> dict:
    if reading.get("official") is not False:
        raise SystemExit("not an unofficial reading (official must be false)")
    rows = rows_of(reading)
    measures, kinds = measures_of(reading)
    sdir = session_dir(root, int(election_of(reading)[:4]))
    if sdir is None:
        raise SystemExit("no session folder to write beside")
    (sdir / OUT_NAME).write_text(render(sdir.name, int(sdir.parent.name), rows, reading), encoding="utf-8")
    (sdir / MEASURES_NAME).write_text(render_measures(sdir, measures, kinds, reading), encoding="utf-8")
    return {"session": sdir.name, "candidates": len(rows), "measures": len(measures)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("reading", type=Path, help="the saved reading (JSON)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    args = ap.parse_args(argv)
    print(write(json.loads(args.reading.read_text(encoding="utf-8")), args.root), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
