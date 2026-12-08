"""The regression gate (ADR 0016): check every row of the verified-facts register against a built index.

    uv run python scripts/verify/check_facts.py                       # dist/azlex.sqlite, report beside it
    uv run python scripts/verify/check_facts.py --db other.sqlite --report /tmp/facts.json

Each register row's key must name exactly one row of its table (none, or more than one, is ``unresolved``, a failure
of its own kind: the fact can no longer be found, or the key no longer tells rows apart), and that row's field must
hold the expected value (else ``fail``). A row whose own shape is wrong (no source, a row id in its key) is
``invalid``. Prints the counts and every failure; writes a JSON report; exits 1 on any fail, unresolved or invalid
row, 0 when every row passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import register  # noqa: E402


def check(con: sqlite3.Connection, rows: list[dict[str, str]]) -> dict:
    """{counts: {pass, fail, unresolved, invalid}, failures: [...], by_table: {table: counts}}."""
    counts = {"pass": 0, "fail": 0, "unresolved": 0, "invalid": 0}
    by_table: dict[str, dict[str, int]] = {}
    failures = []
    tables = {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    seen: set[str] = set()
    for r in rows:
        problems = register.validate(r)
        if r.get("id") in seen:
            problems.append("id listed twice")
        seen.add(r.get("id", ""))
        table = r.get("table", "")
        if not problems and table not in tables and table not in register.JOINED:
            problems.append(f"no table {table!r} in the index")
        got, found = None, None
        kind, detail = "invalid", "; ".join(problems)
        if not problems:
            try:
                found = register.resolve(con, table, json.loads(r["key"]), r["field"])
            except (sqlite3.OperationalError, ValueError) as e:
                detail = str(e)
            if found is None:
                pass
            elif len(found) != 1:
                kind, detail = "unresolved", f"the key names {len(found)} rows"
            elif r["field"] == register.ROW:
                kind, detail = "pass", ""
            else:
                got = register.norm(found[0][0])
                kind = "pass" if got == register.norm(r["expected"]) else "fail"
                detail = "" if kind == "pass" else f"expected {r['expected']!r}, the index has {got!r}"
        counts[kind] += 1
        t = by_table.setdefault(table or "?", {"pass": 0, "fail": 0, "unresolved": 0, "invalid": 0})
        t[kind] += 1
        if kind != "pass":
            failures.append({"id": r.get("id"), "kind": kind, "table": table, "key": r.get("key"), "field": r.get("field"),
                             "expected": r.get("expected"), "got": got, "detail": detail,
                             "source": f"{r.get('source_url')} {r.get('source_page')}".strip()})  # fmt: skip
    return {"counts": counts, "by_table": dict(sorted(by_table.items())), "failures": failures}


def summary(result: dict, facts: Path) -> dict:
    """What MANIFEST.json records of a run: the counts and the register's sha256 (which register was checked)."""
    return {
        "register": str(facts.relative_to(register.ROOT)) if facts.is_relative_to(register.ROOT) else str(facts),
        "register_sha256": hashlib.sha256(facts.read_bytes()).hexdigest() if facts.exists() else None,
        "rows": sum(result["counts"].values()),
        **result["counts"],
        "failed_ids": [f["id"] for f in result["failures"]][:50],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=register.ROOT / "dist" / "azlex.sqlite")
    ap.add_argument("--facts", type=Path, default=register.FACTS)
    ap.add_argument("--report", type=Path, help="the JSON report (default: verify_facts.json beside the database)")
    ap.add_argument("--quiet", action="store_true", help="the counts only, no failure lines")
    a = ap.parse_args(argv)
    if not a.db.exists():
        print(f"{a.db}: no index to check", file=sys.stderr)
        return 2
    rows = register.read(a.facts)
    con = sqlite3.connect(f"file:{a.db.resolve()}?mode=ro", uri=True)
    try:
        result = check(con, rows)
    finally:
        con.close()
    out = {"db": str(a.db), **summary(result, a.facts), "by_table": result["by_table"], "failures": result["failures"]}
    report = a.report or a.db.parent / "verify_facts.json"
    report.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    c = result["counts"]
    if not a.quiet:
        for f in result["failures"]:
            print(f"{f['kind']:10} {f['id']}: {f['table']} {f['key']} {f['field']}: {f['detail']}")
    print(f"facts: {len(rows)} rows, {c['pass']} pass, {c['fail']} fail, {c['unresolved']} unresolved, {c['invalid']} invalid"
          f" ({report})")  # fmt: skip
    return 0 if c["fail"] == c["unresolved"] == c["invalid"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
