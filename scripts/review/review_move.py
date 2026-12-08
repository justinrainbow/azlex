"""Move settled rows from the review queue (``data/review/low-confidence.md``) to ``data/review/reviewed.md``, numbers
kept, with what settled each and the change the page prints in the form ``azlex_tools.session_laws.reviewed`` reads:

    uv run python scripts/review/review_move.py "16=::none" "17=::renumber 8-251 > 8-345" \\
        "18=covered by #17's page sentence::renumber 8-252 > 8-346"

Each argument is ``<row>=<settled by>::<corrected>``; an empty ``settled by`` means a human reviewer's reading of the page.
Every correction is parsed before anything is written.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from azlex_tools.session_laws.reviewed import parse_change

QUEUE = Path("data/review/low-confidence.md")
REVIEWED = Path("data/review/reviewed.md")
USER = "your reading of the page"
_ROW = re.compile(r"^\| (\d+) \|")


def main(argv: list[str]) -> int:
    move: dict[int, tuple[str, str]] = {}
    for a in argv:
        n, _, rest = a.partition("=")
        settled, _, corrected = rest.partition("::")
        if corrected not in ("none",) and not re.fullmatch(r"see #\d+", corrected):
            for c in re.sub(r"^(?:only|vetoed):", "", corrected).split(";"):
                parse_change(c)  # raises on a form the index cannot read
        move[int(n)] = (settled or USER, corrected)
    lines = REVIEWED.read_text().splitlines()
    rows = {int(m.group(1)): line for line in lines if (m := _ROW.match(line))}
    head = [line for line in lines if not _ROW.match(line)]
    keep = []
    for line in QUEUE.read_text().splitlines():
        m = _ROW.match(line)
        if m and int(m.group(1)) in move:
            settled, corrected = move.pop(int(m.group(1)))
            rows[int(m.group(1))] = line.rstrip() + f" {settled} | {corrected} |"
        else:
            keep.append(line)
    if move:
        sys.exit(f"not in the queue: {sorted(move)}")
    QUEUE.write_text("\n".join(keep) + "\n")
    REVIEWED.write_text("\n".join(head + [rows[n] for n in sorted(rows)]) + "\n")
    print(f"{len(rows)} reviewed; {sum(1 for line in keep if _ROW.match(line))} left in the queue")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
