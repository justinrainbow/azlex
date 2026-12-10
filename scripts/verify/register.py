"""The verified-facts register (``data/verify/facts.tsv``, ADR 0016): its columns, reading and writing it, how a key
resolves to one row of the index, and the Wilson interval the accuracy page reports.

A register row says: in ``table``, the one row ``key`` names (a JSON object of natural-key columns, never a row id)
has ``expected`` in ``field``, as ``source_url`` at ``source_page`` shows. ``field`` ``(row)`` says only that exactly one
row matches the key (a fact of presence: a name printed on a roster, an amendment adopted).
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FACTS = ROOT / "data" / "verify" / "facts.tsv"

COLUMNS = (
    "id",
    "table",
    "key",
    "field",
    "expected",
    "source_url",
    "source_page",
    "source_quote",
    "checked_by",
    "checked_on",
    "sample",
    "note",
    # an audit's stratum (a table's era, say) where its sample was drawn by stratum; empty otherwise
    "stratum",
)
KNOWN_ERRORS = ROOT / "data" / "verify" / "known_errors.tsv"
UNSETTLED = ROOT / "data" / "verify" / "audit_unsettled.tsv"
# each audit's design (random, targeted, fixed-number), what it was checked against and its caveats, for the accuracy page
AUDIT_SAMPLES = ROOT / "data" / "verify" / "audit_samples.tsv"
# known errors: the register's columns (expected: the source's value), the index's value when found, and the day it
# was fixed (empty while open); a fixed row stays, so an audit's error count does not fall when the index is mended
KNOWN_ERROR_COLUMNS = (*COLUMNS, "index_value", "fixed_on")
# an audit's facts the source could not settle: ambiguous (the source reads two ways) or unverifiable (not in it); and
# its index-missing facts (the source has a row or value the index lacks), counted as completeness, apart from accuracy
UNSETTLED_COLUMNS = (*COLUMNS, "verdict")

CHECKED_BY = ("human-reviewer", "validator-official-site", "audit-web", "journal")
# index-missing: the source has a row (or a field's value) the index lacks; counted as completeness, not accuracy
VERDICTS = ("agrees", "index-wrong", "ambiguous", "unverifiable", "index-missing")
ROW = "(row)"  # the field that asks only for exactly one row

# a register table that is not one table of the index: the FROM clause, and which alias each key column belongs to
# (a column not listed is the main alias's)
JOINED = {
    "act_sections": {
        "from": "act_sections s JOIN acts a ON a.id = s.act_id",
        "main": "s",
        "columns": {"session_slug": "a", "year": "a", "chapter": "a", "bill": "a"},
    },
}


def read(path: Path = FACTS, columns: tuple[str, ...] = COLUMNS) -> list[dict[str, str]]:
    """The rows of a register-shaped TSV; lines starting "#" are comments. Raises on a missing column."""
    if not path.exists():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    reader = csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    missing = [c for c in columns if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")
    return [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]


def write(rows: list[dict[str, str]], path: Path, columns: tuple[str, ...] = COLUMNS, header: str = "") -> None:
    """Write rows as TSV in ``columns`` order; tabs and newlines inside a value become spaces."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        for line in header.splitlines():
            f.write(f"# {line}\n" if line else "#\n")
        f.write("\t".join(columns) + "\n")
        for r in rows:
            f.write("\t".join(" ".join(str(r.get(c) or "").split()) for c in columns) + "\n")


def validate(r: dict[str, str]) -> list[str]:
    """What is wrong with a register row's own shape (not whether the index agrees)."""
    out = []
    for c in ("id", "table", "key", "field", "source_url", "checked_by", "sample"):
        if not r.get(c):
            out.append(f"no {c}")
    if r.get("checked_by") and r["checked_by"] not in CHECKED_BY:
        out.append(f"checked_by {r['checked_by']!r} is not one of {CHECKED_BY}")
    if r.get("source_url") and not r["source_url"].startswith(("https://", "http://")):
        out.append("source_url is not a URL")
    if len((r.get("source_quote") or "").split()) >= 15:
        out.append("source_quote is 15 words or more")
    try:
        key = json.loads(r.get("key") or "")
        if not isinstance(key, dict) or not key:
            out.append("key is not a JSON object")
        elif any(k == "id" or k.endswith("_id") for k in key):
            out.append("key names a row id; use natural keys")
    except json.JSONDecodeError:
        out.append("key is not JSON")
    return out


def norm(v: object) -> str:
    """A value as compared: NULL and "" alike, 51 and "51" alike, 1.0 and 1 alike, surrounding space dropped."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _ident(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise ValueError(f"not a column or table name: {name!r}")
    return f'"{name}"'


def resolve(con: sqlite3.Connection, table: str, key: dict, field: str) -> list[tuple]:
    """The rows of ``table`` the key names, each as (field's value,). Key values compare as text, so a chapter given
    as 51 or "51" finds the row either way; a key value null finds a NULL or empty column.

    A key that names several rows of a table with ``same_as`` (a volume's reprint of a ballot-measure result points at
    Council's row for the contest) and does not name ``same_as`` itself names the one row that is no reprint, where there
    is exactly one: the reprints carry the contest's election and number too."""
    spec = JOINED.get(table)
    src = spec["from"] if spec else _ident(table)
    main = spec["main"] if spec else None

    def col(c: str) -> str:
        if not spec:
            return _ident(c)
        return f"{spec['columns'].get(c, main)}.{_ident(c)}"

    where, args = [], []
    for k, v in key.items():
        if v is None or v == "":
            where.append(f"NULLIF(CAST({col(k)} AS TEXT), '') IS NULL")
        else:
            where.append(f"CAST({col(k)} AS TEXT) = ?")
            args.append(norm(v))
    pick = "1" if field == ROW else col(field)
    found = con.execute(f"SELECT {pick} FROM {src} WHERE {' AND '.join(where)}", args).fetchall()
    if len(found) > 1 and not spec and "same_as" not in key:
        if "same_as" in {r[1] for r in con.execute(f"PRAGMA table_info({_ident(table)})")}:
            own = con.execute(f"SELECT {pick} FROM {src} WHERE {' AND '.join(where)} AND same_as IS NULL", args).fetchall()
            if len(own) == 1:
                return own
    return found


def wilson(errors: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """The Wilson score interval for ``errors`` in ``n`` (95% at the default z); (0, 1) where nothing was checked."""
    if n <= 0:
        return 0.0, 1.0
    p = errors / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)
