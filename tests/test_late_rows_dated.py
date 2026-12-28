"""A change added after the act's dates were read (Council's table, a review row) takes the date the act's own clause
gives it, read with the act's rows, where the act already gives that date to the same statute, or to another row of the
same act section (index.date_late_rows). Modelled on Laws 2016, ch. 232, sec. 59 D and its renumberings in sec. 24, and
on Laws 1991, ch. 229, sec. 17; the acts' own words, cut."""

import sqlite3
import zlib

from azlex_tools import index

CLAUSE = (
    "Sec. 59. Effective date\n\nD. Sections 3-3491 and 3-3498, Arizona Revised Statutes, as renumbered and amended by"
    " this act, are effective from and after June 30, 2016."
)
COUNCIL = f"{index._COUNCIL_BASIS}; not read from the act's text"


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES ('2016-regular', 2016, '2016-08-06')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (1, '2016-regular', 2016, 'act', 'a1', '232', '2016-05-18', 'general', '2016-08-06')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (1, '59', 'effective_date', 'Effective date', ?)",
        (zlib.compress(CLAUSE.encode()),),
    )
    rows = [
        (1, "24", "renumber", "3-3492", "3-3491", COUNCIL, None, None),
        (2, "24", "renumber", "3-3499", "3-3498", COUNCIL, None, None),
        (3, "24", "renumber", "3-3498", "3-3497", COUNCIL, None, None),
        (4, "25", "amend", "3-3491", None, None, "stated", "2016-07-01"),  # the parser's, dated by the clause
        (5, "24", "renumber", "3-3496", "3-3495", COUNCIL, None, None),
    ]
    for sid, unit, action, section, new, basis, kind, date in rows:
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, new_number, basis, target_kind, eff_kind,"
            " eff_date) VALUES (?, 1, ?, ?, ?, ?, ?, 'ars', ?, ?)",
            (sid, unit, action, section, new, basis, kind, date),
        )
    return con


def _row(con: sqlite3.Connection, sid: int) -> tuple:
    return con.execute("SELECT eff_kind, eff_date, basis FROM act_sections WHERE id = ?", (sid,)).fetchone()


def test_a_council_row_the_act_already_dates_takes_the_clause_date():
    con = _db()
    stats = index.date_late_rows(con, lambda *_: None)
    assert _row(con, 1) == ("stated", "2016-07-01", f"{COUNCIL}; effective date from sec. 59 of this act")
    assert stats["dated"] == 1


def test_without_a_row_of_the_act_giving_that_date_it_keeps_the_acts():
    # 3-3499 renumbered as 3-3498: the clause names 3-3498, but no other row of the act dates 3-3498 or 3-3499
    con = _db()
    stats = index.date_late_rows(con, lambda *_: None)
    assert _row(con, 2)[:2] == (None, None)
    assert stats["no_witness"] == 1


def test_a_renumber_row_named_only_by_its_old_number_is_not_dated():
    con = _db()
    index.date_late_rows(con, lambda *_: None)
    assert _row(con, 3)[:2] == (None, None)  # 3-3498 there is 3-3499's new number
    assert _row(con, 5)[:2] == (None, None)  # not named


CLAUSE_1991 = (
    "Sec. 17. Delayed effective date\n\nC. Sections 13-4401 through 13-4435 and section 13-4437, Arizona Revised Statutes,"
    " as added by section 7 of this act, are effective from and after December 31, 1991.\n\nD. Section 13-4436, Arizona"
    " Revised Statutes, as added by section 7 of this act, is effective from and after June 30, 1992."
)
MACHINE = "read by machines, not checked by a person (text layer and glm-ocr agree); review row 81"


def _db_1991() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES ('1991-regular', 1991, '1991-09-21')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (1, '1991-regular', 1991, 'act', 'a1', '229', '1991-06-12', 'general', '1991-09-21')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (1, '17', 'effective_date', 'Delayed"
        " effective date', ?)",
        (zlib.compress(CLAUSE_1991.encode()),),
    )
    rows = [
        (1, "add", "13-4412", None, "stated", "1992-01-01"),
        (2, "add", "13-4436", None, "stated", "1992-07-01"),
        (3, "add", "13-4413", MACHINE, None, None),  # added by a review row after the dates were read
    ]
    for sid, action, section, basis, kind, date in rows:
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, basis, target_kind, eff_kind, eff_date)"
            " VALUES (?, 1, '7', ?, ?, ?, 'ars', ?, ?)",
            (sid, action, section, basis, kind, date),
        )
    return con


def test_a_review_row_takes_the_date_its_act_section_reading_gives_not_the_single_change_reading():
    # 13-4413 read alone takes D's date, which 13-4436 in the same act section holds; read with the act's rows, C's
    con = _db_1991()
    stats = index.date_late_rows(con, lambda *_: None)
    assert _row(con, 3) == ("stated", "1992-01-01", f"{MACHINE}; effective date from sec. 17 of this act")
    assert stats["dated"] == 1
