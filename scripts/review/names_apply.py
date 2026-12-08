"""Turn the names a human reviewer answered in the review server (``data/review/names/<item>.md``) into roster-row
corrections (``data/review/name_slips.tsv``, read by ``rosters.read_slip`` beside ``rosters.READ_SLIPS``): each row
whose page prints other than the index read, with a note of the reading it puts right. A row the page prints as read
changes nothing. Rewrites the file from all the answers, so it can be run again after each review.

    uv run python scripts/review/names_apply.py [--answers data/review/names] [--out data/review/name_slips.tsv]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

from azlex_tools.people import rosters

ANSWERS = Path("data/review/names")


def answer_rows(f: Path) -> tuple[dict[str, str], list[dict]]:
    """A saved answer's frontmatter fields and its rows: session, chamber, as read, page prints, node, page."""
    text = f.read_text(encoding="utf-8")
    head = text.split("---\n", 2)[1] if text.startswith("---\n") else ""
    meta = dict(re.findall(r"(?m)^(\w+): (.*)$", head))
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 6 and cells[0] not in ("session", "---"):
            rows.append(dict(zip(("session", "chamber", "as_read", "printed", "node", "page"), cells)))
    return meta, rows


def slips(answers: Path = ANSWERS) -> list[dict]:
    """The corrections the answers make: a row's name as the page prints it, where it differs from the reading."""
    out = []
    for f in sorted(answers.glob("N*.md")):
        meta, rows = answer_rows(f)
        day = meta.get("saved", "")[:10]
        for r in rows:
            if r["printed"] and r["printed"] != r["as_read"]:
                note = f"OCR misread as {r['as_read']}; the page ({r['node']} p. {r['page']}) read by a human reviewer"
                out.append({**r, "note": note + (f", {day}" if day else "")})
    return out


def write(rows: list[dict], out: Path = rosters.REVIEWED_SLIPS) -> None:
    with open(out, "w", encoding="utf-8", newline="") as f:
        f.write(
            "# Roster rows whose page prints a name other than the index read, as a human reviewer read the page in the\n"
            "# review server (data/review/names/<item>.md; written by scripts/review/names_apply.py, read by\n"
            "# rosters.read_slip). session, chamber, the name as read (the members.md row), as printed, the row's note.\n"
        )
        w = csv.DictWriter(
            f, rosters.REVIEWED_COLUMNS, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, extrasaction="ignore"
        )
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--out", type=Path, default=rosters.REVIEWED_SLIPS)
    args = ap.parse_args(argv)
    rows = slips(args.answers)
    write(rows, args.out)
    answered = len(list(args.answers.glob("N*.md"))) if args.answers.exists() else 0
    print(f"{answered} names answered, {len(rows)} roster rows corrected -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
