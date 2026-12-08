"""A concurrence is a chamber's last vote passing a bill, for the emergency clause's two-thirds; a general effective
date listed more than ninety days after adjournment is marked unconfirmed."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.journals import emergency


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


def test_a_concurrence_short_of_two_thirds_is_the_chambers_last_passing_vote():
    # Laws 1948, 5th special session, ch. 34 (HB 27): the House passed it 49-5, then concurred in the Senate's
    # amendments 32-14, short of 39 of its 58 seats; the Senate's 17-2 reached its bar
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (3143, '18th-legislature-5th-special-session', 1948, 'act', '34', 'p', 'emergency', '1948-03-18')"
    )
    for chamber, motion, date, yes, no, page in [
        ("house", "third reading", "1948-03-03", 49, 5, 127),
        ("senate", "third reading", "1948-03-11", 17, 2, 160),
        ("house", "concur", "1948-03-12", 32, 14, 240),
    ]:
        con.execute(
            "INSERT INTO floor_votes (session_slug, year, chamber, motion, date, yes, no, outcome, page, act_id)"
            " VALUES ('18th-legislature-5th-special-session', 1948, ?, ?, ?, ?, ?, 'passed', ?, 3143)",
            (chamber, motion, date, yes, no, page),
        )
    why, sure = emergency.short_of_two_thirds(con, 3143) or ("", True)
    assert why.startswith("the House's last vote passing it, on 1948-03-12 (32-14, page 240), was short of the 39 of its 58")
    assert not sure  # before 1997: a later vote may not have been read
    index.fix_failed_emergencies(con, log=lambda *a: None)
    kind, date, uncertain, note = con.execute(
        "SELECT effective_kind, effective_date, effective_uncertain, effective_note FROM acts"
    ).fetchone()
    assert (kind, date, uncertain) == ("emergency", "1948-03-18", 1) and "the clause may have failed" in note


def test_a_general_date_after_the_ninety_days_is_unconfirmed():
    # 1993's sixth special session adjourned November 11, 1993; Legislative Council lists December 10, 1994
    con = _db()
    con.execute(
        "INSERT INTO sessions (slug, year, sine_die, general_effective_date, general_effective_date_source)"
        " VALUES ('41st-legislature-6th-special-session', 1993, '1993-11-11', '1994-12-10', 'council')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (14249, '41st-legislature-6th-special-session', 1993, 'act', '1', 'p', 'general', '1994-12-10')"
    )
    assert index.note_unconfirmed_general_dates(con, log=lambda *a: None) == 1
    date, uncertain = con.execute("SELECT effective_date, effective_uncertain FROM acts").fetchone()
    assert (date, uncertain) == ("1994-12-10", 1)  # kept: no source gives another
    cav = [c["text"] for c in store.get_act(con, act_id=14249)["caveats"] if c["code"] == "effective_uncertain"]
    assert cav == [
        "The act's effective date could not be fixed: Legislative Council lists December 10, 1994 as the session's "
        "general effective date, more than ninety days after it adjourned on November 11, 1993 (the ninety-first day "
        "was February 10, 1994), and no other source held confirms it."
    ]
