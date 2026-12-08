"""Three wrong facts a review of the week's changes found: a sponsor linked across chambers, a rejected act's delayed
section still dated, and a full-name find whose summary counted no sessions."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _member(mid: int, name: str) -> dict:
    sk, nk = index.name_keys(name)
    return {"id": mid, "surname_key": sk, "name_key": nk, "district": 1, "from": None}


def test_a_surname_two_members_of_the_sponsor_s_chamber_bear_is_not_given_to_the_other_chamber_s_namesake():
    rosters = {
        "house": [_member(1, "Smith, John"), _member(2, "Smith, Mary"), _member(3, "Jones, Al")],
        "senate": [_member(10, "Smith, Robert"), _member(11, "Brown, Ed")],
    }
    for printed in ("SMITH", "Smith"):
        s = {"name": printed, "role": "prime", "chamber": None}
        assert index._bill_file_sponsor_member(s, "house", rosters, {}, 1985) == (None, "house", False)
    # a surname only the other chamber bears still goes there
    s = {"name": "BROWN", "role": "prime", "chamber": None}
    assert index._bill_file_sponsor_member(s, "house", rosters, {}, 1985) == (11, "senate", False)


def test_a_rejected_referred_act_s_delayed_section_takes_no_date_either():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, path, session_slug, year, kind, chapter, effective_kind, effective_date, measure_year,"
        " measure_number, measure_link) VALUES (1, 'p', 's2017', 2017, 'act', '139', 'general', '2017-08-09', 2019, 305,"
        " 'referendum')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, eff_kind, eff_date)"
        " VALUES (1, '4', 'amend', '15-2402', 'delayed', '2018-07-01')"
    )
    con.execute("INSERT INTO act_sections (act_id, act_section, action, section) VALUES (1, '1', 'amend', '15-2401')")
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed)"
        " VALUES ('s2019', 2019, 305, '2018 General', 100, 500, 0)"
    )
    assert index._clear_rejected_act_dates(con) == 1
    got = sorted(con.execute("SELECT section, effective, effective_kind FROM events").fetchall())
    assert got == [("15-2401", None, "rejected"), ("15-2402", None, "rejected")]


def test_a_person_found_by_their_full_name_counts_their_sessions_in_the_summary():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for slug, year in (("38th-legislature-1st-regular-session", 1987), ("38th-legislature-2nd-regular-session", 1988)):
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, district, surname_key, name_key)"
            " VALUES (?, ?, 'senate', 'Denny, Bob', 4, ?, ?)",
            (slug, year, *index.name_keys("Denny, Bob")),
        )
    con.execute(
        "INSERT INTO persons (id, key, name, full_name, full_name_key)"
        " VALUES (1, 'denny-bob', 'Bob Denny', 'Robert Marion Denny', 'robert marion denny')"
    )
    con.execute("INSERT INTO person_members (member_id, person_id, legislature) SELECT id, 1, 38 FROM members")
    res = store.find_person(con, "Robert Marion Denny")["result"]
    assert [m["year"] for m in res["members"]] == [1987, 1988]
    s = res["summary"]
    assert (s["sessions_as_member"], s["first_year"], s["last_year"]) == (2, 1987, 1988)


def _override_rows(para: list[str], yes: int, no: int, chamber: str, head: str) -> list[tuple]:
    names = lambda prefix, n: ", ".join(f"{prefix}{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    lines = [head, "", *para, "", f"AYES {yes}: " + names("A", yes), "", f"NAYS {no}: " + names("N", no), ""]
    return [(100, "2005-04-25", None, s) for s in lines]


def test_an_override_short_of_two_thirds_fails_though_its_motion_says_pass():
    from azlex_tools.journals import journal_votes

    for para in (
        [
            "Motion by Mr. Smith that House Bill 2002, which passed the House on March 3, become law notwithstanding"
            " the Governor's veto.",
            "The roll call vote was as follows:",
        ],
        ["The question being, shall House Bill 2002 pass, the Governor's veto notwithstanding?", "The vote was as follows:"],
    ):
        rows = _override_rows(para, 35, 25, "house", "BUSINESS ON THE SPEAKER'S DESK")
        got = [(v["measure"], v["motion"], v["outcome"]) for v in journal_votes.parse(rows, "house", 2005)]
        assert got == [("HB2002", "veto override", "failed")]  # 35 of the 40 needed


def test_a_veto_be_overridden_is_an_override():
    from azlex_tools.journals import journal_votes

    para = [
        "Senator Smith moved that the Governor's veto of Senate Bill 1002 be overridden.",
        "The roll call vote was as follows:",
    ]
    rows = _override_rows(para, 18, 12, "senate", "THIRD READING OF BILLS")
    got = [(v["measure"], v["motion"], v["outcome"]) for v in journal_votes.parse(rows, "senate", 2005)]
    assert got == [("SB1002", "veto override", "failed")]  # 18 of the 20 needed
