"""Conditions on the voters' amending the Constitution of Arizona, settled by the measure that put the amendment to
them (``data/review/conditions.md``, in git): an act, or the act sections a row names, waits on that measure, and the
measure's result says whether its changes took effect. Loaded into ``act_conditions``; ``get_section_history`` reads it.

    uv run python -m azlex_tools.session_laws.conditions dist/azlex.sqlite
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sqlite3
from pathlib import Path

PATH = Path("data/review/conditions.md")
SCHEMA = """
CREATE TABLE IF NOT EXISTS act_conditions (  -- an act's condition settled by a ballot measure (data/review/conditions.md)
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id),
    sections TEXT,  -- JSON list of the act sections that wait; NULL: the whole act
    except_sections TEXT,  -- JSON list of the act sections the whole act's condition excepts
    measure_id INTEGER REFERENCES ballot_measures(id), passed INTEGER, clause TEXT, basis TEXT,
    in_force TEXT,  -- an approved condition's day in force, where the row gives the day it was met: that day, or the
    -- session's general effective date where it is later
    in_force_note TEXT,  -- what kind of date in_force is, and its source
    condition_act_id INTEGER REFERENCES acts(id));  -- a condition on a bill's becoming law: the act the bill became
    -- (bill_conditions; measure_id is then NULL)
CREATE INDEX IF NOT EXISTS ix_act_conditions ON act_conditions(act_id);
"""
_ROW = re.compile(r"^\| (\d{4}) \|")


def load(path: Path = PATH) -> list[dict]:
    """The rows: {year, chapter, session, sections, except, clause, page, node, election, number, result, settled_by,
    in_force}; in_force is (day, words) where the row's last column gives the day the condition was met, else None."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        if not _ROW.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        year, chapter, sections, clause, page, measure, _text, result, settled_by = cells[:9]
        met = cells[9] if len(cells) > 9 else ""
        fm = re.fullmatch(r"(\d{4}-\d\d-\d\d): (.+)", met)
        if met and not fm:
            raise ValueError(f"cannot read the day in force {met!r}")
        session = None
        if m := re.fullmatch(r"(\S+)\s*\((?:(\d+)\w\w S\.S\.|regular)\)", chapter):
            chapter, session = m.group(1), (m.group(2) or "regular")
        whole = sections.startswith("all")
        nums = re.findall(r"\d+(?:\.\d+)?", sections)
        mm = re.fullmatch(r"(\d{4}(?: \w+)?), Proposition (\d+)", measure)
        if not mm:
            raise ValueError(f"cannot read the measure {measure!r}")
        out.append(
            {
                "year": int(year),
                "chapter": chapter,
                "session": session or "regular",
                "sections": None if whole else nums,
                "except": nums if whole else [],
                "clause": clause,
                "node": (n.group(1) if (n := re.search(r"nodes/view/(\d+)", page)) else None),
                "page": (int(p.group(1)) if (p := re.search(r"\[p\. (\d+)\]", page)) else None),
                "election": mm.group(1),
                "number": int(mm.group(2)),
                "result": result,
                "settled_by": settled_by,
                "in_force": (fm.group(1), fm.group(2)) if fm else None,
            }
        )
    return out


def apply(con: sqlite3.Connection, log=print, path: Path = PATH) -> dict:
    """Loads the rows into ``act_conditions``; a row whose act or measure is not found is counted and logged."""
    import json

    from azlex_tools.session_laws import reviewed

    con.executescript(SCHEMA)
    stats = {"rows": 0, "loaded": 0, "no_act": [], "no_measure": []}
    for row in load(path):
        stats["rows"] += 1
        aid = reviewed._act(con, row, [])
        label = f"{row['year']} ch. {row['chapter']}"
        if aid is None:
            stats["no_act"].append(label)
            continue
        found = con.execute(
            # the general election is named by its year alone in the older rows ("1972")
            "SELECT id, passed FROM ballot_measures WHERE number = ? AND same_as IS NULL"
            " AND (election = ? OR (? LIKE '% General' AND election = substr(?, 1, 4)))",
            (row["number"], row["election"], row["election"], row["election"]),
        ).fetchall()
        if len(found) != 1 or found[0][1] is None or bool(found[0][1]) != row["result"].startswith("approved"):
            stats["no_measure"].append(label)  # no measure, two, or a result the row and the index disagree on
            continue
        day = note = None
        if row["in_force"] and found[0][1]:
            day, note = _in_force(con, aid, *row["in_force"])
            _date_waiting(con, aid, row, day, note)
        con.execute(
            "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed, clause, basis, in_force,"
            " in_force_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                aid,
                json.dumps(row["sections"]) if row["sections"] is not None else None,
                json.dumps(row["except"]),
                found[0][0],
                found[0][1],
                row["clause"],
                f"{row['settled_by']} (data/review/conditions.md)",
                day,
                note,
            ),
        )
        stats["loaded"] += 1
    for k in ("no_act", "no_measure"):
        if stats[k]:
            log(f"  conditions: {k}: {', '.join(stats[k])}")
    return stats


def _words(day: str) -> str:
    """ "1970-11-27" as "November 27, 1970"."""
    d = dt.date.fromisoformat(day)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def _in_force(con: sqlite3.Connection, aid: int, met: str, words: str) -> tuple[str, str]:
    """The day the waiting changes took effect: the day the row gives the condition met, or the act's session's general
    effective date where that is later (the act could not take effect before it), with what kind of date it is."""
    general = (
        con.execute(
            "SELECT s.general_effective_date FROM acts a JOIN sessions s ON s.slug = a.session_slug WHERE a.id = ?", (aid,)
        ).fetchone()
        or [None]
    )[0]
    if general and general > met:
        return general, (
            f"the session's general effective date, later than the day the condition was met ({_words(met)}: {words});"
            " not a date the act prints"
        )
    later = f"; the session's general effective date ({_words(general)}) is earlier" if general else ""
    return met, f"the day the condition was met: {words}{later}; not a date the act prints"


def _date_waiting(con: sqlite3.Connection, aid: int, row: dict, day: str, note: str) -> None:
    """Give the act's waiting changes that have no date of their own (conditional, undated) the day in force, the
    note added to their basis, and the act itself where the whole act waited."""
    act_kind = (con.execute("SELECT effective_kind FROM acts WHERE id = ?", (aid,)).fetchone() or [None])[0]
    for sec, kind, date in con.execute(
        "SELECT DISTINCT act_section, eff_kind, eff_date FROM act_sections WHERE act_id = ?", (aid,)
    ).fetchall():
        n = str(sec or "")
        waits = n in row["sections"] if row["sections"] is not None else n not in row["except"]
        # a row with no kind of its own takes the act's
        if not waits or (kind or act_kind) != "conditional" or date:
            continue
        con.execute(
            "UPDATE act_sections SET eff_kind = 'conditional', eff_date = ?, basis = COALESCE(basis || '; ', '') || ?"
            " WHERE act_id = ? AND act_section IS ? AND COALESCE(eff_kind, ?) = 'conditional' AND eff_date IS NULL",
            (day, f"in force {_words(day)}, {note}", aid, sec, act_kind),
        )
    if row["sections"] is None:
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_note = COALESCE(effective_note || ' ', '') || ?"
            " WHERE id = ? AND effective_kind = 'conditional' AND effective_date IS NULL",
            (day, f"In force {_words(day)}, {note}.", aid),
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("db", type=Path)
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    print(apply(con))
    con.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
