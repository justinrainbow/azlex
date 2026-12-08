"""Officers and officials put right after the known-facts audit of 2026-12-02, from the real page lines."""

import sqlite3

from azlex_tools import index
from azlex_tools.people import officials
from azlex_tools.people import rosters as ro

# Laws 1936, 12th Legislature, 1st Special Session, 20982 p. 15 and p. 17 (the page OCR's lines)
P15 = [
    "LAWS OF ARIZONA XV",
    "OFFICERS OF THE SENATE OF THE TWELFTH .",
    "LEGISLATURE OF THE STATE OF :",
    "ARIZONA—FIRST SPECIAL 3",
    "SESSION",
    "JOE C. HALDIMAN (Dem.)",
    "Maricopa County............................... President",
    "W. J. GRAHAM (Dem.)",
    "Maricopa County.................................. Secretary",
    "T. F. HUGHES (Dem.)",
    "Maricopa County....................................Chaplain",
    "F. J. GILLICK (Dem.)",
    "Yavapai County.._................._Sergeant-at-Arms",
    "MEMBERS OF THE SENATE OF THE TWELFTH",
    "LEGISLATURE OF THE STATE OF",
    "ARIZONA—FIRST SPECIAL",
    "SESSION",
    "Maricopa—Joe C. Haldiman (Dem.) ........Phoenix",
]
P17 = [
    "LAWS OF ARIZONA xvii",
    "OFFICERS OF THE HOUSE OF REPRESENTA-",
    "TIVES OF THE TWELFTH LEGISLATURE",
    "FIRST SPECIAL SESSION OF THE",
    "STATE OF ARIZONA",
    "E. F. BOHLINGER...........ccceeiiaaanneeee......Speaker",
    "LALLAH RUTH... ........cccceeeeeneeeaneeno....Chief Clerk",
]


def test_a_county_line_under_an_officer_is_not_the_name():
    leaders: list[dict] = []
    members = ro.parse_pages([(15, "\n".join(P15)), (17, "\n".join(P17))], leaders)
    got = [(x["chamber"], x["role"], x["name"]) for x in leaders]
    assert got == [
        ("senate", "President", "JOE C. HALDIMAN"),
        ("senate", "Secretary", "W. J. GRAHAM"),
        ("senate", "Chaplain", "T. F. HUGHES"),
        ("senate", "Sergeant at Arms", "F. J. GILLICK"),
        ("house", "Speaker", "E. F. BOHLINGER"),  # the House's heading, its word broken over the line, sets the chamber
        ("house", "Chief Clerk", "LALLAH RUTH"),
    ]
    assert [m["name"] for m in members] == ["Joe C. Haldiman"]  # the officers' name lines are not members


def test_county_and_office_words_are_no_name():
    assert ro.leadership_line("Maricopa County............................... President") is None
    assert ro.leadership_line("SECRETARY OF STATE") is None  # 20982 p. 19, the officials' heading
    assert ro.county_officer("Maricopa County.... President", "JOE C. HALDIMAN (Dem.)") == ("President", "JOE C. HALDIMAN")
    assert ro.county_officer("Maricopa County.... President", "Maricopa County") is None


def test_a_name_the_scans_edge_cut_matches_its_member():
    # Laws 2008, 21014 p. 8: "Speaker ..... JAMES P. WEIEI", "Speaker Pro Tempore ..... BOB ROBSO"; the roster (p. 9)
    members = [
        {"chamber": "house", "name": "Weiers, James P"},
        {"chamber": "house", "name": "Weiers, Jerry P"},
        {"chamber": "house", "name": "Robson, Bob"},
        {"chamber": "house", "name": "Robb, Bob"},
    ]
    leaders = [
        {"chamber": "house", "role": "Speaker", "name": "JAMES P. WEIEI"},
        {"chamber": "house", "role": "Speaker Pro Tempore", "name": "BOB ROBSO"},
    ]
    assert ro.assign_roles(members, leaders) == []
    assert [m.get("role") for m in members] == ["Speaker", None, "Speaker Pro Tempore", None]


def test_title_after_the_name_is_the_role():
    m = {"name": "Joe C. Haldiman, Pres", "role": "President"}  # Laws 1935, 20956 p. 4
    ro.title_in_name(m)
    assert m == {"name": "Joe C. Haldiman", "role": "President"}
    m = {"name": "Vernon G. Davis (Speaker)", "role": None}  # Laws 1937, p. 30
    ro.title_in_name(m)
    assert m == {"name": "Vernon G. Davis", "role": "Speaker"}
    assert ro.tidy_name("W arner B. Mattice") == "Warner B. Mattice"  # Laws 1952, p. 5


def test_a_notes_figures_take_the_other_readings_where_they_agree():
    # Laws 1978, 20933 p. 5: the re-run OCR's "(deceased 8/78)"; the earlier OCR and the vision model read 3/78
    rows = [{"office": "Governor", "name": "WESLEY BOLIN", "note": "deceased 8/78"}]
    prev = "~-- 2-2 ---- (deceased 3/78) -.--------------WESLEY BOLIN"
    seen = "(deceased 3/78) WESLEY BOLIN"
    assert officials.vote_notes(rows, [prev, seen]) == 1
    assert rows[0]["note"] == "deceased 3/78"
    # Laws 1988, 20911 p. 5: the vision model agrees with the page OCR's 4/13 against the earlier OCR's 4/18
    rows = [{"office": "Secretary of State", "name": "JIM SHUMWAY", "note": "sworn in 4/13"}]
    assert officials.vote_notes(rows, ["(sworn in 4/18)_______. JIM SHUMWAY", "(sworn in 4/13)...JIM SHUMWAY"]) == 0
    assert rows[0]["note"] == "sworn in 4/13"


def test_official_read_slips():
    assert officials.read_slip("8th-legislature-1st-special-session", "Speaker", "A. lVL Crawford") == "A. M. Crawford"
    assert officials.read_slip("8th-legislature-1st-special-session", "Speaker", "A. M. Crawford") == "A. M. Crawford"


def test_officer_roles_fill_a_members_role_from_officials():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE members (id INTEGER PRIMARY KEY, session_slug TEXT, chamber TEXT, name TEXT, role TEXT);"
        "CREATE TABLE officials (id INTEGER PRIMARY KEY, session_slug TEXT, body TEXT, office TEXT, name TEXT,"
        " source_pages TEXT);"
        "CREATE TABLE role_sources (member_id INTEGER, session_slug TEXT, source_page TEXT);"
    )
    con.executemany(
        "INSERT INTO members (session_slug, chamber, name, role) VALUES (?,?,?,?)",
        [("s1", "house", "SAM B. BRADNER", None), ("s1", "senate", "M. G. Cunniff", None), ("s1", "house", "A. Other", None)],
    )
    con.executemany(
        "INSERT INTO officials (session_slug, body, office, name, source_pages) VALUES (?,?,?,?,?)",
        [
            ("s1", "House of Representatives", "Speaker", "Sam B. Bradner", '["38743 p10"]'),
            ("s1", "Senate", "President", "M. G. Cunniff", '["38743 p12"]'),
            ("s1", "House of Representatives", "Chief Clerk", "B. F. Thum", '["38743 p10"]'),
        ],
    )
    assert index.officer_roles(con, lambda *_: None) == 2
    assert con.execute("SELECT name, role FROM members ORDER BY id").fetchall() == [
        ("SAM B. BRADNER", "Speaker"),
        ("M. G. Cunniff", "President"),
        ("A. Other", None),
    ]
    assert con.execute("SELECT member_id, source_page FROM role_sources ORDER BY member_id").fetchall() == [
        (1, "38743 p10"),
        (2, "38743 p12"),
    ]
