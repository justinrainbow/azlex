"""An emergency act whose bill a chamber last passed short of two-thirds of its members passed without the clause
(the user's ruling, 2026-12-05): the act takes the general effective date (rows from the index)."""

import sqlite3

from azlex_tools import index


def _db(acts: list[tuple], sessions: list[tuple], votes: list[tuple]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for a in acts:
        con.execute(
            "INSERT INTO acts (id, path, session_slug, year, kind, chapter, bill, effective_kind, effective_date, signed_date)"
            " VALUES (?, 'p' || ?, ?, ?, 'act', ?, ?, 'emergency', ?, ?)",
            (a[0], *a),
        )
    con.executemany("INSERT INTO sessions (slug, general_effective_date) VALUES (?, ?)", sessions)
    con.executemany(
        "INSERT INTO floor_votes (id, act_id, session_slug, chamber, year, date, motion, outcome, yes, no, page, checks)"
        " VALUES (?, ?, 's', ?, ?, ?, ?, 'passed', ?, ?, ?, ?)",
        votes,
    )
    return con


def test_2007_sb1265_and_2017_hb2226_take_the_general_effective_date():
    s07, s17 = "48th-legislature-1st-regular-session", "53rd-legislature-1st-regular-session"
    con = _db(
        [
            (19488, s07, 2007, "289", "SB1265", "2007-07-02", "2007-07-02"),
            (22741, s17, 2017, "121", "HB2226", "2017-03-30", "2017-03-30"),
        ],
        [(s07, "2007-09-19"), (s17, "2017-08-09")],
        [
            (56730, 19488, "senate", 2007, "2007-02-27", "third reading", 17, 13, 179, None),
            (57104, 19488, "senate", 2007, "2007-06-18", "final reading", 19, 9, 422, None),
            (57682, 19488, "house", 2007, "2007-06-13", "third reading", 34, 22, 500, None),
            (68452, 22741, "senate", 2017, "2017-03-27", "third reading", 17, 12, 270, None),
            (68736, 22741, "house", 2017, "2017-02-09", "third reading", 33, 25, 139, None),
        ],
    )
    assert index.fix_failed_emergencies(con, lambda *_: None) == 2
    got = {r[0]: r[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_note FROM acts")}
    assert got[19488][:2] == ("general", "2007-09-19")
    assert got[22741][:2] == ("general", "2017-08-09")
    assert (
        "the House's last vote passing it, on 2007-06-13 (34-22, page 500), was short of the 40 of its 60 seats" in got[19488][2]
    )


def test_a_later_vote_at_the_bar_keeps_the_clause_and_an_undated_one_leaves_it_uncertain():
    s = "44th-legislature-2nd-regular-session"
    con = _db(
        [(1, s, 2000, "1", "HB2019", "2000-01-19", "2000-01-19"), (2, s, 2000, "2", "HB2020", "2000-01-19", "2000-01-19")],
        [(s, "2000-07-18")],
        [
            # a third reading short of the bar, then the final reading past it
            (1, 1, "house", 2000, "2000-01-17", "third reading", 38, 19, None, None),
            (2, 1, "house", 2000, "2000-01-20", "final reading", 41, 18, None, None),
            # 2000 HB2019 (chapter 1): 38-19 on January 17, and an undated House vote of 46-13
            (3, 2, "house", 2000, None, "third reading", 46, 13, None, None),
            (4, 2, "house", 2000, "2000-01-17", "third reading", 38, 19, None, None),
        ],
    )
    assert index.fix_failed_emergencies(con, lambda *_: None) == 0
    got = {
        r[0]: r[1:]
        for r in con.execute("SELECT id, effective_kind, effective_date, effective_uncertain, effective_note FROM acts")
    }
    assert got[1][:3] == ("emergency", "2000-01-19", None)
    assert got[2][:3] == ("emergency", "2000-01-19", 1)
    assert "an undated vote of the House reached 46" in got[2][3]
