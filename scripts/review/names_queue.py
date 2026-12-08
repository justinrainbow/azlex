"""Write the review server's queue of names to check against the page (``data/review/names-queue.tsv``): the persons
whose roster rows no reading settles (``data/review/persons_left_for_review_2026-11-30.md``), one line a roster row,
with the page it was read from and the State Library's spelling beside it. A human reviewer answers, in the review
server, what each row's page prints; ``names_apply.py`` turns the answers into roster-row corrections.

The rows' names are taken from the ``members.md`` files as ``rosters.load_session`` reads them, the form
``rosters.read_slip`` is keyed on; the persons and their rows from a built index.

    uv run python scripts/review/names_queue.py [--db dist/azlex.sqlite] [--root ars]
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from azlex_tools.people import azlibrary, rosters

OUT = Path("data/review/names-queue.tsv")
COLUMNS = ("item", "label", "person_key", "library_id", "library_name", "session", "chamber", "as_read", "node", "page")
# the 16 names of persons_left_for_review_2026-11-30.md, by person key: the report's label, and a State Library id
# for a person the matcher left untied ("Co J. Morris Riehards": the list's Richards, Joseph Morris)
ITEMS = (
    ("cunniiff-m-g-1-senate", "M. G. Cunniiff", None),
    ("adam-d-a-10-house", "D. A. Adam / Adams", None),
    ("christy-william-d-9-house", "Christy (D. / G.)", None),
    ("moore-robert-il-6-senate", "Robert L. / E. Lee Moore", None),
    ("studley-charles-f-8-house", "Studley (F. / H.)", None),
    ("earl-marie-s-23-house", "Marie S. Earl", None),
    ("newberry-john-e-2-house", "Newberry / Newbury", None),
    ("berry-rachael-2-house", "Rachael / Rachel Berry", None),
    ("henderson-w-g-9-house", "W. G. Henderson", None),
    ("matthews-d-a-5-house", "Matthews / Mattheus", None),
    ("snyder-herman-l-5-house", "Snyder / Schneider", None),
    ("udall-jesse-a-10-house", "Jesse J. / A. Udall", None),
    ("ulm-john-scott-31-senate", "Ulm: the (C.) parse", None),
    ("phillips-j-j-10-house", "J John Phillips", None),
    ("riehards-co-j-morris-25-senate", "Co J. Morris Riehards", 1174),
    ("porter-bridgie-10-house", "DBridgie M. Porter (no tie id)", None),
)


def rows(con: sqlite3.Connection, root: Path) -> list[dict]:
    lib = {int(r["library_id"]): r["raw"] for r in azlibrary.read_export()}
    out = []
    for i, (key, label, lib_id) in enumerate(ITEMS, 1):
        person = con.execute("SELECT id, library_id FROM persons WHERE key = ?", (key,)).fetchone()
        if person is None:
            sys.exit(f"no person {key} in the index")
        lib_id = person[1] or lib_id
        members = con.execute(
            "SELECT m.session_slug, m.year, m.chamber, m.name, m.node_id, m.page FROM person_members pm"
            " JOIN members m ON m.id = pm.member_id WHERE pm.person_id = ? ORDER BY m.year, m.session_slug",
            (person[0],),
        ).fetchall()
        for slug, year, chamber, name, node, page in members:
            # the row as the members.md gives it (the key of a correction), not as the index put it right
            raw = [
                m["name"]
                for m in rosters.load_session(root / str(year) / slug / rosters.OUT_NAME)
                if m["chamber"] == chamber and rosters.read_slip(slug, chamber, m["name"])[0] == name
            ]
            if len(raw) != 1:
                sys.exit(f"{slug} {chamber} {name}: {len(raw)} roster rows")
            out.append(
                {
                    "item": f"N{i:02d}",
                    "label": label,
                    "person_key": key,
                    "library_id": lib_id or "",
                    "library_name": lib.get(lib_id, "") if lib_id else "",
                    "session": slug,
                    "chamber": chamber,
                    "as_read": raw[0],
                    "node": node,
                    "page": page,
                }
            )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    with sqlite3.connect(args.db) as con:
        out = rows(con, args.root)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        f.write(
            "# Names for a human reviewer to read on the page (scripts/review/names_queue.py), one line a roster row: what\n"
            "# the index reads (as_read, the members.md row), the page it was read from (node, page), the State Library's\n"
            "# spelling (library_name, a reference: the page may print initials). Answered in the review server.\n"
        )
        w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} rows, {len(ITEMS)} names -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
