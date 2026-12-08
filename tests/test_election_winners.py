import sqlite3

from azlex_tools import index
from azlex_tools.elections import canvass_results


def seated(election_year):
    """The session an election seated: where its canvass is filed once that session has a folder."""
    return canvass_results.session_for(election_year)[1]


def _db(rows, members=(), beside=None, status=None, officials=()):
    """Election rows, each beside the session its election seated, or all beside ``beside``; ``officials`` (year,
    body, office, name) as the volumes' front matter lists them."""
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for year, body, office, name, *district in officials:
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, district) VALUES ('s', ?, ?, ?, ?, ?)",
            (year, body, office, name, district[0] if district else None),
        )
    for m in members:
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, district, note)"
            " VALUES (?,?,?,?,?,?,?,?,?)", m)  # fmt: skip
        con.execute("INSERT INTO person_members (person_id, member_id) VALUES (?, ?)", (m[0], m[0]))
    for i, r in enumerate(rows, 1):
        election, office, district, party, cand, votes, winner, member_id = r[:8]
        write_in = int(party is None)  # a write-in: no party, its figure unchecked
        ey = int(election[:4])
        con.execute(
            "INSERT INTO election_results (id, session_slug, year, election, election_year, office, district, party,"
            " candidate, write_in, winner, votes, checked, member_id, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (i, beside or seated(ey), 2025, election, ey, office, district, party, cand, write_in, winner, votes,
             1 - write_in, member_id, status),
        )  # fmt: skip
    index._fill_winners(con)
    return {
        (e[5:], c): (w, by) for e, c, w, by in con.execute("SELECT election, candidate, winner, winner_by FROM election_results")
    }


def test_winners_the_canvass_leaves_unmarked_are_filled_from_the_roster_the_general_and_the_votes():
    got = _db(
        [
            ("2024 General", "State Senator", 4, "REP", "Werner", 76079, 0, 1),
            ("2024 General", "State Senator", 4, "DEM", "Marsh", 70614, 0, None),
            ("2024 Primary", "State Senator", 4, "REP", "Werner", 20000, 0, None),
            ("2024 Primary", "State Senator", 4, "REP", "Other", 10000, 0, None),
            ("2024 General", "U.S. Representative in Congress", 6, "REP", "Ciscomani", 215596, 0, None),
            ("2024 General", "U.S. Representative in Congress", 6, "DEM", "Engel", 204774, 0, None),
            ("2024 General", "Corporation Commissioner", None, "REP", "Thompson", 900000, 0, None),
        ],
        members=[(1, seated(2024), 2025, "senate", "Carine Werner", "WERNER", "WERNERCARINE", 4, None)],
    )
    assert got["General", "Werner"] == (1, "roster") and got["Primary", "Werner"] == (1, "general")
    assert got["General", "Marsh"] == (0, None) and got["Primary", "Other"] == (0, None)
    assert got["General", "Ciscomani"] == (1, "votes") and got["General", "Engel"] == (0, None)
    assert got["General", "Thompson"] == (0, None)  # no officials list of the next term: not guessed


def test_a_canvass_mark_is_kept_and_a_later_appointee_on_the_roster_is_not_a_winner():
    got = _db(
        [
            ("2022 General", "State Representative", 13, "REP", "Harris", 43829, 1, None),
            ("2022 General", "State Representative", 13, "DEM", "Pawlik", 47166, 1, None),
            ("2022 General", "State Representative", 13, "REP", "Willoughby", 43559, 0, 2),
        ],
        members=[(2, seated(2022), 2025, "house", "Julie Willoughby", "WILLOUGHBY", "WILLOUGHBYJULIE", 13, "Appointed 5/5/23")],
    )
    assert got["General", "Harris"] == (1, "canvass") and got["General", "Pawlik"] == (1, "canvass")
    assert got["General", "Willoughby"] == (0, None)


def test_no_roster_winner_in_a_recall_or_beside_the_one_senate_winner():
    """2011 recall, SD18: Pearce sat before the recall and lost it; the roster must not make him a second winner."""
    got = _db(
        [
            ("2011 Recall", "State Senator", 18, "REP", "Jerry Lewis", 9090, 1, None),
            ("2011 Recall", "State Senator", 18, "REP", "Russell Pearce", 7801, 0, 3),
            ("2012 General", "State Senator", 9, "DEM", "Winner", 40000, 1, None),
            ("2012 General", "State Senator", 9, "REP", "Seated", 30000, 0, 4),
            ("2012 General", "State Representative", 9, "DEM", "Marked", 40000, 1, None),
            ("2012 General", "State Representative", 9, "DEM", "Second", 39000, 0, 5),
        ],
        members=[
            (3, seated(2011), 2025, "senate", "Russell Pearce", "PEARCE", "PEARCERUSSELL", 18, None),
            (4, seated(2012), 2025, "senate", "Some Seated", "SEATED", "SEATEDSOME", 9, None),
            (5, seated(2012), 2025, "house", "Some Second", "SECOND", "SECONDSOME", 9, None),
        ],
    )
    assert got["Recall", "Jerry Lewis"] == (1, "canvass") and got["Recall", "Russell Pearce"] == (0, None)
    assert got["General", "Seated"] == (0, None)  # the Senate's one seat is taken
    assert got["General", "Second"] == (1, "roster")  # the House's second seat


def test_an_incumbent_who_lost_is_no_winner_while_the_canvass_is_filed_beside_the_election_years_session():
    """2026's general before 2027's session has a folder: the canvass is filed beside the 57th Legislature's second
    session, whose roster is the incumbents'. One who lost a race the reading left unmarked must not be filled in,
    by the member's own entry or by the person's seat in that legislature."""
    own_year = "57th-legislature-2nd-regular-session"
    rows = [
        ("2026 General", "State Senator", 4, "REP", "Incumbent", 40000, 0, 1),
        ("2026 General", "State Senator", 4, "DEM", "Challenger", 45000, 0, None),
        ("2026 General", "State Representative", 4, "REP", "Sitting", 38000, 0, 2),
        ("2026 General", "State Representative", 4, "DEM", "Newcomer", 44000, 1, None),
        ("2026 General", "State Representative", 4, "DEM", "Another", 43000, 0, None),
    ]
    members = [
        (1, own_year, 2026, "senate", "Some Incumbent", "INCUMBENT", "INCUMBENTSOME", 4, None),
        (2, "57th-legislature-1st-regular-session", 2025, "house", "Some Sitting", "SITTING", "SITTINGSOME", 4, None),
    ]
    got = _db(rows, members, beside=own_year)
    assert got["General", "Incumbent"] == (0, None) and got["General", "Sitting"] == (0, None)
    # the Senate race is one seat with every figure checked: the canvass's own votes name the winner
    assert got["General", "Challenger"] == (1, "votes") and got["General", "Newcomer"] == (1, "canvass")
    # once the session the election seated has its roster, a member on it is filled in wherever the canvass is filed
    won = (3, seated(2026), 2027, "senate", "Some Incumbent", "INCUMBENT", "INCUMBENTSOME", 4, None)
    got = _db([(*rows[0][:7], 3), *rows[1:]], [won, members[1]], beside=seated(2026))
    assert got["General", "Incumbent"] == (1, "roster") and got["General", "Sitting"] == (0, None)


def test_an_unofficial_count_marks_no_winner_and_is_evidence_of_none():
    got = _db(
        [
            ("2026 General", "Secretary of State", None, "DEM", "Ahead", 1401312, 0, None),
            ("2026 General", "Secretary of State", None, "REP", "Behind", 1112383, 0, None),
            ("2026 General", "State Senator", 4, "REP", "Incumbent", 40000, 0, 1),
            ("2026 Primary", "State Senator", 4, "REP", "Incumbent", 9000, 0, None),
        ],
        members=[(1, seated(2026), 2027, "senate", "Some Incumbent", "INCUMBENT", "INCUMBENTSOME", 4, None)],
        status="unofficial",
    )
    assert set(got.values()) == {(0, None)}


def test_a_far_behind_write_in_does_not_block_the_votes_and_a_house_primary_takes_two_nominees():
    got = _db(
        [
            ("2018 General", "Secretary of State", None, "DEM", "Hobbs", 1176384, 0, None),
            ("2018 General", "Secretary of State", None, "REP", "Gaynor", 1156532, 0, None),
            ("2018 General", "Secretary of State", None, None, "Novoa", 169, 0, None),
            ("2024 Primary", "State Representative", 1, "DEM", "Smith", 20000, 1, None),
            ("2024 Primary", "State Representative", 1, "DEM", "Ruby", 19000, 0, None),
            ("2024 General", "State Representative", 1, "DEM", "Ruby", 40911, 0, None),
            ("2024 General", "State Representative", 1, "DEM", "Smith", 40000, 0, None),
        ]
    )
    assert got["General", "Hobbs"] == (1, "votes")
    assert got["Primary", "Smith"] == (1, "canvass") and got["Primary", "Ruby"] == (1, "general")


CC = "Corporation Commission"


def test_a_commission_race_only_a_later_list_would_confirm_is_left_unmarked_and_says_so():
    """1974: no 1975 list is held; the 1976 list has Garfield, but a later list names no winner."""
    office = "Corporation Commissioner (Term ending the 1st Monday in January, 1979)"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO officials (session_slug, year, body, office, name) VALUES ('s', 1976, ?, 'Commissioner', 'ERNEST GARFIELD')",
        (CC,),
    )
    for i, (party, cand, votes) in enumerate([("REP", "Ernest Garfield", 266682), ("DEM", 'R. C. "Bob" Field', 248485)], 1):
        con.execute(
            "INSERT INTO election_results (id, session_slug, year, election, election_year, office, party, candidate,"
            " votes, checked) VALUES (?, ?, 1975, '1974 General', 1974, ?, ?, ?, ?, 1)",
            (i, seated(1974), office, party, cand, votes),
        )
    out = index._fill_winners(con)
    got = con.execute("SELECT DISTINCT winner, race_note FROM election_results").fetchall()
    assert got == [(0, "The canvass marks no winner, and no list of the next term's officials is in the index to confirm "
                       "the most votes; a later list (1976) is not used to name a winner.")]  # fmt: skip
    assert out["races_without_the_next_terms_list"] == 1


def test_a_corporation_commission_race_takes_its_seats_by_the_votes_where_the_next_officials_list_bears_them_out():
    """1978: Akers won the one seat; Ahearn lost, though the 1979 list also names him (appointed later). 2020: three
    seats, the most one party ran, all three on 2021's list (an accent and a nickname aside)."""
    office = "Corporation Commissioner (Term Expiring First Monday in January, 1985)"
    got = _db(
        [
            ("1978 General", office, None, "REP", "Stan Akers", 251944, 0, None),
            ("1978 General", office, None, "DEM", "John Ahearn", 238549, 0, None),
            ("1978 General", office, None, "LBT", "Aaron Leonard", 21093, 0, None),
            ("2020 General", "Corporation Commissioner", None, "DEM", "Anna Tovar", 1450194, 0, None),
            ("2020 General", "Corporation Commissioner", None, "REP", "Lea Marquez Peterson", 1449963, 0, None),
            ("2020 General", "Corporation Commissioner", None, "REP", 'James "Jim" O\'Connor', 1434236, 0, None),
            ("2020 General", "Corporation Commissioner", None, "REP", "Eric Sloan", 1379804, 0, None),
            ("2020 General", "Corporation Commissioner", None, "DEM", 'William "Bill" Mundell', 1295836, 0, None),
            ("2020 General", "Corporation Commissioner", None, "DEM", "Shea Stanfield", 1264909, 0, None),
        ],
        officials=[
            (1979, CC, "Chairman", "BUD TIMS"), (1979, CC, "Commissioner", "JIM WEEKS"),
            (1979, CC, "Commissioner", "STAN AKERS"), (1979, CC, "Commissioner", "JOHN AHEARN"),
            (2021, CC, "Chairman", "LEA MÁRQUEZ PETERSON"), (2021, CC, "Commissioner", "JIM O'CONNOR"),
            (2021, CC, "Commissioner", "ANNA TOVAR"), (2021, CC, "Commissioner", "SANDRA KENNEDY"),
        ],
    )  # fmt: skip
    assert got["General", "Stan Akers"] == (1, "votes and officials")
    assert got["General", "John Ahearn"] == (0, None) and got["General", "Aaron Leonard"] == (0, None)
    won = {c for (_, c), (w, by) in got.items() if w and by == "votes and officials"} - {"Stan Akers"}
    assert won == {"Anna Tovar", "Lea Marquez Peterson", 'James "Jim" O\'Connor'}


def test_a_race_whose_winner_is_not_read_is_left_unmarked():
    """1974: the Commission's term to 1981 is read as Morales's row alone, and the Governor's as Russ Williams's;
    the next lists hold Tims and Castro. A one-seat Senate race whose one row is not the roster's member (1988 SD4)
    and a House race of two rows neither of whom is seated (1976 LD12) are left too. Bob Corbin is ROBERT K. CORBIN."""
    got = _db(
        [
            ("1974 General", "Corporation Commissioner (Term ending the 1st Monday in January, 1981)", None, "DEM",
             "Hector A. Morales", 240281, 0, None),
            ("1974 General", "Governor", None, "REP", "Russ Williams", 273674, 0, None),
            ("1978 General", "Attorney General", None, "REP", "Bob Corbin", 260564, 0, None),
            ("1978 General", "Attorney General", None, "DEM", "Ted M. Martinez", 186168, 0, None),
            ("1988 General", "State Senator", 4, "REP", "Brenda Udall", 13109, 0, None),
            ("1976 General", "State Representative", 12, "DEM", "Cauthorn, Jo", 12667, 0, None),
            ("1976 General", "State Representative", 12, "REP", "Oswalt, John", 11667, 0, None),
            ("1988 General", "U.S. Senator", None, "NAL", "Ed Finkelstein", 5195, 0, None),
            ("1988 General", "U.S. Representative in Congress", 1, "DEM", "John M. Fillmore", 71388, 0, None),
            ("1996 General", "U.S. Representative in Congress", 1, "REP", "Salmon", 135634, 0, None),
            ("1996 General", "U.S. Representative in Congress", 1, "DEM", "Cox", 89738, 0, None),
        ],
        members=[
            (1, seated(1988), 1989, "senate", "Hardt, A. V. “Bill”", "HARDT", "HARDTBILL", 4, None),
            (2, seated(1976), 1977, "house", "Goodwin, Thomas N", "GOODWIN", "GOODWINTHOMAS", 12, None),
            (3, seated(1976), 1977, "house", "Kromko, John", "KROMKO", "KROMKOJOHN", 12, None),
        ],
        officials=[
            (1976, CC, "Commissioner", "ERNEST GARFIELD"), (1976, CC, "Commissioner", "BUD TIMS"),
            (1976, None, "Governor", "RAUL H. CASTRO"), (1979, None, "Attorney General", "ROBERT K. CORBIN"),
            (1989, "Congress", "Senator", "DENNIS DeCONCINI"), (1989, "Congress", "Senator", "JOHN McCAIN"),
            (1997, "Congress", "Representative", "MATT SALMON", 1), (1989, "Congress", "Representative", "JOHN J. RHODES III", 1),
        ],
    )  # fmt: skip
    assert got["General", "Ed Finkelstein"] == (0, None) and got["General", "John M. Fillmore"] == (0, None)
    assert got["General", "Salmon"] == (1, "votes")  # the surname alone, as 1996's pages print it
    assert got["General", "Hector A. Morales"] == (0, None) and got["General", "Russ Williams"] == (0, None)
    assert got["General", "Brenda Udall"] == (0, None)
    assert got["General", "Cauthorn, Jo"] == (0, None) and got["General", "Oswalt, John"] == (0, None)
    assert got["General", "Bob Corbin"] == (1, "votes")


def test_a_general_elections_president_is_the_states_plurality_and_a_preference_election_marks_none():
    got = _db(
        [
            ("1996 General", "President of the United States", None, "DEM", "Clinton", 653288, 0, None),
            ("1996 General", "President of the United States", None, "REP", "Dole", 622073, 0, None),
            ("1996 General", "President of the United States", None, "RPA", "Perot", 112072, 0, None),
            ("2000 Presidential Preference", "President of the United States", None, "REP", "John McCain", 193708, 0, None),
            ("2000 Presidential Preference", "President of the United States", None, "REP", "George W. Bush", 115115, 0, None),
        ]
    )
    assert got["General", "Clinton"] == (1, "votes") and got["General", "Dole"] == (0, None)
    assert got["Presidential Preference", "John McCain"] == (0, None)


def test_an_election_says_whether_every_legislative_district_is_read():
    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    rows = [("2024 General", 2024, o, d, "x") for d in range(1, 31) for o in ("State Senator", "State Representative")]
    rows += [("1980 General", 1980, "State Senator", 6, "Getzwiller"), ("1980 General", 1980, "U.S. Senator", None, "Goldwater")]
    rows += [("2012 Recount", 2012, "State Representative", 9, "y")]
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate, checked)"
        " VALUES ('s', 0, ?, ?, ?, ?, ?, 1)",
        rows,
    )
    store._PARTS_CACHE.clear()
    got = store.get_election_results(con, year=1980)
    parts = got["coverage"]["election_parts"]
    assert parts["2024 General"]["complete"] is True and parts["2012 Recount"]["complete"] is None
    general_1980 = {k: parts["1980 General"][k] for k in ("races", "legislative_districts", "complete")}
    assert general_1980 == {"races": 2, "legislative_districts": {"State Senator": 1, "State Representative": 0},
                            "complete": False}  # fmt: skip
    # what complete covers, and the district races the index lacks (all four House districts, 29 and 30 legislative)
    assert "not the U.S. House races" in parts["1980 General"]["complete_covers"]
    assert len(parts["1980 General"]["districts_lacking"]) == 4 + 29 + 30 and "complete_covers" not in parts["2012 Recount"]
    assert any(c["code"] == "parser_recall" and "1980 General" in c["text"] for c in got["caveats"])


def test_a_candidate_with_a_members_surname_and_another_given_name_is_not_that_member():
    # 2026 LD13: Janet Weninger ran for the House seat of the member Jeff Weninger; a misread surname still links
    import sqlite3

    from azlex_tools.index import SCHEMA, _near_member, name_keys

    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    for i, name in enumerate(("Jeff Weninger", "Rosanna Gabaldón"), 1):
        sk, nk = name_keys(name)
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, district, name, surname_key, name_key) VALUES (?, 's', 2026, 'house', 13, ?, ?, ?)",
            (i, name, sk, nk),
        )
    assert _near_member(con, "Janet Weninger", "house", 13, ("s",)) is None
    assert _near_member(con, "J. Weninger", "house", 13, ("s",)) == 1
    assert _near_member(con, "Rosanna Gabaldén", "house", 13, ("s",)) == 2


def test_a_general_no_one_won_has_no_winner_though_the_plurality_holds_the_office_next():
    """1990's Governor: Symington led Goddard by 4,293 short of the majority then required, and won the runoff of 1991;
    the 1991 list has him Governor, but the general elected no one."""
    got = _db(
        [
            ("1990 General", "Governor", None, "DEM", "Terry Goddard", 519691, 0, None),
            ("1990 General", "Governor", None, "REP", "Fife Symington", 523984, 0, None),
            ("1990 General", "Secretary of State", None, "DEM", "Richard Mahoney", 591664, 0, None),
            ("1990 General", "Secretary of State", None, "REP", "Ray Rottas", 418361, 0, None),
        ],
        officials=[(1991, None, "Governor", "FIFE SYMINGTON"), (1991, None, "Secretary of State", "RICHARD MAHONEY")],
    )
    assert got["General", "Fife Symington"] == (0, None) and got["General", "Terry Goddard"] == (0, None)
    assert got["General", "Richard Mahoney"] == (1, "votes")
    assert "runoff" in index.NO_WINNER["1990 General", "Governor"]


def test_a_general_left_without_a_winner_says_why_and_never_names_the_top_row_read():
    """1974's Mine Inspector: Romero's row is unread, McCutchan's alone is read; no 1975 list is held, and the 1976
    list (Romero) can follow the next election, so it names no one, but it withholds McCutchan's mark. 1990's
    Superintendent: the 1991 list's Bishop is not among the rows. 1988's SD4: the roster's Hardt is not among them.
    1988's U.S. Senate: the list names both Senators. 1990's Governor: the runoff. A race whose holder is among the
    rows, or that no list names, gets no note."""
    from azlex_mcp import store

    rows = [
        ("1974 General", "State Mine Inspector", None, "REP", "Verne McCutchan", 246218),
        ("1990 General", "Superintendent of Public Instruction", None, "REP", "Bob Miller", 462499),
        ("1988 General", "State Senator", 4, "REP", "Brenda Udall", 13109),
        ("1988 General", "U.S. Senator", None, "NAL", "Ed Finkelstein", 5195),
        ("1990 General", "Governor", None, "REP", "Fife Symington", 523984),
        ("1990 General", "Governor", None, "DEM", "Terry Goddard", 519691),
        ("1986 General", "State Treasurer", None, "REP", "Ray Rottas", 429614),
        ("1986 General", "State Treasurer", None, "DEM", "Mike Morgan", 429614),
    ]
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, district) VALUES"
        " (1, ?, 1989, 'senate', 'Hardt, A. V. “Bill”', 'hardt', 'a v hardt', 4)",
        (seated(1988),),
    )
    for o in [(1976, None, "State Mine Inspector", "BERT ROMERO"), (1989, "Congress", "Senator", "DENNIS DeCONCINI"),
              (1989, "Congress", "Senator", "JOHN McCAIN"), (1991, None, "Governor", "FIFE SYMINGTON"),
              (1987, None, "State Treasurer", "RAY ROTTAS"), (1991, None, "Superintendent of Public Instruction",
              "C. DIANE BISHOP")]:  # fmt: skip
        con.execute("INSERT INTO officials (session_slug, year, body, office, name) VALUES ('s', ?, ?, ?, ?)", o)
    for i, (election, office, district, party, cand, votes) in enumerate(rows, 1):
        ey = int(election[:4])
        con.execute(
            "INSERT INTO election_results (id, session_slug, year, election, election_year, office, district, party,"
            " candidate, votes, checked) VALUES (?,?,?,?,?,?,?,?,?,?,1)",
            (i, seated(ey), ey + 1, election, ey, office, district, party, cand, votes),
        )
    out = index._fill_winners(con)
    notes = {o: n for o, n in con.execute("SELECT DISTINCT office, race_note FROM election_results")}
    assert notes["State Mine Inspector"] == (
        "A candidate's row in this race could not be read from the canvass, so no winner is marked; no list of the "
        "next term's officials is in the index to say who won."
    )
    assert con.execute("SELECT winner FROM election_results WHERE candidate = 'Verne McCutchan'").fetchone()[0] == 0
    assert notes["Superintendent of Public Instruction"] == (
        "A candidate's row in this race could not be read from the canvass, so no winner is marked; the next term's "
        "holder (C. Diane Bishop, from the officials list) is not among the rows read."
    )
    assert "(A. V. Hardt, from the roster of the Legislature the election seated)" in notes["State Senator"]
    assert "none of the next term's holders of the office (Dennis DeConcini and John McCain" in notes["U.S. Senator"]
    assert notes["Governor"] == index.NO_WINNER["1990 General", "Governor"]
    assert notes["State Treasurer"] is None  # a tie, Rottas among the rows: no winner, and no note
    assert out["races_noted_without_winner"] == 5
    store._PARTS_CACHE.clear()
    got = store.get_election_results(con, year=1974)
    assert [r["race_note"] for r in got["result"]["candidates"]] == [notes["State Mine Inspector"]]
    assert any("1974 General, State Mine Inspector: A candidate's row" in c["text"] for c in got["caveats"])
    assert "race_note" not in store.get_election_results(con, year=1986)["result"]["candidates"][0]


def test_an_elections_canvass_beside_two_sessions_is_read_once_from_the_one_it_chose(tmp_path):
    """The 2026 general's canvass was left beside the 57th Legislature's 2nd regular session and written again beside
    the 58th's 1st: Cody Reim (REP, LD3, 72,895) stored twice. The chosen session's copy is read; the other's rows are
    skipped and counted."""
    import json

    row = {"race": "STATE REPRESENTATIVE - DISTRICT NO. 3", "party": "REP", "name": "Cody Reim", "write_in": False,
           "winner": True, "votes": 72895, "counties": {"Maricopa": 72895}, "page": 1, "checks": None, "read": "ocr"}  # fmt: skip
    results = tmp_path / "r.jsonl"
    results.write_text(json.dumps({"file": "2026_General_Canvass.pdf", **row}))
    root = tmp_path / "ars"
    for y, slug in ((2026, "57th-legislature-2nd-regular-session"), (2027, "58th-legislature-1st-regular-session")):
        d = root / str(y) / slug
        d.mkdir(parents=True)
        (d / canvass_results.OUT_NAME).write_text(canvass_results.render(slug, y, [{
            "election": "2026 General", "office": "State Representative", "district": 3, "party": "REP",
            "candidate": "Cody Reim", "write_in": False, "winner": True, "votes": 72895, "counties": {"Maricopa": 72895},
            "checked": True, "checks": None, "page": 1, "read": "ocr", "source_url": None}]))  # fmt: skip
    skipped: dict[str, int] = {}
    got = [(y, slug, len(rows)) for y, slug, rows, *_ in index._election_files(root, None, skipped) if rows]
    assert got == [(2027, "58th-legislature-1st-regular-session", 1)]
    assert skipped == {"2026 General beside 57th-legislature-2nd-regular-session": 1}


def _indexed(tmp_path, rows, members):
    """``rows`` (election, office, district, party, candidate, votes, winner) written beside the session each
    election seated and indexed with ``members`` (id, session, chamber, name, district, note) on the rosters."""
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for mid, slug, chamber, name, district, note in members:
        sk, nk = index.name_keys(name)
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, district, note)"
            " VALUES (?,?,?,?,?,?,?,?,?)", (mid, slug, int(slug[:2]) * 2 + 1911, chamber, name, sk, nk, district, note))  # fmt: skip
        con.execute("INSERT OR IGNORE INTO sessions (slug) VALUES (?)", (slug,))
    root = tmp_path / "ars"
    by: dict = {}
    for election, office, district, party, cand, votes, winner in rows:
        y, slug = canvass_results.session_for(int(election[:4]))
        by.setdefault((y, slug), []).append({
            "election": election, "office": office, "district": district, "party": party, "candidate": cand,
            "write_in": False, "winner": bool(winner), "votes": votes, "counties": {"Pima": votes}, "checked": True,
            "checks": None, "page": 1, "read": "ocr", "source_url": None})  # fmt: skip
    for (y, slug), rs in by.items():
        (root / str(y) / slug).mkdir(parents=True)
        (root / str(y) / slug / canvass_results.OUT_NAME).write_text(canvass_results.render(slug, y, rs))
    index.index_election_results(con, root, lambda *_: None)
    return {
        (e[5:], c): (w, by, mid, note)
        for e, c, w, by, mid, note in con.execute(
            "SELECT election, candidate, winner, winner_by, member_id, race_note FROM election_results"
        )
    }


def test_a_given_name_chooses_between_namesakes_and_never_rules_the_one_member_out(tmp_path):
    """1982 HD1: "Jerry Everall" is the 36th's "Everall, H. Gerard"; the given names kept him unlinked and the race had
    one winner (Aldridge 17,455) of two, Everall's 18,292 unmarked. Not the sessions before: a newcomer is not the
    namesake who sat there (2026 LD13's Janet Weninger is not Jeff Weninger), nor one of two of a surname in the race."""
    leg36, leg35 = "36th-legislature-1st-regular-session", "35th-legislature-1st-regular-session"
    got = _indexed(
        tmp_path,
        [
            ("1982 General", "State Representative", 1, "REP", "Jerry Everall", 18292, 0),
            ("1982 General", "State Representative", 1, "REP", "Gene Aldridge", 17455, 1),
            ("1982 General", "State Representative", 1, "DEM", "Other Person", 9000, 0),
            ("1982 General", "State Representative", 2, "REP", "Janet Weninger", 9000, 0),
            ("1982 General", "State Representative", 3, "REP", "Ann Smith", 9000, 0),
            ("1982 General", "State Representative", 3, "DEM", "Bob Smith", 8000, 0),
        ],
        [
            (1, leg36, "house", "Everall, H. Gerard", 1, None),
            (2, leg36, "house", "Aldridge, Gene", 1, None),
            (3, leg35, "house", "Weninger, Jeff", 2, None),
            (4, leg36, "house", "Smith, Carl", 3, None),
        ],
    )
    assert got["General", "Jerry Everall"][:3] == (1, "roster", 1)
    assert got["General", "Gene Aldridge"][:2] == (1, "canvass")
    assert got["General", "Janet Weninger"][2] is None
    assert got["General", "Ann Smith"][2] is None and got["General", "Bob Smith"][2] is None


def test_a_seat_won_and_not_taken_is_noted_and_a_seated_primary_candidate_is_the_nominee(tmp_path):
    """1996 HD15: Ned King won, died, and Mike Gleason was appointed to succeed him: the winner, and a race note. 1992
    HD4: E. C. "Polly" Rosenbaum, top Democrat in the primary, on the 41st's roster, her general row unread."""
    leg43, leg41 = "43rd-legislature-1st-regular-session", "41st-legislature-1st-regular-session"
    got = _indexed(
        tmp_path,
        [
            ("1996 General", "State Representative", 15, "REP", "Jerry Overton", 30430, 1),
            ("1996 General", "State Representative", 15, "REP", "Ned King", 28368, 0),
            ("1996 General", "State Representative", 15, "DEM", "Cuker", 19988, 0),
            ("1992 Primary", "State Representative", 4, "DEM", 'E. C. "Polly" Rosenbaum', 12819, 0),
            ("1992 Primary", "State Representative", 4, "DEM", "Jack A. Brown", 11940, 1),
            ("1992 Primary", "State Representative", 4, "DEM", "Third Man", 3000, 0),
        ],
        [
            (1, leg43, "house", "Overton, Jerry", 15, None),
            (2, leg43, "house", "Gleason, Mike", 15, 'appointed to succeed Edwin "Ned" H. King, Jr. (died); seated 1996-12-10'),
            (3, leg41, "house", "Rosenbaum, E. C. “Polly”", 4, None),
            (4, leg41, "house", "Brown, Jack A", 4, None),
        ],
    )
    w, by, _, note = got["General", "Ned King"]
    assert (w, by) == (1, "votes")
    assert note == (
        "Ned King won but is not on the 43rd Legislature's roster in this seat: it has Mike Gleason appointed to succeed"
        ' Edwin "Ned" H. King, Jr. (died), seated 1996-12-10.'
    )
    assert got["General", "Jerry Overton"][3] == note
    assert got["Primary", 'E. C. "Polly" Rosenbaum'][:2] == (1, "roster")
    assert got["Primary", "Third Man"][:2] == (0, None)


def test_a_corporation_commission_primary_has_as_many_nominees_a_party_as_the_general_elects():
    """2020: three Commission seats; the primary's Tovar (531,599), Mundell, Stanfield, Sloan, Marquez Peterson and
    O'Connor are each their party's candidate in the general, where only Mundell and O'Connor were marked."""
    cc = "Corporation Commissioner"
    got = _db([
        ("2020 General", cc, None, "DEM", "Anna Tovar", 1450194, 0, None),
        ("2020 General", cc, None, "DEM", 'William "Bill" Mundell', 1295836, 0, None),
        ("2020 General", cc, None, "DEM", "Shea Stanfield", 1264909, 0, None),
        ("2020 General", cc, None, "REP", "Lea Marquez Peterson", 1449963, 0, None),
        ("2020 General", cc, None, "REP", 'James "Jim" O\'Connor', 1434236, 0, None),
        ("2020 General", cc, None, "REP", "Eric Sloan", 1379804, 0, None),
        ("2020 Primary", cc, None, "DEM", "Anna Tovar", 531599, 0, None),
        ("2020 Primary", cc, None, "DEM", 'William "Bill" Mundell', 416203, 0, None),
        ("2020 Primary", cc, None, "DEM", "Shea Stanfield", 406165, 0, None),
        ("2020 Primary", cc, None, "REP", "Eric Sloan", 517054, 0, None),
        ("2020 Primary", cc, None, "REP", "Lea Marquez Peterson", 456271, 0, None),
        ("2020 Primary", cc, None, "REP", 'James "Jim" O\'Connor', 455440, 1, None),
        ("2020 Primary", cc, None, "REP", "Not Nominated", 100, 0, None),
    ])  # fmt: skip
    for name in ("Anna Tovar", 'William "Bill" Mundell', "Shea Stanfield", "Eric Sloan", "Lea Marquez Peterson"):
        assert got["Primary", name] == (1, "general"), name
    assert got["Primary", 'James "Jim" O\'Connor'] == (1, "canvass")
    assert got["Primary", "Not Nominated"] == (0, None)


def test_a_one_seat_primary_still_has_one_nominee_a_party():
    got = _db([
        ("2020 General", "State Senator", 9, "REP", "Ann Lee", 50000, 0, None),
        ("2020 Primary", "State Senator", 9, "REP", "Ann Lee", 9000, 1, None),
        ("2020 Primary", "State Senator", 9, "REP", "Bo Lee", 8000, 0, None),
    ])  # fmt: skip
    assert got["Primary", "Bo Lee"] == (0, None)


def test_a_special_primary_s_nominees_are_its_special_general_s_candidates():
    """2025: CD7's special primary (Grijalva 38,679, Butierez 11,121, Quintana 42) and the special general, "2025
    Special", where each is the party's candidate."""
    cd = "U.S. Representative in Congress"
    got = _db([
        ("2025 Special", cd, 7, "DEM", "Adelita Grijalva", 70148, 1, None),
        ("2025 Special", cd, 7, "REP", "Daniel Francis Butierez Sr.", 29944, 0, None),
        ("2025 Special", cd, 7, "GRN", "Eduardo Quintana", 1118, 0, None),
        ("2025 Special Primary", cd, 7, "DEM", "Adelita Grijalva", 38679, 0, None),
        ("2025 Special Primary", cd, 7, "DEM", "Deja Foxx", 14078, 0, None),
        ("2025 Special Primary", cd, 7, "REP", "Daniel Francis Butierez Sr.", 11121, 0, None),
        ("2025 Special Primary", cd, 7, "GRN", "Eduardo Quintana", 42, 0, None),
    ])  # fmt: skip
    assert got["Special Primary", "Adelita Grijalva"] == (1, "general")
    assert got["Special Primary", "Daniel Francis Butierez Sr."] == (1, "general")
    assert got["Special Primary", "Eduardo Quintana"] == (1, "general")
    assert got["Special Primary", "Deja Foxx"] == (0, None)


def test_a_primary_nominee_is_found_under_the_general_s_printed_term_and_a_name_run_together():
    """2020: the general's office is "U.S. Senator (Term Expires Jan. 2023)", the primary's "U.S. Senator" (McSally
    551,401). 2016 HD22: the general reads "MANUELHERNANDEZ", the primary "MANUEL HERNANDEZ" (10,686)."""
    got = _db([
        ("2020 General", "U.S. Senator (Term Expires Jan. 2023)", None, "REP", "Martha McSally", 1637661, 0, None),
        ("2020 Primary", "U.S. Senator", None, "REP", "Martha McSally", 551401, 0, None),
        ("2020 Primary", "U.S. Senator", None, "REP", 'Daniel "Demand Daniel" McCarthy', 181667, 0, None),
        ("2016 General", "State Representative", 22, "DEM", "MANUELHERNANDEZ", 37938, 0, None),
        ("2016 Primary", "State Representative", 22, "DEM", "MANUEL HERNANDEZ", 10686, 0, None),
    ])  # fmt: skip
    assert got["Primary", "Martha McSally"] == (1, "general")
    assert got["Primary", 'Daniel "Demand Daniel" McCarthy'] == (0, None)
    assert got["Primary", "MANUEL HERNANDEZ"] == (1, "general")


def _rostered(rows, members):
    """``_db`` with roster ``members`` (id, legislature's session, chamber, name, district, note)."""
    return _db(rows, members=[(mid, slug, 2025, ch, name, *index.name_keys(name), d, note)
                              for mid, slug, ch, name, d, note in members])  # fmt: skip


def test_a_winner_the_roster_has_succeeded_is_marked_with_a_note_and_one_who_sat_is_not():
    """1976 HD21 (two seats): Rockwell 8,848 and Hubbard 8,811, ahead of Simonson 8,422 and Wheeler 7,353; the 33rd's
    roster has "Kenney, Donald J: appointed to succeed Hubbard (left the seat); seated 1977-04-25" and no Hubbard.
    1990 HD22: Hamilton and Wilcox ran for the two seats; the 40th's roster has Hamilton and "Lopez, Joe Eddie:
    appointed to fill a vacancy; seated 1991-01-24". 2024 SD9: Eva Burch, on the 57th's roster, resigned later."""
    leg33, leg40, leg57 = seated(1976), seated(1990), seated(2024)
    hd = "State Representative"
    con_rows = [
        ("1976 General", hd, 21, "DEM", "Simonson, Mary Ellen", 8422, 0, None),
        ("1976 General", hd, 21, "DEM", "Wheeler, Tom", 7353, 0, None),
        ("1976 General", hd, 21, "REP", "Hubbard, Keith W.", 8811, 0, None),
        ("1976 General", hd, 21, "REP", "Rockwell, Elizabeth Adams", 8848, 1, None),
        ("1990 General", hd, 22, "DEM", "Art Hamilton", 8530, 1, None),
        ("1990 General", hd, 22, "DEM", "Earl V. Wilcox", 8249, 0, None),
        ("2024 General", "State Senator", 9, "DEM", "Eva Burch", 42072, 1, None),
        ("2024 General", "State Senator", 9, "REP", "Robert Scantlebury", 39261, 0, None),
    ]  # fmt: skip
    members = [
        (1, leg33, "house", "Kenney, Donald J", 21, "appointed to succeed Hubbard (left the seat); seated 1977-04-25"),
        (2, leg33, "house", "Rockwell, Elizabeth Adams", 21, None),
        (3, leg40, "house", "Hamilton, Art", 22, None),
        (4, leg40, "house", "Lopez, Joe Eddie", 22, "appointed to fill a vacancy; seated 1991-01-24"),
        (5, leg57, "senate", "Eva Burch", 9, "Kiana Sears was appointed to fill the vacancy; resigned 2025-03-14"),
        (6, leg57, "senate", "Kiana Sears", 9, "appointed to succeed Eva Burch (resigned); seated 2025-03-31"),
    ]  # fmt: skip
    got = _rostered(con_rows, members)
    assert got["General", "Hubbard, Keith W."] == (1, "votes")
    assert got["General", "Simonson, Mary Ellen"] == (0, None)
    assert got["General", "Earl V. Wilcox"] == (1, "votes")
    notes = dict(_notes(con_rows, members))
    assert notes["Hubbard, Keith W."] == (
        "Keith W. Hubbard won but is not on the 33rd Legislature's roster in this seat: it has Donald J Kenney "
        "appointed to succeed Hubbard (left the seat), seated 1977-04-25."
    )
    assert notes["Earl V. Wilcox"] == (
        "Earl V. Wilcox won but is not on the 40th Legislature's roster in this seat: it has Joe Eddie Lopez appointed "
        "to fill a vacancy, seated 1991-01-24."
    )
    assert notes["Eva Burch"] is None  # she sat, and resigned


def _notes(rows, members):
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for mid, slug, ch, name, d, note in members:
        sk, nk = index.name_keys(name)
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, district, note)"
            " VALUES (?,?,?,?,?,?,?,?,?)", (mid, slug, 2025, ch, name, sk, nk, d, note))  # fmt: skip
    for i, (election, office, district, party, cand, votes, winner, mid) in enumerate(rows, 1):
        con.execute(
            "INSERT INTO election_results (id, session_slug, year, election, election_year, office, district, party,"
            " candidate, winner, votes, checked, member_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?)",
            (i, seated(int(election[:4])), 2025, election, int(election[:4]), office, district, party, cand, winner,
             votes, mid))  # fmt: skip
    index._fill_winners(con)
    return con.execute("SELECT candidate, race_note FROM election_results").fetchall()
