"""Check the README's "Coverage and caveats" figures against a built index.

Usage: uv run python scripts/check_readme_figures.py [dist/azlex.sqlite] [README.md]

Prints each figure the README should carry for this build and whether the README has it. Exits 1 when
one is missing, so the final build's figures go into the README before the release is published.
"""

import json
import sqlite3
import sys
from pathlib import Path

from azlex_mcp import store


def _meta(con: sqlite3.Connection, key: str) -> object:
    row = con.execute("select value from meta where key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def expected(con: sqlite3.Connection) -> list[str]:
    acts = int(str(_meta(con, "acts")))
    resolutions = int(str(_meta(con, "resolutions")))
    changes = int(str(_meta(con, "act_sections")))
    sessions = con.execute("select count(distinct session_slug) from acts").fetchone()[0]
    validation = _meta(con, "validation")
    assert isinstance(validation, dict)
    built = str(_meta(con, "built_at"))[:10]
    cov = store.coverage(con)["result"]
    rosters = cov["people"]["sessions_with_rosters"]
    latest = max(cov["compilations"], key=lambda c: c["year"])
    elections = _meta(con, "election_results")
    assert isinstance(elections, dict)
    share = 100 * elections["checked"] / elections["candidates"]
    out = [
        f"Figures from the data release v{built.replace('-', '.')};",  # tagged by built_at's date (UTC)
        f"{acts:,} acts and {resolutions:,} resolutions and ballot measures in {sessions} sessions",
        f"{changes:,} statute changes",
        f"{validation['checked']:,} were checked and {validation['corrected']:,} corrected",
        f"members of {rosters} sessions' rosters",
        f"{share:.1f}% of candidate rows sum to their printed totals",
    ]
    if latest.get("listed"):
        out.append(f"{latest['archived']:,} of its {latest['listed']:,} listed sections")
    return out


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else "dist/azlex.sqlite"
    readme = Path(sys.argv[2] if len(sys.argv) > 2 else "README.md")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    # The README wraps lines: compare with runs of whitespace collapsed.
    text = " ".join(readme.read_text().split())
    missing = 0
    for phrase in expected(con):
        ok = phrase in text
        missing += not ok
        print(f"{'ok     ' if ok else 'MISSING'} {phrase}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
