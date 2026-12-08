"""Verify a build (ADR 0016): the register's facts and the consistency rules, their summary merged into MANIFEST.json.

    uv run python scripts/verify/verify_build.py --db dist/azlex.sqlite --manifest dist/MANIFEST.json

Writes ``verify_facts.json`` and ``verify_invariants.json`` beside the database and adds ``"verification"`` to the
manifest (its other keys, the artifact's sha256 among them, are left as they are). Exits 1 when a register fact fails
or cannot be resolved; the consistency rules report only (holding them to their thresholds is a release criterion,
docs/release-checklist.md).
"""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_facts  # noqa: E402
import invariants  # noqa: E402
import register  # noqa: E402


def verify(db: Path, facts: Path = register.FACTS) -> tuple[dict, dict, list[dict]]:
    con = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    try:
        facts_result = check_facts.check(con, register.read(facts))
    finally:
        con.close()
    con = invariants.connect(db)
    try:
        rules = invariants.run(con)
    finally:
        con.close()
    known = register.read(register.KNOWN_ERRORS, register.KNOWN_ERROR_COLUMNS)
    block = {
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "facts": check_facts.summary(facts_result, facts),
        "invariants": invariants.summary(rules),
        "known_errors_open": sum(1 for r in known if not r.get("fixed_on")),
    }
    return block, facts_result, rules


def merge(manifest: Path, block: dict) -> None:
    m = json.loads(manifest.read_text())
    m["verification"] = block
    manifest.write_text(json.dumps(m, indent=1))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=register.ROOT / "dist" / "azlex.sqlite")
    ap.add_argument("--manifest", type=Path, help="the MANIFEST.json to add the summary to (default: beside the database)")
    ap.add_argument("--facts", type=Path, default=register.FACTS)
    ap.add_argument("--out", type=Path, help="the folder for the two reports (default: the database's)")
    a = ap.parse_args(argv)
    block, facts_result, rules = verify(a.db, a.facts)
    out = a.out or a.db.parent
    (out / "verify_facts.json").write_text(
        json.dumps({"db": str(a.db), **block["facts"], "by_table": facts_result["by_table"],
                    "failures": facts_result["failures"]}, indent=1) + "\n")  # fmt: skip
    (out / "verify_invariants.json").write_text(
        json.dumps({"db": str(a.db), **block["invariants"], "rules": rules}, indent=1, default=str) + "\n"
    )
    merge(a.manifest or a.db.parent / "MANIFEST.json", block)
    f, inv = block["facts"], block["invariants"]
    for x in facts_result["failures"]:
        print(f"  {x['kind']:10} {x['id']}: {x['detail']}")
    print(f"verification: facts {f['rows']} rows, {f['pass']} pass, {f['fail']} fail, {f['unresolved']} unresolved,"
          f" {f['invalid']} invalid; invariants {inv['rules']} rules, {len(inv['over_threshold'])} over threshold"
          + (f" ({', '.join(inv['over_threshold'])})" if inv["over_threshold"] else ""))  # fmt: skip
    return 0 if f["fail"] == f["unresolved"] == f["invalid"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
