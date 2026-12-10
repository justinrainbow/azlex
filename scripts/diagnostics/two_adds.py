"""Diagnostic, not a rule: the sections a history shows added twice by different acts with no removal the reused-number
eras count between the adds (36-437: Laws 1994, ch. 115 adds it; Laws 2013, ch. 202 adds it again). A long gap is
mostly a repeal the index does not hold or a chapter re-enacted whole; one of a year, a session's acts adding one
section. Prints the counts and the pairs, longest gap first.

    uv run python scripts/diagnostics/two_adds.py [--db PATH] [--limit N]
"""

import argparse
import collections
import sqlite3
from pathlib import Path

from azlex_mcp import store


def pairs(con: sqlite3.Connection) -> list[tuple[str, str, str, int]]:
    secs = [
        s
        for (s,) in con.execute(
            "SELECT section FROM events WHERE action = 'add' GROUP BY section HAVING COUNT(DISTINCT act_id) > 1"
        )
    ]
    out = []
    for s in secs:
        r = store.get_section_history(con, s)["result"] or {}
        events = [e for x in (r.get("reused_number_eras") or []) for e in x["events"]] + r.get("events", [])
        last = None
        for e in events:
            if store._did_not_happen(e):
                continue
            if e["action"] in ("repeal", "renumber"):
                last = None
            elif e["action"] == "add":
                if last and (last["year"], last["chapter"]) != (e["year"], e["chapter"]):
                    out.append(
                        (s, f"{last['year']} ch. {last['chapter']}", f"{e['year']} ch. {e['chapter']}", e["year"] - last["year"])
                    )
                last = e
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=Path("dist") / "azlex.sqlite")
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    got = pairs(con)
    gaps = collections.Counter("one year" if g == 0 else "1-2 years" if g <= 2 else "3+ years" for *_, g in got)
    print(f"{len(got)} pairs in {len({p[0] for p in got})} sections: {dict(gaps)}")
    for p in sorted(got, key=lambda p: -p[3])[: args.limit]:
        print("  ", *p)


if __name__ == "__main__":
    main()
