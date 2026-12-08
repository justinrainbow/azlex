"""Compare two builds of azlex.sqlite table by table, ignoring the file's own bytes.

    uv run python scripts/compare/compare_db.py dist/azlex.sqlite other.sqlite      # compare
    uv run python scripts/compare/compare_db.py dist/azlex.sqlite --json            # print one build's digest

Each table's digest is its row count and a sha256 over its rows in sorted order (each row as JSON, a compressed body as its text, other blobs as hex),
so two builds agree where their content agrees whatever order SQLite stored it in (the meta rows of when the
build ran and how long it took are left out). ``--json`` writes the digest so
a build on another machine can be compared without copying its database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import zlib

# the meta rows a build writes about itself, which differ every time: when it ran and how long each phase took
VARIES = {"built_at", "phase_seconds"}


def _blob(v: bytes) -> str:
    """A compressed body as the text it holds (zlib 1.2 and 1.3 compress the same text to different bytes), any
    other blob as hex."""
    try:
        return "z:" + zlib.decompress(v).decode()
    except (zlib.error, UnicodeDecodeError):
        return v.hex()


def digest(path: str) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    out = {}
    tables = [
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    ]
    for t in tables:
        rows = sorted(
            json.dumps([_blob(v) if isinstance(v, bytes) else v for v in r], ensure_ascii=False, default=str)
            for r in con.execute(f'SELECT * FROM "{t}"')
            if not (t == "meta" and r[0] in VARIES)
        )
        h = hashlib.sha256()
        for r in rows:
            h.update(r.encode())
            h.update(b"\n")
        cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
        out[t] = {"rows": len(rows), "sha256": h.hexdigest(), "columns": cols}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("a")
    ap.add_argument("b", nargs="?", help="a second database, or a digest written with --json")
    ap.add_argument("--json", action="store_true", help="print the digest of A")
    args = ap.parse_args()
    a = digest(args.a)
    if args.json or not args.b:
        json.dump(a, sys.stdout, indent=1)
        return 0
    b = json.load(open(args.b)) if args.b.endswith(".json") else digest(args.b)
    differ = 0
    for t in sorted(set(a) | set(b)):
        x, y = a.get(t), b.get(t)
        if x and y and (x["rows"], x["sha256"]) == (y["rows"], y["sha256"]):
            continue
        differ += 1
        if not x or not y:
            print(f"{t}: only in {'B' if not x else 'A'}")
        elif "columns" in x and "columns" in y and x["columns"] != y["columns"]:  # a digest sent without them
            print(f"{t}: columns differ")
        else:
            print(f"{t}: rows {x['rows']} vs {y['rows']}" + ("" if x["rows"] != y["rows"] else ", same count, content differs"))
    print(f"{len(set(a) | set(b))} tables, {differ} differ")
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
