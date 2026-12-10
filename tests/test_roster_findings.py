"""The persons and rosters fixes of 2026-11-30, each from real roster rows: a change's member printed two ways in one
legislature (``member_changes.match``), a husband and the widow who succeeded him kept apart (``persons``), a roster
footnote read as a member (``index.drop_footnote_rows``), a published key kept through a join
(``persons.published_keys``), the name the State Library spells where the picked one is a misreading
(``persons.library_spelled``), and the 1975 journal roster's "James 0. Thomas"."""

import collections
import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.journals import journal_rosters as JR
from azlex_tools.journals import member_changes as MC
from azlex_tools.people import azlibrary as A
from azlex_tools.people import azlibrary_page as A_page
from azlex_tools.people import name_match as N
from azlex_tools.people import persons, rosters

LIST = {r["library_id"]: r for r in A.read_export()}


def _hit(name, roster, chamber):
    return (MC.match(name, roster, chamber) or {}).get("name")


def _row(slug, chamber, name, district=None, counties=""):
    return {"slug": slug, "chamber": chamber, "name": name, "district": district, "counties": counties}


def test_a_member_the_legislatures_rosters_print_two_ways_is_matched():
    # the 45th House: "Pierce, Gary L." (2001) and "Pierce, Gary" (2002), District 21
    pierce = [
        _row("45th-legislature-1st-regular-session", "house", "Pierce, Gary L.", 21),
        _row("45th-legislature-2nd-regular-session", "house", "Pierce, Gary", 21),
    ]
    assert _hit("Gary L. Pierce", pierce, "house") == "Pierce, Gary L."
    # the 32nd House: the 1975 journal's "Thomas B. Richey", "Jim Skelly"; the 1976 volume's "Richey, Thomas B",
    # "Skelly, Jim"
    richey = [
        _row("32nd-legislature-1st-regular-session", "house", "Thomas B. Richey", 9, "Cochise, Pima, Santa Cruz"),
        _row("32nd-legislature-2nd-regular-session", "house", "Richey, Thomas B", 9),
        _row("32nd-legislature-1st-regular-session", "house", "Jim Skelly", 25, "Maricopa"),
        _row("32nd-legislature-2nd-regular-session", "house", "Skelly, Jim", 25),
    ]
    assert _hit("Richey, Thomas B", richey, "house") == "Thomas B. Richey"
    assert MC.match("Skelly, Jim", richey, "house") is not None
    # the 48th House: "Saradnik, Lena" and "Saradnik, Lena S", District 26
    saradnik = [
        _row("48th-legislature-1st-regular-session", "house", "Saradnik, Lena", 26),
        _row("48th-legislature-2nd-regular-session", "house", "Saradnik, Lena S", 26),
    ]
    assert _hit("Lena Saradnik", saradnik, "house") == "Saradnik, Lena S"


def test_a_quoted_nickname_is_the_given_name_the_roster_prints():
    # the State Library's 'Franklin "Jake" Lars Flake' (died 2008) is the 48th Senate's "Flake, Jake"
    flake = [_row("48th-legislature-2nd-regular-session", "senate", "Flake, Jake", 5)]
    assert _hit('Franklin "Jake" Lars Flake', flake, "senate") == "Flake, Jake"
    assert MC.match("Franklin Flake", flake, "senate") is None


def test_a_husband_and_the_widow_who_succeeded_him_are_matched_apart():
    # the 10th House (1931): "M. J. Francis" died; "Mrs. Mary Francis" took his seat (Richards' History p. 29)
    roster = [
        _row("10th-legislature-1st-regular-session", "house", "M. J. Francis", None, "Maricopa"),
        _row("10th-legislature-1st-regular-session", "house", "Mrs. Mary Francis", None, "Maricopa"),
    ]
    assert not MC.spellings(roster[0], roster[1])
    assert _hit("M. J. Francis", roster, "house") == "M. J. Francis"
    assert _hit("Mary Francis", roster, "house") == "Mrs. Mary Francis"


FRANCIS = [
    ("8th-legislature-1st-regular-session", 1927, "house", "M. J. Francis", None, "Maricopa", None),
    ("9th-legislature-1st-regular-session", 1929, "house", "M. J. Francis", None, "Maricopa", None),
    ("10th-legislature-1st-regular-session", 1931, "house", "M. J. Francis", None, "Maricopa", None),
    ("10th-legislature-1st-regular-session", 1931, "house", "Mrs. Mary Francis", None, "Maricopa", None),
    ("11th-legislature-1st-regular-session", 1933, "house", "Mary Francis (Mrs.)", None, "Maricopa", None),
]


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, district, counties, home, surname_key, name_key)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(*r, *index.name_keys(r[3])) for r in rows],
    )
    return con


def _francis_change(tmp_path, con):
    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "richards.tsv").write_text(
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id\tpages\n"
        "10th-legislature-1st-regular-session\thouse\tMaricopa\tMaricopa\tM. J. Francis\tdied\t\tMary Francis\t\t\t40821\t29\n",
        encoding="utf-8",
    )
    index.index_member_changes(con, lambda *_: None, folder)


def test_a_changes_note_goes_to_each_side_not_both(tmp_path):
    con = _db(FRANCIS)
    _francis_change(tmp_path, con)
    notes = {(r["session_slug"][:4], r["name"]): r["note"] for r in con.execute("SELECT session_slug, name, note FROM members")}
    assert notes[("10th", "M. J. Francis")] == "died; succeeded by Mary Francis"
    assert notes[("10th", "Mrs. Mary Francis")] == "appointed to succeed M. J. Francis (died)"
    (c,) = con.execute(
        "SELECT l.name, s.name FROM member_changes c JOIN members l ON l.id = c.left_member_id"
        " JOIN members s ON s.id = c.successor_member_id"
    ).fetchall()
    assert tuple(c) == ("M. J. Francis", "Mrs. Mary Francis")


def test_the_leaver_and_successor_of_a_change_are_never_one_entry_or_person(tmp_path):
    con = _db(FRANCIS)
    _francis_change(tmp_path, con)
    ents = persons.load(con)
    tenth = [sorted(e["names"]) for e in ents if e["leg"] == 10]
    assert tenth == [["M. J. Francis"], ["Mrs. Mary Francis"]]  # not one entry of both names
    assert all(not persons.kept_apart(a, b) for a in ents for b in ents if a["leg"] != 10 or b["leg"] != 10)
    # an untied entry goes with its own earlier entries, not the widow's tied to her library id
    by_name = {(e["leg"], next(iter(e["names"]))): i for i, e in enumerate(ents)}
    ties: list[N.Match] = [N.Match(None, None, 0.0, 0.0)] * len(ents)
    for (leg, name), i in by_name.items():
        lid = None if (leg, name) == (10, "M. J. Francis") else 471 if "M. J." in name else 470
        ties[i] = N.Match(lid, "exact" if lid else None, 1.0, 0.0)
    groups, _ = persons.regroup([list(range(len(ents)))], ties, ents)
    his = next(g for g in groups if by_name[(8, "M. J. Francis")] in g)
    assert by_name[(10, "M. J. Francis")] in his and by_name[(10, "Mrs. Mary Francis")] not in his


RHODES = [
    # the 27th Senate, Maricopa: B. C. Rhodes on the 1965 regular and earlier special sessions' rosters; the 3rd
    # special session's prints "George Peck (D)*" and its footnote "*Appointed to replace B. C. Rhodes (D), deceased."
    # (252949 p. 9), read as a row of its own
    ("27th-legislature-1st-regular-session", 1965, "senate", "B. C. Rhodes", None, "Maricopa", "Goody"),
    ("27th-legislature-2nd-special-session", 1965, "senate", "B.C. Rhodes", None, "Maricopa", "Goody"),
    ("27th-legislature-3rd-special-session", 1965, "senate", "George Peck", None, "Maricopa", "Phoenix"),
    ("27th-legislature-3rd-special-session", 1965, "senate", "Appointed to replace B. C. Rhodes", None, None, None),
]


def test_a_rosters_footnote_read_as_a_member_is_dropped_and_its_key_goes_to_the_successor(tmp_path):
    con = _db(RHODES)
    con.execute(
        "INSERT INTO member_changes (session_slug, legislature, chamber, left_name, how, left_date, successor_member_id,"
        " successor_name, source) VALUES ('27th-legislature-3rd-special-session', 27, 'senate', 'B. C. Rhodes', 'died',"
        " '1965-06-21', (SELECT id FROM members WHERE name = 'George Peck'), 'George W. Peck', 'both')"
    )
    assert index.drop_footnote_rows(con, lambda *_: None) == 1
    names = [n for (n,) in con.execute("SELECT name FROM members WHERE session_slug LIKE '27th-legislature-3rd%'")]
    assert names == ["George Peck"]
    persons.index_persons(con, lambda *a: None, library=[])
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        "rhodes-appointed-to-replace-b-c-27-senate\t\tAppointed to replace B. C. Rhodes\t1965\t1965\t"
        "27th-legislature-3rd-special-session|senate|Appointed to replace B. C. Rhodes\n",
        encoding="utf-8",
    )
    persons.index_key_aliases(con, keys, log=lambda *a: None)
    (new,) = con.execute("SELECT new_key FROM person_key_aliases").fetchone()
    assert new.startswith("peck-george")


def test_a_footnote_no_change_accounts_for_is_left():
    con = _db(RHODES)
    assert index.drop_footnote_rows(con, lambda *_: None) == 0


LANDRUM = [
    # Leah Landrum Taylor (823): "Landrum, Leah" 1999-2002, "Landrum Taylor, Leah" from 2003
    ("44th-legislature-1st-regular-session", 1999, "house", "Landrum, Leah", 23, None, "Phoenix"),
    ("45th-legislature-1st-regular-session", 2001, "house", "Landrum, Leah", 23, None, "Phoenix"),
    ("46th-legislature-1st-regular-session", 2003, "house", "Landrum Taylor, Leah", 16, None, "Phoenix"),
    ("46th-legislature-2nd-regular-session", 2004, "house", "Landrum Taylor, Leah", 16, None, "Phoenix"),
]


def test_a_join_keeps_the_older_published_key(tmp_path):
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        "landrum-leah-44-house\t\tLandrum, Leah\t1999\t2001\t44th-legislature-1st-regular-session|house|Landrum, Leah;"
        "45th-legislature-1st-regular-session|house|Landrum, Leah\n"
        "taylor-leah-46-house\t823\tLeah Landrum Taylor\t2003\t2008\t46th-legislature-1st-regular-session|house|"
        "Landrum Taylor, Leah\n",
        encoding="utf-8",
    )
    origin, every = persons.published_keys(keys)
    assert origin[("44th-legislature-1st-regular-session", "house", "landrumleah")] == "landrum-leah-44-house"
    assert every == {"landrum-leah-44-house", "taylor-leah-46-house"}
    con = _db(LANDRUM)
    # the rosters alone keep her two persons apart: each keeps its published key
    persons.index_persons(con, lambda *a: None, library=[], keys_dir=keys)
    got = sorted(k for (k,) in con.execute("SELECT key FROM persons"))
    assert got == ["landrum-leah-44-house", "taylor-leah-46-house"]


MOORE = [
    # Senator Thomas Moore of Tucson (District 10), 1975-78, printed three ways: the rosters join them
    ("32nd-legislature-1st-regular-session", 1975, "senate", "Thomas Moore", 10, None, "Tucson"),
    ("32nd-legislature-2nd-regular-session", 1976, "senate", "Moore, Tom", 10, None, "Tucson"),
    ("33rd-legislature-1st-regular-session", 1977, "senate", "Moore, Thomas", 10, None, "Tucson"),
]


def test_a_published_key_wins_over_one_the_rules_would_make_now(tmp_path):
    # as Leah Landrum Taylor's: the join made taylor-leah-44-house (her usual surname), a key no build gave, and
    # landrum-leah-44-house, the key her first entry had, only redirected; here a key file giving moore-tom-32-senate
    # for the first entry, where the rules make moore-thomas-32-senate
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        "moore-tom-32-senate\t\tThomas Moore\t1975\t1976\t32nd-legislature-1st-regular-session|senate|Thomas Moore;"
        "32nd-legislature-2nd-regular-session|senate|Moore, Tom\n",
        encoding="utf-8",
    )
    con = _db(MOORE)
    persons.index_persons(con, lambda *a: None, library=[])
    assert [k for (k,) in con.execute("SELECT key FROM persons")] == ["moore-thomas-32-senate"]
    con = _db(MOORE)
    stats = persons.index_persons(con, lambda *a: None, library=[], keys_dir=keys)
    assert [k for (k,) in con.execute("SELECT key FROM persons")] == ["moore-tom-32-senate"]
    assert stats["published_keys_kept"] == 1


def test_a_published_key_survives_its_entry_read_again_with_a_space_moved(tmp_path):
    # the 1975 journal roster's 'C.W. "Bill" Lewis' (38701 p. 9) reads 'C. W. "Bill" Lewis' once regenerated: the
    # entry a key was made from is the same entry, and the key stays (not "lewis-c-w-32-house-2")
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        'lewis-c-w-32-house\t841\tC.W. "Bill" Lewis\t1975\t1975\t32nd-legislature-1st-regular-session|house|C.W. "Bill" Lewis\n',
        encoding="utf-8",
    )
    con = _db([("32nd-legislature-1st-regular-session", 1975, "house", 'C. W. "Bill" Lewis', 17, "Maricopa", None)])
    persons.index_persons(con, lambda *a: None, library=[], keys_dir=keys)
    assert [k for (k,) in con.execute("SELECT key FROM persons")] == ["lewis-c-w-32-house"]


def test_the_name_the_library_spells_where_the_picked_one_is_misread():
    # Lillian E. Retzloff (1169): "Lillian Retzloff" in 1955-1956, "Lillhan Retzloff" in the 1957 roster
    printed = collections.Counter({"Lillian Retzloff": 2, "Lillhan Retzloff": 1})
    assert persons.library_spelled("Lillhan Retzloff", printed, LIST[1169]) == "Lillian Retzloff"
    # Ruth Irene Hunt (694): "Ruth I. Hunt" 1955, "Ruth I. Humt" 1956
    printed = collections.Counter({"Ruth I. Hunt": 1, "Ruth I. Humt": 1})
    assert persons.library_spelled("Ruth I. Humt", printed, LIST[694]) == "Ruth I. Hunt"
    # the 25th's "Arnold Elias (D) ccccrinrc...": a scrap beside the name
    printed = collections.Counter({"Arnold Elias": 4, "Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees": 1})
    assert persons.library_spelled("Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees", printed, LIST[393]) == "Arnold Elias"


def test_a_name_kept_where_it_is_no_misreading_or_no_row_prints_the_librarys():
    # "Pete" Rios went by his short name: not a misreading of the list's Peter
    rios = next(r for r in LIST.values() if r["surname"] == "Rios" and r["given"].startswith("Peter"))
    printed = collections.Counter({"Pete Rios": 10, "Rios, Peter": 1})
    assert persons.library_spelled("Pete Rios", printed, rios) is None
    # Jonathan Paton: the list's "Jonathon" is its own slip; no roster prints it (a human reviewer, 2026-11-25)
    assert persons.library_spelled("Jonathan Paton", collections.Counter({"Paton, Jonathan": 4}), LIST[1083]) is None
    # 'Venden "Vince" Leach': the name in full with the nickname the list gives, not a scrap round it
    leach = next(r for r in LIST.values() if r["surname"] == "Leach")
    printed = collections.Counter({'Venden "Vince" Leach': 2, "Vince Leach": 4})
    assert persons.library_spelled('Venden "Vince" Leach', printed, leach) is None


def test_an_initial_o_read_as_a_zero_in_the_1975_house_journal_roster():
    # 38701 p. 7: "&Yuma | James 0. Thomas | D | 38 Glen Oaks" (District 1, Prescott)
    assert JR._person("James 0. Thomas") == "James O. Thomas"


def test_a_term_takes_its_own_side_of_a_change_both_sides_of_which_fit_its_name():
    # get_person's partial_term for the 10th House's Francises: his "M." fits her name too
    members = [
        {"chamber": "house", "name": "M. J. Francis", "note": None, "party": "D"},
        {"chamber": "house", "name": "Mrs. Mary Francis", "note": None, "party": None},
    ]
    change = {"chamber": "house", "left_name": "M. J. Francis", "successor_name": "Mary Francis", "source": "both",
              "how": "died", "left_date": None, "appointed_date": None, "seated_date": None}  # fmt: skip
    store._partial_from_changes(members, [change])
    his, hers = members[0]["partial_term"], members[1]["partial_term"]
    assert (his["left_mid_term"], his["joined_mid_term"], his["replaced_by"]) == (True, False, "Mary Francis")
    assert (hers["left_mid_term"], hers["joined_mid_term"], hers["replaced"]) == (False, True, "M. J. Francis")


def test_a_reviewers_correction_is_kept_out_of_the_members_note():
    # the 1931 change as reviewed: the journal's row named "Mrs. Mary Francis" as the one who died; the record keeps
    # that (disagree, "before review"), her note does not
    c = {"how": "died", "left": "M. J. Francis", "left_date": "", "successor": "Mary Francis", "seated_date": "",
         "sources": ["journal", "richards"], "disagree": [("left", "Mrs. Mary Francis", "before review")]}  # fmt: skip
    assert MC.note_words(c, "successor") == "appointed to succeed M. J. Francis (died)"


def test_an_honorific_in_brackets_is_no_part_of_the_shown_name():
    # Mary Francis, the 11th House (1933): "Mary Francis (Mrs.)"
    con = _db([("11th-legislature-1st-regular-session", 1933, "house", "Mary Francis (Mrs.)", None, "Maricopa", None)])
    persons.index_persons(con, lambda *a: None, library=[])
    (p,) = con.execute("SELECT name, name_printed FROM persons").fetchall()
    assert tuple(p) == ("Mary Francis", "Mary Francis (Mrs.)")


def test_an_honorific_before_the_name_is_no_part_of_it_but_a_wife_under_her_husbands_name_keeps_it():
    # the reviewer's rule of 2026-11-30, as with "(Mrs.)": "Mrs. Nellie Hayward" (1919), "Miss C. Louise Boehringer"
    # (1921); "Mrs. W. G. Rosenbaum" (1949) is her husband's name, not hers, and no other entry gives hers
    con = _db([
        ("4th-legislature-regular-session", 1919, "house", "Mrs. Nellie Hayward", None, "Cochise", None),
        ("5th-legislature-regular-session", 1921, "house", "Miss C. Louise Boehringer", None, "Yavapai", None),
        ("19th-legislature-1st-regular-session", 1949, "house", "Mrs. W. G. Rosenbaum", None, "Gila", "Hayden"),
    ])  # fmt: skip
    persons.index_persons(con, lambda *a: None, library=[])
    got = {tuple(p) for p in con.execute("SELECT name, name_printed FROM persons")}
    assert got == {
        ("Nellie Hayward", "Mrs. Nellie Hayward"),
        ("C. Louise Boehringer", "Miss C. Louise Boehringer"),
        ("Mrs. W. G. Rosenbaum", None),
    }


def test_a_roster_reading_the_page_image_puts_right_is_noted_and_keeps_its_key(tmp_path):
    # 252936 p. 17 prints "2. *Elijah Allen (R) ... Mesa"; the reading gave "Rlijah"
    assert rosters.read_slip("21st-legislature-1st-regular-session", "house", "Rlijah Allen") == (
        "Elijah Allen",
        "OCR misread as Rlijah Allen",
    )
    # the book's own print is kept: "A. C. Petterson" (38753 p. 836)
    assert rosters.read_slip("4th-legislature-regular-session", "house", "A. C. Petterson") == ("A. C. Petterson", None)
    # a key made from the misread entry is the corrected entry's
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        "humt-ruth-i-22-house\t694\tRuth I. Humt\t1956\t1956\t22nd-legislature-2nd-regular-session|house|Ruth I. Humt\n",
        encoding="utf-8",
    )
    origin, _ = persons.published_keys(keys)
    assert origin[("22nd-legislature-2nd-regular-session", "house", "ruthihunt")] == "humt-ruth-i-22-house"


def test_a_rosters_names_put_right_as_read():
    # 2001 "Weiers1, Jim"; 2011 'Vogt,Janson T Ted"', 'Mesnard, Javan D J.D."'; 1977-86 "Guerrero, Edward G. Bunch)";
    # 1959 "“°° Hiram S. (Hi) Corbett", 1963 '"M J. (Buck) Brown'; 1957 "W. 1 (Ike) Lowry"
    assert rosters.tidy_name("Weiers1, Jim") == "Weiers, Jim"
    assert rosters.tidy_name('Vogt,Janson T Ted"') == 'Vogt, Janson T "Ted"'
    assert rosters.tidy_name('Mesnard, Javan D J.D."') == 'Mesnard, Javan D "J.D."'
    assert rosters.tidy_name("Guerrero, Edward G. Bunch)") == "Guerrero, Edward G. (Bunch)"
    assert rosters.tidy_name("“°° Hiram S. (Hi) Corbett") == "Hiram S. (Hi) Corbett"
    assert rosters.tidy_name('"M J. (Buck) Brown') == "M J. (Buck) Brown"
    assert rosters.tidy_name("W. 1 (Ike) Lowry") == "W. I. (Ike) Lowry"
    assert rosters.tidy_name('Javan "J.D." Mesnard') == 'Javan "J.D." Mesnard'  # already whole


ROSTER_2001 = """## House of Representatives

| name | party | district | counties | home | page | note | role |
|---|---|---:|---|---|---:|---|---|
| Marsh, Wes | R | 28 |  | Scottsdale | 10 |  |  |
| May, Steve | R | 26 |  | Phoenix | 10 |  |  |
| McClure, Marian A | R | 9 |  | Tucson | 10 |  |  |
| Miranda, Richard | D | 22 |  | Phoenix | 10 |  |  |
| Nelson, John | R | 17 |  | Glendale | 10 |  |  |
| Norris, Debora | D | 11 |  | Sells | 10 |  |  |
| O'Halleran, Tom | R | 2 |  | Sedona | 10 |  |  |
| Pearce, Russell K | R | 29 |  | Mesa | 10 |  |  |
| Pickens, Marion L | D | 14 |  | Tucson | 10 |  | Assistant Democratic Leader |
| Pierce, Gary L. | R | 21 |  | Mesa | 10 |  |  |
| Poelstra, Edward Mark | R | 14 |  | Tucson | 10 |  |  |
| Robson, Bob | R | 6 |  | Chandler | 10 |  |  |
| Sedillo, James J | D | 2 |  | Flagstaff | 10 |  |  |
| Soltero, Victor | D | 10 |  | Tucson | 10 |  |  |
| Somers, Carol | R | 13 |  | Tucson | 10 |  |  |
| Tom, Albert | D | 3 |  | Klagetoh | 10 |  |  |
| Tully, Stephen | R | 24 |  | Phoenix | 10 |  |  |
| Voss, Roberta L | R | 19 |  | Glendale | 10 |  |  |
| Weason, Christine | D | 25 |  | Phoenix | 10 |  |  |
| Weiers1, Jim | R | 16 |  | Phoenix | 10 |  | Speaker |
| Majority TL SEIN NHI 07.8 | D |  |  | ALLEN | 9 |  |  |
| Pockets, = 0 | R |  |  | CHANALET | 10 |  |  |
"""


def test_a_heading_read_as_a_row_with_no_district_is_dropped(tmp_path):
    # the 2001 House roster as written (21009 p. 10): two page-OCR-only "rows" with no district
    f = tmp_path / "members.md"
    f.write_text(ROSTER_2001, encoding="utf-8")
    names = [m["name"] for m in rosters.load_session(f)]
    assert len(names) == 20 and names[-1] == "Weiers, Jim"
    assert rosters.junk_name("Majority TL SEIN NHI 07.8") and rosters.junk_name("Pockets, = 0")
    assert not rosters.junk_name("O'Halleran, Tom")


def test_a_seat_vacated_on_a_day_is_the_leavers_date():
    # Person/1430 (Jim Waring), 49th 2nd regular: the page gives the day; Bunch's page (1535) does not
    assert A_page.page_changes("vacated his seat on January 28, 2010 and was replaced by Ed Bunch") == [
        {"role": "left", "how": "vacated", "date": "2010-01-28", "date_kind": "left", "other": "Ed Bunch"}
    ]


def test_a_leaver_on_the_legislatures_earlier_roster_gets_a_row_in_the_session_they_left_in(tmp_path):
    # Harry E. Mitchell, 47th Senate District 17: on the 2005 roster, resigned 2006-03-23, not on the 2006 roster
    folder = tmp_path / "member_changes"
    folder.mkdir()
    (folder / "azlibrary.tsv").write_text(
        "session_slug\tchamber\tcounty\twhere\tleft\thow\tleft_date\tsuccessor\tappointed_date\tseated_date\tnode_id"
        "\tpages\tcertainty\tcite\n"
        "47th-legislature-2nd-regular-session\tsenate\tMaricopa\tDistrict 17\tHarry E. Mitchell\tresigned\t2006-03-23"
        '\t"Edward ""Ed"" Zachary Ableser"\t\t2006-03-30\tPerson/4; Person/993\t\tboth pages\t\n',
        encoding="utf-8",
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, legislature, convened, sine_die) VALUES (?,?,47,?,?)",
        [("47th-legislature-1st-regular-session", 2005, "2005-01-10", "2005-05-13"),
         ("47th-legislature-2nd-regular-session", 2006, "2006-01-09", "2006-06-22")],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, party, district, home) VALUES (?,?,'senate',?,?,?,?)",
        [("47th-legislature-1st-regular-session", 2005, "Mitchell, Harry E", "D", 17, "Tempe"),
         ("47th-legislature-2nd-regular-session", 2006, "Ableser, Ed", "D", 17, "Tempe"),
         ("47th-legislature-2nd-regular-session", 2006, "Aboud, Paula", "D", 28, "Tucson")],
    )  # fmt: skip
    got = index.index_member_changes(con, lambda *_: None, folder)
    assert got["leavers_carried"] == 1
    (row,) = con.execute(
        "SELECT name, party, district, note FROM members WHERE session_slug = '47th-legislature-2nd-regular-session'"
        " AND name LIKE 'Mitchell%'"
    ).fetchall()
    assert row[:3] == ("Mitchell, Harry E", "D", 17)
    assert row[3].startswith(MC.CARRIED_NOTE) and "resigned 2006-03-23" in row[3]
    (left,) = con.execute("SELECT m.session_slug FROM member_changes c JOIN members m ON m.id = c.left_member_id").fetchone()
    assert left == "47th-legislature-2nd-regular-session"


def test_a_notes_parts_joined_without_a_stop_before_the_semicolon():
    # Chuck Gray, the 47th Senate (2006): the roster's footnote, then the change's words
    got = MC.join_notes("Sworn in on March 15, 2006 to replace Marilyn Jarrett who died on March 10, 2006.",
                        "appointed to succeed Marilyn Black Jarrett (died)")  # fmt: skip
    assert got == (
        "Sworn in on March 15, 2006 to replace Marilyn Jarrett who died on March 10, 2006; "
        "appointed to succeed Marilyn Black Jarrett (died)"
    )
    # a stop that ends an abbreviation stays
    assert MC.join_notes("succeeded by Verne D. Seidel, Jr.", None) == "succeeded by Verne D. Seidel, Jr."


def test_a_session_is_named_in_words_in_a_note():
    from azlex.sessions import session_name

    assert session_name("47th-legislature-1st-regular-session") == "the 47th Legislature, 1st Regular Session"
    assert session_name("4th-legislature-special-session") == "the 4th Legislature, Special Session"
    c = {"sources": ["azlibrary"]}
    note = MC.carried_note(c, "47th-legislature-1st-regular-session")
    assert "the 47th Legislature, 1st Regular Session" in note and "-legislature-" not in note


def test_a_roster_mark_says_what_the_pages_key_says():
    # 1931 House: "*M. J. Francis", the key on the next page (20970 p. 50) "* Deceased."
    assert rosters.mark_note("10th-legislature-1st-regular-session", "*") == "marked * on the roster: deceased"
    # 1953: "*Deceased; William S. Porter": the word before the successor's name is the earlier member's
    assert rosters.mark_note("21st-legislature-1st-regular-session", "Deceased") == (
        "the roster prints “Deceased” before the name: the seat's earlier member, deceased"
    )
    # a mark no key explains
    assert rosters.mark_note("31st-legislature-1st-regular-session", "*") == (
        "marked * on the roster (the page's own mark, unexplained)"
    )


def test_the_snapshot_of_published_keys_reads_back_as_published(tmp_path):
    """After a release, its index's keys are written to data/person_keys/<version>.tsv; a later build reads them back
    as keys a published build gave, each from its first roster entry."""
    con = _db(LANDRUM)
    persons.index_persons(con, lambda *a: None, library=[], keys_dir=tmp_path / "none")
    path = tmp_path / "person_keys" / "0.2.0.tsv"
    keys = sorted(k for (k,) in con.execute("SELECT key FROM persons"))
    assert persons.write_published_keys(con, path) == len(keys)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers"
    assert [line.split("\t")[0] for line in lines[1:]] == keys
    origin, every = persons.published_keys(path.parent)
    assert every == set(keys)
    first = lines[1].split("\t")[5].split(";")[0].split("|")
    assert origin[persons.origin_entry(*first)] == keys[0]
    # the next build keeps every key
    again = _db(LANDRUM)
    persons.index_persons(again, lambda *a: None, library=[], keys_dir=path.parent)
    assert sorted(k for (k,) in again.execute("SELECT key FROM persons")) == keys
