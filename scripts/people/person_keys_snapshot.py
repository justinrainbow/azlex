"""Write the person keys a published index gives to data/person_keys/<version>.tsv.

Run once a release is published, on the index that was published:

    uv run python scripts/people/person_keys_snapshot.py --db dist/release/<tag>/azlex.sqlite --version <version>

Later builds read every file there (persons.published_keys, persons.index_key_aliases): a key a published index gave is
kept by the person holding its first roster entry, or redirected to the person holding most of its entries. A file
already there is never overwritten.

0.1.0.1.tsv holds the keys of the data published on 2026-12-08 (v2026.12.08), written after the fact: 0.1.0.tsv
came from the build of 2026-11-27. The name sorts after 0.1.0 and before any later version (persons._keys_order).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from azlex_tools.people import persons


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the person keys a published index gives.")
    ap.add_argument("--db", required=True, type=Path, help="the published index")
    ap.add_argument("--version", required=True, help="the file's name, without .tsv (the release's version)")
    ap.add_argument("--folder", type=Path, default=persons.PERSON_KEYS)
    args = ap.parse_args(argv)
    out = args.folder / f"{args.version}.tsv"
    if out.exists():
        print(f"{out} exists: a published snapshot is not rewritten", file=sys.stderr)
        return 1
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    n = persons.write_published_keys(con, out)
    print(f"{n} keys written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
