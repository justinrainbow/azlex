"""Check the article headings an adding unit is read to print over its sections: within a unit whose lead-in adds a
chapter or a run of articles, the article each added section is placed in never goes backward as the printed order
advances (a cross-reference read as a heading, "TITLE 41, CHAPTER 6, ARTICLE 1. THE HEARING", or an OCR'd number,
"ARTICLE 8" for 3, would show as a step back).

Usage: uv run python scripts/diagnostics/check_heading_order.py [dist/azlex.sqlite]

Prints the units, the placements and each unit that steps back (the section before, its article, the section after,
its article); exits 1 when any does.
"""

import re
import sqlite3
import sys

from azlex_mcp import store


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else "dist/azlex.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    units = placements = 0
    failing = []
    for r in con.execute(
        "SELECT u.act_id, u.number, u.body_z, a.year, a.chapter FROM act_units u JOIN acts a ON a.id = u.act_id"
        " WHERE u.body_z IS NOT NULL ORDER BY a.year, a.id, u.id"
    ).fetchall():
        body = re.sub(r"\s+", " ", store.unz(r["body_z"]))
        m = store._ADDING_LEAD.search(body[:400])
        if not m or not (m[6] or m[8]):
            continue  # not a lead-in adding a chapter or a run of articles: no headings to read
        title = m[1] or m[7]
        secs = [
            s
            for (s,) in con.execute(
                "SELECT DISTINCT section FROM events WHERE act_id = ? AND act_section = ? AND action = 'add'",
                (r["act_id"], r["number"]),
            )
            if s and s.split("-")[0] == title
        ]
        if not secs:
            continue
        units += 1
        placed = []
        for s in secs:
            place = store._adding_place(con, body, s, title)
            placements += 1
            if place and place[2] is not None and re.fullmatch(r"\d+(?:\.\d+)?", place[1] or ""):
                placed.append((place[2], s, place[0], float(place[1])))
        placed.sort()
        for (_, s1, c1, a1), (_, s2, c2, a2) in zip(placed, placed[1:]):
            if c1 == c2 and a2 < a1:
                failing.append(f"Laws {r['year']}, ch. {r['chapter']}, § {r['number']}: {s1} art. {a1:g}, then {s2} art. {a2:g}")
                break
    print(f"units {units}, placements {placements}, units stepping back {len(failing)}")
    for f in failing:
        print("  " + f)
    return 1 if failing else 0


if __name__ == "__main__":
    raise SystemExit(main())
