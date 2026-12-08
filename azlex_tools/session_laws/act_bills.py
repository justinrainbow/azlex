"""Acts' bill numbers settled against another record (``data/review/act_bills.tsv``, in git), applied by the index after
every other reading of the bill (the heading, the printed tables, the journals' vote).

Each row names the act (session, chapter), the bill as the index reads it, and the bill it is: ``basis`` is ``human``
(a human reviewer read the page) or ``machine`` (two readings agree, the bill file's), ``read_by`` says who read it in
words (it becomes the act's ``bill_source``), and ``evidence`` where. A row applies only while the index still reads
``bill_as_read`` (empty: no bill); a row whose reading has since changed is stale and left out, so a parser fix is never
overruled by an old correction.
"""

from __future__ import annotations

import csv
from pathlib import Path

PATH = Path("data/review/act_bills.tsv")
COLS = ("session", "chapter", "bill_as_read", "bill", "basis", "read_by", "evidence")
BASES = ("human", "machine")


def load(path: Path = PATH) -> dict[tuple[str, str], dict[str, str]]:
    """(session, chapter) -> the row; lines starting "#" are comments."""
    if not path.exists():
        return {}
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    out: dict[tuple[str, str], dict[str, str]] = {}
    for r in csv.DictReader(lines, delimiter="\t"):
        row = {k: (r.get(k) or "").strip() for k in COLS}
        if not row["session"] or not row["chapter"] or not row["bill"]:
            raise ValueError(f"{path}: a row without session, chapter or bill: {r}")
        if row["basis"] not in BASES:
            raise ValueError(f"{path}: basis must be one of {BASES}: {r}")
        key = (row["session"], row["chapter"])
        if key in out:
            raise ValueError(f"{path}: {key} is listed twice")
        out[key] = row
    return out


def apply(
    rows: dict[tuple[str, str], dict[str, str]], slug: str, chapter: str, bill: str | None, bill_source: str | None
) -> tuple[str | None, str | None, str | None]:
    """(bill, bill_source, status) for the act: the row's bill where the index reads ``bill_as_read`` ("applied"),
    else the act's own ("stale" where a row no longer matches, None where there is no row)."""
    row = rows.get((slug, chapter))
    if row is None:
        return bill, bill_source, None
    if (bill or "") != row["bill_as_read"]:
        return bill, bill_source, "stale" if bill != row["bill"] else "already"
    return row["bill"], row["read_by"], "applied"
