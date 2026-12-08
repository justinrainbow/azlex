"""The Secretary of State's results export (``scripts/spiders/sos_results_export.py``) as the reading
``azlex_tools.elections.unofficial_results`` takes: the SoS's own unofficial count, statewide and county by county, in place of
civicAPI's (the user's decision, 2026-11-20, ADR 0004). The file is a public record of the SoS's, CC0 in the release as
the canvasses are; civicAPI's rows and their attribution go.

The export names its contests and options as the results page does, a space or two apart ("District No.  1"); it
gives no write-in mark, the page reading of 2026-11-12 (``2026_general_20261112.json``, the same contests) does, so
an option takes it from there by name, and a contest its group and ballot text. The page's ballot progress (ballots
left to count) is not in the export: none is claimed.

    uv run python -m azlex_tools.elections.sos_results_export data/research/sos_unofficial/export-110326GeneralElection_<created>.json \\
        --page data/research/sos_unofficial/2026_general_20261112.json
    uv run python -m azlex_tools.elections.unofficial_results data/research/sos_unofficial/2026_general_<date>_export.json --root ars
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

READ = "results export"
LINKED_FROM = "https://azsos.gov/elections/results-data (the Secretary of State's results site's export of its count)"
SOURCE_NAME = "Secretary of State's results export"
# the export's party names, as the results page codes them
PARTY = {
    "Democratic": "DEM", "Republican": "REP", "Libertarian": "LIB", "Green": "GRN", "No Labels": "NOL",
    "Independent": "IND", "Other": "NON",
}  # fmt: skip


def _key(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def reading(export: dict, page: dict, url: str) -> dict:
    """The export as a results-page reading: every contest and option, each option's votes by county."""
    by_name = {_key(c["name"]): c for c in page["contests"]}
    county_votes: dict[tuple[str, str], dict[str, int]] = {}
    for local in export.get("localResults") or []:
        county = re.sub(r"\s+County$", "", local["name"])
        for item in local.get("ballotItems") or []:
            for o in item["ballotOptions"]:
                county_votes.setdefault((_key(item["name"]), _key(o["name"])), {})[county] = o["voteCount"]
    contests = []
    for item in export["results"]["ballotItems"]:
        name = _key(item["name"])
        seen = by_name.get(name) or {}
        own = {_key(o["name"]): o for o in seen.get("options") or []}
        options = []
        for o in item["ballotOptions"]:
            oname = _key(o["name"])
            was = own.get(oname) or {}
            options.append(
                {
                    "name": oname,
                    "party": PARTY.get(o.get("politicalParty") or "", o.get("politicalParty")),
                    "votes": o["voteCount"],
                    "write_in": was.get("write_in", 1 if re.search(r"(?i)write-?in", oname) else 0),
                    "qualified_write_in": was.get("qualified_write_in", 0),
                    "winner": None,
                    "counties": county_votes.get((name, oname), {}),
                }
            )
        contests.append(
            {
                "group": seen.get("group"),
                "name": name,
                "vote_for": seen.get("vote_for") or f"Vote for {item.get('voteFor') or 1}",
                "type": "Candidate" if item["contestType"] == "Candidate" else "Ballot Measure",
                "total": sum(o["voteCount"] for o in item["ballotOptions"]),
                "text": seen.get("text"),
                "options": options,
            }
        )
    created = export["createdAt"]
    return {
        "source_url": url,
        "linked_from": LINKED_FROM,
        "read": f"the Secretary of State's results export, fetched by code ({READ}); created {created}",
        "row_read": READ,
        "source_name": SOURCE_NAME,
        "official": False,
        "as_of": created,
        "last_updated": created,
        "publish_date": created,
        "registered_voters": page.get("registered_voters"),
        "counties": [],
        "ballot_progress": [],
        "contests": contests,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("export", type=Path)
    ap.add_argument("--page", type=Path, required=True, help="the results page's reading of the same election")
    ap.add_argument("--log", type=Path, default=Path("data/research/sos_unofficial/exports.jsonl"))
    args = ap.parse_args(argv)
    export = json.loads(args.export.read_text(encoding="utf-8"))
    page = json.loads(args.page.read_text(encoding="utf-8"))
    rec = next(
        (
            json.loads(line)
            for line in args.log.read_text().splitlines()
            if line.strip() and json.loads(line)["file"] == str(args.export)
        ),
        None,
    )
    if rec is None:
        raise SystemExit(f"{args.export} is not in {args.log}")
    if page["contests"] and page["source_url"].rsplit("/", 1)[-1] not in rec["url"]:
        raise SystemExit("the page reading is of another election")
    out = reading(export, page, rec["url"])
    out["sha256"] = rec["sha256"]
    stamp = re.sub(r"\D", "", out["as_of"])[:8]
    year_kind = re.sub(r"_\d{8}.*$", "", args.page.stem)  # "2026_general"
    path = args.page.with_name(f"{year_kind}_{stamp}_export.json")
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{path}: {len(out['contests'])} contests as of {out['as_of']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
