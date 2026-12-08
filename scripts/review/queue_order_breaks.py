"""Queue high-confidence amendments and repeals that break their act's own order, for a human reviewer to check against the
page: an act takes up the sections it changes in the order of their numbers, so one that falls outside its
neighbours' numbers is likely one misread digit that still parses cleanly ("Section 18-911" for 13-911 between
13-908 and 13-1002, 1978 ch. 201 sec. 121).

A row is flagged when

- its act section changes one section only;
- its number is not between those of its neighbours in the act's order;
- two of the other readers (the volume's text layer, GLM-OCR, DeepSeek-OCR-2) print, in that act section's opening
  sentence, the same other number, which is between the neighbours and within two digits of the one we read; or one
  reader does, and the number we read is one no compilation and no other act knows, or is of a title of its own
  between two sections of one title.

A second check uses the act's title: a section the title cites and no act section changes, beside a change the title
does not cite and within two digits of it ("amending section 36-135" over a body read as 86-185, 1962 ch. 98), is one
section read two ways. The row is flagged when another reader prints the title's number in the act section's opening
sentence, or when no reader settles it and only the title's number is one the compilations know.

"Neighbours" are the nearest act sections on the longest rising run of the act's numbers, so two misreadings in a row
do not hide each other. ``--pages`` lists the pages of the suspect numbers (unknown, or of another title) that no
vision model has read yet, for a GPU-worker batch.

Rows read by a human reviewer already, queued, or read by the vision models in the build are left out. A high-confidence row
is replaced on a human reviewer's reading only, so these are queued and never settled here.

    uv run python scripts/review/queue_order_breaks.py            # report only
    uv run python scripts/review/queue_order_breaks.py --write    # append the rows to the queue
"""

from __future__ import annotations

import argparse
import collections
import re
import sqlite3
import sys
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
from queue_list_misreads import DONE, QUEUE  # noqa: E402
from review_settle import READERS, Pages, changes_of, near, passage  # noqa: E402

_SKIP = ("review row", "read by ", "Council")


def key(s: str | None) -> tuple[int, str, int, int] | None:
    """A section number as the statutes order it: title 3 before title 13, 36A after 36, 41-1304.01 after 41-1304."""
    m = re.fullmatch(r"(\d+)([A-Z]?)-(\d+)(?:\.(\d+))?", s or "")
    return (int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4) or 0)) if m else None


def breaks(seq: list[tuple[int, str]]) -> list[tuple[int, str, tuple[int, str] | None, tuple[int, str] | None]]:
    """(act section, number, the in-order (act section, number) before it, the one after it) of each number outside
    the act's order: the numbers not on the longest rising run of the act's numbers, each with its nearest neighbours
    on that run. A number given twice in a row has only one of the two on the run, so its twin is returned as well
    (either may be the misread one). Of two runs as long, the one ending later is the act's: a pair of misread titles
    (18-3619, 18-3620 among title 13) rises too, and the act returns from it."""
    ks = [key(s) for _, s in seq]
    best, prev = [1] * len(seq), [-1] * len(seq)
    for i in range(len(seq)):
        for j in range(i):
            if (kj := ks[j]) and (ki := ks[i]) and kj < ki and best[j] + 1 > best[i]:
                best[i], prev[i] = best[j] + 1, j
    on, i = set(), max(range(len(seq)), key=lambda i: (best[i], i), default=-1)  # of two runs, the later-ending
    while i >= 0:
        on.add(i)
        i = prev[i]
    if len(on) < 3:
        return []
    out = []
    for i, (n, s) in enumerate(seq):
        twin = any(0 <= j < len(seq) and j not in on and ks[j] == ks[i] for j in (i - 1, i + 1))
        if ks[i] is None or (i in on and not twin):
            continue
        before = next((seq[j] for j in range(i - 1, -1, -1) if j in on), None)
        after = next((seq[j] for j in range(i + 1, len(seq)) if j in on), None)
        out.append((n, s, before, after))
    return out


def unit_pages(root: Path, path: str, sec: int) -> list[int]:
    f = root / path / f"section-{sec}.md"
    m = re.search(r"^pages: \[([\d, ]+)\]", f.read_text()[:3000], re.M) if f.exists() else None
    pp = [int(x) for x in m.group(1).split(",")] if m else []
    return list(range(pp[0], pp[-1] + 1)) if pp else []


def readings(pages: Pages, node: str, pp: list[int], sec: int, action: str, year: int) -> dict[str, tuple[str, int, str]]:
    """Per reader, the one number its opening sentence of the act section gives: reader -> (number, page, sentence)."""
    out = {}
    for r in READERS:
        for p in pp[:2]:  # the opening sentence is on the unit's first page (or the next, when a heading ends one)
            s = passage(pages.text(r, node, p), str(sec))
            if not s:
                continue
            got = [c for c in changes_of(s, str(sec), year) if c[0] == action and key(c[1])]
            if len(got) == 1:
                out[r] = (got[0][1], p, s)
            break
    return out


def title_pairs(cited: list[str], title: set[str], body: list[tuple[int, str, str]]) -> list[tuple[int, str, str, str]]:
    """(act section, action, number as read, the title's number) of each change the act's title prints otherwise:
    ``cited`` are the sections only the title names, ``title`` every section it names, ``body`` the act's changes
    (act section, action, number). A pair is kept only when each of the two has no other partner: a title citing
    13-813, 13-815 and 13-817 over one misread 18-818 does not say which."""
    pairs = [(n, a, b, t) for t in cited for n, a, b in body if b not in title and b != t and near(b, t)]
    out = []
    for n, a, b, t in pairs:
        kb, kt = key(b), key(t)
        if not kb or not kt or sum(x[3] == t for x in pairs) > 1 or sum((x[0], x[2]) == (n, b) for x in pairs) > 1:
            continue
        if kb[:3] == kt[:3] and (kb[3] == 0) != (kt[3] == 0):
            continue  # 3-372 and 3-372.03 are two sections: the title cites one and the body adds the other
        out.append((n, a, b, t))
    return out


def session_label(ch: str, slug: str) -> str:
    """The chapter as the queue prints it: "8 (3rd S.S.)" for a special session's."""
    if s := re.search(r"(\d+)(?:st|nd|rd|th)-special", slug):
        k = int(s.group(1))
        return f"{ch} ({k}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(k if k < 20 else k % 10, 'th') } S.S.)"
    return ch


def title_rows(con, root: Path, pages: Pages, have: set, known: set, named, taken: set, unread: set, tally) -> list[tuple]:
    """Queue rows for the changes an act's title prints otherwise (``title_pairs``), in the form ``main`` writes."""
    from azlex_tools.session_laws import acts as parser

    cited = collections.defaultdict(list)
    for aid, s in con.execute(
        "SELECT act_id, section FROM act_sections WHERE action = 'mention' AND basis LIKE '%title only%' AND section IS NOT NULL"
    ):
        cited[aid].append(s)
    rows = []
    for aid, ts in cited.items():
        y, ch, path, node, slug, title = con.execute(
            "SELECT year, chapter, path, node_id, session_slug, IFNULL(title_text, '') FROM acts WHERE id = ?", (aid,)
        ).fetchone()
        if not node or not path:
            continue
        body = collections.defaultdict(list)
        for sec, action, section, conf, basis in con.execute(
            "SELECT act_section, action, section, confidence, IFNULL(basis, '') FROM act_sections WHERE act_id = ?"
            " AND action IN ('amend', 'repeal', 'add', 'renumber') AND section IS NOT NULL"
            " AND act_section GLOB '[0-9]*' AND act_section NOT GLOB '*[^0-9]*'",
            (aid,),
        ):
            body[int(sec)].append((action, section, conf, basis))
        single = [
            (n, v[0][0], v[0][1])
            for n, v in sorted(body.items())
            if len(v) == 1
            and v[0][0] in ("amend", "repeal", "add")
            and v[0][2] == "high"
            and not any(k in v[0][3] for k in _SKIP)
        ]
        label = session_label(ch, slug)
        for n, action, cur, t in title_pairs(ts, set(parser.sections_in(parser.repair_citation(title))), single):
            if (str(y), ch, str(n), cur) in have or (y, label, n) in taken:
                continue
            pp = unit_pages(root, path, n)
            got = readings(pages, node, pp, n, action, y)
            votes = collections.Counter(v[0] for v in got.values())
            who = [r for r in READERS if got.get(r, ("",))[0] == t]
            if votes[cur] >= 2 or (votes[cur] and not who):
                tally["the title's number is the misread one (the readers print ours)"] += 1
                continue
            suspect = cur not in known and named[cur] == 1 and t in known
            if not who and not suspect:
                tally["the title prints another number and no reader settles it"] += 1
                unread.update((node, p) for p in pp[:2] for r in READERS[1:] if pages.text(r, node, p) is None)
                continue
            if len(who) < 3:
                unread.update((node, p) for p in pp[:2] for r in READERS[1:] if pages.text(r, node, p) is None)
            says = f"{' and '.join(who)} print{'' if len(who) > 1 else 's'} {t}" if who else "no other reader has its sentence"
            why = (
                f"high-confidence reading the act's title prints otherwise, read as {cur}; the title cites {t},"
                f" which no section of the act changes; {says}"
            )
            page, sentence = (got[who[0]][1], got[who[0]][2]) if who else ((pp or [0])[0], "")
            hint = (f"{', '.join(who)}: Sec. {n}. {sentence[:160]}" if who else f"title: {t}").replace("|", "/")
            rows.append((y, label, n, action, cur, why, hint, page, node))
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--pages", type=Path, help="write the unread pages of unsettled breaks here (TSV)")
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    text = QUEUE.read_text() + DONE.read_text()
    have = set(re.findall(r"(?m)^\| \d+ \| (\d{4}) \| (\S+)[^|]* \| (\d+) \| \w+ \| (\S+) \|", text))
    per = collections.defaultdict(lambda: collections.defaultdict(list))
    for aid, sec, action, section, basis in con.execute(
        "SELECT act_id, act_section, action, section, IFNULL(basis, '') FROM act_sections"
        " WHERE action IN ('amend', 'repeal', 'add', 'renumber') AND section IS NOT NULL AND confidence = 'high'"
        " AND act_section GLOB '[0-9]*' AND act_section NOT GLOB '*[^0-9]*'"
    ):
        per[aid][int(sec)].append((action, section, basis))
    known = {s for (s,) in con.execute("SELECT DISTINCT section FROM section_versions")}
    named = collections.Counter(
        s for (s,) in con.execute("SELECT section FROM act_sections WHERE section IS NOT NULL AND confidence = 'high'")
    )
    pages = Pages()
    rows, unread, tally = [], set(), collections.Counter()
    for aid, secs in per.items():
        seq = [(n, v[0][1]) for n, v in sorted(secs.items()) if len(v) == 1 and v[0][0] in ("amend", "repeal")]
        found = breaks(seq)
        if not found:
            continue
        y, ch, path, node, slug = con.execute(
            "SELECT year, chapter, path, node_id, session_slug FROM acts WHERE id = ?", (aid,)
        ).fetchone()
        if not node or not path:
            continue
        label = session_label(ch, slug)
        for n, cur, before, after in found:
            action, _, basis = secs[n][0]
            if any(k in basis for k in _SKIP) or (str(y), ch, str(n), cur) in have:
                continue
            pp = unit_pages(args.root, path, n)
            got = readings(pages, node, pp, n, action, y)
            votes = collections.Counter(v[0] for v in got.values())
            pick, k = votes.most_common(1)[0] if votes else (None, 0)
            if k >= 2 and pick == cur:
                tally["the readers print the number we read (the act's own order)"] += 1
                continue
            fit = [
                v
                for v in votes
                if v != cur
                and near(v, cur)
                and (not before or cast(tuple, key(before[1])) <= cast(tuple, key(v)))
                and (not after or cast(tuple, key(v)) <= cast(tuple, key(after[1])))
            ]
            suspect = cur not in known and named[cur] == 1
            # numbers off and on the act's run are read ones (``breaks``): their keys are not None
            if (
                before
                and after
                and cast(tuple, key(before[1]))[:2] == cast(tuple, key(after[1]))[:2] != cast(tuple, key(cur))[:2]
            ):
                suspect = True  # a title of its own between two sections of one title
            if k >= 2 and pick in fit:
                one = ""
            elif suspect and len(fit) == 1:
                pick, one = fit[0], "only "
            else:
                if suspect:
                    tally["a number no other act or compilation knows, or of another title, and no reading that fits"] += 1
                    unread.update((node, p) for p in pp[:2] for r in READERS[1:] if pages.text(r, node, p) is None)
                else:
                    tally["no reading that fits (most are the act's own order)"] += 1
                continue
            who = [r for r in READERS if got.get(r, ("",))[0] == pick]
            if len(who) < 3:  # a queued row is better for every reader's word: list its pages for a reading too
                unread.update((node, p) for p in pp[:2] for r in READERS[1:] if pages.text(r, node, p) is None)
            page, sentence = got[who[0]][1], got[who[0]][2]
            near_by = " and ".join(f"{b[1]} (sec. {b[0]})" for b in (before, after) if b)
            why = (
                f"high-confidence reading out of the act's order, read as {cur} {'between' if before and after else 'beside'}"
                f" {near_by}; {one}{' and '.join(who)} print{'' if len(who) > 1 else 's'} {pick}"
            )
            hint = f"{', '.join(who)}: Sec. {n}. {sentence[:160]}".replace("|", "/")
            rows.append((y, label, n, action, cur, why, hint, page, node))
    rows += title_rows(con, args.root, pages, have, known, named, {(r[0], r[1], r[2]) for r in rows}, unread, tally)
    nxt = 1 + max(int(x) for x in re.findall(r"(?m)^\| (\d+) \|", text))
    out = []
    for y, label, n, action, cur, why, hint, page, node in sorted(rows):
        out.append(
            f"| {nxt} | {y} | {label} | {n} | {action} | {cur} | {why} | {hint} |"
            f" [p. {page}](https://azmemory.azlibrary.gov/nodes/view/{node}) | |"
        )
        nxt += 1
    print(f"{len(out)} rows; " + "; ".join(f"{v} more: {k}" for k, v in tally.items()))
    for line in out:
        print(line[:330])
    if args.pages:  # the pages of unsettled breaks no vision model has read: a list for a GPU-worker batch
        args.pages.write_text("node_id\tpage\n" + "".join(f"{a}\t{b}\n" for a, b in sorted(unread)))
        print(f"{len(unread)} pages without a vision reading written to {args.pages}")
    if args.write and out:
        with QUEUE.open("a") as fh:
            fh.write("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
