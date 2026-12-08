"""Settle the renumbering pairs on pages a human reviewer saved from the review page (``scripts/review/review_server.py``,
``data/review/pages/<node>/pNNNN.md``): every "A as B" pair the reading prints is checked against the index's
renumbering of that act section, and each one that differs becomes a settled row credited to a human reviewer.

What counts as a human reviewer's reading follows the page's ``checked`` field: ``page`` (every number on the page) settles
every pair; ``listed`` the pairs the page listed for a look, the pairs a human reviewer changed, and the queued rows'; ``rows``
only the pairs of the queued rows the page covers, the rest left for the next reading. The text
is split at its "Sec. N." headings; the text before the first heading belongs to the section before it.

A pair the index read with another number is replaced (the row is a human reviewer's, so a high-confidence reading gives way);
a pair the index lacks is added (action ``missing``); a queued row the page shows to be right is settled as read. A
page is marked ``settled:`` once done. Other changes on the page (repeals, additions) are left to Claude, as for a
pasted page.

Item-vetoed text is wrapped in ``~~double tildes~~`` (a single ``~`` marks an ordinary strike-out): an act section
whose "Sec. N." heading lies inside such a span made no change, so its queued rows are settled as no change and its
changes in the index are removed, credited to a human reviewer's page.

    uv run python scripts/review/review_pages.py            # report only
    uv run python scripts/review/review_pages.py --write    # add and move the rows, mark the pages
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import review_server as rs  # noqa: E402

from azlex_tools.session_laws import reviewed  # noqa: E402

QUEUE, DONE, DB = Path("data/review/low-confidence.md"), Path("data/review/reviewed.md"), Path("dist/azlex.sqlite")
_PAIR = re.compile(r"(\d{1,2}-\d{3,5}(?:\.\d+)?) as (\d{1,2}-\d{3,5}(?:\.\d+)?)")


def front(f: Path) -> dict:
    head = f.read_text().split("---\n", 2)[1]
    return dict(re.findall(r"(?m)^(\w+): (.*)$", head))


def parts(text: str) -> list[tuple[str | None, str]]:
    heads = list(re.finditer(r"\bSec\. (\d+)\.", text))
    sec = str(int(heads[0].group(1)) - 1) if heads else None
    out, last = [], 0
    for m in heads:
        out.append((sec, text[last : m.start()]))
        sec, last = m.group(1), m.end()
    return out + [(sec, text[last:])]


def vetoed_sections(raw: str) -> set[str]:
    """The act sections whose "Sec. N." heading lies inside a ``~~ ... ~~`` span of a saved page: item-vetoed text."""
    return {
        m.group(1)
        for span in re.finditer(r"~~(.+?)~~", raw, re.S)
        for m in re.finditer(r"\b(?:Sec\.|Section)\s*(\d+)\.", span.group(1))
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--only", nargs="*", help="pages to settle, as node/page (20907/511); default all")
    ap.add_argument("--hold", nargs="*", default=[], help="old numbers to leave for a human reviewer (a doubtful saved pair)")
    args = ap.parse_args(argv)
    con = sqlite3.connect(DB)
    q = rs.queue()
    queued = {}
    for rows in q.values():
        for r in rows:
            queued[(r["year"], re.sub(r"\s*\(.*\)$", "", r["chapter"]), r["act_section"], r["as_read"])] = r
    nxt = 1 + max(int(x) for f in (QUEUE, DONE) for x in re.findall(r"(?m)^\| (\d+) \|", f.read_text()))
    new_rows, moves, done = [], [], []
    for f in sorted(rs.PAGES.glob("*/p*.md")):
        meta = front(f)
        if "settled" in meta:
            continue
        node, page = meta["node_id"].strip('"'), int(meta["page"])
        if args.only and f"{node}/{page}" not in args.only:
            continue
        mine = q.get((node, page), [])
        # the act from the page's rows, queued or (on a page read again) already settled
        listed = set(re.findall(r"(?<![D\d])\d+", meta.get("rows", "")))  # not a session-date row's D1
        known = mine + [dict(zip(rs.COLS, [c.strip() for c in line.strip()[1:-1].split("|")]))
                        for line in DONE.read_text().splitlines() if (m := rs._ROW.match(line)) and m.group(1) in listed]  # fmt: skip
        acts = {(r["year"], re.sub(r"\s*\(.*\)$", "", r["chapter"]), r["chapter"]) for r in known}
        if len(acts) != 1:
            print(f"{f}: {len(acts)} acts among its rows; left for Claude")
            continue
        year, ch, label = acts.pop()
        session = m.group(1) or "regular" if (m := re.search(r"\((?:(\d+)\w\w S\.S\.|(regular))\)", label)) else None
        aid = None
        for r in known:  # a row's own reading tells the year's acts of that chapter apart (1987 ch. 2 regular or special)
            aid = aid or reviewed._act(con, {"year": int(year), "chapter": ch, "act_section": r["act_section"] or None,
                                             "action": r["action"], "as_read": r["as_read"] or None,
                                             **({"session": session} if session else {})}, [])  # fmt: skip
        aid = aid or reviewed._act(con, {"year": int(year), "chapter": ch, "act_section": None, "action": "renumber",
                                         "as_read": None, **({"session": session} if session else {})}, [])  # fmt: skip
        if aid is None:
            print(f"{f}: act not found; left for Claude")
            continue
        whole = meta.get("checked") == "page"
        # the rows the page was saved for (queued or settled already), and any pair a human reviewer changed: always theirs
        start, _ = rs.reading(node, page, own=False)
        edited = set(rs._PAIR.findall(re.sub(r"\s+", " ", f.read_text().split("---\n", 2)[-1]))) - set(
            rs._PAIR.findall(re.sub(r"\s+", " ", start))
        )
        asked = {r["as_read"] for r in known} | {o for o, _ in edited}
        if meta.get("checked") == "listed":
            # the pairs the page listed for a look (computed from the machine's text, as a human reviewer saw them), and any pair
            # a human reviewer changed in the text
            flagged, _ = rs.doubtful_pairs(node, page, start, known)
            asked |= {o for o, *_ in flagged}
        raw = f.read_text().split("---\n", 2)[-1]
        text = re.sub(r"\s+", " ", raw.replace("~~", ""))
        url = f"[p. {page}](https://azmemory.azlibrary.gov/nodes/view/{node})"
        n_diff = 0
        # an act section whose "Sec. N." heading a human reviewer wrapped in ~~ ~~ is item-vetoed: its changes never became law
        vetoed = vetoed_sections(raw)
        for sec in sorted(vetoed, key=int):
            by = f"item vetoed (a human reviewer's saved p. {page} marks sec. {sec} vetoed)"
            for k in [k for k in queued if k[:3] == (year, ch, sec)]:
                moves.append(f"{queued.pop(k)['n']}={by}::none")
            for action, section, conf in con.execute(
                "SELECT action, IFNULL(section, ''), confidence FROM act_sections WHERE act_id = ? AND act_section = ?"
                " AND action != 'mention'",
                (aid, sec),
            ).fetchall():
                kind = "high-confidence reading" if conf == "high" else "reading"
                why = f"{kind} of an act section a human reviewer's saved page marks item-vetoed"
                new_rows.append(f"| {nxt} | {year} | {label} | {sec} | {action} | {section} | {why} |  | {url} | |")
                moves.append(f"{nxt}={by}::none")
                nxt += 1
            adds = [
                r["n"]
                for r in reviewed.load()
                if (str(r["year"]), r["chapter"], r["act_section"]) == (year, ch, sec) and r.get("changes")
            ]
            if adds:
                print(f"{f}: sec. {sec} is marked vetoed, but settled rows {adds} add changes to it; left for Claude")
        for sec, part in parts(text):
            pairs = _PAIR.findall(part)
            if not pairs or sec is None or sec in vetoed:
                continue
            olds = {o for o, _ in pairs}
            idx: dict[str, set] = {}
            byn: dict[str, set] = {}
            for o, n in con.execute(
                "SELECT section, new_number FROM act_sections WHERE act_id = ? AND action = 'renumber' AND act_section = ?",
                (aid, sec),
            ):
                idx.setdefault(o, set()).add(n)
                byn.setdefault(n, set()).add(o)
            for o, n in pairs:
                if o in args.hold:
                    continue
                held = sorted(x for x in byn.get(n, ()) if x not in olds)
                as_read = o if o in idx else (held[0] if held else "")
                if not whole and as_read not in asked and o not in asked:
                    continue
                k = (year, ch, sec, as_read or o)
                if n in idx.get(o, set()):
                    if k in queued:  # the flag was a neighbour's; the page shows this pair right
                        moves.append(f"{queued.pop(k)['n']}=::renumber {o} > {n}")
                    continue
                n_diff += 1
                if as_read and k in queued:
                    moves.append(f"{queued.pop(k)['n']}=::renumber {o} > {n}")
                    continue
                why = (
                    f"high-confidence reading inside a renumbering list, read as {as_read} as"
                    f" {', '.join(sorted(idx.get(as_read) or byn.get(n, ())))}; a human reviewer's page prints {o} as {n}"
                    if as_read
                    else f"the pair {o} as {n} a human reviewer's page prints is not in the index"
                )
                action = "renumber" if as_read else "missing"
                new_rows.append(f"| {nxt} | {year} | {label} | {sec} | {action} | {as_read} | {why} |  | {url} | |")
                moves.append(f"{nxt}=::renumber {o} > {n}")
                nxt += 1
        print(f"{f}: checked {meta.get('checked', '?')}, {n_diff} pairs differ from the index")
        if not args.hold:  # a page with pairs held is settled again once they are answered
            done.append(f)
    print(f"{len(new_rows)} new rows, {len(moves)} rows to settle")
    for line in new_rows + moves:
        print("  ", line[:160])
    if args.write:
        if new_rows:
            with QUEUE.open("a") as fh:
                fh.write("\n".join(new_rows) + "\n")
        if moves:
            subprocess.run([sys.executable, "scripts/review/review_move.py", *moves], check=True)
        stamp = dt.date.today().isoformat()
        for f in done:
            t = f.read_text()
            f.write_text(t.replace("\n---\n", f"\nsettled: {stamp} (pairs; scripts/review/review_pages.py)\n---\n", 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
