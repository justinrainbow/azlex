"""Compare every high-confidence amendment and repeal that is its act section's one change with what the other
readers print in that act section's opening sentence (the volume's text layer, GLM-OCR, DeepSeek-OCR-2): a row the
act's order and title do not catch can still be one misread digit ("Section 36-2904" read as 86-2904).

Report only: a TSV of the rows where a reader prints another number, most readers first, and a tally. Nothing is
queued or settled here; a row no reader could be read for (no page, no sentence found) is counted as unread.

    uv run python scripts/compare/compare_all_rows.py --out data/research/audit/all_rows.tsv
"""

from __future__ import annotations

import argparse
import collections
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review"))
from queue_order_breaks import _SKIP, key, readings, session_label, unit_pages  # noqa: E402
from review_settle import READERS, Pages, near  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, help="stop after this many rows (a trial run)")
    ap.add_argument("--pages", type=Path, action="append", help="only rows on a page of this list (node_id<TAB>page)")
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    per = collections.defaultdict(lambda: collections.defaultdict(list))
    for aid, sec, action, section, basis in con.execute(
        "SELECT act_id, act_section, action, section, IFNULL(basis, '') FROM act_sections"
        " WHERE action IN ('amend', 'repeal', 'add', 'renumber') AND section IS NOT NULL AND confidence = 'high'"
        " AND act_section GLOB '[0-9]*' AND act_section NOT GLOB '*[^0-9]*'"
    ):
        per[aid][int(sec)].append((action, section, basis))
    known = {s for (s,) in con.execute("SELECT DISTINCT section FROM section_versions")}
    only = {tuple(ln.split("\t")) for f in args.pages or () for ln in f.read_text().splitlines()[1:]}
    pages, tally, rows, done = Pages(), collections.Counter(), [], 0
    for aid in sorted(per):
        y, ch, path, node, slug = con.execute(
            "SELECT year, chapter, path, node_id, session_slug FROM acts WHERE id = ?", (aid,)
        ).fetchone()
        if not node or not path:
            continue
        for n, v in sorted(per[aid].items()):
            action, cur, basis = v[0]
            if len(v) != 1 or action not in ("amend", "repeal") or not key(cur) or any(k in basis for k in _SKIP):
                continue
            pp = unit_pages(args.root, path, n)
            if only and not any((str(node), str(p)) in only for p in pp[:2]):
                continue
            done += 1
            got = readings(pages, node, pp, n, action, y)
            if not got:
                tally["unread: no reader's sentence found"] += 1
                continue
            votes = collections.Counter(g[0] for g in got.values())
            if set(votes) == {cur}:
                tally[f"{len(got)} reader(s) print ours"] += 1
                continue
            pick, k = max(((s, c) for s, c in votes.items() if s != cur), key=lambda t: t[1])
            tally[f"{k} reader(s) print another number, {votes[cur]} ours"] += 1
            who = [r for r in READERS if got.get(r, ("",))[0] == pick]
            rows.append({
                "year": y, "chapter": session_label(ch, slug), "sec": n, "action": action, "ours": cur, "theirs": pick,
                "readers": ", ".join(who), "agree": k, "print_ours": votes[cur], "near": int(near(pick, cur)),
                "ours_known": int(cur in known), "theirs_known": int(pick in known), "node": node,
                "page": got[who[0]][1], "sentence": got[who[0]][2][:200],
            })  # fmt: skip
            if args.limit and done >= args.limit:
                break
        if args.limit and done >= args.limit:
            break
    rows.sort(key=lambda r: (-r["agree"], r["print_ours"], -r["near"], r["year"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["year"], delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(f"{done} rows compared; {len(rows)} differ -> {args.out}")
    for k, c in sorted(tally.items()):
        print(f"  {c:6d}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
