"""A later unofficial count from civicAPI (civicapi.org) merged into the Secretary of State's, race by race, until the
canvass (decided 2026-11-15, ADR 0004).

The SoS results site is read in a human reviewer's browser (``data/research/sos_unofficial/<election>_<date>.json``,
``azlex_tools.elections.unofficial_results``); civicAPI's races are fetched by ``scripts/spiders/civicapi_races.py`` into
``data/research/civicapi/<election day>/``. For each federal, statewide and legislative race civicAPI counted
later than the SoS reading, its candidates, votes and county results replace the SoS race's; a race civicAPI lacks
(it lists 27 of each chamber's 30 districts for 2026) keeps the SoS count. The merged reading is written as
``<election>_<date>_civicapi.json`` beside the SoS reading, in its shape, each contest saying where it came from, and
is read as the SoS reading is:

    uv run python -m azlex_tools.elections.civicapi_results data/research/sos_unofficial/2026_general_20261112.json \\
        data/research/civicapi/2026-11-03
    uv run python -m azlex_tools.elections.unofficial_results data/research/sos_unofficial/2026_general_<date>_civicapi.json --root ars

civicAPI asks attribution for non-personal use: every row taken from it is marked (``read`` "civicAPI"), and an
answer holding one carries the ``attribution_required`` caveat; the release keeps these rows outside CC0.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import unicodedata
from pathlib import Path

from azlex_tools.elections import canvass_results

READ = "civicAPI"
ATTRIBUTION = "civicAPI (civicapi.org): free to use, attribution required"
# civicAPI's race type -> the canvass's contest name (with " - District No. N" for a district race)
_OFFICE = {
    "State Senate": "State Senator",
    "State House": "State Representative",
    "House of Representatives": "U.S. Representative in Congress",
    "Senate": "U.S. Senator",
    "Governor": "Governor and Lieutenant Governor",
    "Secretary of State": "Secretary of State",
    "Attorney General": "Attorney General",
    "Treasurer": "State Treasurer",
    "Education": "Superintendent of Public Instruction",
    "Mine Inspector": "State Mine Inspector",
    "Corporation Commission": "Corporation Commissioner",
}
_PARTY = {"Democratic": "DEM", "Republican": "REP", "Libertarian": "LBT", "Green": "GRN", "No Labels": "NOL",
          "Independent": "IND", "Nonpartisan": "NON"}  # fmt: skip


def contest_of(race: dict, url: str) -> dict | None:
    """One civicAPI race as a contest of the SoS reading's shape, or None (a local race, an empty one)."""
    office = _OFFICE.get(race.get("type") or _type_of(race))
    if not office or race.get("election_scope", "Statewide") == "Local" and not race.get("district"):
        return None
    m = re.search(r"-(\d+)$", race.get("district") or "")
    name = f"{office} - District No. {int(m[1])}" if m else office
    options = [
        {
            "name": c["name"],
            "party": _PARTY.get(c.get("party") or "", c.get("party")),
            "votes": c.get("votes") or 0,
            "write_in": 0,
            "qualified_write_in": 0,
            "winner": None,
        }  # fmt: skip
        for c in race.get("candidates") or []
        if not re.fullmatch(r"(?i)write-?ins?", c["name"].strip())  # the write-in total, nobody's
    ]
    if not options or not any(o["votes"] for o in options):
        return None  # a race with no count (2026's duplicate "Corporation Commissioner", all zero)
    counties: dict[str, dict[str, int]] = {}
    for region in (race.get("region_results") or {}).values():
        for c in region.get("candidates") or []:
            counties.setdefault(c["name"], {})[region["name"]] = c.get("votes") or 0
    for o in options:
        o["counties"] = counties.get(o["name"], {})
    return {"group": "civicAPI", "name": name, "type": "Candidate", "total": sum(o["votes"] for o in options),
            "options": options, "source_url": url, "read": READ, "as_of": race.get("last_updated")}  # fmt: skip


def _type_of(race: dict) -> str:
    """The race's type from its name, where the race record leaves it out."""
    n = race.get("election_name") or ""
    return next((k for k in _OFFICE if k.lower() in n.lower()), "")


def _key(name: str) -> tuple:
    office, district = canvass_results.office_of(name)
    if re.search(r"(?i)governor", name):
        office = "Governor and Lieutenant Governor"
    return office, district


def _when(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    return dt.datetime.fromisoformat(re.sub(r"(\.\d{6})\d*", r"\1", s).replace("Z", "+00:00"))


def _fold(name: str) -> list[str]:
    """A name's words, unaccented and lower case, without quoted nicknames, suffixes or a ticket's running mate."""
    name = unicodedata.normalize("NFKD", name.split(" / ")[0]).encode("ascii", "ignore").decode().lower()
    name = re.sub(r'"[^"]*"|\([^)]*\)', " ", name)
    return [w for w in re.findall(r"[a-z]+", name) if w not in {"jr", "sr", "ii", "iii", "iv", "dr"}]


def _initials(name: str, words: list[str]) -> set[str]:
    """A first name's initial, or its quoted nickname's ("Thomas \"Jay\" Feely IV" is J. Feely too)."""
    nick = re.search(r'"([A-Za-z])', name)
    return {words[0][0]} | ({nick.group(1).lower()} if nick else set())


def _matched(sos_options: list[dict], civic_options: list[dict]) -> list[dict] | None:
    """civicAPI's votes under the SoS's names (the ballot's: "Rosanna Gabaldón", "Thomas \"Jay\" Feely IV", the
    governor's ticket), each civicAPI candidate to the one SoS candidate of the same surname and first initial; None
    where one does not match exactly one (the race keeps the SoS count). The SoS's write-in tallies are kept."""
    named = [o for o in sos_options if not re.match(r"(?i)(?:unofficial|unassigned) write-?in", o["name"])]
    out, used = [], set()
    for c in civic_options:
        cw = _fold(c["name"])
        fits = [
            i
            for i, o in enumerate(named)
            if (ow := _fold(o["name"])) and cw and ow[-1] == cw[-1] and cw[0][0] in _initials(o["name"], ow)
        ]
        if len(fits) != 1 or fits[0] in used:
            return None
        used.add(fits[0])
        out.append({**named[fits[0]], "votes": c["votes"], "counties": c.get("counties", {})})
    if len(used) != len(named):
        return None  # a SoS candidate civicAPI lacks
    return out + [o for o in sos_options if o not in named]


def merge(sos: dict, races_dir: Path) -> tuple[dict, dict]:
    """The SoS reading with each race civicAPI counted later replaced by civicAPI's; and how many were."""
    log = [json.loads(line) for line in (races_dir / "races.jsonl").read_text().splitlines() if line.strip()]
    latest: dict[int, dict] = {}
    for r in log:  # a race fetched more than once: its last fetch
        latest[r["race_id"]] = r
    civic: dict[tuple, dict] = {}
    for r in latest.values():
        race = json.loads(Path(r["file"]).read_text())
        race.setdefault("type", r.get("type"))
        if c := contest_of(race, r["url"]):
            civic[_key(c["name"])] = c
    sos_time = _when(sos["as_of"]) or dt.datetime.min.replace(tzinfo=dt.UTC)
    out, counts = dict(sos), {"replaced": 0, "kept": 0, "civicapi_only": 0}
    contests = []
    for c in sos["contests"]:
        k = _key(c["name"]) if c["type"] == "Candidate" else None
        got = civic.pop(k, None) if k else None
        later = got is not None and (_when(got["as_of"]) or dt.datetime.min.replace(tzinfo=dt.UTC)) > sos_time
        options = _matched(c["options"], got["options"]) if later and got is not None else None
        if options and got is not None:
            contests.append({**got, "name": c["name"], "group": c.get("group"), "options": options})
            counts["replaced"] += 1
        else:
            if later:
                counts["unmatched"] = counts.get("unmatched", 0) + 1  # a candidate either side lacks: the SoS count
            contests.append(c)
            counts["kept"] += c["type"] == "Candidate"
    counts["civicapi_only"] = len(civic)  # races the SoS reading lacks: left out (a name we could not match)
    out["contests"] = contests
    stamps = [x for x in (_when(c.get("as_of")) for c in contests if c.get("read") == READ) if x]
    out["civicapi"] = {"attribution": ATTRIBUTION, "races_dir": str(races_dir), "races": counts["replaced"],
                       "as_of": max(stamps).isoformat() if stamps else None}  # fmt: skip
    return out, counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("sos", type=Path, help="the SoS reading (data/research/sos_unofficial/<election>_<date>.json)")
    ap.add_argument("races", type=Path, help="civicAPI's races (data/research/civicapi/<election day>/)")
    args = ap.parse_args(argv)
    merged, counts = merge(json.loads(args.sos.read_text()), args.races)
    day = (merged["civicapi"]["as_of"] or "")[:10].replace("-", "") or "civicapi"
    out = args.sos.with_name(re.sub(r"_\d{8}$", "", args.sos.stem) + f"_{day}_civicapi.json")
    out.write_text(json.dumps(merged, indent=1, ensure_ascii=False) + "\n")
    print(f"{out}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
