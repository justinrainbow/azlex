"""Effective dates settled by reading the acts' own words where the date rules give a wrong or unsettled one
(``data/review/date_settlements.tsv``, in git). They are machine readings of the texts the index holds, not a human
review, and each row says so and quotes the words it rests on.

Each row names a change (the act, its section, the A.R.S. section and the action; ``*`` for every section the act section
changes by the action, and, in an ``uncertain`` or a dated row only, the repeal of a title, chapter or article it makes) and settles it one of five ways:

- ``never in force``: a later act repealed the version the change made, or the act section making it, before the day
  it was to take effect. The repealing act is the ``by`` column (``Laws 2004 regular ch 148 § 1``); its day in force is
  the index's. Loaded into ``never_in_force``; ``get_section_history`` marks the change ``never_took_effect``.
- ``date 1996-09-01 stated`` (optionally ``uncertain``): the day the act's words give, with its kind. Ending in
  ``not retroactive``, it also drops a day the change was read to apply from, where the words that gave it date
  something else (who may appeal, say) and not the change.
- ``uncertain``: the change keeps its date, marked uncertain; the note says what the date hangs on.
- ``conditional uncertain``: the change waits on a condition whose day the index does not hold: no date, the kind
  conditional, marked uncertain, as the rules serve a change that waits on another act's condition.
- ``note``: the change keeps its date; the note is added.

A settled row drops the note the amended-dating rule adds where it could not read an amendment in full: the
settlement takes its place.

The file is applied after every rule that dates a row (index.build: the reviewed rows, Council's event days, the
conditions on other bills, the amended dating sections and the part-section clauses come first), so a row overrides
what the rules give. Refused, the build stopping on the file: a row out of form, a date that is no day, a kind the
index does not use, two rows on one change (or a ``*`` row and a row naming one of its sections). Applied but
reported (the build log and the manifest's ``validation.date_settlements``): a row that matches no change
(``unmatched``); a row on a change a person reviewed against the page, which is left as the person read it
(``reviewed``); and a row whose day, kind and uncertain mark the rules already give (``already``), which a rule now
covers and can leave the file. ``tests/test_never_in_force_dist.py`` fails on an unmatched or reviewed row.

    uv run python -m azlex_tools.session_laws.date_settlements dist/azlex.sqlite --dry-run
"""

from __future__ import annotations

import argparse
import csv
import re
import sqlite3
from datetime import date
from pathlib import Path

from azlex_tools.session_laws.amended_dates import UNREAD_NOTE
from azlex_tools.session_laws.reviewed import BASIS as REVIEWED

PATH = Path("data/review/date_settlements.tsv")
COLUMNS = ("year", "session", "chapter", "act_section", "section", "action", "settlement", "by", "words", "settled_by")
SCHEMA = """
CREATE TABLE IF NOT EXISTS never_in_force (  -- a change a later act repealed before its day (data/review/date_settlements.tsv)
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id), act_section TEXT, section TEXT, action TEXT,
    by_act_id INTEGER REFERENCES acts(id), by_section TEXT, effective TEXT, words TEXT, basis TEXT);
CREATE INDEX IF NOT EXISTS ix_never_in_force ON never_in_force(act_id, act_section);
"""
_SETTLEMENT = re.compile(
    r"never in force|uncertain|conditional uncertain|note|date (\d{4}-\d\d-\d\d) (\w+)( uncertain)?( not retroactive)?"
)
_BY = re.compile(r"Laws (\d{4}) (regular|special-\d+) ch (\w+) § (\w+)")
KINDS = ("stated", "general", "conditional", "retroactive")  # act_sections.eff_kind as the index uses it


def load(path: Path = PATH) -> list[dict[str, str]]:
    """The rows, each checked for form: {year, session, chapter, act_section, section, action, settlement, by, words,
    settled_by, n} (n: the row's line in the file)."""
    if not path.exists():
        return []
    out = []
    lines = [(n, line) for n, line in enumerate(path.read_text().splitlines(), 1) if line and not line.startswith("#")]
    reader = csv.reader([line for _, line in lines], delimiter="\t")
    header = next(reader)
    if tuple(header) != COLUMNS:
        raise ValueError(f"{path}: header {header!r}, expected {COLUMNS!r}")
    for (n, _), cells in zip(lines[1:], reader, strict=False):
        row: dict[str, str] = dict(zip(COLUMNS, cells))
        row["n"] = str(n)
        if len(cells) != len(COLUMNS):
            raise ValueError(f"{path}:{n}: {len(cells)} cells, expected {len(COLUMNS)}")
        if not _SETTLEMENT.fullmatch(row["settlement"]):
            raise ValueError(f"{path}:{n}: cannot read the settlement {row['settlement']!r}")
        if row["settlement"] == "never in force" and not _BY.fullmatch(row["by"]):
            raise ValueError(f"{path}:{n}: a change never in force names the act that repealed it, not {row['by']!r}")
        if not row["words"].strip() or "read by machine" not in row["settled_by"]:
            raise ValueError(f"{path}:{n}: each row quotes the act's words and says it is a machine reading")
        if m := re.fullmatch(r"date (\S+) (\w+).*", row["settlement"]):
            try:
                date.fromisoformat(m[1])
            except ValueError:
                raise ValueError(f"{path}:{n}: {m[1]!r} is not a day") from None
            if m[2] not in KINDS:
                raise ValueError(f"{path}:{n}: the kind {m[2]!r} is not one the index uses ({', '.join(KINDS)})")
        out.append(row)
    seen: dict[tuple[str, ...], str] = {}  # (year, session, chapter, act section, action, section): its line
    for row in out:
        key = tuple(row[k] for k in ("year", "session", "chapter", "act_section", "action", "section"))
        if key in seen:
            raise ValueError(f"{path}:{row['n']}: a second row on the change line {seen[key]} settles")
        seen[key] = row["n"]
    for row in out:  # a row naming one section beside a * row on the same act section and action
        star = tuple(row[k] for k in ("year", "session", "chapter", "act_section", "action")) + ("*",)
        if row["section"] != "*" and star in seen:
            raise ValueError(f"{path}:{row['n']}: a second row on a change line {seen[star]} settles (section *)")
    return out


def _act(con: sqlite3.Connection, year: str, session: str, chapter: str) -> int | None:
    like = "%-regular-session" if session == "regular" else f"%-{_ordinal(int(session.split('-')[1]))}-special-session"
    row = con.execute(
        "SELECT id FROM acts WHERE year = ? AND chapter = ? AND session_slug LIKE ? AND reprint_of IS NULL",
        (int(year), chapter, like),
    ).fetchall()
    return row[0][0] if len(row) == 1 else None


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def basis_note(row: dict) -> str:
    """The row's note on the change's basis: what settled the date, and the words it rests on."""
    words = " ".join(row["words"].split())
    return f"effective date settled by reading the act's words, {row['settled_by']}: {words}"


def match(con: sqlite3.Connection, row: dict[str, str]) -> list[tuple[int, str]]:
    """The act_sections rows (id, section) a settlement row names; empty when it names none."""
    aid = _act(con, row["year"], row["session"], row["chapter"])
    if not aid:
        return []
    if row["section"] == "*":  # every change the act section makes by the action
        # an "uncertain" or a dated row also reaches the act section's repeal of a title, chapter or article (the
        # sections it reaches are the history's to find; Laws 1966, ch. 95, sec. 14's repeal of an article takes its own
        # day); a never-in-force or note row does not, so it cannot mark a repeal its author did not mean
        scope = " OR scope_title IS NOT NULL" if row["settlement"] == "uncertain" or row["settlement"].startswith("date ") else ""
        return con.execute(
            "SELECT id, section FROM act_sections WHERE act_id = ? AND act_section = ? AND action = ?"
            f" AND (section IS NOT NULL{scope})",
            (aid, row["act_section"], row["action"]),
        ).fetchall()
    return con.execute(
        "SELECT id, section FROM act_sections WHERE act_id = ? AND act_section = ? AND action = ?"
        " AND (section = ? OR (action = 'renumber' AND new_number = ?))",
        (aid, row["act_section"], row["action"], row["section"], row["section"]),
    ).fetchall()


def apply(con: sqlite3.Connection, log=print, path: Path = PATH) -> dict:
    con.executescript(SCHEMA)
    con.execute("DELETE FROM never_in_force")
    stats: dict = {
        "rows": 0,
        "never_in_force": 0,
        "dated": 0,
        "uncertain": 0,
        "noted": 0,
        "unmatched": [],
        "reviewed": [],
        "already": [],
    }
    for row in load(path):
        aid = _act(con, row["year"], row["session"], row["chapter"])
        found = match(con, row)
        where = f"line {row['n']}: {row['year']} {row['session']} ch. {row['chapter']} sec. {row['act_section']} {row['action']}"
        reviewed = {
            r[0]
            for r in found
            if (con.execute("SELECT basis FROM act_sections WHERE id = ?", (r[0],)).fetchone()[0] or "").startswith(REVIEWED)
        }
        if reviewed:  # a person read this change against the page: the machine reading does not override it
            stats["reviewed"].append(f"{where} {row['section']}")
            found = [r for r in found if r[0] not in reviewed]
        ids = [r[0] for r in found]
        sections = {r[0]: r[1] for r in found}
        if not ids and reviewed:
            continue
        if not ids:
            stats["unmatched"].append(
                f"line {row['n']}: {row['year']} {row['session']} ch. {row['chapter']} sec. {row['act_section']} {row['action']} {row['section']}"
            )
            continue
        stats["rows"] += 1
        note = basis_note(row)
        s = row["settlement"]
        if m := re.fullmatch(r"date (\S+) (\w+)( uncertain)?( not retroactive)?", s):
            have = {
                con.execute(
                    "SELECT eff_date, eff_kind, eff_uncertain, applies_from FROM act_sections WHERE id = ?", (i,)
                ).fetchone()
                for i in ids
            }
            if all(h[:3] == (m[1], m[2], int(bool(m[3]))) and (not m[4] or h[3] is None) for h in have):
                stats["already"].append(f"{where} {row['section']}")
        elif s == "conditional uncertain" and all(
            con.execute("SELECT eff_date, eff_kind, eff_uncertain FROM act_sections WHERE id = ?", (i,)).fetchone()
            == (None, "conditional", 1)
            for i in ids
        ):
            stats["already"].append(f"{where} {row['section']}")
        elif s == "uncertain" and all(
            con.execute("SELECT eff_uncertain FROM act_sections WHERE id = ?", (i,)).fetchone()[0] for i in ids
        ):
            stats["already"].append(f"{where} {row['section']}")
        for rid in ids:
            basis: str = con.execute("SELECT basis FROM act_sections WHERE id = ?", (rid,)).fetchone()[0] or ""
            notes = [n for n in basis.split("; ") if n and not UNREAD_NOTE.fullmatch(n) and n != note]
            new_basis = "; ".join([*notes, note])
            if s == "never in force":
                if sections[rid] is None:  # never_in_force names a section; a scope row has none
                    raise ValueError(f"{where}: a never-in-force row reaches a change with no section")
                by = _BY.fullmatch(row["by"])
                assert by
                bid = _act(con, by[1], by[2], by[3])
                eff = (
                    con.execute(
                        "SELECT COALESCE(s.eff_date, a.effective_date) FROM acts a LEFT JOIN act_sections s ON s.act_id = a.id"
                        " AND s.act_section = ? WHERE a.id = ? ORDER BY s.eff_date IS NULL LIMIT 1",
                        (by[4], bid),
                    ).fetchone()[0]
                    if bid
                    else None
                )
                if not bid or not eff:
                    stats["unmatched"].append(f"line {row['n']}: the repealing act {row['by']} is not held, or has no date")
                    break
                con.execute(
                    "INSERT INTO never_in_force (act_id, act_section, section, action, by_act_id, by_section, effective,"
                    " words, basis) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (aid, row["act_section"], sections[rid], row["action"], bid, by[4], eff, row["words"], note),
                )
                con.execute("UPDATE act_sections SET eff_uncertain = 0, basis = ? WHERE id = ?", (new_basis, rid))
                stats["never_in_force"] += 1
            elif m := re.fullmatch(r"date (\S+) (\w+)( uncertain)?( not retroactive)?", s):
                con.execute(
                    "UPDATE act_sections SET eff_date = ?, eff_kind = ?, eff_uncertain = ?, basis = ? WHERE id = ?",
                    (m[1], m[2], int(bool(m[3])), new_basis, rid),
                )
                if m[4]:
                    con.execute("UPDATE act_sections SET applies_from = NULL WHERE id = ?", (rid,))
                stats["dated"] += 1
            elif s == "uncertain":
                con.execute("UPDATE act_sections SET eff_uncertain = 1, basis = ? WHERE id = ?", (new_basis, rid))
                stats["uncertain"] += 1
            elif s == "conditional uncertain":
                con.execute(
                    "UPDATE act_sections SET eff_date = NULL, eff_kind = 'conditional', eff_uncertain = 1, basis = ?"
                    " WHERE id = ?",
                    (new_basis, rid),
                )
                stats["uncertain"] += 1
            else:
                con.execute("UPDATE act_sections SET basis = ? WHERE id = ?", (new_basis, rid))
                stats["noted"] += 1
    log(
        f"date settlements: {stats['rows']} rows; never in force {stats['never_in_force']}, dated {stats['dated']},"
        f" uncertain {stats['uncertain']}, noted {stats['noted']}; unmatched {len(stats['unmatched'])}"
        f", left as a person reviewed them {len(stats['reviewed'])}, already so {len(stats['already'])}"
    )
    for k, label in (("unmatched", "unmatched"), ("reviewed", "reviewed by a person, not applied"), ("already", "already so")):
        for u in stats[k]:
            log(f"  {label}: {u}")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    con = sqlite3.connect(a.db)
    apply(con)
    if a.dry_run:
        con.rollback()
    else:
        con.commit()


if __name__ == "__main__":
    main()
