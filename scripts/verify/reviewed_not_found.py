"""The review rows a build could not apply, against the previous release's: a parser change that re-reads a sentence a
review row settled leaves that row behind, and the build still passes unless a register fact names one of its rows
(a trial build of 2026-12-10 lost eleven this way; one failed the facts).

    uv run python scripts/verify/reviewed_not_found.py <build>/azlex.sqlite <previous release>/azlex.sqlite

Prints the rows newly not found and those found again. Exits 1 if any row is newly not found: settle it (re-key the
row, or make the parser's reading give way to the review) or explain it in the release notes.
"""

from __future__ import annotations

import json
import sqlite3
import sys


def not_found(db: str) -> tuple[set[int], list[int]]:
    """(the rows the build could not apply, those of them left unsettled) from the index's meta."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for (value,) in con.execute("SELECT value FROM meta"):
        if value and '"reviewed"' in value:
            r = json.loads(value)["reviewed"]
            return set(r["not_found"]), list(r.get("not_found_unsettled") or [])
    raise SystemExit(f"{db}: no review-row statistics in its meta table")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("usage: reviewed_not_found.py <build>/azlex.sqlite <previous release>/azlex.sqlite")
    (new, unsettled), (old, _) = not_found(args[0]), not_found(args[1])
    print(f"not found: {len(new)} in the build, {len(old)} in the previous release; unsettled {unsettled}")
    if gone := sorted(old - new):
        print(f"found again: {gone}")
    if added := sorted(new - old):
        print(f"FAIL newly not found: {added}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
