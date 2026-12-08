import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.people import persons


def _db(rows, library=()):
    """An index holding only these roster rows: (session slug, year, chamber, name, district, counties, home), and the
    State Library's legislators given (none by default: not the local data/azlibrary)."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, district, counties, home, surname_key, name_key)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(*r, *index.name_keys(r[3])) for r in rows],
    )
    persons.index_persons(con, lambda *a: None, library=list(library))
    return con


def _careers(con):
    return sorted(
        sorted(
            {
                r["name"]
                for r in con.execute(
                    "SELECT m.name FROM person_members pm JOIN members m ON m.id = pm.member_id WHERE pm.person_id = ?", (pid,)
                )
            }
        )
        for (pid,) in con.execute("SELECT id FROM persons")
    )


def test_one_person_across_legislatures_and_name_forms():
    con = _db(
        [
            ("39th-legislature-1st-regular-session", 1989, "house", "Rosenbaum, Polly", 4, None, "Globe"),
            ("40th-legislature-1st-regular-session", 1991, "house", 'Rosenbaum, E. C. "Polly"', 4, None, "Globe"),
            # within one legislature: two forms of one name, the same home
            ("54th-legislature-1st-regular-session", 2019, "senate", "Javan D. Mesnard", 17, None, "Chandler"),
            ("54th-legislature-2nd-regular-session", 2020, "senate", "MESNARD, J.D", 17, None, "Chandler"),
            # a quoted nickname, and a chamber change into another districting plan
            ("55th-legislature-1st-regular-session", 2021, "house", 'Denise "Mitzi" Epstein', 18, None, "Tempe"),
            ("56th-legislature-1st-regular-session", 2023, "senate", "EPSTEIN, Mitzi", 12, None, "Tempe"),
        ]
    )
    assert _careers(con) == [
        ['Denise "Mitzi" Epstein', "EPSTEIN, Mitzi"],
        ["Javan D. Mesnard", "MESNARD, J.D"],
        ['Rosenbaum, E. C. "Polly"', "Rosenbaum, Polly"],
    ]
    pid = store.find_person(con, "Epstein")["result"]["persons"][0]["person_id"]
    got = store.get_person(con, pid)["result"]
    assert [(t["legislature"], t["chamber"]) for t in got["terms"]] == [(55, "house"), (56, "senate")]
    assert got["terms"][0]["linked_by"] is None and "home Tempe" in got["terms"][1]["linked_by"]
    assert got["person"]["person_id"] == pid and "id" not in got["person"]


def test_a_widow_under_her_husbands_initials_and_a_father_and_son_stay_apart():
    con = _db(
        [
            ("18th-legislature-1st-regular-session", 1947, "house", "W. G. Rosenbaum", None, "Gila", "Hayden"),
            ("19th-legislature-1st-regular-session", 1949, "house", "Mrs. W. G. Rosenbaum", None, "Gila", "Hayden"),
            ("27th-legislature-1st-regular-session", 1965, "senate", "Cloves C. Campbell Sr.", 8, None, "Phoenix"),
            ("28th-legislature-1st-regular-session", 1967, "senate", "Cloves C. Campbell Jr.", 8, None, "Phoenix"),
        ]
    )
    assert len(_careers(con)) == 4


def test_namesakes_in_one_legislature_leave_a_later_entry_unlinked():
    con = _db(
        [
            ("10th-legislature-regular-session", 1931, "house", "J. Smith", None, "Maricopa", "Phoenix"),
            ("10th-legislature-regular-session", 1931, "house", "J. Smith", None, "Pima", "Tucson"),
            ("11th-legislature-regular-session", 1933, "house", "J. Smith", None, None, None),
        ]
    )
    # the first two are one entry each only if their homes differ; the third matches both equally
    assert con.execute("SELECT COUNT(*) FROM person_members WHERE linked_by IS NOT NULL").fetchone()[0] == 0


def test_a_persons_id_survives_a_rebuild_that_adds_someone_before_them():
    rows = [
        ("39th-legislature-1st-regular-session", 1989, "house", "Rosenbaum, Polly", 4, None, "Globe"),
        ("40th-legislature-1st-regular-session", 1991, "house", 'Rosenbaum, E. C. "Polly"', 4, None, "Globe"),
    ]
    before = store.find_person(_db(rows), "Rosenbaum")["result"]["persons"][0]["person_id"]
    con = _db([("18th-legislature-1st-regular-session", 1947, "house", "W. G. Rosenbaum", None, "Gila", "Hayden"), *rows])
    assert before == "rosenbaum-polly-39-house"
    assert store.get_person(con, before)["result"]["terms"][0]["legislature"] == 39
    assert store.get_person(con, "1")["result"] is None


def test_a_middle_initial_is_not_a_spelled_out_first_name():
    con = _db(
        [
            ("36th-legislature-1st-regular-session", 1983, "house", "Kenney, Donald J", 25, None, "Phoenix"),
            ("38th-legislature-1st-regular-session", 1987, "house", "Kennedy, Sandra D", 23, None, "Phoenix"),
            ("48th-legislature-1st-regular-session", 2007, "house", "Campbell, Chad", 14, None, "Phoenix"),
            ("49th-legislature-1st-regular-session", 2009, "house", "Campbell, Cloves C., Jr", 14, None, "Phoenix"),
            # still: the name it goes by after the initials, and a middle name spelled out
            ("39th-legislature-1st-regular-session", 1989, "house", "Richardson, J. Breck", 7, None, "Bisbee"),
            ("40th-legislature-1st-regular-session", 1991, "house", "Breck Richardson", 7, None, "Bisbee"),
        ]
    )
    assert _careers(con) == [
        ["Breck Richardson", "Richardson, J. Breck"],
        ["Campbell, Chad"],
        ["Campbell, Cloves C., Jr"],
        ["Kennedy, Sandra D"],
        ["Kenney, Donald J"],
    ]


def test_a_member_in_both_chambers_lists_of_one_legislature_with_no_home_still_links_on():
    con = _db(
        [
            ("29th-legislature-1st-regular-session", 1969, "house", "John B. Conlan", 8, "Maricopa", None),
            ("29th-legislature-1st-regular-session", 1969, "senate", "John B. Conlan", 8, "Maricopa", None),
            ("30th-legislature-1st-regular-session", 1971, "senate", "John B. Conlan", 21, "Maricopa", None),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_home_the_ocr_cut_short_is_the_same_home():
    con = _db(
        [
            ("24th-legislature-1st-regular-session", 1959, "house", "Charles Moody", None, "Pinal", "Coolid"),
            ("25th-legislature-1st-regular-session", 1961, "house", "Charles Moody", None, None, "Coolidge"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_home_the_ocr_misread_or_prefixed_is_the_same_home():
    assert [persons.home_key(h) for h in ("Co Phoenix", "Box Yuma", "zGlendale")] == ["phoenix", "yuma", "zglendale"]
    a, b = {"homes": {persons.home_key("LUCSON")}}, {"homes": {persons.home_key("Tucson")}}
    assert persons.same_home(a, b) and not persons.same_home({"homes": {"mesa"}}, {"homes": {"messa yuma"}})


def test_a_name_with_only_a_suffix_after_its_comma_keeps_its_given_names():
    assert [persons.parse_name(n) for n in ("Joe Haldiman, Jr", "Bridgie M. Porter, Mrs", "Fred Koory, Ir", "Haldiman, Jr")] == [
        ("haldiman", ("joe",)),
        ("porter", ("bridgie", "m")),
        ("koory", ("fred",)),
        ("haldiman", ()),
    ]
    con = _db(
        [
            ("37th-legislature-1st-regular-session", 1985, "senate", "Jackson, Jack C", 3, None, "Window Rock"),
            ("46th-legislature-1st-regular-session", 2003, "house", "Jackson, Jack C., Jr", 2, None, "Window Rock"),
            ("50th-legislature-1st-regular-session", 2011, "senate", "Jack C. Jackson, Jr", 2, None, "Window Rock"),
        ]
    )
    assert _careers(con) == [["Jack C. Jackson, Jr", "Jackson, Jack C., Jr"], ["Jackson, Jack C"]]


def test_a_given_name_with_one_letter_misread_is_the_same_name_but_not_a_near_name():
    assert persons.given_ok(("willlam", "b"), ("william", "b")) and persons.given_ok(("naney",), ("nancy",))
    assert not persons.misread("louise", "louis") and not persons.misread("marie", "mario")


def test_one_sessions_roster_without_the_home_does_not_split_a_member_from_the_next_legislature():
    con = _db(
        [
            ("27th-legislature-1st-regular-session", 1965, "house", "David B. Kret", None, "Maricopa", None),
            ("27th-legislature-2nd-regular-session", 1966, "house", "David B. Kret", None, "Maricopa", "Scottsdale"),
            ("28th-legislature-1st-regular-session", 1967, "senate", "David B. Kret", 8, "Maricopa", None),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_curly_apostrophe_is_the_straight_one():
    assert persons.parse_name("Sandra D. O’Connor") == persons.parse_name("Sandra D. O'Connor") == ("o'connor", ("sandra", "d"))
    assert persons.parse_name("‘James Boyce Scott") == persons.parse_name("James Boyce Scott")


def test_a_tie_between_two_sessions_entries_of_one_member_is_no_ambiguity():
    con = _db(
        [
            ("24th-legislature-1st-regular-session", 1959, "house", "W. B. Barkley", None, "Maricopa", "Glendale"),
            ("25th-legislature-1st-regular-session", 1961, "house", "W.B.Barkley", None, "Maricopa", "Glendale"),
            ("25th-legislature-1st-special-session", 1961, "house", "W.B. Barkley", None, "Maricopa", None),
            ("26th-legislature-2nd-regular-session", 1964, "house", "W. B. Barkley", None, "Maricopa", "Gl€nd"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_name_initial_for_initial_alike_with_its_county_links_without_a_home():
    con = _db(
        [
            ("2nd-legislature-regular-session", 1915, "house", "Chas. T. Francis", None, "Cochise", None),
            ("3rd-legislature-regular-session", 1917, "house", "C. T. Francis", None, "Cochise", None),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1
    assert persons.parse_name("WW. B. Mattice") == persons.parse_name("W. B. Mattice")
    assert persons.parse_name("W arner B. Mattice") == persons.parse_name("Warner B. Mattice")
    assert not persons.same_initials(("c", "g"), ("c", "j")) and not persons.same_initials(("john",), ("j",))


def test_the_same_bracketed_nickname_outweighs_a_misread_initial_but_is_not_a_given_name():
    con = _db(
        [
            ("22nd-legislature-1st-regular-session", 1955, "house", "W. I. (Ike) Lowry", None, "Maricopa", "Phoenix"),
            ("23rd-legislature-1st-regular-session", 1957, "house", "W. L (Ike) Lowry", None, "Maricopa", "Phoenix"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1
    con = _db(
        [
            ("9th-legislature-1st-regular-session", 1929, "house", "A. H. Smith", None, "Mohave", "Kingman"),
            ("10th-legislature-1st-regular-session", 1931, "senate", "J. H. (Hubert) Smith", None, "Mohave", "Kingman"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 2


def test_entries_joined_by_a_nickname_keep_both_forms_of_the_name():
    con = _db(
        [
            ("22nd-legislature-1st-regular-session", 1955, "house", "M. A. (Moe) Lindner", None, "Yavapai", "Clarkdale"),
            ("22nd-legislature-1st-special-session", 1955, "house", "M. O. (Moe) Lindner", None, "Yavapai", "Clarkdale"),
            ("23rd-legislature-1st-regular-session", 1957, "house", "Milton O. “Mo” Lindner", None, "Yavapai", "Clarkdale"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_one_sessions_misread_home_does_not_split_a_member_from_the_legislatures_other_sessions():
    con = _db(
        [
            ("27th-legislature-1st-regular-session", 1965, "house", "Stan Turley", None, "Maricopa", "Mesa"),
            ("27th-legislature-4th-special-session", 1965, "house", "Stan Turley", None, "Maricopa", "VS"),
            ("27th-legislature-2nd-regular-session", 1966, "house", "Stan Turley", None, "Maricopa", "MESE"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_member_back_after_years_away_and_misread_middle_initials():
    con = _db(
        [
            ("16th-legislature-1st-regular-session", 1943, "house", "Clara Osborne Botzum", None, "Yuma", "Parker"),
            ("19th-legislature-1st-regular-session", 1949, "house", "Clara Osborne Botzum", None, "Yuma", "Parker"),
            ("24th-legislature-1st-regular-session", 1959, "house", "Clara Osborne Botzum", None, "Yuma", "Parker"),
        ]
    )
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1
    assert persons.given_ok(("hubert", "o"), ("hubert", "d")) and not persons.given_ok(("o",), ("d",))


def test_the_state_librarys_legislator_joins_their_entries_but_not_one_two_could_claim():
    rows = [
        ("1st-legislature-regular-session", 1912, "senate", "H. A. Davis", None, "Cochise", None),
        ("7th-legislature-regular-session", 1925, "senate", "H. A. Davis", None, "Cochise", None),
        ("8th-legislature-regular-session", 1927, "house", "W. G. Rosenbaum", None, "Gila", "Hayden"),
        ("19th-legislature-1st-regular-session", 1949, "house", "Mrs. W. G. Rosenbaum", None, "Gila", "Hayden"),
    ]
    assert len(_careers(_db(rows))) == 4  # the rosters alone: thirteen years apart, initials only
    library = [
        {
            "id": 339,
            "name": "Harry Austin Davis",
            "names": ["Harry Austin Davis"],
            "url": None,
            "service": [(1, "senate", "cochise"), (7, "senate", "cochise")],
        },
        {
            "id": 1214,
            "name": "William George Rosenbaum",
            "names": ["William George Rosenbaum"],
            "url": None,
            "service": [(8, "house", "gila"), (19, "house", "gila")],
        },
    ]
    con = _db(rows, library)
    assert _careers(con) == [["H. A. Davis"], ["Mrs. W. G. Rosenbaum"], ["W. G. Rosenbaum"]]
    assert con.execute("SELECT COUNT(*) FROM person_members WHERE linked_by LIKE '%State Library%'").fetchone()[0] == 1


def test_a_rosters_members_and_an_official_who_was_a_legislator_carry_the_person_id():
    con = _db(
        [
            ("34th-legislature-1st-regular-session", 1979, "house", "Jane Dee Hull", 18, None, "Phoenix"),
            ("40th-legislature-1st-regular-session", 1991, "house", "Hull, Jane Dee", 18, None, "Phoenix"),
            ("9th-legislature-1st-regular-session", 1929, "house", "J. J. Shumway", None, "Navajo", "Taylor"),
        ]
    )
    con.executemany(
        "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key, source_pages)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [
            ("42nd-legislature-1st-regular-session", 1995, "State", "Secretary of State", n, *index.name_keys(n), "[]")
            for n in ("Jane Dee Hull", "Jim Shumway")
        ],
    )
    members = store.get_legislature(con, "34th-legislature-1st-regular-session")["result"]["sessions"][0]["members"]
    hull = members[0]["person_id"]
    assert hull and store.get_person(con, hull)["result"]["person"]["last_year"] == 1991
    offs = {o["name"]: o["person_id"] for o in store.find_person(con, "Hull")["result"]["officials"]}
    assert offs == {"Jane Dee Hull": hull}
    # initials alone fit too many: "J. J. Shumway" (1929) is not Jim Shumway
    assert store.find_person(con, "Shumway")["result"]["officials"][0]["person_id"] is None


def test_an_official_decades_from_a_namesakes_legislative_years_is_not_linked():
    con = _db([("2nd-legislature-regular-session", 1915, "house", "John W. Smith", None, "Pima", "Tucson")])
    con.executemany(
        "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key, source_pages)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [
            (
                "3rd-legislature-regular-session",
                1917,
                "State",
                "State Treasurer",
                "John W. Smith",
                *index.name_keys("John W. Smith"),
                "[]",
            ),
            (
                "37th-legislature-1st-regular-session",
                1985,
                "Supreme Court",
                "Justice",
                "John W. Smith",
                *index.name_keys("John W. Smith"),
                "[]",
            ),
        ],
    )
    got = {o["year"]: o["person_id"] for o in store.find_person(con, "Smith")["result"]["officials"]}
    assert got[1917] is not None and got[1985] is None


def test_a_surname_with_two_letters_swapped_is_the_same_surname():
    from azlex_tools.people import persons

    assert persons.edit1("ligouri", "liguori")
    assert not persons.edit1("ligouri", "liguoir") and not persons.edit1("ligouri", "lugiori")
    assert not persons.edit1("bauer", "baeur")  # too short to tell from another name


def test_a_person_is_keyed_by_the_surname_most_of_their_legislatures_print():
    from azlex_tools.people import persons

    first = {"leg": 31, "sur": "guteirrez"}
    group = [first, {"leg": 31, "sur": "gutierrez"}, {"leg": 32, "sur": "gutierrez"}, {"leg": 33, "sur": "gutierrez"}]
    assert persons.usual_surname(group, first) == "gutierrez"
    first = {"leg": 15, "sur": "pulsipher"}
    tie = [first, {"leg": 27, "sur": "pulispher"}, {"leg": 27, "sur": "pulispher"}]  # one legislature printed twice
    assert persons.usual_surname(tie, first) == "pulsipher"


def test_a_member_who_changed_her_surname_is_one_person_by_the_rosters_formerly():
    con = _db(
        [
            ("56th-legislature-2nd-regular-session", 2024, "house", "JONES, Rachel", 17, None, None),
            ("57th-legislature-1st-regular-session", 2025, "house", "Rachel Keshel (formerly Jones)", 17, None, None),
            ("57th-legislature-2nd-regular-session", 2026, "house", "Rachel Keshel", 17, None, None),
            # another member of the district stays apart
            ("57th-legislature-1st-regular-session", 2025, "house", "Kevin Volk", 17, None, None),
        ]
    )
    assert _careers(con) == [["JONES, Rachel", "Rachel Keshel", "Rachel Keshel (formerly Jones)"], ["Kevin Volk"]]


def test_find_person_lists_candidacies_won_and_lost():
    """A candidate who never sat in the Legislature is still found, by every race the canvasses list."""
    con = _db([("49th-legislature-1st-regular-session", 2009, "house", "Mesnard, Javan", 17, None, "Chandler")])
    rows = [
        ("2010 General", 2010, "U.S. Senator", None, "DEM", "Rodney Glassman", 0, 592011, None),
        ("2010 Primary", 2010, "U.S. Senator", None, "DEM", "Rodney Glassman", 1, 100307, None),
        ("2022 Primary", 2022, "Attorney General", None, "REP", "Rodney Glassman", 0, 186863, None),
        ("2012 Primary", 2012, "State Representative", 17, "REP", "Javan Mesnárd", 1, 9000, 1),
    ]
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, party, candidate,"
        " winner, votes, member_id) VALUES ('s', 0, ?,?,?,?,?,?,?,?,?)",
        rows,
    )
    index._link_persons(con)
    got = store.find_person(con, "glassman")["result"]
    assert [(c["election"], c["winner"]) for c in got["candidacies"]] == [
        ("2010 Primary", True),
        ("2010 General", False),
        ("2022 Primary", False),
    ]
    assert got["members"] == [] and got["summary"]["candidacies"] == 3
    assert got["summary"]["primaries_won"] == 1 and got["summary"]["generals_won"] == 0
    # accents folded; a candidate linked to a roster member carries the person
    mes = store.find_person(con, "Mesnard")["result"]
    assert mes["candidacies"][0]["person_id"] == mes["persons"][0]["person_id"]
    # the 2010 primary has a winner marked (so a loser there lost); the 2010 general and 2022 primary have none
    assert [c["race_winner_marked"] for c in got["candidacies"]] == [True, False, False]


def test_a_legislators_congressional_race_is_linked_by_full_name():
    con = _db([("50th-legislature-1st-regular-session", 2011, "senate", "Kyrsten Sinema", 15, None, "Phoenix")])
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, party, candidate,"
        " winner, votes, member_id) VALUES ('s', 0, ?,?,?,?,?,?,?,?,?)",
        [
            ("2010 General", 2010, "State Senator", 15, "DEM", "Kyrsten Sinema", 1, 20000, 1),
            ("2012 General", 2012, "U.S. Representative in Congress", 9, "DEM", "Kyrsten Sinema", 1, 121881, None),
            ("2012 General", 2012, "U.S. Representative in Congress", 5, "REP", "Matt Salmon", 1, 183470, None),
        ],
    )
    assert index._link_persons(con) == 1
    pid = store.find_person(con, "Sinema")["result"]["persons"][0]["person_id"]
    got = store.get_election_results(con, person_id=pid)["result"]["candidates"]
    assert [(r["election"], r["office"]) for r in got] == [
        ("2010 General", "State Senator"),
        ("2012 General", "U.S. Representative in Congress"),
    ]


def test_a_replaced_member_is_marked_and_the_seats_hold():
    con = _db([
        ("50th-legislature-1st-regular-session", 2011, "senate", "Pearce, Russell", 18, None, "Mesa"),
        ("50th-legislature-1st-regular-session", 2011, "senate", "Lewis, Jerry", 18, None, "Mesa"),
        ("50th-legislature-1st-regular-session", 2011, "senate", "Smith, Steve", 23, None, "Maricopa"),
        ("50th-legislature-2nd-regular-session", 2012, "senate", "Lewis, Jerry", 18, None, "Mesa"),
        ("50th-legislature-2nd-regular-session", 2012, "senate", "Smith, Steve", 23, None, "Maricopa"),
    ])  # fmt: skip
    con.execute("UPDATE members SET note = 'Sworn in on 11/22/2011' WHERE name = 'Lewis, Jerry' AND year = 2011")
    con.executemany(
        "INSERT INTO sessions (slug, year, legislature, convened) VALUES (?,?,50,?)",
        [
            ("50th-legislature-1st-regular-session", 2011, "2011-01-10"),
            ("50th-legislature-2nd-regular-session", 2012, "2012-01-09"),
        ],
    )
    s = store.get_legislature(con, "50th-legislature-1st-regular-session")["result"]["sessions"][0]
    by = {m["name"]: m.get("partial_term") or {} for m in s["members"]}
    assert by["Russell Pearce"]["left_mid_term"] and by["Russell Pearce"]["replaced_by"] == "Jerry Lewis"
    assert by["Jerry Lewis"]["replaced"] == "Russell Pearce" and by["Steve Smith"] == {}
    assert s["counts"]["senate"] == 3 and s["serving"]["senate"] == 2 and s["seats"] == {"senate": 30, "house": 60}


def test_a_successor_named_in_the_note_is_paired_with_that_member():
    con = _db([
        ("53rd-legislature-2nd-regular-session", 2018, "house", "MITCHELL, Darin", 13, None, "Litchfield Park"),
        ("53rd-legislature-2nd-regular-session", 2018, "house", "DUNN, Tim", 13, None, "Yuma"),
        ("53rd-legislature-2nd-regular-session", 2018, "house", "Don Shooter", 13, None, "Yuma"),
    ])  # fmt: skip
    con.execute("UPDATE members SET note = 'Sworn in February 12, 2018 to replace Representative Don Shooter who was"
                " expelled by HR 2003 on February 1, 2018.' WHERE name = 'DUNN, Tim'")  # fmt: skip
    con.execute("UPDATE members SET note = 'expelled 2/1/2018' WHERE name = 'Don Shooter'")
    con.executemany(
        "INSERT INTO sessions (slug, year, legislature, convened) VALUES (?,?,53,?)",
        [
            ("53rd-legislature-2nd-regular-session", 2018, "2018-01-08"),
            ("53rd-legislature-2nd-special-session", 2018, "2018-05-01"),
        ],
    )
    s = store.get_legislature(con, "53rd-legislature-2nd-regular-session")["result"]["sessions"][0]
    by = {m["name"]: m.get("partial_term") or {} for m in s["members"]}
    assert by["Don Shooter"]["replaced_by"] == "Tim Dunn" and by["Tim Dunn"]["replaced"] == "Don Shooter"
    assert by["Darin Mitchell"] == {} and s["serving"]["house"] == 2


def test_a_persons_term_says_who_replaced_them():
    con = _db([
        ("50th-legislature-1st-regular-session", 2011, "senate", "Pearce, Russell", 18, None, "Mesa"),
        ("50th-legislature-1st-regular-session", 2011, "senate", "Lewis, Jerry", 18, None, "Mesa"),
        ("50th-legislature-2nd-regular-session", 2012, "senate", "Lewis, Jerry", 18, None, "Mesa"),
    ])  # fmt: skip
    con.execute("UPDATE members SET note = 'Sworn in on 11/22/2011' WHERE name = 'Lewis, Jerry' AND year = 2011")
    con.executemany(
        "INSERT INTO sessions (slug, year, legislature, convened) VALUES (?,?,50,?)",
        [
            ("50th-legislature-1st-regular-session", 2011, "2011-01-10"),
            ("50th-legislature-2nd-regular-session", 2012, "2012-01-09"),
        ],
    )
    pid = store.find_person(con, "Pearce")["result"]["persons"][0]["person_id"]
    (term,) = store.get_person(con, pid)["result"]["terms"]
    assert term["partial_term"]["left_mid_term"] and term["partial_term"]["replaced_by"] == "Jerry Lewis"
    lewis = store.get_person(con, store.find_person(con, "Lewis")["result"]["persons"][0]["person_id"])["result"]
    assert lewis["terms"][0]["partial_term"]["replaced"] == "Russell Pearce"


def test_a_father_without_jr_and_a_son_with_it_in_one_legislature_stay_apart():
    # Jack C. Jackson in the 46th Legislature's Senate, Jack C. Jackson, Jr in its House
    con = _db(
        [
            ("45th-legislature-1st-regular-session", 2001, "senate", "Jackson, Jack C", 3, "", "Window Rock"),
            ("46th-legislature-1st-regular-session", 2003, "senate", "Jackson, Jack C", 2, "", "Window Rock"),
            ("46th-legislature-1st-regular-session", 2003, "house", "Jack C. Jackson, Jr", 2, "", "Window Rock"),
            ("50th-legislature-1st-regular-session", 2011, "senate", "Jackson, Jr., Jack", 2, "", "Window Rock"),
        ]
    )
    assert _careers(con) == [
        ["Jack C. Jackson, Jr", "Jackson, Jr., Jack"],
        ["Jackson, Jack C"],
    ]


def test_initials_alone_with_other_homes_and_counties_are_two_people_but_a_shared_nickname_is_one():
    # C. J. Carreon of Pima and Tucson (1939) and of Maricopa and Phoenix (1941); R. T. (Bob) Jones
    con = _db(
        [
            ("14th-legislature-1st-regular-session", 1939, "house", "C. J. Carreon", None, "Pima", "Tucson"),
            ("15th-legislature-1st-regular-session", 1941, "house", "C. J. Carreon", None, "Maricopa", "Phoenix"),
            ("10th-legislature-1st-regular-session", 1931, "senate", "R. T. (Bob) Jones", None, "Maricopa", "Phoenix"),
            ("12th-legislature-1st-regular-session", 1935, "senate", "R. T. (Bob) Jones", None, "Yavapai", "Prescott"),
        ]
    )
    assert _careers(con) == [["C. J. Carreon"], ["C. J. Carreon"], ["R. T. (Bob) Jones"]]


def test_a_person_the_librarys_list_matches_one_to_one_carries_its_library_id():
    rows = [
        ("31st-legislature-1st-regular-session", 1973, "house", "John F. Wettaw", 2, "Coconino", "Flagstaff"),
        ("1st-legislature-regular-session", 1912, "senate", "J. Smith", None, "Pima", "Tucson"),
    ]
    export = [
        {
            "library_id": 1456,
            "surname": "Wettaw",
            "suffix": "",
            "given": "John F.",
            "nickname": "",
            "raw": "Wettaw, Ph.D., John F.",
        },
        # two list names the initials fit equally: no id
        {"library_id": 1, "surname": "Smith", "suffix": "", "given": "John", "nickname": "", "raw": "Smith, John"},
        {"library_id": 2, "surname": "Smith", "suffix": "", "given": "James", "nickname": "", "raw": "Smith, James"},
    ]
    plain = _db(rows)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, district, counties, home, surname_key, name_key)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(*r, *index.name_keys(r[3])) for r in rows],
    )
    assert persons.index_persons(con, lambda *a: None, library=[], export=export)["library_ids"] == 1
    got = {r["key"]: r["library_id"] for r in con.execute("SELECT key, library_id FROM persons")}
    assert got == {"wettaw-john-f-31-house": 1456, "smith-j-1-senate": None}
    # names and keys as without the list
    assert sorted(got) == sorted(r["key"] for r in plain.execute("SELECT key FROM persons"))


def test_one_session_s_misread_first_name_in_the_same_seat_is_the_same_member():
    """1948 18th Legislature 7th special session prints "LT A ROSOK" (I. A. Rosok, Cochise, Bisbee, in the 1st regular
    and 1st special sessions); 1963's 1st special session "Bhrier T. Burson" (Elmer T. Burson, Maricopa, Phoenix). One
    member each; the misread row keeps its printed name, and the person's name is the one the other sessions print."""
    con = _db(
        [
            ("18th-legislature-1st-regular-session", 1947, "house", "I. A. Rosok", None, "Cochise", "Bisbee"),
            ("18th-legislature-1st-special-session", 1947, "house", "I. A. Rosok", None, "Cochise", "Bisbee"),
            ("18th-legislature-7th-special-session", 1948, "house", "LT A ROSOK", None, "Cochise", "Bisbee"),
            ("26th-legislature-1st-special-session", 1963, "house", "Bhrier T. Burson", None, "Maricopa", "Co Phoenix"),
            ("26th-legislature-2nd-special-session", 1963, "house", "Elmer T. Burson", None, "Maricopa", "Phoenix"),
            ("26th-legislature-2nd-regular-session", 1964, "house", "Elmer T. Burson", None, "Maricopa", "Phoenix"),
        ]
    )
    assert _careers(con) == [["Bhrier T. Burson", "Elmer T. Burson"], ["I. A. Rosok", "LT A ROSOK"]]
    assert sorted(r[0] for r in con.execute("SELECT name FROM persons")) == ["Elmer T. Burson", "I. A. Rosok"]
    (why,) = con.execute(
        "SELECT pm.linked_by FROM person_members pm JOIN members m ON m.id = pm.member_id WHERE m.name = 'LT A ROSOK'"
    ).fetchone()
    assert why == (
        "one member read two ways: LT A ROSOK in the seat Cochise, Bisbee that I. A. Rosok holds in the legislature's"
        " other sessions"
    )


def test_a_misread_first_name_is_not_joined_in_another_seat_beside_a_namesake_or_in_the_same_session():
    rows = [
        ("18th-legislature-1st-regular-session", 1947, "house", "I. A. Rosok", None, "Cochise", "Bisbee"),
        ("18th-legislature-7th-special-session", 1948, "house", "LT A ROSOK", None, "Pima", "Tucson"),  # another seat
    ]
    assert len(_careers(_db(rows))) == 2
    rows = [
        ("26th-legislature-1st-special-session", 1963, "house", "Bhrier T. Burson", None, "Maricopa", "Phoenix"),
        ("26th-legislature-1st-special-session", 1963, "house", "Elmer T. Burson", None, "Maricopa", "Phoenix"),
    ]
    assert len(_careers(_db(rows))) == 2  # both in one session: two members
    rows = [
        ("26th-legislature-1st-special-session", 1963, "house", "Bhrier T. Burson", None, "Maricopa", "Phoenix"),
        ("26th-legislature-2nd-special-session", 1963, "house", "Elmer T. Burson", None, "Maricopa", "Phoenix"),
        ("26th-legislature-2nd-special-session", 1963, "house", "Ann T. Burson", None, "Maricopa", "Mesa"),
    ]
    assert len(_careers(_db(rows))) == 3  # a third of the surname: no telling
