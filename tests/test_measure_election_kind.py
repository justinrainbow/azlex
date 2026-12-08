"""A number on a year's general and special ballots is two measures: a referred resolution is joined to its result
by volume year, number and election kind (1950's Prop 102: passed at the special election 63,514 to 50,918, failed at
the general 65,263 to 100,286)."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index

LOG = lambda *a: None  # noqa: E731
S51 = "20th-legislature-1st-regular-session"


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (id, session_slug, year, number, election, yes, no, passed, description) VALUES"
        " (?, ?, 1951, ?, ?, ?, ?, ?, ?)",
        [
            (132, S51, 100, "1950", 61196, 91067, 0, "Liability of bank stockholders"),
            (133, S51, 100, "1950 Special", 57201, 58001, 0, "Legislature; membership"),
            (134, S51, 102, "1950 Special", 63514, 50918, 1, "Sessions of the legislature; annual sessions and compensation"),
            (135, S51, 102, "1950", 65263, 100286, 0, "Maintenance of schools; county and state aid"),
        ],
    )
    return con


def test_a_referred_resolution_takes_the_result_of_its_own_election():
    con = _con()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, title_text, path, effective_kind, measure_year,"
        " measure_number, measure_special) VALUES (3410, '19th-legislature-1st-special-session', 1950, 'resolution',"
        " 'HCR-10', 'x', 'a', 'general', 1951, 102, 1), (3330, '19th-legislature-1st-regular-session', 1949,"
        " 'resolution', 'HCR-14', 'y', 'b', 'general', 1951, 100, 0)"
    )
    index.fix_referred_resolution_effective(con, LOG)
    got = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, effective_kind, effective_note FROM acts")}
    # HCR 10 had been "rejected" with the general election's 65,263 to 100,286
    assert got[3410][0] == "proclamation" and "1950 Special election (Proposition 102, 63,514 yes, 50,918 no)" in got[3410][1]
    assert got[3330][0] == "rejected" and "1950 election (Proposition 100, 61,196 yes, 91,067 no)" in got[3330][1]
    special, general = store._referred(con, 3410), store._referred(con, 3330)
    assert special is not None and special["passed"] is True and special["yes"] == 63514
    assert general is not None and general["no"] == 91067
    assert ("19th-legislature-1st-regular-session", "HCR-14") in store._rejected_acts(con)
    assert ("19th-legislature-1st-special-session", "HCR-10") not in store._rejected_acts(con)


def test_the_link_records_the_election_of_the_measure_it_matched():
    con = _con()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, title_text, path) VALUES (3410,"
        " '19th-legislature-1st-special-session', 1950, 'resolution', 'HCR-10',"
        " 'SESSIONS OF THE LEGISLATURE; ANNUAL SESSIONS AND COMPENSATION OF MEMBERS', 'a')"
    )
    index.link_referred_measures(con, LOG)
    row = con.execute("SELECT measure_year, measure_number, measure_special FROM acts WHERE id = 3410").fetchone()
    assert tuple(row) == (1951, 102, 1)


def test_a_copy_ending_on_its_results_vote_is_a_reprint(tmp_path):
    """Laws 1973, vol. 2, p. 1025 prints 1972's S.C.R. 1006 ending "104 YES—325,965 104 NO—173,642" and then 1972's
    H.C.R. 2003 again: the copy is a reprint, not a 1973 resolution (it had been linked to 1974's Prop 104 and dated
    by that election, and 1972's rejected Prop 105 is the original's)."""
    con = _con()
    s72, s73 = "30th-legislature-2nd-regular-session", "31st-legislature-1st-regular-session"
    vol = "session-laws-volume-2-chapters-136-to-end"
    page = tmp_path / "1973" / s73 / vol / "pages" / "p1025.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        "---\npage: 1025\n---\n\nLAWS OF ARIZONA 1983\n\nApproved by the Governor—April 24, 1972.\nFiled in the Office of"
        " the Secretary of State—April 24, 1972\n104 YES—325,965 104 NO—173,642\n\nHOUSE CONCURRENT RESOLUTION 2003\n"
        "A CONCURRENT RESOLUTION\n",
        encoding="utf-8",
    )
    con.execute("INSERT INTO volumes (session_slug, dir, year, node_id) VALUES (?, ?, 1973, '20916')", (s73, vol))
    title = (
        "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA RELATING TO CORPORATIONS;"
        " ABOLISHING THE CORPORATION COMMISSION; PROVIDING FOR A PUBLIC UTILITIES COMMISSION"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, title_text, path, node_id, page_first) VALUES"
        " (7357, ?, 1972, 'resolution', 'HCR-2003', ?, 'a', '252956', 1664),"
        " (7572, ?, 1973, 'resolution', 'HCR-2003', ?, 'b', '20916', 1025),"
        " (7589, ?, 1973, 'measure', 'MEASURE-1', 'x', 'c', '20916', 1007)",
        (s72, title, s73, title, s73),
    )
    index.link_referred_measures(con, LOG, tmp_path)
    assert con.execute("SELECT reprint_of FROM acts WHERE id = 7572").fetchone()[0] == 7357


def test_an_emergency_act_proposing_a_rejected_amendment_keeps_its_date_and_says_the_rejection():
    """Laws 1946, 3rd S.S., ch. 30 (H.B. 39): "AN ACT PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA, RELATING
    TO THE LEGISLATURE; CALLING A SPECIAL ELECTION FOR THE SUBMISSION OF THE SAME; ... AND DECLARING AN EMERGENCY",
    Proposition 108 of the 1946 special election, rejected 49,877 to 54,502. The act (the election it called) took
    effect; the amendment never did."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO ballot_measures (id, session_slug, year, number, election, yes, no, passed, description) VALUES"
        " (122, '18th-legislature-1st-regular-session', 1947, 108, '1946 Special', 49877, 54502, 0,"
        " 'Legislators; compensation')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, title_text, path, effective_kind, effective_date,"
        " measure_year, measure_number, measure_special, measure_link) VALUES (2886,"
        " '17th-legislature-3rd-special-session', 1946, 'act', '30', 'HB39', 'PROPOSING AN AMENDMENT TO THE"
        " CONSTITUTION OF ARIZONA, RELATING TO THE LEGISLATURE; CALLING A SPECIAL ELECTION FOR THE SUBMISSION OF THE"
        " SAME', 'a', 'emergency', '1946-09-30', 1947, 108, 1, 'pamphlet title')"
    )
    index.fix_referred_resolution_effective(con, LOG)
    index.fix_referred_resolution_effective(con, LOG)  # again: one note
    kind, day, note = con.execute("SELECT effective_kind, effective_date, effective_note FROM acts").fetchone()
    assert (kind, day) == ("emergency", "1946-09-30")
    assert note.startswith("Its measure was referred to the voters and rejected at the 1946 Special election"
                           " (Proposition 108, 49,877 yes, 54,502 no): the amendment to the constitution it proposed"
                           " never took effect")  # fmt: skip
