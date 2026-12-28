"""The seed-1211 audit's replacement rule for a human item withdrawn before its blind read (protocol amendment 2): the
next undrawn item of the same stratum, in a seeded order that continues the human subsample's own stream.

The human subsample was drawn by ``mark_human`` (scripts/verify/draw_histories_audit.py): one stream,
``random.Random("1211-H")``, sampling a few items from each part A cell and each part B decade in turn. A sample of k+1
is not a sample of k with one more (``random.sample`` changes method with k), and drawing more from the stream would
move every later stratum's draw. So a stratum's replacement order is the stream as it stood right after that stratum's
own draw, copied, ordering the stratum's undrawn items: ``copy.sample(undrawn, len(undrawn))``, undrawn in draw order.
The first of them that is not already withdrawn or in use replaces a withdrawn item. Nothing recorded on any item is
read: the rule needs the draw's rows (item, stratum, human mark) only.

    uv run python scripts/verify/audit_replace.py <draw>/draw_a.tsv <draw>/draw_b.tsv ITEM [ITEM ...]

The draw files are the whole draw kept beside the packet (``draw/``); part B's is also committed.
"""

from __future__ import annotations

import csv
import random
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

SEED = "1211-H"
HUMAN_A = 5  # as draw_histories_audit.HUMAN_A
HUMAN_B = 2  # as draw_histories_audit.HUMAN_B


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def replay(rows_a: Sequence[dict], rows_b: Sequence[dict]) -> dict[str, tuple[list[str], list[str]]]:
    """Each stratum's (drawn, replacement order), by item id, replaying mark_human's stream in its own order."""
    rng = random.Random(SEED)
    out: dict[str, tuple[list[str], list[str]]] = {}
    for rows, k in ((rows_a, HUMAN_A), (rows_b, HUMAN_B)):
        by: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by[r["stratum"]].append(r)
        for stratum in sorted(by):
            drawn = rng.sample(by[stratum], min(k, len(by[stratum])))
            cont = random.Random()
            cont.setstate(rng.getstate())
            ids = {r["item"] for r in drawn}
            undrawn = [r for r in by[stratum] if r["item"] not in ids]
            order = cont.sample(undrawn, len(undrawn))
            out[stratum] = ([r["item"] for r in drawn], [r["item"] for r in order])
    return out


def check(rows_a: Sequence[dict], rows_b: Sequence[dict]) -> None:
    """The replay must give exactly the human marks the draw recorded."""
    drawn = {i for d, _ in replay(rows_a, rows_b).values() for i in d}
    marked = {r["item"] for r in (*rows_a, *rows_b) if r.get("human") == "yes"}
    if drawn != marked:
        raise ValueError(f"the replay does not give the recorded human marks: {sorted(drawn ^ marked)}")


def replacements(rows_a: Sequence[dict], rows_b: Sequence[dict], withdrawn: Sequence[str]) -> dict[str, str]:
    """Each withdrawn item's replacement: the first of its stratum's replacement order not withdrawn and not already
    taken by an earlier withdrawal, withdrawals taken in the order given."""
    check(rows_a, rows_b)
    strata = replay(rows_a, rows_b)
    where = {i: s for s, (d, _) in strata.items() for i in d}
    taken: set[str] = set(withdrawn)
    out: dict[str, str] = {}
    for item in withdrawn:
        if item not in where:
            raise ValueError(f"{item} is not a human item of the draw")
        nxt = next(i for i in strata[where[item]][1] if i not in taken)
        taken.add(nxt)
        out[item] = nxt
    return out


if __name__ == "__main__":
    a, b, *items = sys.argv[1:]
    for k, v in replacements(read(Path(a)), read(Path(b)), items).items():
        print(k, "->", v)
