"""Bill-file facts a human reviewer settled (``data/review/bill_file_facts.tsv``, in git), applied by the index to the
session files ``facts`` wrote, before they are set against the acts (``azlex_tools.index.index_bill_files``).

Each row names a bill of a session, a field and its value:

- ``outcome``, ``chapter``, ``signed`` (an ISO date): the fact, at high confidence, its source the reader and where
  they read it;
- ``sponsors``: the sponsors as the file prints them, first listed first, separated by ``; `` ("BARR; MEREDITH;
  ..."): the list replaces the machine-read one and is not parted again; the index links each name as it links any
  file's sponsor (a name two members fit is left unlinked);
- ``file``: ``<node> <session> <bill>``, a file catalogued under this bill that is another's (1988 HB2511's Senate
  file 270553 is the 1986 bill's history report). The file moves to that bill with every fact, sponsor and event read
  from it alone; a bill left with no file is dropped.

The answers behind the rows are the review server's pages (``data/review/bill-files/<item>.md``).
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

PATH = Path("data/review/bill_file_facts.tsv")
COLS = ("session", "bill", "field", "value", "read_by", "evidence")
FIELDS = ("outcome", "chapter", "signed", "sponsors", "file")


def load(path: Path = PATH) -> list[dict[str, str]]:
    """The rows, in order; lines starting "#" are comments."""
    if not path.exists():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    out = []
    for r in csv.DictReader(lines, delimiter="\t"):
        row = {k: (r.get(k) or "").strip() for k in COLS}
        if row["field"] not in FIELDS or not all(row[k] for k in ("session", "bill", "value", "read_by")):
            raise ValueError(f"{path}: a row needs session, bill, value, read_by and a field of {FIELDS}: {r}")
        if row["field"] == "file" and not re.fullmatch(r"\d+ \S+ [A-Z]+\d+", row["value"]):
            raise ValueError(f"{path}: a file row's value is '<node> <session> <bill>': {r}")
        out.append(row)
    return out


def _only(source: str | None, node: str) -> bool:
    """A fact's source names this file and no other."""
    files = re.findall(r"\bfile (\d+)", source or "")
    return bool(files) and set(files) == {node}


def _bill(sessions: dict[str, list[dict]], slug: str, bill: str) -> dict:
    """The session's entry of the bill, made where the session has none of it (a file moved to it)."""
    bills = sessions.setdefault(slug, [])
    found = next((b for b in bills if b["bill"] == bill), None)
    if found is None:
        found = {"bill": bill, "facts": {}, "sponsors": [], "events": [], "files": [], "notes": []}
        bills.append(found)
    return found


def apply(rows: list[dict[str, str]], sessions: dict[str, list[dict]]) -> dict[str, int]:
    """Apply the rows to ``sessions`` (slug -> its bills, as ``facts.load_session`` gives them), in place; counts."""
    counts = {"facts": 0, "sponsor_lists": 0, "files_moved": 0, "bills_dropped": 0, "not_found": 0}
    for r in rows:
        src = next((b for b in sessions.get(r["session"], []) if b["bill"] == r["bill"]), None)
        if src is None:  # a session file not built, or a bill it no longer has: nothing to settle
            counts["not_found"] += 1
            continue
        source = f"{r['read_by']}, {r['evidence']}" if r["evidence"] else r["read_by"]
        if r["field"] == "sponsors":
            names = [n.strip() for n in r["value"].split(";") if n.strip()]
            src["sponsors"] = [
                {"name": n, "role": "sponsor", "position": i, "confidence": "high", "source": source}
                for i, n in enumerate(names, 1)
            ]
            src["sponsors_reviewed"] = True
            counts["sponsor_lists"] += 1
            continue
        if r["field"] != "file":
            old = src["facts"].get(r["field"]) or {}
            src["facts"][r["field"]] = {
                **{k: v for k, v in old.items() if k == "printed"},
                "value": r["value"],
                "confidence": "high",
                "source": source,
            }
            counts["facts"] += 1
            continue
        node, slug, bill = r["value"].split()
        moving = [f for f in src["files"] if f["node_id"] == node]
        if not moving:
            counts["not_found"] += 1
            continue
        dst = _bill(sessions, slug, bill)
        src["files"] = [f for f in src["files"] if f["node_id"] != node]
        dst["files"] += [f for f in moving if f not in dst["files"]]
        for k, fact in list(src["facts"].items()):
            if _only(fact.get("source"), node):
                del src["facts"][k]
                dst["facts"].setdefault(k, fact)
                if (dst["facts"][k].get("value") in (None, "unknown")) and fact.get("value") not in (None, "unknown"):
                    dst["facts"][k] = fact
        moved_sponsors = [s for s in src["sponsors"] if _only(s.get("source"), node)]
        src["sponsors"] = [s for s in src["sponsors"] if s not in moved_sponsors]
        if not dst["sponsors"]:
            dst["sponsors"] = moved_sponsors
        moved_events = [e for e in src["events"] if _only(e.get("source"), node)]
        src["events"] = [e for e in src["events"] if e not in moved_events]
        dst["events"] += moved_events
        dst["notes"].append(f"file {node} was catalogued under {r['session']} {r['bill']}; it is this bill's ({r['read_by']})")
        counts["files_moved"] += 1
        if not src["files"]:
            sessions[r["session"]].remove(src)
            counts["bills_dropped"] += 1
    return counts
