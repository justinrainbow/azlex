"""List the ballot measures whose votes, as the page OCR reads them, two vision-model readers both read otherwise.

    uv run python scripts/compare/check_ballot_votes.py [--root ars] [--out data/research/vote_disagreements.tsv]

``elections`` never overwrites a figure the page OCR gives; this lists the ones the readers agree are something else,
for review against the page (a misread digit in the page OCR, or a misprint the readers share).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from azlex_tools.elections import elections


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--out", type=Path, default=Path("data/research/vote_disagreements.tsv"))
    args = ap.parse_args(argv)
    rows = ["year\tsession\tmeasure\tside\tpage_ocr\treaders\treaders_figure\tpages"]
    for s in sorted(args.root.glob("*/*-session*")):
        f = s / elections.OUT_NAME
        if not f.exists():
            continue
        measures = [m for m in elections.load_session(f) if m.get("votes_from") and "page OCR" in m["votes_from"]]
        for vol in sorted(s.glob("session-laws*")):
            node = elections._node(vol)
            if not node:
                continue
            refs = [(node, p) for p in elections.results_pages(vol)]
            got = elections.vlm_votes({m["number"] for m in measures}, refs)
            for m in measures:
                for side in ("yes", "no"):
                    hit = got.get((m["number"], side))
                    if hit and m[side] is not None and hit[0] != m[side]:
                        rows.append(
                            f"{s.parent.name}\t{s.name}\t{m['number']}\t{side}\t{m[side]}\t{hit[1]}\t{hit[0]}\t"
                            f"{', '.join(m['pages'])}"
                        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"{len(rows) - 1} disagreements written to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
