"""get_act for a section the index does not hold speaks of the index, not the act (2016 ch. 372 sec. 21, whose page the
split took for a second scan), and says more when the number falls between sections the index holds."""

import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


@pytest.fixture()
def act_db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s16', 2016, 'Regular', '2016-08-06', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (1, 's16', 2016, 'act', '372', 'HB2666', 'a1', '2016-08-06')"
    )
    for i, n in enumerate(["1", "2", "20", "22"], start=1):
        con.execute(
            "INSERT INTO act_units (id, act_id, number, kind, path, page_first, chars, body_z)"
            " VALUES (?, 1, ?, 'amendment', ?, 1, 10, ?)",
            (i, n, f"u{n}", index.z(f"Sec. {n}. text")),
        )
    return con


def _not_found(con, act_section):
    return [
        c["text"] for c in store.get_act(con, 2016, chapter="372", act_section=act_section)["caveats"] if c["code"] == "not_found"
    ]


def test_a_section_inside_the_held_numbering_may_be_on_a_page_left_out(act_db):
    (text,) = _not_found(act_db, "21")
    assert text == (
        "The index holds no section 21 of this act; its sections: 1, 2, 20, 22. Section 21 falls between sections the"
        " index holds, so it may be on a page the split left out or misread, and the act's changes may still hold its"
        " change without a section number."
    )
    assert "falls between" in _not_found(act_db, 3)[0]  # an int as the store takes it


def test_a_section_outside_the_held_numbering_is_only_said_not_held(act_db):
    for asked in ("23", "0", "abc"):
        (text,) = _not_found(act_db, asked)
        assert text == f"The index holds no section {asked} of this act; its sections: 1, 2, 20, 22."
    assert not _not_found(act_db, "20")  # a held section: nothing said


def test_a_resolution_whose_unit_numbers_are_the_sections_it_amends_is_not_said_to_miss_a_page(act_db):
    """1976 SCR 1009 holds units 3, 5 and 6: the numbers of the constitution's sections it amends, not its own."""
    act_db.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s76', 1976, 'Regular', '1976-06-27', 1)"
    )
    act_db.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (2, 's76', 1976, 'resolution', 'SCR-1009', 'SCR1009', 'a2')"
    )
    for i, n in enumerate(["3", "5", "6"], start=10):
        act_db.execute(
            "INSERT INTO act_units (id, act_id, number, kind, path, page_first, chars, body_z)"
            " VALUES (?, 2, ?, 'amendment', ?, 1, 10, ?)",
            (i, n, f"r{n}", index.z(f"Sec. {n}. text")),
        )
    (text,) = [
        c["text"] for c in store.get_act(act_db, 1976, chapter="SCR-1009", act_section="4")["caveats"] if c["code"] == "not_found"
    ]
    assert text == (
        "The index holds no section 4 of this resolution; its sections: 3, 5, 6. The numbers of a measure's or resolution's"
        " units can be those of the constitution's or statute's sections it amends, so a number between them need not"
        " be missing."
    )
    assert "falls between" in _not_found(act_db, "21")[0]  # 2016 ch. 372, an act: unchanged


def test_a_measure_takes_the_resolution_wording_and_a_number_above_the_last_held_only_not_held(act_db):
    act_db.execute("INSERT INTO sessions (slug, year, session, acts_indexed) VALUES ('s78', 1978, 'Regular', 1)")
    act_db.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (3, 's78', 1978, 'measure', 'PROP-100', 'a3')"
    )
    for i, n in enumerate(["3", "5", "6"], start=20):
        act_db.execute(
            "INSERT INTO act_units (id, act_id, number, kind, path, page_first, chars, body_z)"
            " VALUES (?, 3, ?, 'amendment', ?, 1, 10, ?)",
            (i, n, f"m{n}", index.z(f"Sec. {n}. text")),
        )

    def said(asked):
        return [
            c["text"]
            for c in store.get_act(act_db, 1978, chapter="PROP-100", act_section=asked)["caveats"]
            if c["code"] == "not_found"
        ]

    assert said("4")[0].endswith("so a number between them need not be missing.")
    assert said("7") == ["The index holds no section 7 of this measure; its sections: 3, 5, 6."]


def test_a_long_list_ends_with_how_many_more_not_a_doubled_stop(act_db):
    for i in range(3, 60):
        act_db.execute(
            "INSERT INTO act_units (id, act_id, number, kind, path, page_first, chars, body_z)"
            " VALUES (?, 1, ?, 'section', ?, 1, 10, ?)",
            (100 + i, str(i), f"x{i}", index.z(f"Sec. {i}. text")),
        )
    (text,) = _not_found(act_db, "70")
    assert text.endswith(", 37, 38 and 21 more.") and "..." not in text  # 61 held: the fixture's 4 and 3-59
