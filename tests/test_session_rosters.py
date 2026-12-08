"""The rosters a session's names resolve on (``index._session_rosters``): the Legislature's own, never a former one's."""

import sqlite3

from azlex_tools import index

ROWS = [
    # (id, slug, year, chamber, name, surname_key, name_key, note)
    (7911, "41st-legislature-2nd-regular-session", 1994, "house", "Burns, Brenda", "burns", "brenda burns", None),
    (7912, "41st-legislature-2nd-regular-session", 1994, "house", "Burns, Robert “Bob”", "burns", "robert burns", None),
    (7954, "41st-legislature-2nd-regular-session", 1994, "house", "Richardson, Gary", "richardson", "gary richardson", None),
    (7967, "42nd-legislature-1st-regular-session", 1995, "senate", "Burns, Brenda", "burns", "brenda burns", None),
    (8004, "42nd-legislature-1st-regular-session", 1995, "house", "Burns, Robert “Bob”", "burns", "robert burns", None),
    (7986, "42nd-legislature-1st-regular-session", 1995, "senate", "Richardson, Gary", "richardson", "gary richardson", None),
    (8044, "42nd-legislature-1st-regular-session", 1995, "house", "Richardson, Elaine", "richardson", "elaine richardson", None),
    # 1990-91: Armando Ruiz left the House for the Senate before the 1991 regular session's roster was printed; the
    # House roster of that year's special session still has him
    (7501, "39th-legislature-2nd-regular-session", 1990, "house", "Ruiz, Armando", "ruiz", "armando ruiz", None),
    (7534, "40th-legislature-1st-regular-session", 1991, "senate", "Ruiz, Armando", "ruiz", "armando ruiz", None),
    (7683, "40th-legislature-1st-special-session", 1991, "house", "Ruiz, Armando", "ruiz", "armando ruiz", "left the seat"),
    (7600, "40th-legislature-1st-regular-session", 1991, "house", "Smith, A", "smith", "a smith", None),
    # 1970-71: Jones Osborn in the 1970 House and the 1971 Senate
    (5400, "29th-legislature-2nd-regular-session", 1970, "house", "Jones Osborn", "osborn", "jones osborn", None),
    (5450, "30th-legislature-1st-regular-session", 1971, "senate", "Jones Osborn", "osborn", "jones osborn", None),
    (5460, "30th-legislature-1st-regular-session", 1971, "house", "A. Smith", "smith", "a smith", None),
    # 2009-10: Paton resigned in February 2010; the 2009 roster has him
    (9300, "49th-legislature-1st-regular-session", 2009, "senate", "Paton, Jonathan", "paton", "jonathan paton", None),
    (9400, "49th-legislature-2nd-regular-session", 2010, "senate", "Smith, A", "smith", "a smith", None),
]


def _con():
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE members (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chamber TEXT, name TEXT,"
        " surname_key TEXT, name_key TEXT, district INTEGER, counties TEXT, note TEXT)"
    )
    con.executemany(
        "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, note) VALUES (?,?,?,?,?,?,?,?)",
        ROWS,
    )
    return con


def test_a_new_legislatures_first_session_has_no_year_before():
    con = _con()
    rosters, earlier = index._session_rosters(con, "42nd-legislature-1st-regular-session", 1995)
    assert earlier == {"senate": [], "house": []}
    # 1995 House: "Burns B" fits no 1995 representative, and the 1994 House roster is not looked at
    assert index._resolve("Burns B", rosters["house"], earlier["house"], "1995-02-01") is None
    rosters, earlier = index._session_rosters(con, "30th-legislature-1st-regular-session", 1971)
    assert index._floor_vote_member_ids(["Osborn", "Smith"], rosters["house"], earlier["house"], "1971-02-01", False) == [
        None,
        5460,
    ]
    # within the Legislature the year before stands
    rosters, earlier = index._session_rosters(con, "49th-legislature-2nd-regular-session", 2010)
    assert index._resolve("Paton", rosters["senate"], earlier["senate"], "2010-03-01") == 9300


def test_the_years_other_session_holds_a_member_the_rosters_left_out():
    con = _con()
    rosters, earlier = index._session_rosters(con, "40th-legislature-1st-regular-session", 1991)
    assert index._resolve("Ruiz", rosters["house"], earlier["house"], "1991-02-25") == 7683  # not 1990's row 7501


def test_a_bill_files_sponsor_of_the_other_chamber_by_the_initial():
    con = _con()
    rosters, earlier = index._session_rosters(con, "42nd-legislature-1st-regular-session", 1995)
    # 1995 House files' "BURNS B" and "RICHARDSON G": Senators Brenda Burns and Gary Richardson, not their 1994 House rows
    s = {"name": "BURNS B", "role": "cosponsor", "chamber": "house"}
    assert index._bill_file_sponsor_member(s, "house", rosters, earlier, 1995) == (7967, "senate", False)
    s = {"name": "RICHARDSON G", "role": "prime", "chamber": "house"}
    assert index._bill_file_sponsor_member(s, "house", rosters, earlier, 1995) == (7986, "senate", False)
    # the own chamber's member where the initial fits
    s = {"name": "BURNS R", "role": "cosponsor", "chamber": "house"}
    assert index._bill_file_sponsor_member(s, "house", rosters, earlier, 1995) == (8004, "house", False)
    # a bare surname the own chamber holds once is that member
    s = {"name": "RICHARDSON", "role": "cosponsor", "chamber": "senate"}
    assert index._bill_file_sponsor_member(s, "senate", rosters, earlier, 1995) == (7986, "senate", False)


def test_a_bare_surname_is_not_given_to_the_other_chamber_in_a_new_legislature():
    con = _con()
    con.executemany(
        "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?,?,?,?,?,?,?)",
        [
            (7940, "41st-legislature-2nd-regular-session", 1994, "house", "Patterson, Greg", "patterson", "greg patterson"),
            (
                7990,
                "42nd-legislature-1st-regular-session",
                1995,
                "senate",
                "Patterson, Thomas C",
                "patterson",
                "thomas c patterson",
            ),
        ],
    )
    rosters, earlier = index._session_rosters(con, "42nd-legislature-1st-regular-session", 1995)
    former = index._former_surnames(con, 1995)
    # 1995 House files' bare "PATTERSON": Greg Patterson was in the 1994 House; not guessed to be Senator Patterson
    s = {"name": "PATTERSON", "role": "cosponsor", "chamber": "house"}
    assert index._bill_file_sponsor_member(s, "house", rosters, earlier, 1995, former) == (None, "house", False)
    # the initial settles it
    s = {"name": "PATTERSON T", "role": "cosponsor", "chamber": "house"}
    assert index._bill_file_sponsor_member(s, "house", rosters, earlier, 1995, former) == (7990, "senate", False)
    assert index._former_surnames(con, 2010) == {}
