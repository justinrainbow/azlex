"""A change a review adds where the parser read none in that act section takes the date the act's own clauses give it."""

import sqlite3
import zlib

from azlex_tools.session_laws import reviewed


def test_a_change_the_parser_read_none_of_takes_the_remainder_date():
    # Laws 1990, ch. 374, sec. 449
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER, session_slug TEXT, signed_date TEXT);"
        "CREATE TABLE sessions (slug TEXT, general_effective_date TEXT);"
        "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, kind TEXT, heading TEXT, body_z BLOB);"
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,"
        " new_number TEXT, target_kind TEXT);"  # the act's rows, read with the change: none here
    )
    con.execute("INSERT INTO acts VALUES (1, 's', '1990-06-28')")
    con.execute("INSERT INTO sessions VALUES ('s', '1990-09-27')")
    clause = (
        "Sec. 449. Effective dates; retroactivity\n\nA. Sections 420 and 446 of this act are effective as provided by law "
        "and, in addition, section 420 of this act is effective retroactive to July 1, 1990.\n\nB. The remainder of this "
        "act is effective from and after December 31, 1990."
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (1, '449', 'effective_date', ?, ?)",
        ("Effective dates; retroactivity", zlib.compress(clause.encode())),
    )
    got = reviewed._clause_date(con, 1, "363", "amend", "3-2168")
    assert got is not None and (got["eff_kind"], got["eff_date"]) == ("stated", "1991-01-01")
    assert "effective date from sec. 449 B of this act (the remainder of the act)" in (got["note"] or "")
    excepted = reviewed._clause_date(con, 1, "446", "amend", "23-1102")
    assert excepted is not None and (excepted["eff_kind"], excepted["eff_date"]) == ("general", "1990-09-27")


def test_the_date_note_ends_the_basis():
    from azlex_tools.index import date_note_last

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_sections (id INTEGER PRIMARY KEY, basis TEXT)")
    con.execute(
        "INSERT INTO act_sections (basis) VALUES (?)",
        (
            "effective date from sec. 449 B of this act (the remainder of the act); section read as 83-1205; the quoted"
            " heading reads 3-1205",
        ),
    )
    assert date_note_last(con, lambda *_: None) == 1
    assert con.execute("SELECT basis FROM act_sections").fetchone()[0] == (
        "section read as 83-1205; the quoted heading reads 3-1205; effective date from sec. 449 B of this act (the"
        " remainder of the act)"
    )
