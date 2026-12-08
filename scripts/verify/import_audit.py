"""Load a sampled audit's findings into the register (ADR 0016).

    uv run python scripts/verify/import_audit.py findings.tsv            # load; prints what went where
    uv run python scripts/verify/import_audit.py findings.tsv --dry-run
    uv run python scripts/verify/import_audit.py --mark-fixed <id> [--on 2026-12-09]
    uv run python scripts/verify/import_audit.py --mark-fixed-absent <id>   # a wrong row, fixed by its removal

The findings file has the register's columns (``data/verify/facts.tsv``; ``stratum`` optional) plus ``verdict``, one
of agrees, index-wrong, ambiguous, unverifiable or index-missing, and optionally ``index_value`` (what the index held).
``expected`` is always the source's value. ``sample`` must start "audit-" and name the audit (``audit-2026-12-seed1208``).

- agrees: a passing register row (``data/verify/facts.tsv``);
- index-wrong: a known error (``data/verify/known_errors.tsv``), open until the index is fixed. ``--mark-fixed`` then
  records the day and adds the fact to the register, where the gate holds it from then on. The known error stays, so
  the audit's error count is not lost when the index is mended. A known error whose fix is a row's absence (a
  change the index held that never happened) is marked with ``--mark-fixed-absent``: the day and a note, and no
  register fact, since a fact whose key names no row is unresolved;
- ambiguous, unverifiable: ``data/verify/audit_unsettled.tsv``, counted apart on the accuracy page;
- index-missing (the source has a row, or a field's value, that the index lacks): also ``audit_unsettled.tsv``, with
  its verdict. The accuracy page counts it as completeness, apart from the error rate: a fact the index does not hold
  is a gap in coverage, not a wrong value. Its key names the row as it would be keyed, so it resolves to no row (or to
  a row whose field is empty) until the gap is filled.

A row whose id is already in any of the three files is skipped (an audit loaded twice adds nothing).
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import register  # noqa: E402

KNOWN_HEADER = """Facts a sampled audit found the index wrong on (ADR 0016), loaded by scripts/verify/import_audit.py. `expected`
is the source's value, `index_value` what the index held. `fixed_on` is set when the index is mended (the fact then
joins data/verify/facts.tsv); the row stays, as the audit's error count is read from here."""
UNSETTLED_HEADER = """Facts a sampled audit could not settle (ADR 0016): ambiguous (the source reads two ways) or unverifiable (the
source does not say); and facts the index lacks (index-missing: the source has a row or a value the index does not).
Counted apart from the error rate on docs/data-release/ACCURACY.md, the missing ones as completeness."""


def _check(r: dict[str, str]) -> list[str]:
    bad = register.validate(r)
    if not r.get("sample", "").startswith("audit-"):
        bad.append("sample must start 'audit-'")
    if r.get("verdict") not in register.VERDICTS:
        bad.append(f"verdict must be one of {register.VERDICTS}")
    return bad


def load(path: Path, facts: Path, known: Path, unsettled: Path, dry_run: bool = False) -> dict[str, int]:
    rows = register.read(path, (*register.COLUMNS[:-1], "verdict"))
    have_f = register.read(facts)
    have_k = register.read(known, register.KNOWN_ERROR_COLUMNS)
    have_u = register.read(unsettled, register.UNSETTLED_COLUMNS)
    ids = {r["id"] for r in [*have_f, *have_k, *have_u]}
    bad = {r.get("id") or f"line {i}": b for i, r in enumerate(rows, 2) if (b := _check(r))}
    if bad:
        raise ValueError(
            f"{path}: {len(bad)} rows rejected: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in list(bad.items())[:10])
        )
    counts = {v: 0 for v in register.VERDICTS} | {"skipped": 0}
    new_f, new_k, new_u = [], [], []
    for r in rows:
        if r["id"] in ids:
            counts["skipped"] += 1
            continue
        ids.add(r["id"])
        counts[r["verdict"]] += 1
        if r["verdict"] == "agrees":
            new_f.append(r)
        elif r["verdict"] == "index-wrong":
            new_k.append({**r, "fixed_on": ""})
        else:
            new_u.append(r)
    if not dry_run:
        if new_f:
            register.write(have_f + new_f, facts, header=_header(facts))
        if new_k:
            register.write(have_k + new_k, known, register.KNOWN_ERROR_COLUMNS, KNOWN_HEADER)
        if new_u:
            register.write(have_u + new_u, unsettled, register.UNSETTLED_COLUMNS, UNSETTLED_HEADER)
    return counts


def mark_fixed(fact_id: str, on: str, facts: Path, known: Path, unsettled: Path | None = None, absent: bool = False) -> None:
    """Record that a known error is fixed and put its fact in the register. A fact the index lacked (index-missing,
    in the unsettled file) that a build now holds joins the register too; its unsettled row stays, so the audit's
    completeness count is durable as a known error's is, and the accuracy page does not count it as agreeing.
    ``absent``: the error was a row that should not exist, fixed by its removal; the day and a note are recorded and
    no fact joins the register (its key would name no row)."""
    have_k = register.read(known, register.KNOWN_ERROR_COLUMNS)
    row = next((r for r in have_k if r["id"] == fact_id), None)
    if row is None and absent:
        raise ValueError(f"{fact_id}: not in {known}")
    if row is None:
        missing = register.read(unsettled, register.UNSETTLED_COLUMNS) if unsettled and unsettled.exists() else []
        m = next((r for r in missing if r["id"] == fact_id and r.get("verdict") == "index-missing"), None)
        if m is None:
            raise ValueError(f"{fact_id}: not in {known}, nor index-missing in {unsettled}")
        have_f = register.read(facts)
        if any(r["id"] == fact_id for r in have_f):
            raise ValueError(f"{fact_id}: already in {facts}")
        note = f"{m.get('note', '')}; the index lacked it until fixed {on}".lstrip("; ")
        fact = {c: m.get(c, "") for c in register.COLUMNS} | {"note": note}
        register.write(have_f + [fact], facts, header=_header(facts))
        return
    if row.get("fixed_on"):
        raise ValueError(f"{fact_id}: already fixed on {row['fixed_on']}")
    row["fixed_on"] = on
    if absent:
        row["note"] = f"{row.get('note', '')}; fixed by the row's absence (no register fact)".lstrip("; ")
    register.write(have_k, known, register.KNOWN_ERROR_COLUMNS, KNOWN_HEADER)
    if absent:
        return
    have_f = register.read(facts)
    if all(r["id"] != fact_id for r in have_f):
        note = f"{row.get('note', '')}; the index held {row.get('index_value') or '?'} until fixed {on}".lstrip("; ")
        fact = {c: row.get(c, "") for c in register.COLUMNS} | {"note": note}
        register.write(have_f + [fact], facts, header=_header(facts))


def _header(facts: Path) -> str:
    """The register's own comment lines, kept as they are."""
    if not facts.exists():
        from seed_facts import HEADER

        return HEADER
    lines = facts.read_text(encoding="utf-8").splitlines()
    return "\n".join(ln[2:] if ln.startswith("# ") else ln[1:] for ln in lines if ln.startswith("#"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("findings", type=Path, nargs="?")
    ap.add_argument("--facts", type=Path, default=register.FACTS)
    ap.add_argument("--known", type=Path, default=register.KNOWN_ERRORS)
    ap.add_argument("--unsettled", type=Path, default=register.UNSETTLED)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mark-fixed", metavar="ID")
    ap.add_argument("--mark-fixed-absent", metavar="ID", help="a known error fixed by removing the row it names")
    ap.add_argument("--on", default=datetime.date.today().isoformat(), help="the day it was fixed (default today)")
    a = ap.parse_args(argv)
    if a.mark_fixed_absent:
        mark_fixed(a.mark_fixed_absent, a.on, a.facts, a.known, a.unsettled, absent=True)
        print(f"{a.mark_fixed_absent}: fixed {a.on} by the row's absence; no register fact")
        return 0
    if a.mark_fixed:
        mark_fixed(a.mark_fixed, a.on, a.facts, a.known, a.unsettled)
        print(f"{a.mark_fixed}: fixed {a.on}; added to {a.facts}")
        return 0
    if not a.findings:
        ap.error("a findings file, --mark-fixed or --mark-fixed-absent")
    counts = load(a.findings, a.facts, a.known, a.unsettled, a.dry_run)
    print(("would load: " if a.dry_run else "loaded: ") + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
