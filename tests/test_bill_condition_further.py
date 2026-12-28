"""A condition on another bill settles a change only where the bill's becoming law is the whole condition."""

import sqlite3

from azlex_mcp import store

S88 = "38th-legislature-2nd-regular-session"
S89 = "39th-legislature-1st-regular-session"
S81 = "35th-legislature-7th-special-session"


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, bill TEXT, kind TEXT, year INT, chapter TEXT,"
        " effective_date TEXT)"
    )
    con.executemany(
        "INSERT INTO acts VALUES (?, ?, ?, 'act', ?, ?, ?)",
        [
            (1, S88, "SB1261", 1988, "271", "1988-09-30"),
            (2, S88, "HB2001", 1988, "312", "1988-09-30"),
            (3, S89, "SB1140", 1989, "311", "1989-09-15"),
            (4, S89, "SB1141", 1989, "312", "1989-09-15"),
            (5, S89, "HB2002", 1989, "310", "1989-09-15"),
            (6, S81, "HB2002", 1981, "3", "1982-03-08"),
            (7, S81, "HB2001", 1981, "2", "1982-03-08"),
        ],
    )
    return con


def test_a_second_condition_beside_the_bill_leaves_the_change_unsettled():
    # Laws 1988, ch. 312, sec. 20 B: the bill became law, the collider's site is not something the index holds
    clause = (
        "B. Section 42-1409, Arizona Revised Statutes, as amended by this act, does not become effective unless both"
        " senate bill 1261, thirty-eighth legislature, second regular session is enacted into law and the final site"
        " selection is made before January 1, 1990 to locate the proposed federal superconducting super collider in"
        " this state."
    )
    e = {"clause": clause, "session_slug": S88, "act_id": 2, "act_section": "18"}
    assert store._bill_condition(_con(), e) is None


def test_two_bills_that_both_became_law_still_settle_it():
    # Laws 1989, ch. 310: S.B. 1140 and S.B. 1141 both became law (chs. 311 and 312)
    clause = (
        "This act does not become effective unless Senate Bill 1140, relating to general appropriations, and Senate"
        " Bill 1141, relating to taxation and revenue, thirty-ninth legislature, first regular session are enacted"
        " into law. Filed in the Office of the Secretary of State, June 29, 1989."
    )
    e = {"clause": clause, "session_slug": S89, "act_id": 5, "act_section": "1"}
    met = store._bill_condition(_con(), e)
    assert met is not None and met[0]


def test_a_filing_is_left_to_the_builds_reader():
    # Laws 1981, 7th S.S., ch. 2, as the index holds its clause: no "enacted" or "becomes law", so this reader does
    # not reach it (the change is met by the build's settled row), with or without the further-condition check
    clause = (
        "This act shall not become effective unless house bill 2002, thirty-fifth legisiature, seventh special"
        " session, relating to establishment of congressional district boundaries, is filed in the office of the"
        " secretary of state after final action by the governor or following adoption of house bill 2002"
    )
    e = {"clause": clause, "session_slug": S81, "act_id": 7, "act_section": "1"}
    assert store._bill_condition(_con(), e) is None
