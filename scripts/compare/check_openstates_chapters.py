"""Compare the index's acts with an Open States extract of chaptered bills (chapter -> bill, approval date).

Research aid, not part of the build: Open States (open.pluralpolicy.com) is a comparison source here (ADR 0004).
The extract is one TSV per session (``bill chapter action date overview_id session_id``), e.g. from
data/research/openstates/chapters/. Prints each disagreement with the index's page reference, so it can be
settled from the volume's page image.

    uv run python scripts/compare/check_openstates_chapters.py data/research/openstates/chapters/*.tsv
"""

from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path
from typing import cast

_SLUG = re.compile(r"^(\d+(?:st|nd|rd|th))-(\d+(?:st|nd|rd|th))-(regular|special)$")


def slug(os_name: str) -> str:
    m = cast(re.Match[str], _SLUG.match(os_name))  # None for a name not of the form: raises as before
    return f"{m.group(1)}-legislature-{m.group(2)}-{m.group(3)}-session"


def norm_bill(b: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (b or "").upper())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tsv", nargs="+", type=Path)
    ap.add_argument("--db", default="dist/azlex.sqlite")
    args = ap.parse_args(argv)
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    w = csv.writer(sys.stdout, delimiter="\t")
    w.writerow(["session", "chapter", "issue", "openstates", "index", "index_path", "page_first"])
    totals = {}
    for f in args.tsv:
        s = slug(f.stem)
        rows = [r for r in csv.DictReader(f.open(), delimiter="\t") if r["chapter"].isdigit()]
        ours = {
            int(c): (b, d, p, pg)
            for c, b, d, p, pg in con.execute(
                "SELECT chapter, bill, signed_date, path, page_first FROM acts WHERE session_slug = ? AND kind = 'act'"
                " AND chapter GLOB '[0-9]*'",
                (s,),
            )
        }
        n = {"rows": len(rows), "held": 0, "bill_differs": 0, "date_differs": 0, "missing": 0}
        for r in rows:
            c = int(r["chapter"])
            if c not in ours:
                n["missing"] += 1
                w.writerow([s, c, "missing", r["bill"], "", "", ""])
                continue
            n["held"] += 1
            b, d, p, pg = ours[c]
            if norm_bill(b) != norm_bill(r["bill"]):
                n["bill_differs"] += 1
                w.writerow([s, c, "bill", r["bill"], b or "", p, pg])
            if d != r["date"]:
                n["date_differs"] += 1
                w.writerow([s, c, "signed", r["date"], d or "", p, pg])
        extra = sorted(set(ours) - {int(r["chapter"]) for r in rows})
        for c in extra:
            w.writerow([s, c, "not_in_openstates", "", ours[c][0] or "", ours[c][2], ours[c][3]])
        n["not_in_openstates"] = len(extra)
        totals[s] = n
    for s, n in totals.items():
        print(s, n, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
