"""Queue high-confidence renumberings that break their own list's pattern, for a human reviewer to check against the page:
one digit misread inside a long list still parses cleanly ("13-591 as 13-3208" for 13-3209, 1977 ch. 142 sec. 96).

In a list of four or more renumberings in one act section, a pair is flagged when

- its new number is given twice in the list;
- its new number's title is not the list's (15- among 13-);
- its old number's title is not the list's, where the list's old numbers come from one title (a list gathering
  sections from several titles, 2016 ch. 80, is not flagged for it);
- its new number breaks the run of its neighbours and differs by one or two digits from a number between them
  (13-4027 between 13-4021 and 13-4023; a list that jumps between articles is not flagged).

Rows read by a human reviewer already, or queued, are left out.

    uv run python scripts/review/queue_list_misreads.py            # report only
    uv run python scripts/review/queue_list_misreads.py --write    # append the rows to the queue
"""

from __future__ import annotations

import argparse
import collections
import re
import sqlite3
from pathlib import Path
from typing import cast

QUEUE, DONE = Path("data/review/low-confidence.md"), Path("data/review/reviewed.md")


def key(s: str | None):
    m = re.fullmatch(r"(\d+[A-Z]?)-(\d+)(?:\.(\d+))?", s or "")
    return (m.group(1), int(m.group(2)), int(m.group(3) or 0)) if m else None


def digits_off(a: str, b: str) -> int:
    return sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))


def flags(rows: list[tuple[str, str, str]]) -> list[tuple[str, str, list[str]]]:
    olds, news = [key(o) for o, _, _ in rows], [key(n) for _, n, _ in rows]
    if len(rows) < 4 or None in olds or None in news:
        return []
    olds, news = cast("list[tuple[str, int, int]]", olds), cast("list[tuple[str, int, int]]", news)
    old_titles = collections.Counter(k[0] for k in olds)
    to, tn = old_titles.most_common(1)[0][0], collections.Counter(k[0] for k in news).most_common(1)[0][0]
    one_old_title = old_titles[to] >= len(rows) - 2  # at most two odd ones out
    seen = collections.Counter(news)
    pairs = sorted(zip(olds, news, rows))
    out = []
    for i, (o, n, r) in enumerate(pairs):
        if r[2].startswith("reviewed"):
            continue
        why = []
        if seen[n] > 1:
            why.append("its new number is given twice in the list")
        if n[0] != tn:
            why.append(f"its new number's title is not the list's ({tn}-)")
        if o[0] != to and one_old_title:
            why.append(f"its old number's title is not the list's ({to}-)")
        if 0 < i < len(pairs) - 1:
            lo, hi = pairs[i - 1][1], pairs[i + 1][1]
            if lo <= hi and not lo <= n <= hi and lo[0] == hi[0] == tn and lo[1] < hi[1]:
                between = [f"{lo[0]}-{x}" for x in range(lo[1] + 1, hi[1])] or [f"{lo[0]}-{lo[1]}"]
                if min(digits_off(r[1], b) for b in between) <= 2:
                    why.append(f"its new number breaks the run ({pairs[i - 1][2][1]} … {pairs[i + 1][2][1]})")
        if why:
            out.append((r[0], r[1], why))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    text = QUEUE.read_text() + DONE.read_text()
    have = set(re.findall(r"(?m)^\| \d+ \| (\d{4}) \| (\S+)[^|]* \| (\d+) \| renumber \| (\S+) \|", text))
    groups = collections.defaultdict(list)
    for aid, sec, old, new, basis in con.execute(
        "SELECT act_id, act_section, section, new_number, IFNULL(basis, '') FROM act_sections"
        " WHERE action = 'renumber' AND new_number IS NOT NULL AND confidence = 'high'"
    ):
        groups[(aid, sec)].append((old, new, basis))
    rows = []
    for (aid, sec), rs in groups.items():
        found = flags(rs)
        if not found:
            continue
        y, ch, path, node, slug = con.execute(
            "SELECT year, chapter, path, node_id, session_slug FROM acts WHERE id = ?", (aid,)
        ).fetchone()
        f = Path("ars") / path / f"section-{sec}.md"
        m = re.search(r"^pages: \[(\d+)", f.read_text()[:3000], re.M) if node and f.exists() else None
        if not m:
            continue
        label = ch
        if s := re.search(r"(\d+)(?:st|nd|rd|th)-special", slug):
            k = int(s.group(1))
            label += f" ({k}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(k if k < 20 else k % 10, 'th') } S.S.)"
        for o, n, why in found:
            if (str(y), ch, sec, o) not in have:
                rows.append((y, label, int(sec), o, n, why, m.group(1), node))
    nxt = 1 + max(int(x) for x in re.findall(r"(?m)^\| (\d+) \|", text))
    out = []
    for y, label, sec, o, n, why, page, node in sorted(rows):
        out.append(
            f"| {nxt} | {y} | {label} | {sec} | renumber | {o} | high-confidence reading inside a renumbering list,"
            f" read as {o} as {n}; {'; '.join(why)} |  | [p. {page}](https://azmemory.azlibrary.gov/nodes/view/{node}) | |"
        )
        nxt += 1
    print(f"{len(out)} rows" + (f", {out[0].split(' | ')[0][2:]} to {nxt - 1}" if out else ""))
    for line in out[:400]:
        print(line[:200])
    if args.write and out:
        with QUEUE.open("a") as fh:
            fh.write("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
