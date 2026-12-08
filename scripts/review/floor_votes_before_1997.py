"""The table in docs/data-release/floor-votes-before-1997.md, from a built index: for each pre-1997 journal (one
chamber's roll calls for one session) its roll calls, how many fail the journal's own checks (flagged), and how many
the journal's history of bills confirms or differs from.

    uv run python scripts/review/floor_votes_before_1997.py [dist/azlex.sqlite] > rows.md

Prints the summary line and the table's rows; the document's prose above them is written by hand.
"""

from __future__ import annotations

import sqlite3
import sys


def rows(con: sqlite3.Connection) -> list[tuple]:
    return con.execute(
        "SELECT session_slug, MIN(year), chamber, COUNT(*),"
        " COALESCE(SUM(checks IS NOT NULL AND checks NOT IN ('', '[]')), 0),"
        " COALESCE(SUM(history_check LIKE 'confirmed%'), 0),"
        " COALESCE(SUM(history_check IS NOT NULL AND history_check NOT LIKE 'confirmed%'), 0)"
        " FROM floor_votes WHERE year < 1997 GROUP BY session_slug, chamber"
        " ORDER BY MIN(year), MIN(COALESCE(date, '')), session_slug, chamber"
    ).fetchall()


def main(argv: list[str]) -> None:
    con = sqlite3.connect(f"file:{argv[0] if argv else 'dist/azlex.sqlite'}?mode=ro", uri=True)
    got = rows(con)
    calls = sum(r[3] for r in got)
    flagged = sum(r[4] for r in got)
    print(f"In this release: {len(got)} journals, {calls:,} roll calls, {flagged:,} flagged ({100 * flagged / calls:.1f}%).")
    print()
    print("| Session | Chamber | Roll calls | Flagged | Share | History confirms | History differs |")
    print("|---|---|---:|---:|---:|---:|---:|")
    for slug, year, chamber, n, f, ok, differs in got:
        print(f"| {slug} ({year}) | {chamber} | {n:,} | {f:,} | {100 * f / n:.1f}% | {ok:,} | {differs:,} |")


if __name__ == "__main__":
    main(sys.argv[1:])
