"""Release-day check of the package as a user installs it: build the wheel, install it into a fresh virtual environment
without the ``pipeline`` extra, and call every MCP tool once against a built index. Fails if a tool raises, if the
server imports a pipeline-only package (pymupdf, scrapy), or if a tool the server exposes has no call here.

    uv run python scripts/smoke_wheel.py [--db dist/azlex.sqlite] [--python 3.11]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# one ordinary call per tool; a tool the server adds must be added here (the check fails until it is)
CALLS = {
    "get_section": {"section": "13-1102"},
    "get_section_history": {"section": "13-1102"},
    "get_act": {"year_or_slug": 2025, "chapter": 1},
    "search": {"query": "sales tax"},
    "diff_section": {"section": "13-1102", "year_a": 2020, "year_b": 2026},
    "get_citations": {"section": "13-1102"},
    "get_legislature": {"year_or_slug": 1973},
    "find_person": {"name": "Rhodes"},
    "get_person": None,  # takes a person id: called with the first one find_person gives
    "get_governor_message": {"year_or_slug": 2009},
    "get_committees": {"year_or_slug": 2025},
    "get_committee_votes": {"year_or_slug": 2025},
    "get_floor_votes": {"year_or_slug": 1962, "bill": "SB71"},
    "get_sponsors": {"year_or_slug": 2025},
    "get_officeholders": {"office": "Governor"},
    "get_vetoes": {"year_or_slug": 1997},
    "get_ballot_measures": {"year_or_slug": 2024},
    "get_election_results": {"year": 2026},
    "get_appropriations": {"fiscal_year": 2010},
    "get_executive_budget": {"fiscal_year": 2020},
    "get_candidate_filings": {"year": 2026},
    "get_fiscal_notes": {"year_or_slug": 2019},
    "get_amendments": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_bill_summaries": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_district": {"district": 13},
    "get_voter_protected": {"measure_year": 2020, "measure_number": 207},
    "get_bills": {"year_or_slug": 2019, "limit": 5},
    "get_bill_file": {"bill": "SB1271", "year_or_slug": 1996},
    "get_opinions": {"section": "38-431.01", "limit": 5},
    "get_scheduled_repeals": {"date_from": "2027", "date_to": "2028", "limit": 20},
    "get_pamphlet": {"year": 2024, "number": 311},
    "get_bill_versions": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_title": {"title": 13},
    "coverage": {},
}

PROBE = r"""
import inspect, json, os, sys, time
import azlex_mcp.server as srv
calls = json.loads(sys.argv[1])
heavy = [m for m in ("pymupdf", "fitz", "scrapy") if m in sys.modules]
if heavy:
    print("FAIL the server imports pipeline-only packages:", heavy); sys.exit(1)
# every function the server registers with @mcp.tool() must have a call here
with open(srv.__file__, encoding="utf-8") as f:
    src = f.read()
import re
tools = set(re.findall(r"@mcp\.tool\([^)]*\)\s*\ndef (\w+)", src))
missing = sorted(tools - set(calls))
bad = 0
if missing:
    print("FAIL no call in scripts/smoke_wheel.py for:", missing); bad += len(missing)
person = None
for name, kw in calls.items():
    fn = getattr(srv, name, None)
    if fn is None:
        print("FAIL no tool", name); bad += 1; continue
    f = getattr(fn, "fn", fn)
    if kw is None:
        kw = {"person_id": person}
    t = time.time()
    try:
        r = f(**kw)
        if name == "find_person":
            person = next((p.get("person_id") for p in (r.get("result") or {}).get("people", []) if p.get("person_id")), None)
        print(f"ok   {name:24} {time.time() - t:5.2f}s {len(json.dumps(r, default=str)):>9} bytes")
    except Exception as e:
        bad += 1
        print(f"FAIL {name:24} {type(e).__name__}: {str(e)[:160]}")
print(f"{len(calls) - bad} of {len(calls)} tools answered")
sys.exit(1 if bad else 0)
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=ROOT / "dist" / "azlex.sqlite")
    # the Python of the fresh environment: requires-python is >=3.11, so run it on 3.11 as well as the default
    ap.add_argument("--python", default="3.13", help="Python version for the fresh environment (default 3.13)")
    args = ap.parse_args(argv)
    if not args.db.exists():
        print(f"no index at {args.db}: build it first (scripts/build_dist.sh)", file=sys.stderr)
        return 2
    import json
    import os

    with tempfile.TemporaryDirectory() as tmp:
        out, env = Path(tmp, "wheel"), Path(tmp, "env")
        subprocess.run(["uv", "build", "--wheel", "-o", str(out)], cwd=ROOT, check=True, capture_output=True)
        wheel = next(out.glob("*.whl"))
        subprocess.run(["uv", "venv", "-q", str(env), "--python", args.python], check=True)
        subprocess.run(["uv", "pip", "install", "-q", str(wheel)], check=True, env={**os.environ, "VIRTUAL_ENV": str(env)})
        print(f"installed {wheel.name} without the pipeline extra, Python {args.python}")
        run = subprocess.run(
            [str(env / "bin" / "python"), "-c", PROBE, json.dumps(CALLS)],
            env={**os.environ, "AZLEX_DB": str(args.db.resolve())},
            cwd=tmp,
        )
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
