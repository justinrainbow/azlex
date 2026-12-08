"""Mid-session member changes as the journals print them (``azlex_tools.journals.member_changes``)."""

from azlex_tools.journals import member_changes as mc


def test_a_credentials_report_on_an_appointed_member():
    """1953 House, first special session, p. 23."""
    r = mc.read_sentence(
        "Your Committee on Suffrage and Elections reports that it has examined the credentials of Mrs. Mabel Ellis, "
        "Yavapai county, district No. 1, appointed to fill the unexpired term of Mr. Henry Rush, resigned, finds the "
        "credentials in order and reports Mrs. Ellis is entitled to her seat"
    )
    assert r is not None
    assert (r["left"], r["successors"], r["how"], r["where"]) == (["Henry Rush"], ["Mabel Ellis"], "resigned", "Yavapai")


def test_a_list_of_appointments_one_part_each():
    """1934 Senate, third special session, p. 7 (scan): three senators appointed by boards of supervisors."""
    s = (
        "Peter Riley, appointed by the Board of Supervisors of Greenlee County as a State Senator to fill the vacancy "
        "caused by the resignation of C. C. Olney; Paul C. Keefe, appointed by the Board of Supervisors of Yavapai "
        "County as a State Senator, to fill the vacancy caused by the resignation of John F. Connor"
    )
    got = [mc.read_sentence(p) for p in mc._parts(s)]
    assert [(g["successors"], g["left"], g["where"]) for g in got if g] == [
        (["Peter Riley"], ["C. C. Olney"], "Greenlee"),
        (["Paul C. Keefe"], ["John F. Connor"], "Yavapai"),
    ]


def test_a_credentials_list_that_names_no_chamber():
    """1934 House, third special session, p. 11: the report's lines say only "to succeed"; the page is the
    credentials report's."""
    r = mc.read_sentence("Pima County: Mr. Wm. Spaid to succeed Mr. K. K. Surber (resigned)", seat_page=True)
    assert r is not None and (r["successors"], r["left"], r["how"]) == (["Wm. Spaid"], ["K. K. Surber"], "resigned")
    assert mc.read_sentence("Pima County: Mr. Wm. Spaid to succeed Mr. K. K. Surber (resigned)") is None


def test_a_committee_place_or_a_board_seat_is_no_member_change():
    """1931 Senate p. 64: a standing committee's places; 1958 Senate p. 58: the governor's highway commission."""
    assert mc.read_sentence("STATE INSTITUTIONS: Senator Connor appointed, vice Senator Hill") is None
    assert (
        mc.read_sentence(
            "Mr. L. F. (Letch) Quinn, Route 1, Box 604, Miami (Gila County) as a member of the state highway "
            "commission, for the term of office expiring on January 31, 1960, to fill the vacancy created by the "
            "resignation of Mr. James R. Heron"
        )
        is None
    )


def test_the_one_who_left_named_in_the_possessive_and_the_day_appointed():
    """1976 House p. 973 (a member's note in the index of the journal)."""
    r = mc.read_sentence(
        "He was replaced by Jacque Steiner who was appointed by the Maricopa County Board of Supervisors, July 6, 1976, "
        "to fill the unexpired portion of Mr. Skelly’s term"
    )
    assert r is not None
    assert (r["successors"], r["left"], r["appointed_date"]) == (["Jacque Steiner"], ["Skelly"], "1976-07-06")


def test_a_name_matched_to_the_legislature_s_members():
    roster = [
        {"name": "George P. Sellers", "chamber": "house", "counties": "Pinal", "district": None, "slug": "x"},
        {"name": "Frank W. Beer", "chamber": "house", "counties": "Maricopa", "district": None, "slug": "x"},
    ]
    hit = mc.match("Geo. Sellers", roster)
    assert hit is not None and hit["name"] == "George P. Sellers"
    assert mc.match("W. Sellers", roster) is None  # the initials differ
    assert mc.clean_name("Third Special Session") == ""


# --- the index and get_legislature, from real rows

JOURNAL_ROWS = """\
session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id\tpages\tcertainty
11th-legislature-2nd-special-session\tsenate\tGreenlee\tGreenlee\tHarry W. Hill\tresigned\t\tC. C. Olney\t\t1933-07-18\t45392\t297\tjournal
11th-legislature-2nd-special-session\tsenate\tCoconino\tCoconino\tEarl C. Slipher\tresigned\t\tGeorge Hochderffer\t\t\t45392\t364\tjournal
11th-legislature-3rd-special-session\tsenate\tGreenlee\tGreenlee\tC. C. Olney\tresigned\t\tPeter Riley\t\t1934-11-26\t45301\t7\tjournal
11th-legislature-3rd-special-session\tsenate\tYavapai\tYavapai\tJohn Francis Connor\tresigned\t\tPaul C. Keefe\t\t1934-11-26\t45301\t7\tjournal
11th-legislature-3rd-special-session\tsenate\tGila\tGila\tJohn P. Dougherty\tresigned\t\tDaniel E. Rienhardt\t\t1934-11-26\t45301\t7\tjournal
11th-legislature-3rd-special-session\thouse\tMaricopa\tMaricopa\tFrank W. Beer\tresigned\t\tJames E. DeSouza\t\t1934-11-26\t38778\t9\tjournal
31st-legislature-1st-regular-session\tsenate\tYuma\tYuma\tHarold C. Giss\tdied\t1973-04-15\tJones Osborn\t1973-04-26\t\t45442\t5\tjournal
40th-legislature-1st-regular-session\thouse\t\tDistrict 19\t\t\t\tJohn Keegan\t1991-03-11\t1991-03-12\t38707\t162\tuncertain: who left not read
"""
RICHARDS_ROWS = """\
session_slug\tchamber\tcounty\tleft\thow\tleft_date\tsuccessor\tseated_date\tnode_id\tpages\tcertainty
11th-legislature-2nd-special-session\tsenate\tCoconino\tEarl C. Slipher\tresigned\t1933-07-18\tGeorge Hochderffer\t1933-07-20\t40680\t19\tnarrative
11th-legislature-2nd-special-session\tsenate\tGreenlee\tHarry W. Hill\tresigned\t1933-07-10\tC. C. Olney\t\t40680\t13\tnarrative
11th-legislature\thouse\tMaricopa\tJ. Lee Loveless\tresigned\t\tFrank W. Beer\t\t40680\t6\tlist
"""


def _index(tmp_path):
    import sqlite3

    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "journals.tsv").write_text("# the journals' rows\n" + JOURNAL_ROWS)
    (folder / "richards.tsv").write_text("# Richards' rows\n" + RICHARDS_ROWS)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    sessions = [
        ("11th-legislature-1st-regular-session", 1933, 11, "1933-01-09", "1933-03-14"),
        ("11th-legislature-2nd-special-session", 1933, 11, "1933-06-27", "1933-06-27"),
        ("11th-legislature-3rd-special-session", 1934, 11, "1934-11-26", "1934-12-14"),
        ("31st-legislature-1st-regular-session", 1973, 31, "1973-01-08", "1973-05-19"),
        ("40th-legislature-1st-regular-session", 1991, 40, "1991-01-14", "1991-06-30"),
        ("40th-legislature-2nd-regular-session", 1992, 40, "1992-01-13", "1992-07-01"),
    ]
    for slug, year, leg, conv, sd in sessions:
        con.execute(
            "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, ?, ?, ?, ?)",
            (slug, year, leg, conv, sd),
        )
    members = [
        ("11th-legislature-1st-regular-session", 1933, "senate", "Harry W. Hill", "Greenlee", None),
        ("11th-legislature-1st-regular-session", 1933, "senate", "Earl C. Slipher", "Coconino", None),
        ("11th-legislature-1st-regular-session", 1933, "senate", "John Francis Connor", "Yavapai", None),
        ("11th-legislature-1st-regular-session", 1933, "senate", "John P. Dougherty", "Gila", None),
        ("11th-legislature-1st-regular-session", 1933, "senate", "Dodd L. Greer", "Apache", None),
        ("11th-legislature-1st-regular-session", 1933, "house", "Frank W. Beer", "Maricopa", None),
        ("31st-legislature-1st-regular-session", 1973, "senate", "Giss, Harold C.", "Yuma", 5),
        ("40th-legislature-2nd-regular-session", 1992, "house", "Keegan, John C", None, 19),
        ("13th-legislature-1st-regular-session", 1937, "senate", "Daniel E. Rienhardt", "Gila", None),
    ]
    for slug, year, ch, name, counties, district in members:
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, counties, district, party) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (slug, year, ch, name, counties, district, {"Daniel E. Rienhardt": "D", "Earl C. Slipher": "R"}.get(name)),
        )
    index.index_member_changes(con, lambda *_: None, folder)
    return con


def test_a_special_session_s_roster_with_the_seats_changed_by_then(tmp_path):
    """The 1934 third special session has no roster: the regular session's, with Hochderffer, Riley, Keefe, Rienhardt
    and DeSouza in the seats; Olney, appointed in 1933 and gone by 1934, is added and marked."""
    from azlex_mcp import store

    con = _index(tmp_path)
    got = store.get_legislature(con, "11th-legislature-3rd-special-session")
    [s] = got["result"]["sessions"]
    present = {m["name"] for m in s["members"] if m.get("present", True)}
    assert {"George Hochderffer", "Peter Riley", "Paul C. Keefe", "Daniel E. Rienhardt", "James E. DeSouza"} <= present
    assert not present & {
        "Harry W. Hill",
        "Earl C. Slipher",
        "John Francis Connor",
        "John P. Dougherty",
        "Frank W. Beer",
        "C. C. Olney",
    }
    hill = next(m for m in s["members"] if m["name"] == "Harry W. Hill")
    assert hill["present"] is False and hill["not_member"] == {"how": "resigned", "date": "1933-07-10", "by": "1933-07-18"}
    riley = next(m for m in s["members"] if m["name"] == "Peter Riley")
    assert riley["added"] is True and riley["fills"]["name"] == "C. C. Olney"
    assert len(s["seat_changes"]) == 6 and s["serving"]["senate"] == 5
    assert "seat_changes_from_journals" in [c["code"] for c in got["caveats"]]
    # the 1933 second special session's own Senate changes (the Senate sat on to August 4) are its, by the row's
    # session, whatever its sine die (the House's, June 27)
    [s2] = store.get_legislature(con, "11th-legislature-2nd-special-session")["result"]["sessions"]
    assert {c["left"]["name"] for c in s2["seat_changes"]} == {"Harry W. Hill", "Earl C. Slipher"}


def test_the_sources_joined_and_the_note_in_words(tmp_path):
    """Slipher's seat: the journal (no dates read) and Richards' History (resigned 1933-07-18, Hochderffer seated
    07-20) are one change, from both."""
    con = _index(tmp_path)
    row = con.execute("SELECT * FROM member_changes WHERE left_name = 'Earl C. Slipher'").fetchone()
    assert (row["source"], row["left_date"], row["seated_date"]) == ("both", "1933-07-18", "1933-07-20")
    note = con.execute("SELECT note FROM members WHERE name = 'Earl C. Slipher'").fetchone()[0]
    assert note == "resigned 1933-07-18; succeeded by George Hochderffer, seated 1933-07-20"


def test_a_death_on_the_roster_s_note_and_a_successor_with_no_predecessor_read(tmp_path):
    """1973: Senator Harold C. Giss died April 15, Jones Osborn appointed April 26; 1991: John Keegan appointed to a
    District 19 seat, who left not read."""
    from azlex_mcp import store

    con = _index(tmp_path)
    giss = con.execute("SELECT note FROM members WHERE name = 'Giss, Harold C.'").fetchone()[0]
    assert giss == "died 1973-04-15; succeeded by Jones Osborn"
    [s] = store.get_legislature(con, "31st-legislature-1st-regular-session")["result"]["sessions"]
    pt = next(m for m in s["members"] if "Giss" in m["name"])["partial_term"]
    assert (pt["inferred"], pt["left_mid_term"], pt["replaced_by"], pt["left_date"]) == (
        False,
        True,
        "Jones Osborn",
        "1973-04-15",
    )
    keegan = con.execute("SELECT note FROM members WHERE name = 'Keegan, John C'").fetchone()[0]
    assert keegan == "appointed to fill a vacancy; seated 1991-03-12"


def test_the_fuller_of_two_sources_names_for_one_person():
    """1934: the journal's "Riley" is Richards' "Peter Riley"; "J. Ney Miles" and "John Ney Miles" one man; "Frank Beer"
    and "Fred Beer" two."""
    assert mc._fuller("Riley", "Peter Riley") and mc._fuller("J. Ney Miles", "John Ney Miles")
    assert not mc._fuller("Frank Beer", "Fred Beer") and not mc._fuller("Peter Riley", "Riley")
    rows = [
        {"session_slug": "11th-legislature-3rd-special-session", "chamber": "senate", "left": "C. C. Olney", "successor": "Riley",
         "how": "resigned", "left_date": "", "seated_date": "1934-11-26", "source": "journal"},
        {"session_slug": "11th-legislature-3rd-special-session", "chamber": "senate", "left": "C. C. Olney",
         "successor": "Peter Riley", "how": "resigned", "left_date": "", "seated_date": "", "source": "richards"},
    ]  # fmt: skip
    [c] = mc.combine(rows)
    assert (c["successor"], c["seated_date"], c["disagree"]) == ("Peter Riley", "1934-11-26", [])


def test_a_change_the_borrowed_roster_already_shows_is_not_applied_again(tmp_path):
    """Frank W. Beer is on the 1933 regular roster (J. Lee Loveless gone before it was printed): at the 1934 third
    special session he is the printed row, marked as DeSouza's predecessor, not added a second time; his not_member
    has no day he left (none known), only the day DeSouza was seated."""
    from azlex_mcp import store

    con = _index(tmp_path)
    [s] = store.get_legislature(con, "11th-legislature-3rd-special-session")["result"]["sessions"]
    beers = [m for m in s["members"] if m["name"] == "Frank W. Beer"]
    assert len(beers) == 1 and not beers[0].get("added")
    assert beers[0]["not_member"] == {"how": "resigned", "date": None, "by": "1934-11-26"}
    assert not any((m.get("fills") or {}).get("name") == "J. Lee Loveless" for m in s["members"])
    assert s["serving"]["house"] == 1  # DeSouza for Beer


def test_an_added_successor_s_county_and_party(tmp_path):
    """Rienhardt fills Dougherty's Gila seat (the journal's list names Yavapai first, for Keefe), and is a Democrat on
    the 1937 roster."""
    from azlex_mcp import store

    con = _index(tmp_path)
    [s] = store.get_legislature(con, "11th-legislature-3rd-special-session")["result"]["sessions"]
    r = next(m for m in s["members"] if m["name"] == "Daniel E. Rienhardt")
    assert (r["counties"], r["party"]) == ("Gila", "D")


def test_the_caveats_of_a_special_session_with_its_seat_changes(tmp_path):
    from azlex_mcp import store

    con = _index(tmp_path)
    got = {c["code"]: c["text"] for c in store.get_legislature(con, "11th-legislature-3rd-special-session")["caveats"]}
    assert got["seat_changes_from_journals"].startswith("This special session has no roster of its own")
    assert "11th-legislature" not in got["seat_changes_from_journals"]
    assert "listed as seat changes" in got["roster_from_other_session"] and "is not shown" not in got["roster_from_other_session"]


def test_a_roster_s_footnote_mark_is_no_part_of_the_name(tmp_path):
    """The 1953 Session Laws roster: "*Deceased; H. S. Corbett" printed for Ewing's successor, "*James W. Ewing"."""
    from azlex_mcp import store
    from azlex_tools.people import rosters

    md = tmp_path / "21st-legislature-1st-regular-session" / "members.md"
    md.parent.mkdir()
    md.write_text(
        "## Senate\n\n| name | party | district | counties | home | page | note | role |\n|---|---|---:|---|---|---:|---|---|\n"
        "| *James W. Ewing | R |  | Pima | Tucson | 15 |  |  |\n| *Deceased; H. S. Corbett | R |  |  |  | 15 |  |  |\n"
    )
    rows = rosters.load_session(md)
    # the mark said as the page's key says it (252936 p. 17: "*Deceased; William S. Porter")
    assert [(r["name"], r["note"]) for r in rows] == [
        ("James W. Ewing", "marked * on the roster: deceased"),
        ("H. S. Corbett", "the roster prints “*Deceased” before the name: the seat's earlier member, deceased"),
    ]
    got = store._member_partial([{"name": r["name"], "note": r["note"]} for r in rows])
    assert not any("partial_term" in r for r in got)  # the mark alone says nothing of who left


def test_the_1953_roster_with_its_marks_its_ocr_slip_and_each_seat_once(tmp_path):
    """The 21st Legislature's regular-session roster (printed after the October special session): "*James W. Ewing" and
    "Deceased; H. S. Corbett" in one Senate seat, "*Rlijah Allen" (Elijah) and "*Deceased; William S. Porter" in one
    House seat, Jack Hays with his successor not printed. The member changes reach each: Corbett and Porter joined and
    did not leave, Allen died and was replaced by Porter, and each seat counts once."""
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index
    from azlex_tools.people import rosters

    md = tmp_path / "21st-legislature-1st-regular-session" / "members.md"
    md.parent.mkdir()
    md.write_text(
        "## Senate\n\n| name | party | district | counties | home | page | note | role |\n|---|---|---:|---|---|---:|---|---|\n"
        "| Bryant Whiting | R |  | Apache | Springerville | 15 |  |  |\n| *James W. Ewing | R |  | Pima | Tucson | 15 |  |  |\n"
        "| Deceased; H. S. Corbett | R |  |  |  | 15 |  |  |\n\n## House of Representatives\n\n"
        "| name | party | district | counties | home | page | note | role |\n|---|---|---:|---|---|---:|---|---|\n"
        "| *Rlijah Allen | R |  | Maricopa | Mesa | 17 |  |  |\n| *Deceased; William S. Porter | R |  | Maricopa | Ave Mesa | 17 |  |  |\n"
        "| Jack Hays | R |  | Maricopa | Phoenix | 18 |  |  |\n"
    )
    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "journals.tsv").write_text(
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id\tpages\tcertainty\n"
        "21st-legislature-1st-special-session\tsenate\tPima\tPima\tJames W. Ewing\tdied\t\tH. S. Corbett\t\t1953-10-13\t251885\t5\tjournal\n"
        "21st-legislature-1st-special-session\thouse\tMaricopa\tMaricopa\tElijah Allen\tdied\t\tWilliam S. Porter\t\t1953-10-13\t251884\t14\tjournal\n"
        "21st-legislature-1st-special-session\thouse\tMaricopa\tMaricopa\tJack Hays\tresigned\t\tJames B. Phillips\t\t1953-10-13\t251884\t14\tjournal\n"
    )
    (folder / "richards.tsv").write_text(
        "session_slug\tchamber\tcounty\tleft\thow\tleft_date\tsuccessor\tseated_date\tnode_id\tpages\tcertainty\n"
        "21st-legislature-1st-special-session\thouse\tMaricopa\tElijah Allen\tdied\t\tWilliam S. Porter\t\t40740\t5\tlist\n"
    )
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "21st-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, 1953, 21, '1953-01-12', '1953-03-21')",
        (slug,),
    )
    for r in rosters.load_session(md):
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, party, counties, note) VALUES (?, 1953, ?, ?, ?, ?, ?)",
            (slug, r["chamber"], r["name"], r["party"], ", ".join(r["counties"]), r["note"]),
        )
    index.index_member_changes(con, lambda *_: None, folder)
    notes = dict(con.execute("SELECT name, note FROM members").fetchall())
    # the mark said, then the change's words
    assert notes["Rlijah Allen"] == "marked * on the roster: deceased; died; succeeded by William S. Porter, seated 1953-10-13"
    assert notes["H. S. Corbett"] == (
        "the roster prints “Deceased” before the name: the seat's earlier member, deceased; appointed to succeed James W."
        " Ewing (died); seated 1953-10-13"
    )
    [s] = store.get_legislature(con, slug)["result"]["sessions"]
    pt = {m["name"]: m.get("partial_term") or {} for m in s["members"]}
    assert (pt["H. S. Corbett"]["inferred"], pt["H. S. Corbett"]["joined_mid_term"], pt["H. S. Corbett"]["left_mid_term"]) == (
        False,
        True,
        False,
    )
    # the roster's OCR slip shown as both sources spell it, the printed form kept
    allen = next(m for m in s["members"] if m.get("name_printed") == "Rlijah Allen")
    assert allen["name"] == "Elijah Allen" and allen["partial_term"]["replaced_by"] == "William S. Porter"
    assert pt["William S. Porter"]["left_mid_term"] is False
    assert s["serving"] == {"senate": 2, "house": 2}  # Whiting and Corbett; Porter and Hays (his successor not printed)


def test_an_appointed_successor_takes_the_predecessor_s_party():
    """A county board appoints from the departed member's party: the roster's party where it prints one, else the
    predecessor's; a difference noted; not for a successor seated after a contest."""
    from azlex_mcp import store

    assert store._successor_party(None, "R", "resigned") == ("R", "predecessor", None)
    assert store._successor_party("D", "D", "died") == ("D", "roster", None)
    assert store._successor_party("D", "R", "resigned") == ("D", "roster", "the roster prints D; the predecessor's party was R")
    assert store._successor_party(None, "R", "contest") == (None, None, None)


def test_the_1934_appointees_parties(tmp_path):
    """Hochderffer, on no roster, takes Slipher's party (R); Rienhardt keeps the party his own later roster prints."""
    from azlex_mcp import store

    con = _index(tmp_path)
    [s] = store.get_legislature(con, "11th-legislature-3rd-special-session")["result"]["sessions"]
    by = {m["name"]: m for m in s["members"]}
    assert (by["George Hochderffer"]["party"], by["George Hochderffer"]["party_source"]) == ("R", "predecessor")
    assert by["George Hochderffer"]["partial_term"]["party_source"] == "predecessor"
    assert (by["Daniel E. Rienhardt"]["party"], by["Daniel E. Rienhardt"]["party_source"]) == ("D", "roster")


def _change(**kw) -> dict:
    row = {"session_slug": "45th-legislature-1st-regular-session", "chamber": "senate", "where": "", "county": "",
           "left": "", "how": "", "left_date": "", "successor": "", "appointed_date": "", "seated_date": "",
           "sources": ["azlibrary"]}  # fmt: skip
    return row | kw


def test_a_leaver_the_printed_roster_lacks_is_added_where_they_sat_in_the_session():
    """2001 Senate (21009 p7-p8 prints Yrun and Jarrett with footnotes, not Nichols and Bowers): Nichols died during
    the session; Bowers's date is not in the row, but Jarrett was seated after the session adjourned (2001-05-10)."""
    roster = [{"chamber": "senate", "name": "Yrun, Virginia"}, {"chamber": "senate", "name": "Jarrett, Marilyn"}]
    nichols = _change(left='Dr. Andrew "Andy" Wilkinson Nichols, M.D.', how="died", left_date="2001-04-19",
                      successor="Virginia L. Yrun", seated_date="2001-04-26")  # fmt: skip
    bowers = _change(left="Russell Bowers", how="resigned", successor="Marilyn Black Jarrett", seated_date="2001-09-12")
    assert mc.predecessor(nichols, roster, "2001-01-08", "2001-05-10")[0] == "add"
    assert mc.predecessor(bowers, roster, "2001-01-08", "2001-05-10")[0] == "add"
    assert mc.bare_name(nichols["left"]) == 'Andrew "Andy" Wilkinson Nichols'
    assert mc.predecessor_note(bowers) == (
        "not on the session's printed roster: added from the record of the change (the State Library's page)"
    )


def test_an_added_leaver_s_name_takes_the_roster_s_form():
    surname_first = ["Yrun, Virginia", "Jarrett, Marilyn", "Jack A. Brown"]  # 2001: "Jack A. Brown" as printed
    assert mc.roster_form('Andrew "Andy" Wilkinson Nichols', surname_first) == 'Nichols, Andrew "Andy" Wilkinson'
    assert mc.roster_form("Russell Bowers", surname_first) == "Bowers, Russell"
    assert mc.roster_form("Milton O. Lindner, Sr.", surname_first) == "Lindner, Milton O., Sr."
    assert mc.roster_form("Harold C. Giss", ["A. W. Olcott", "Jones Osborn"]) == "Harold C. Giss"


def test_a_leaver_not_added_before_the_session_on_the_roster_or_with_no_date():
    roster = [{"chamber": "senate", "name": "Flake, Jake", "district": 5}, {"chamber": "house", "name": "Gleason, Lowell S"}]
    # on the roster under another spelling (2008)
    flake = _change(left='Franklin "Jake" Lars Flake', where="District 5", how="died", left_date="2008-06-08",
                    successor="Sylvia Allen")  # fmt: skip
    assert mc.predecessor(flake, roster, "2008-01-14", "2008-06-27") == ("skip", "on the roster, not linked: Flake, Jake")
    # another member of the surname, of another county (1965): not the leaver
    cook = _change(chamber="house", county="Pima", left="Harold L. Cook", how="resigned", left_date="1965-02-01")
    tay = [{"chamber": "house", "name": "W. L. (Tay) Cook", "counties": "Cochise"}]
    assert mc.predecessor(cook, tay, "1965-01-11", "1965-04-01")[0] == "add"
    # died 1996-11-28, before the 43rd Legislature convened
    king = _change(chamber="house", left='Edwin "Ned" H. King, Jr.', how="died", left_date="1996-11-28",
                   successor="Lowell S. Gleason", seated_date="1996-12-10")  # fmt: skip
    assert mc.predecessor(king, [roster[0]], "1997-01-13", "1997-04-21")[0] == "skip"
    # no date of leaving and the successor seated during the session: held
    mortensen = _change(chamber="house", left="Paul Mortensen", how="resigned", successor="Lela Steffey",
                        seated_date="1997-01-17")  # fmt: skip
    assert mc.predecessor(mortensen, roster, "1997-01-13", "1997-04-21")[0] == "hold"
    surname_only = _change(left="Carpenter", how="died", left_date="1967-02-07")
    assert mc.predecessor(surname_only, roster, "1967-01-09", None)[0] == "hold"
    assert mc.predecessor(flake, [], "2008-01-14", "2008-06-27")[0] == "skip"  # a session with no roster of its own


def test_the_index_adds_the_2001_senators_who_left(tmp_path):
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "azlibrary.tsv").write_text(
        "# the State Library's rows\n"
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id\tpages"
        "\tcertainty\tcite\n"
        "45th-legislature-1st-regular-session\tsenate\tMaricopa\tDistrict 21\tRussell Bowers\tresigned\t\t"
        "Marilyn Black Jarrett\t\t2001-09-12\tPerson/714\t\tone page\t\n"
        '45th-legislature-1st-regular-session\tsenate\tPima\tDistrict 13\t"Dr. Andrew ""Andy"" Wilkinson Nichols, M.D."'
        "\tdied\t2001-04-19\tVirginia L. Yrun\t\t2001-04-26\tPerson/1036; Person/1515\t\tboth pages\t\n"
    )
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "45th-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, 2001, 45, '2001-01-08', '2001-05-10')",
        (slug,),
    )
    for name, party, district in [("Jarrett, Marilyn", "R", 21), ("Yrun, Virginia", "D", 13), ("Solomon, Ruth", "D", 14)]:
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, party, district) VALUES (?, 2001, 'senate', ?, ?, ?)",
            (slug, name, party, district),
        )
    got = index.index_member_changes(con, lambda *_: None, folder)
    assert got["predecessors_added"] == 2
    rows = {r["name"]: dict(r) for r in con.execute("SELECT * FROM members")}
    bowers, nichols = rows["Bowers, Russell"], rows['Nichols, Andrew "Andy" Wilkinson']
    # no party inferred from the successor's: blank until the State Library's page gives one
    assert (bowers["party"], bowers["district"], bowers["counties"], bowers["page"]) == (None, 21, "Maricopa", None)
    assert bowers["note"] == (
        "not on the session's printed roster: added from the record of the change (the State Library's page); "
        "resigned; succeeded by Marilyn Black Jarrett, seated 2001-09-12"
    )
    assert nichols["party"] is None
    # the successor's note names him as his own row does, the State Library's "Dr." and "M.D." off
    assert rows["Yrun, Virginia"]["note"] == 'appointed to succeed Andrew "Andy" Wilkinson Nichols (died); seated 2001-04-26'
    assert mc.note_name("Mrs. W. G. Rosenbaum") == "Mrs. W. G. Rosenbaum"
    assert {r[0] for r in con.execute("SELECT left_member_id FROM member_changes")} == {bowers["id"], nichols["id"]}
    [s] = store.get_legislature(con, slug)["result"]["sessions"]
    assert (s["counts"]["senate"], s["serving"]["senate"]) == (5, 3)
    shown = next(m for m in s["members"] if "Nichols" in m["name"])
    assert shown["partial_term"]["inferred"] is False and shown["partial_term"]["how"] == "died"
    # the 2nd special session (November 2001) lends the regular roster: Bowers and Nichols gone by then
    special = "45th-legislature-2nd-special-session"
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, 2001, 45, '2001-11-13', '2001-12-19')",
        (special,),
    )
    [s] = store.get_legislature(con, special)["result"]["sessions"]
    gone = {m["name"] for m in s["members"] if m.get("present", True) is False}
    assert gone == {"Russell Bowers", 'Andrew "Andy" Wilkinson Nichols'}  # shown first name first
    assert s["serving"]["senate"] == 3
    # the successor's term: joined from the sources' facts, and no leave read from her predecessor's "(died)"
    parts = store._session_partials(con, slug)
    yrun = parts[rows["Yrun, Virginia"]["id"]]
    assert (yrun["inferred"], yrun["joined_mid_term"], yrun["left_mid_term"]) == (False, True, False)
    assert yrun["replaced"] == 'Andrew "Andy" Wilkinson Nichols'  # shown without the source's "Dr." and "M.D."


def _library_page(name: str, rows: list[tuple[str, str, str]]) -> str:
    cells = "".join(f"<tr><td>{s}</td><td>{c}</td><td>{p}</td></tr>" for s, c, p in rows)
    return (
        f"<h1>{name}</h1><h2>Arizona Legislative Service</h2>"
        f"<table><tr><th>Session</th><th>Chamber</th><th>Party</th></tr>{cells}</table>"
    )


def test_an_added_leaver_s_party_is_the_state_library_page_s_or_blank(tmp_path):
    """Bowers (legislator 144) takes the party his page gives for the 45th Legislature's 1st Regular Session in the
    Senate; Nichols, tied to no page, and a third whose page names two parties for that session, stay blank."""
    import sqlite3

    from azlex_tools import index

    slug = "45th-legislature-1st-regular-session"
    added = mc.predecessor_note(_change())
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("ALTER TABLE persons ADD COLUMN library_id INTEGER")
    for mid, name, lid, tie in [(1, "Bowers, Russell", 144, None), (2, "Nichols, Andrew", None, None), (3, "Doe, Jo", None, 9)]:
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, note) VALUES (?, ?, 2001, 'senate', ?, ?)",
            (mid, slug, name, f"{added}; resigned; succeeded by Someone"),
        )
        con.execute("INSERT INTO persons (id, key, name, library_id) VALUES (?, ?, ?, ?)", (mid, f"k{mid}", name, lid))
        con.execute("INSERT INTO person_members (member_id, person_id, library_id) VALUES (?, ?, ?)", (mid, mid, tie))
    pages = tmp_path / "people"
    pages.mkdir()
    (pages / "144.html").write_text(
        _library_page(
            "Russell Bowers",
            [
                ("44th Legislature, 2nd Regular", "Senate", "Democrat"),
                ("45th Legislature, 1st Regular", "House", "Democrat"),
                ("45th Legislature, 1st Regular", "Senate", "Republican"),
            ],
        )  # fmt: skip
    )
    (pages / "9.html").write_text(
        _library_page(
            "Jo Doe",
            [("45th Legislature, 1st Regular", "Senate", "Republican"), ("45th Legislature, 1st Regular", "Senate", "Democrat")],
        )  # fmt: skip
    )
    got = index.fill_added_leaver_parties(con, lambda *_: None, pages)
    assert got == {"rows": 3, "filled": 1, "no_page": 1, "no_single_party": 1}
    rows = {r[0]: r[1:] for r in con.execute("SELECT id, party, note FROM members")}
    assert rows[1] == (
        "R",
        f"{added}; party from the State Library's page; resigned; succeeded by Someone",
    )
    assert rows[2] == (None, f"{added}; resigned; succeeded by Someone")
    assert rows[3] == (None, f"{added}; resigned; succeeded by Someone")
    # no pages on disk (a test's build): every party left blank
    assert index.fill_added_leaver_parties(con, lambda *_: None, None)["no_page"] == 3


def test_a_successor_s_note_of_the_predecessor_s_leaving_is_no_leave_of_hers():
    from azlex_mcp import store

    note = 'appointed to succeed Andrew "Andy" Wilkinson Nichols (died); seated 2001-04-26'
    [m] = store._member_partial([{"name": "Yrun, Virginia", "note": note}])
    assert (m["partial_term"]["joined_mid_term"], m["partial_term"]["left_mid_term"]) == (True, False)


def test_a_change_s_note_goes_to_its_member_not_another_of_the_surname(tmp_path):
    """2008 Senate: Sylvia Allen succeeded Jake Flake; Carolyn Allen, also a senator, gets no note."""
    import sqlite3

    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "azlibrary.tsv").write_text(
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id\tpages"
        "\tcertainty\tcite\n"
        '48th-legislature-2nd-regular-session\tsenate\tNavajo\tDistrict 5\tFranklin "Jake" Lars Flake\tdied\t2008-06-08'
        "\tSylvia Allen\t\t\tPerson/1\t\tone page\t\n"
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    rows = [
        ("48th-legislature-1st-regular-session", "Flake, Jake", 5),
        ("48th-legislature-1st-regular-session", "Allen, Carolyn S", 8),
        ("48th-legislature-2nd-regular-session", "Flake, Jake", 5),
        ("48th-legislature-2nd-regular-session", "Allen, Carolyn S", 8),
        ("48th-legislature-2nd-regular-session", "Allen, Sylvia", 5),
    ]
    for slug, name, district in rows:
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, district) VALUES (?, 2008, 'senate', ?, ?)",
            (slug, name, district),
        )
    index.index_member_changes(con, lambda *_: None, folder)
    notes = {(s, n): note for s, n, note in con.execute("SELECT session_slug, name, note FROM members")}
    assert notes[("48th-legislature-2nd-regular-session", "Allen, Sylvia")] == (
        'appointed to succeed Franklin "Jake" Lars Flake (died)'
    )
    assert notes[("48th-legislature-1st-regular-session", "Allen, Carolyn S")] is None
    assert notes[("48th-legislature-2nd-regular-session", "Allen, Carolyn S")] is None


def test_the_1975_senate_district_10_change_a_human_reviewer_settled(tmp_path):
    """The 1975 Senate roster lists Sam Lena and Thomas Moore for District 10; the journal's footnotes (38701 p. 13)
    say Lena resigned January 20, 1975 and Moore was appointed to replace him. A human reviewer (2026-11-30): Lena
    declined the oath, to sit on the Pima County Board of Supervisors. The change, from the tracked file, makes Lena
    gone and the seat counted once."""
    import json
    import shutil
    import sqlite3
    from pathlib import Path

    from azlex_mcp import store
    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    shutil.copy(Path("data/member_changes/human_review.tsv"), folder / "human_review.tsv")
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "32nd-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, 1975, 32, '1975-01-13', '1975-05-30')",
        (slug,),
    )
    for name, d in (("Sam Lena", 10), ("Thomas Moore", 10), ("Bill Other", 11)):
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, party, district, counties) VALUES (?, 1975, 'senate', ?, 'D', ?, 'Pima')",
            (slug, name, d),
        )
    index.index_member_changes(con, lambda *_: None, folder)
    (c,) = con.execute("SELECT left_name, how, left_date, successor_name, source, refs FROM member_changes").fetchall()
    assert tuple(c)[:5] == ("Sam Lena", "declined to take the oath", "1975-01-20", "Thomas Moore", "journal")
    (journal, reviewed) = json.loads(c["refs"])
    assert journal == ["journal", "38701", "13"] and reviewed[0] == "reviewed" and "a human reviewer" in reviewed[2]
    notes = dict(con.execute("SELECT name, note FROM members").fetchall())
    assert notes["Sam Lena"] == (
        "declined to take the oath 1975-01-20; succeeded by Thomas Moore; left to become a member of the Pima County"
        " Board of Supervisors"
    )
    assert notes["Thomas Moore"] == "appointed to succeed Sam Lena (declined to take the oath)"
    [s] = store.get_legislature(con, slug)["result"]["sessions"]
    assert (s["counts"]["senate"], s["serving"]["senate"]) == (3, 2)


# --- the 2007-2025 footnotes' spellings, and others the rosters print another way (2026-12-02)


def test_a_surname_of_two_words_capitals_accents_or_a_degree_is_the_roster_s():
    """The rosters' "Surname, Given" with a surname of two words, in capitals or with an accent, and a generation or
    degree after it, are the changes' names (2008, 2009, 2014, 2022, 2024)."""
    for change, roster in [
        ("Nancy Young Wright", "Young Wright, Nancy"),
        ("David E. Funkhouser, III", "Funkhouser III, David"),
        ("Robert Clark Cannell, M.D.", "Cannell, Robert"),
        ("Norma A. Munoz", "Norma A. Muñoz"),
        ("Raquel Teran", "TERÁN, Raquel"),
        ("Marcelino Quiñonez", "QUINONEZ, Marcelino"),
        ("Stephanie Stahl-Hamilton", "STAHL HAMILTON, Stephanie"),
        ("Elda Luna-Nájera", "LUNA-NÁJERA, Elda"),
    ]:
        assert mc._key(change) == mc._key(roster), (change, roster)
        assert mc.match(change, [{"name": roster, "chamber": "house", "counties": "", "district": 1}]) is not None
    assert mc._key("Giss, Harold C.") == ("giss", "h")
    assert mc._key("Hubbard, Arthur J., Sr") == ("hubbard", "a")


def _row(i: int, name: str, chamber: str, district: int | None, counties: str = "") -> dict:
    return {"id": i, "slug": "x", "chamber": chamber, "name": name, "counties": counties, "district": district}


def test_a_spelling_a_letter_or_two_from_the_roster_s_in_the_seat():
    """The 2022 House journal's footnotes: "Aaron Liberman" (District 28) is Aaron Lieberman, "Jamacita Peshlaki" (the
    Senate, no district: her successor Theresa Hatathlie's, 7) is Jamescita Peshlakai; the 2024 House roster's
    "LIGOURI, Sarah" (District 5) is Sarah Liguori. Never the change's other side, another seat or a given name
    that disagrees."""
    house = [_row(1, "Aaron Lieberman", "house", 28), _row(2, "LIGUORI, Sarah", "house", 28)]
    assert (hit := mc.close_match("Aaron Liberman", house, "house", 28, "")) and hit["id"] == 1
    assert mc.close_match("Aaron Liberman", house, "house", 27, "") is None  # another district
    assert mc.close_match("Aaron Liberman", house, "house", None, "") is None  # no seat known
    senate = [_row(3, "Jamescita Peshlakai", "senate", 7), _row(4, "HATATHLIE, Theresa", "senate", 7)]
    assert (hit := mc.close_match("Jamacita Peshlaki", senate, "senate", 7, "", [4])) and hit["id"] == 3
    assert mc.close_match("Sarah Liguori", [_row(5, "LIGOURI, Sarah", "house", 5)], "house", 5, "")
    # Debora Norris left, Noemi Rodriguez Norris succeeded (2002): the one of the surname is the other side
    norris = [_row(6, "Norris, Debora", "house", 11)]
    assert mc.close_match("Noemi Rodriguez Norris", norris, "house", 11, "", [6]) is None
    # W. L. (Tay) Cook is not Harold L. Cook (1965); "Gleason, Mike" is no close spelling of Lowell S. Gleason
    assert mc.close_match("Harold L. Cook", [_row(7, "W. L. (Tay) Cook", "house", 16)], "house", 16, "") is None
    assert mc.close_match("Lowell S. Gleason", [_row(8, "Gleason, Mike", "house", 15)], "house", 15, "") is None
    # before districts, the county ("Thomas Malony" of Pima, 1931: "Thos. Maloney")
    pima = [_row(9, "Thos. Maloney", "house", None, "Pima")]
    assert (hit := mc.close_match("Thomas Malony", pima, "house", None, "Pima")) and hit["id"] == 9
    assert mc.close_match("Thomas Malony", pima, "house", None, "Yuma") is None


def test_a_widow_by_her_husband_s_initials_the_change_s_own_form_and_the_library_s_nickname():
    """1949: "Mrs. W. G. Rosenbaum", the roster's, is Edwynne C. (Polly) Rosenbaum, who succeeded her husband, not
    W. G. Rosenbaum, who died; 1955: "Josephine Bailey (Mrs. Weldon Bailey)"; 1937: "Gus Wieden" is August Wieden
    (the State Library's 'Wieden, August "Gus" C. F.'); 1955: "Milton O. Lindner, Sr." beside the rosters' "M. O.
    (Moe) Lindner" and "M. A. (Moe) Lindner"."""
    assert not mc.given_agree("W. G. Rosenbaum", "Mrs. W. G. Rosenbaum")
    assert mc.given_agree("Mabel Ellis", "Mrs. Mabel Ellis")
    assert mc.widow_of("Edwynne C. (Polly) Rosenbaum", "W. G. Rosenbaum") == "Mrs. W. G. Rosenbaum"
    assert mc.widow_of("Thelma Bollinger", "Mrs. C. Clyde Bollinger") == ""
    assert mc.widow_of("Lowell S. Gleason", 'Edwin "Ned" H. King, Jr.') == ""
    nicks = mc.library_nicknames(
        [
            {"surname": "Wieden", "given": "August C. F.", "nickname": "Gus"},
            {"surname": "Kenney", "given": "Donald J.", "nickname": "Don"},
        ]
    )
    assert mc.alternate_names("Gus Wieden", nicks) == ["August Wieden"]
    assert mc.alternate_names("Josephine Bailey (Mrs. Weldon Bailey)", nicks) == ["Mrs. Weldon Bailey"]
    assert mc.alternate_names("Gus Smith", nicks) == []
    lindner = [
        _row(10, "M. A. (Moe) Lindner", "house", None, "Yavapai"),
        _row(11, "M. O. (Moe) Lindner", "house", None, "Yavapai"),
    ]
    assert (hit := mc.match("Milton O. Lindner, Sr.", lindner, "house")) and hit["id"] == 11


def test_the_index_links_the_2022_footnotes_and_adds_no_row(tmp_path):
    """The 2022 House journal's footnotes, as azleg_journals.tsv has them, against the 55th Legislature's rosters as
    they print the members: each side linked, no leaver added from a footnote's spelling. The 1949 change: the widow's
    row is the successor's, and W. G. Rosenbaum, with no row of his own, is left unlinked."""
    import sqlite3

    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    head = (
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id"
        "\tpages\tcertainty\n"
    )
    s = "55th-legislature-2nd-regular-session"
    (folder / "azleg_journals.tsv").write_text(
        "# the 2022 House journal's footnotes\n" + head
        + f"{s}\thouse\t\tDistrict 28\tAaron Liberman\tresigned\t2021-09-20\tSarah Liguori\t2021-10-18\t2021-10-26\thouse-2022\t10\tjournal\n"
        + f"{s}\thouse\t\tDistrict 10\tStephanie Stahl-Hamilton\tresigned\t2021-10-28\tMorgan Abraham\t2021-12-07\t2021-12-09\thouse-2022\t10\tjournal\n"
        + f"{s}\tsenate\t\t\tJamacita Peshlaki\tresigned\t\tTheresa Hatathlie\t2022-01-10\t\thouse-2022\t13\tjournal\n"
        + f"{s}\tsenate\t\t\tKristen Engel\tresigned\t2021-09-08\tStephanie Stahl-Hamilton\t2021-10-19\t2021-10-20\thouse-2022\t13\tjournal\n"
    )  # fmt: skip
    (folder / "richards.tsv").write_text(
        "# Richards' rows\nsession_slug\tchamber\tcounty\tleft\thow\tleft_date\tsuccessor\tseated_date\tnode_id\tpages"
        "\tcertainty\n19th-legislature-1st-regular-session\thouse\tGila\tW. G. Rosenbaum\tdied\t1949-01-12"
        "\tEdwynne C. (Polly) Rosenbaum\t1949-01-17\t40833\t45-49\tnarrative\n"
    )
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    first = "55th-legislature-1st-regular-session"
    for slug, year, leg, conv, sd in [
        (first, 2021, 55, "2021-01-11", "2021-06-30"),
        (s, 2022, 55, "2022-01-10", "2022-06-25"),
        ("19th-legislature-1st-regular-session", 1949, 19, "1949-01-10", "1949-03-19"),
    ]:
        con.execute(
            "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, ?, ?, ?, ?)",
            (slug, year, leg, conv, sd),
        )
    members = [
        (first, 2021, "house", "Aaron Lieberman", 28, None),
        (first, 2021, "house", "Stephanie Stahl Hamilton", 10, None),
        (first, 2021, "senate", "Jamescita Peshlakai", 7, None),
        (first, 2021, "senate", "Kirsten Engel", 10, None),
        (s, 2022, "house", "LIGUORI, Sarah", 28, None),
        (s, 2022, "house", "ABRAHAM, Morgan", 10, None),
        (s, 2022, "senate", "HATATHLIE, Theresa", 7, None),
        (s, 2022, "senate", "STAHL HAMILTON, Stephanie", 10, None),
        ("19th-legislature-1st-regular-session", 1949, "house", "Mrs. W. G. Rosenbaum", None, "Gila"),
    ]
    for slug, year, ch, name, district, counties in members:
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, district, counties) VALUES (?, ?, ?, ?, ?, ?)",
            (slug, year, ch, name, district, counties),
        )
    got = index.index_member_changes(con, lambda *_: None, folder)
    assert got.get("predecessors_added", 0) == 0
    names = dict(con.execute("SELECT id, name FROM members").fetchall())
    assert len(names) == len(members)  # no row added
    links = {
        (r["left_name"], r["successor_name"]): (names.get(r["left_member_id"]), names.get(r["successor_member_id"]))
        for r in con.execute("SELECT * FROM member_changes")
    }
    assert links == {
        ("Aaron Liberman", "Sarah Liguori"): ("Aaron Lieberman", "LIGUORI, Sarah"),
        ("Stephanie Stahl-Hamilton", "Morgan Abraham"): ("Stephanie Stahl Hamilton", "ABRAHAM, Morgan"),
        ("Jamacita Peshlaki", "Theresa Hatathlie"): ("Jamescita Peshlakai", "HATATHLIE, Theresa"),
        ("Kristen Engel", "Stephanie Stahl-Hamilton"): ("Kirsten Engel", "STAHL HAMILTON, Stephanie"),
        ("W. G. Rosenbaum", "Edwynne C. (Polly) Rosenbaum"): (None, "Mrs. W. G. Rosenbaum"),
    }


def test_the_party_flips_notes_are_kept_when_the_file_is_written_again(tmp_path):
    """data/review/party_flips.tsv's notes (evidence for the human reviewer) survive the build's rewrite: Arnold
    Elias's 1961 special-session L, the roster line's own "(D)"."""
    from azlex_tools.people import party_flips

    out = tmp_path / "party_flips.tsv"
    note = 'the roster\'s own line reads "Arnold Elias (D)"'
    out.write_text(
        "# the review file\n" + "\t".join(party_flips.COLUMNS) + "\n"
        "elias-arnold-24-house\tArnold Elias\thouse\t25th-legislature-1st-regular-session\tD"
        f"\t25th-legislature-1st-special-session\tL\t393\t{note}\n"
    )
    a = {"person": "elias-arnold-24-house", "session": "25th-legislature-1st-regular-session", "party": "D"}
    b = {"name": "Arnold Elias", "chamber": "house", "session": "25th-legislature-1st-special-session", "party": "L"}
    party_flips.write([(a, {**b, "library_id": 393})], out)
    [row] = [x for x in out.read_text().splitlines() if x.startswith("elias")]
    assert row.split("\t")[-1] == note


def test_a_successor_s_two_notes_of_her_predecessor_s_leaving_are_no_leave_of_hers():
    """2024's "LIGOURI, Sarah": the roster's "to replace Representative Jennifer Longdon who resigned" and the index's
    "appointed to succeed Jennifer Longdon (resigned)" in one note: she joined mid-term, and did not leave."""
    from azlex_mcp import store

    note = (
        "Sworn in February 8, 2024 to replace Representative Jennifer Longdon who resigned January 26, 2024; "
        "appointed to succeed Jennifer Longdon (resigned)"
    )
    [r] = store._member_partial([{"name": "LIGOURI, Sarah", "chamber": "house", "district": 5, "note": note}])
    assert (r["partial_term"]["joined_mid_term"], r["partial_term"]["left_mid_term"]) == (True, False)


def _real_changes_index(tmp_path, sessions, members):
    """An index of the tracked member-change files (the journals', Richards', the reviewed corrections) over the
    sessions and roster rows given."""
    import shutil
    import sqlite3
    from pathlib import Path

    from azlex_tools import index

    folder = tmp_path / "member_changes"
    (folder / "reviewed").mkdir(parents=True)
    for f in ("journals.tsv", "richards.tsv", "reviewed/corrections.tsv"):
        shutil.copy(Path("data/member_changes") / f, folder / f)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for slug, year, conv, sd in sessions:
        leg = int(slug.split("-")[0].rstrip("stndrh"))
        con.execute(
            "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?, ?, ?, ?, ?)",
            (slug, year, leg, conv, sd),
        )
    for slug, year, name, county, home in members:
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, party, counties, home) VALUES (?, ?, 'house', ?, 'D', ?, ?)",
            (slug, year, name, county, home),
        )
    index.index_member_changes(con, lambda *_: None, folder)
    return con


def test_a_widow_s_partial_term_is_hers_not_her_late_husband_s(tmp_path):
    """1949: the 19th Legislature's roster prints "Mrs. W. G. Rosenbaum", Edwynne C. (Polly) Rosenbaum, appointed to
    succeed her husband, who died 1949-01-12 (Richards' History; the journal; a human reviewer's correction). Her
    row joined mid-term and did not leave; her printed name is kept."""
    from azlex_mcp import store

    slug = "19th-legislature-1st-regular-session"
    con = _real_changes_index(
        tmp_path, [(slug, 1949, "1949-01-10", "1949-03-19")], [(slug, 1949, "Mrs. W. G. Rosenbaum", "Gila", "Hayden")]
    )
    [s] = store.get_legislature(con, slug)["result"]["sessions"]
    [m] = [m for m in s["members"] if "Rosenbaum" in m["name"]]
    assert m["name"] == "Mrs. W. G. Rosenbaum" and "name_printed" not in m
    assert m["note"] == "appointed to succeed W. G. Rosenbaum (died); seated 1949-01-17"
    pt = m["partial_term"]
    assert (pt["joined_mid_term"], pt["left_mid_term"], pt["replaced"]) == (True, False, "W. G. Rosenbaum")
    assert "replaced_by" not in pt and "how" not in pt


def test_a_member_linked_by_the_change_s_own_form_has_both_sides_of_her_term(tmp_path):
    """1955: Richards' History seats "Josephine Bailey (Mrs. Weldon Bailey)" in Robert R. Hathaway's place on
    1955-01-10, and has her resign, Hathaway succeeding her, seated 1955-10-24. The roster's "Mrs. Weldon Bailey"
    joined mid-term and left, each by the change the index linked to her row."""
    from azlex_mcp import store

    first, special = "22nd-legislature-1st-regular-session", "22nd-legislature-1st-special-session"
    con = _real_changes_index(
        tmp_path,
        [(first, 1955, "1955-01-10", "1955-04-03"), (special, 1955, "1955-10-24", "1955-11-28")],
        [
            (first, 1955, "Robert R. Hathaway", "Santa Cruz", "Nogales"),
            (first, 1955, "Mrs. Weldon Bailey", "Santa Cruz", "Tubac"),
            (special, 1955, "Robert R. Hathaway", "Santa Cruz", "Nogales"),
        ],
    )
    [s] = store.get_legislature(con, first)["result"]["sessions"]
    [m] = [m for m in s["members"] if "Bailey" in m["name"]]
    pt = m["partial_term"]
    assert (pt["joined_mid_term"], pt["left_mid_term"]) == (True, True)
    assert (pt["replaced"], pt["seated_date"], pt["how"], pt["replaced_by"]) == (
        "Robert R. Hathaway",
        "1955-01-10",
        "resigned",
        "Robert R. Hathaway",
    )


def test_a_committee_place_left_or_a_member_s_wife_s_death_is_no_member_change():
    """No seat changed hands, though no successor is named: a committee or a chairmanship resigned (1912 Senate pp.
    78, 91, 96; 1982 House p. 61), a board or committee filled by the governor or the President (1957 Senate p. 248,
    1961 Senate p. 83), and a member's wife's death (1943 Senate p. 29, 1919 House p. 41, 1929 House p. 211)."""
    for s in (
        "The President appointed Senator Wessel as Chairman of the Committee on Mines and Mining, vice Senator Lovin resigned",
        "On account of the press of work in connection with the Joint Committee on Revision of the Code, Senator "
        "Hechtman resigned as a member of the special committee appointed by the President, and without objection, "
        "Senator Kinney was appointed to serve in his stead",
        "Without objection, Senator Kinney resigned from the committee appointed by the Senate in the matter of the "
        "investigation of the State Prison at Florence",
        "Speaker Kelley announced acceptance of Representative Goodwin's resignation as Chairman of the Appropriations "
        "Committee and appointed the Vice Chairman, Representative Wettaw, as Acting Chairman of the Committee on "
        "Appropriations pending further notice",
        "Dear Mr. President: I have today appointed Mr. J. R. McEvoy, of Holbrook, Navajo County, as a member of the "
        "Arizona Development Board, to fill a vacancy created by the resignation of Senator J. Morris Richards",
        "(On August 10, 1961, Senator Dan S. Kitchel was appointed to the Welfare Advisory Committee to replace Senator "
        "Charles S. Goff who had resigned)",
        "JAMES MINOTTO Mr. Keefe, on behalf of the members of the Senate, introduced Senate Resolution No. 2 on the "
        "death of Mrs. James Minotto, which was read in full as follows: A RESOLUTION On the death of the wife of "
        "Senator James Minotto",
        "WHEREAS, Mrs. Chas. R. Waters, wife of the Representative of Mohave County, is dead after a life characterized "
        "by a uniform kindness and courtesy; BE IT RESOLVED, That the House of Representatives of the State of Arizona "
        "sincerely regrets the death of Mrs. Waters",
        "Mr. Speaker announced the death of Mrs. Hinton, the wife of the Honorable A. E. Hinton, member of the House, on "
        "Friday, February 15, 1929",
    ):
        assert mc.read_sentence(s) is None, s
    # a member who resigned their seat is still read
    r = mc.read_sentence("Senator Slipher resigned his seat in the Senate")
    assert r is not None and r["left"] == ["Slipher"]


def _mention(quote: str, journal: str, slug: str, year: int, page: int = 1, seat_page: bool = False) -> dict:
    r = mc.read_sentence(quote, seat_page)
    assert r is not None, quote
    return {**r, "node": "x", "journal": journal, "year": year, "page": page, "day": None, "session_slug": slug,
            "quote": quote}  # fmt: skip


def test_a_leaver_by_surname_alone_is_one_member_of_the_chamber_or_none():
    """1977 House journal p. 1121: "Mr. Hubbard's term" is Representative Keith W. Hubbard's (District 21), whom no
    roster of the 33rd Legislature prints: not Senator Arthur J. Hubbard. 1960 Senate p. 7: "Senator Bollinger of
    Mohave County" is the one Senator of the surname."""
    slug = "33rd-legislature-1st-regular-session"
    roster = {"33rd": [{"slug": slug, "chamber": "senate", "name": "Hubbard, Arthur J., Sr", "counties": "", "district": 3},
                       {"slug": slug, "chamber": "house", "name": "Kenney, Donald J", "counties": "", "district": 21}]}  # fmt: skip
    q = (
        "He was replaced by Donald J. Kenney who was appointed by the Maricopa County Board of Supervisors, April 25, "
        "1977, to fill the unexpired portion of Mr. Hubbard’s term."
    )
    (c,) = mc.changes([_mention(q, "house", slug, 1977)], roster)
    assert (c["chamber"], c["left"], c["successor"]) == ("house", "Hubbard", "Kenney, Donald J")
    assert "left" not in c["matched"]

    slug = "24th-legislature-2nd-regular-session"
    roster = {
        "24th": [{"slug": slug, "chamber": "senate", "name": "Mrs. Thelma Bollinger", "counties": "Mohave", "district": None}]
    }
    q = (
        "President Carpenter stated that because of the death of Senator Bollinger of Mohave County he had the sad "
        "duty to announce a vacancy in the Senate membership"
    )
    (c,) = mc.changes([_mention(q, "senate", slug, 1960)], roster)
    assert (c["chamber"], c["left"], c["how"]) == ("senate", "Mrs. Thelma Bollinger", "died")


def test_the_seat_a_sentence_names_decides_the_chamber():
    """1955 House journal p. 10: Neilson Brown resigned the House seat (he sits in the Senate on the 22nd
    Legislature's roster), not a Senate seat. (Whose seat Mrs. Weldon Bailey took in the 22nd is left to Richards'
    History, which seats her in Robert R. Hathaway's place.)"""
    slug = "22nd-legislature-1st-regular-session"
    roster = {"22nd": [{"slug": slug, "chamber": "senate", "name": "Neilson Brown", "counties": "Santa Cruz", "district": None},
                       {"slug": slug, "chamber": "house", "name": "Mrs. Weldon Bailey", "counties": "Santa Cruz", "district": None}]}  # fmt: skip
    q = (
        "Your Committee on Credentials herewith reports that the seat from Santa Cruz county was formerly held by "
        "Neilson Brown; that on the 15th day of December, 1954, the resignation of Neilson Brown was received by "
        "Representative John Smith, Speaker of the House of the 21st legislature, who, on the same day duly transmitted "
        "such resignation to the governor of the state of Arizona; that on the 15th day of December, 1954 the "
        "resignation of Neilson Brown was accepted by the governor; that thereafter and on the 20th day of December, "
        "1954, Mrs. Weldon Bailey was duly appointed by the Board of Supervisors of Santa Cruz county to the House of "
        "Representatives as a member of the legislature for the seat left vacant by the resignation of Neilson Brown"
    )
    (c,) = mc.changes([_mention(q, "house", slug, 1955)], roster)
    assert (c["chamber"], c["left"], c["how"]) == ("house", "Neilson Brown", "resigned")
    assert c["matched"] == ""  # no House member of the 22nd is Neilson Brown: not Senator Neilson Brown


def test_from_1967_a_leave_and_an_arrival_are_joined_by_district_or_the_day_of_appointment_never_the_county():
    """1993 House journal's index (38700 pp. 449, 463, 492, 493): Nancy Wessel (District 19) resigned 4/12, David L.
    Eberhart appointed 4/19; Jane Dee Hull (District 18) resigned 10/4, Barry Wong appointed 10/8. All four name
    Maricopa County's board; the 1993 roster's footnotes pair them so ("Barry Wong was sworn in 10/14/93 to replace
    Jane Dee Hull who resigned 10/4/93")."""
    slug = "41st-legislature-1st-regular-session"
    roster = {
        "41st": [
            {"slug": slug, "chamber": "house", "name": n, "counties": "", "district": d}
            for n, d in (("Wessel, Nancy", 19), ("Eberhart, David", 19), ("Hull, Jane Dee", 18), ("Wong, Barry", 18))
        ]
    }
    quotes = [
        (449, "Rules House Interim Committee to Review the Expenditure of Monies from the Heritage Fund ** appointed by "
              "Maricopa County Board of Supervisors on 4/19 to fill unexpired term of Nancy K. Wessel who resigned on 4/12 "
              "sworn in as State Representative of District 19, 4/20"),
        (463, "Barry Wong appointed by Maricopa County Board of Supervisors to fill vacancy, 10/8"),
        (492, "David L. Eberhart appointed by Maricopa County Board of Supervisors on 4/19 to fill vacancy."),
        (493, "478 INDEX TO HOUSE JOURNAL WONG, BARRY** (R) District 18 Member of Committees on Economic Development, "
              "International Trade & Tourism; Human Services; Public Institutions ** appointed by Maricopa County Board of "
              "Supervisors on 10/8 to fill unexpired term of Jane Dee Hull who resigned on 10/4 } sworn in as State "
              "Representative of District 18, 10/14"),
    ]  # fmt: skip
    got = mc.changes([_mention(q, "house", slug, 1993, page, seat_page=True) for page, q in quotes], roster)
    assert sorted((c["left"], c["successor"], c["where"], c["appointed_date"]) for c in got) == [
        ("Hull, Jane Dee", "Wong, Barry", "District 18", "1993-10-08"),
        ("Wessel, Nancy", "Eberhart, David", "District 19", "1993-04-19"),
    ]


def test_before_1967_a_leave_and_an_arrival_of_one_county_are_one_change():
    a = {"where": "Gila", "_year": 1953, "appointed_date": "", "_appointed": ""}
    assert mc._one_seat(a, {**a})
    b = {"where": "Maricopa", "_year": 1993, "appointed_date": "", "_appointed": ""}
    assert not mc._one_seat(b, {**b})  # a county alone joins nothing from 1967
    assert mc._one_seat({**b, "where": "District 19"}, {**b, "where": "District 19"})
    assert not mc._one_seat({**b, "where": "District 19", "_appointed": "1993-04-19"},
                            {**b, "where": "District 18", "appointed_date": "1993-04-19"})  # fmt: skip


def test_a_leaver_read_as_the_successor_takes_the_other_source_s_leaver():
    """1960: the Senate journal's "Bollinger" was matched to the roster's Mrs. Thelma Bollinger, so the change had her
    leave the seat she was appointed to. Richards' History names the one who died, C. Clyde Bollinger."""
    rows = [
        {"session_slug": "24th-legislature-2nd-regular-session", "chamber": "senate", "left": "Mrs. Thelma Bollinger",
         "successor": "", "how": "died", "left_date": "", "seated_date": "", "source": "journal"},
        {"session_slug": "24th-legislature-2nd-regular-session", "chamber": "senate", "left": "C. Clyde Bollinger",
         "successor": "Thelma Bollinger", "how": "died", "left_date": "1959-06-03", "seated_date": "1960-01-11",
         "source": "richards"},
    ]  # fmt: skip
    [c] = mc.combine(rows)
    assert (c["left"], c["successor"], c["left_date"]) == ("C. Clyde Bollinger", "Thelma Bollinger", "1959-06-03")
    assert ("left", "Mrs. Thelma Bollinger", "journal") in c["disagree"]


def test_a_change_whose_leaver_is_its_successor_is_refused(tmp_path):
    """A change whose two sides match one member (the 1960 Bollinger change, before the fix: left_member_id and
    successor_member_id both Thelma Bollinger's) is not stored."""
    import sqlite3

    from azlex_tools import index

    folder = tmp_path / "member_changes"
    folder.mkdir()
    head = "session_slug\tchamber\tcounty\tleft\thow\tleft_date\tsuccessor\tseated_date\tnode_id\tpages\tcertainty\n"
    (folder / "richards.tsv").write_text(
        "# Richards' rows\n" + head + "24th-legislature-2nd-regular-session\tsenate\tMohave\tMrs. Thelma Bollinger\tdied"
        "\t1959-06-03\tThelma Bollinger\t1960-01-11\t40804\t8\tnarrative\n"
    )
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die)"
        " VALUES ('24th-legislature-2nd-regular-session', 1960, 24, '1960-01-11', '1960-03-26')"
    )
    con.execute(
        "INSERT INTO members (session_slug, year, chamber, name, counties) VALUES"
        " ('24th-legislature-2nd-regular-session', 1960, 'senate', 'Mrs. Thelma Bollinger', 'Mohave')"
    )
    logged: list[str] = []
    got = index.index_member_changes(con, logged.append, folder)
    assert got.get("refused_self_succession") == 1 and not got.get("changes")
    assert con.execute("SELECT COUNT(*) FROM member_changes").fetchone()[0] == 0
    assert any("Bollinger" in x for x in logged)


def test_a_member_recalled_is_a_change_from_the_canvass_and_both_notes_say_so():
    """2011's recall in Senate District 18: Russell Pearce lost to Jerry Lewis (the canvass in election_results). The
    change is recorded once, Pearce's note "recalled; succeeded by Jerry Lewis", Lewis's rows "elected in the 2011
    recall election to succeed Russell Pearce (recalled)" after the roster's own words; a recall the member survived,
    or a race naming no sitting member, changes nothing; a second run adds nothing."""
    import sqlite3 as _sqlite3

    from azlex_mcp import store
    from azlex_tools import index as _index

    con = _sqlite3.connect(":memory:")
    con.executescript(_index.SCHEMA)
    s1, s2 = "50th-legislature-1st-regular-session", "50th-legislature-2nd-regular-session"
    con.executemany(
        "INSERT INTO members (id, session_slug, year, chamber, name, name_key, district, note) VALUES (?,?,?,?,?,?,?,?)",
        [(1, s1, 2011, "senate", "Pearce, Russell", "pearce russell", 18, None),
         (2, s1, 2011, "senate", "Lewis, Jerry", "lewis jerry", 18, "Sworn in on 11/22/2011"),
         (3, s2, 2012, "senate", "Lewis, Jerry", "lewis jerry", 18, None),
         (4, s1, 2011, "senate", "Smith, Ann", "smith ann", 9, None)],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate, winner,"
        " member_id) VALUES (?, 2011, ?, 2011, 'State Senator', ?, ?, ?, ?)",
        [(s1, "2011 Recall", "18", "Jerry Lewis", 1, 2), (s1, "2011 Recall", "18", "Russell Pearce", 0, 1),
         (s1, "2011 Recall", "18", "Olivia Cortes (Withdrawn)", 0, None),
         (s1, "2011 Recall", "9", "Ann Smith", 1, 4), (s1, "2011 Recall", "9", "Bob Jones", 0, None)],
    )  # fmt: skip
    assert _index.index_recalls(con, lambda *_: None)["recalled"] == 1
    assert _index.index_recalls(con, lambda *_: None).get("recalled") is None
    notes = dict(con.execute("SELECT id, note FROM members"))
    assert notes[1] == "recalled; succeeded by Jerry Lewis"
    assert notes[2] == "Sworn in on 11/22/2011; elected in the 2011 recall election to succeed Russell Pearce (recalled)"
    assert notes[3] == "elected in the 2011 recall election to succeed Russell Pearce (recalled)"
    assert notes[4] is None
    (row,) = con.execute("SELECT left_member_id, how, successor_member_id, source, district FROM member_changes")
    assert tuple(row) == (1, "recalled", 2, "canvass", "District 18")
    con.row_factory = _sqlite3.Row
    lewis = [m for m in store.find_person(con, "Jerry Lewis")["result"]["members"] if m["session_slug"] == s1][0]
    assert not (lewis.get("partial_term") or {}).get("left_mid_term")


def test_a_resolution_on_a_member_s_death_is_not_a_seat_filled(tmp_path):
    # 1965 Senate, 4th special session: the Senate's copy of a House resolution on Representative Sechrist's death;
    # its account of his 1963 appointment is his life, not a successor seated now (the change is the House's, Huffer)
    page22 = (
        "House Concurrent Resolution No. 1, entitled: “A Concurrent Reso-\n"
        "lution on the death of the Honorable Dr. Charles W. Sechrist,” was\nintroduced and read in full as follows:\n"
    )
    page23 = (
        "The Honorable Dr. Charles W. Sechrist was appointed to\nthe Twenty-sixth Legislature to fill a vacancy caused by the\n"
        "death of the elected Representative. During the years of 1963\nand 1964, while in the Legislature, Dr. Sechrist served.\n"
    )
    assert mc.memorial_subjects(page22) == {"sechrist"}
    assert mc.memorial_subjects("credentials of Harold L. Huffer to fill the vacancy created by the death of the Honorable "
                                "Charles W. Sechrist") == set()  # fmt: skip
    node = tmp_path / "251903"
    node.mkdir()
    (node / "p0022.txt").write_text(page22)
    (node / "p0023.txt").write_text(page23)
    j = {"node": "251903", "chamber": "senate", "year": 1965, "held": "", "title": "1965, SJ Twenty-Seventh Leg, 4th SS"}
    assert not [m for m in mc.read_journal(j, tmp_path) if "Sechrist" in " ".join(m["successors"])]


def _memorial_journal(tmp_path, page1: str, page2: str) -> list[dict]:
    node = tmp_path / "1"
    node.mkdir()
    (node / "p0001.txt").write_text(page1)
    (node / "p0002.txt").write_text(page2)
    j = {"node": "1", "chamber": "house", "year": 1960, "held": "", "title": "1960, HJ Twenty-Fourth Leg, 2nd Regular"}
    return mc.read_journal(j, tmp_path)


_BOLLINGER_MEMORIAL = (
    "House Resolution 3, a Resolution on the death of the Honorable Bert Bollinger, who served the people of Pima\n"
    "County, was adopted.\n"
)


def test_a_widow_appointed_to_her_husband_s_seat_beside_his_memorial_is_kept(tmp_path):
    # constructed on the 1959-1960 Bollinger change: the memorial names him, the oath names her and no one who left
    oath = "OATH OF OFFICE\nMrs. Thelma Bollinger, appointed to fill the vacancy, was administered the oath of office.\n"
    got = _memorial_journal(tmp_path, _BOLLINGER_MEMORIAL, oath)
    assert [m["successors"] for m in got] == [["Thelma Bollinger"]]
    # printed by her husband's name: another person all the same
    assert not mc._memorial_subject("Mrs. Weldon Bailey", ["Weldon Bailey"])


def test_a_stranger_of_the_memorial_s_surname_is_kept(tmp_path):
    oath = "OATH OF OFFICE\nJohn Bollinger, appointed to fill the vacancy, was administered the oath of office.\n"
    assert [m["successors"] for m in _memorial_journal(tmp_path, _BOLLINGER_MEMORIAL, oath)] == [["John Bollinger"]]


def test_the_memorial_s_subject_is_one_person_by_full_name():
    sechrist = ["Charles W. Sechrist"]
    assert mc._memorial_subject("Charles W. Sechrist", sechrist)
    assert mc._memorial_subject("Dr. Charles W. Sechrist", sechrist)
    assert not mc._memorial_subject("John Sechrist", sechrist)
    # a surname alone on either side proves nothing: the mention is kept
    assert not mc._memorial_subject("Sechrist", sechrist)
    assert not mc._memorial_subject("Charles W. Sechrist", ["Sechrist"])


def test_memorial_names_end_where_the_name_does():
    assert mc.memorial_names("A Resolution on the death of Representative Harold Giss. WHEREAS, the Honorable") == ["Harold Giss"]
    assert mc.memorial_names("A resolution on the death of Senator Frank Lee. The Senate") == ["Frank Lee"]
    assert mc.memorial_names("A Resolution on the death of the Honorable Charles W. Sechrist of Maricopa County, whereas") == [
        "Charles W. Sechrist"
    ]
    assert mc.memorial_names("A Resolution on the death of the Honorable John Smith and the Honorable Jane Doe, members") == [
        "John Smith",
        "Jane Doe",
    ]
    assert mc.memorial_names("A Resolution on the death of the Honorable Chas. W. Sechrist, who") == ["Chas. W. Sechrist"]


def test_quelland_s_removal_from_office_is_not_a_resignation():
    # the 2010 Senate journal's footnote says he "vacated seat"; the State Library: removed from office (Clean Elections)
    c = {"session_slug": "49th-legislature-2nd-regular-session", "chamber": "house", "left": "Doug Quelland",
         "how": "resigned", "successor": "Kimberly Yee"}  # fmt: skip
    (got,) = mc.apply_reviewed([c])
    assert got["how"] == "other" and ("how", "resigned", "before review") in got["disagree"]
