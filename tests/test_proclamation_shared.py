"""An election's canvass is proclaimed once: a held proclamation day answers for its other measures and reprints."""

import sqlite3

from azlex_tools.index import share_proclamation_dates

EARLIEST = "; the volume does not print the date, so the date given is the earliest it can be (the election's day)."
NONE = "; the volume does not print the date, so no date is given: the index holds neither the proclamation's day nor the election's."


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT, kind TEXT, effective_kind TEXT,"
        " effective_date TEXT, effective_uncertain INTEGER, effective_note TEXT, reprint_of INTEGER)"
    )
    con.executemany("INSERT INTO acts VALUES (?, ?, ?, ?, 'proclamation', ?, ?, ?, ?)", rows)
    return con


def _row(con, aid):
    return con.execute("SELECT effective_date, effective_uncertain, effective_note FROM acts WHERE id = ?", (aid,)).fetchone()


def test_an_elections_held_day_answers_for_its_other_measures():
    con = _db(
        [
            (1, 2000, "1", "act", "2000-11-27", 0, "Referred to the voters and approved at the 2000 General election"
             " (Proposition 301, 1 yes, 0 no): in effect on the governor's proclamation of the canvass, November 27, 2000.", None),
            (2, 2000, "HCR-2004", "resolution", "2000-11-07", 1, "Referred to the voters and approved at the 2000 General"
             " election (Proposition 101, 1 yes, 0 no): in effect on the governor's proclamation of the canvass" + EARLIEST, None),
            (3, 2002, "HCR-2001", "resolution", "2002-11-05", 1, "Referred to the voters and approved at the 2002 General"
             " election (Proposition 101, 1 yes, 0 no): in effect on the governor's proclamation of the canvass" + EARLIEST, None),
        ]
    )  # fmt: skip
    assert share_proclamation_dates(con, lambda *_: None) == 1
    day, uncertain, note = _row(con, 2)
    assert (day, uncertain) == ("2000-11-27", 1)
    assert note.endswith("November 27, 2000, the day the index holds for the proclamation of that canvass (Proposition 301).")
    assert _row(con, 3)[0] == "2002-11-05"  # another election: no day held for it


def test_a_reprints_proclamation_day_answers_for_its_act():
    con = _db(
        [
            (1, 1927, "75", "act", None, 1, "Referred to the voters and approved at the 1928 election (Proposition 114, 1 yes,"
             " 0 no): in effect on the governor's proclamation of the canvass" + NONE, None),
            (2, 1928, "BALLOT-314-315", "measure", "1928-11-28", 0, "Took effect on the Governor's proclamation dated"
             " November 28, 1928, as the Secretary of State's note after the measure prints it.", 1),
        ]
    )  # fmt: skip
    assert share_proclamation_dates(con, lambda *_: None) == 1
    day, uncertain, note = _row(con, 1)
    assert (day, uncertain) == ("1928-11-28", 0)
    assert "neither" not in note and note.endswith("(1928, BALLOT-314-315) prints it.")


def test_two_held_days_for_one_election_decide_nothing():
    note = "Referred to the voters and approved at the 1990 General election (Proposition 1, 1 yes, 0 no): in effect"
    con = _db(
        [
            (1, 1990, "A", "act", "1990-11-26", 0, note, None),
            (2, 1990, "B", "act", "1990-11-30", 0, note, None),
            (3, 1990, "C", "resolution", "1990-11-06", 1, note + EARLIEST, None),
        ]
    )
    assert share_proclamation_dates(con, lambda *_: None) == 0
    assert _row(con, 3)[0] == "1990-11-06"
