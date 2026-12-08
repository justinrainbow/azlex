import sqlite3

from azlex_mcp import store
from azlex_tools import frontmatter, index
from azlex_tools.journals import journal_rosters as jr


def _names(text, chamber="house"):
    return [(m["county"], m["name"], m["party"], m["home"]) for m in jr.parse_text(text, chamber)]


def test_the_four_forms_of_a_journal_roster():
    # 1912 House: name, county, home (DeepSeek-OCR-2's leaders; GLM-OCR's table cells)
    assert _names("Don C. Babbitt..... Maricopa County ..... Phoenix\nJ. M. Ball | Cochise County | Bisbee |") == [
        ("Maricopa", "Don C. Babbitt", None, "Phoenix"),
        ("Cochise", "J. M. Ball", None, "Bisbee"),
    ]
    # 1912 Senate: a county and its senators, on its line or the next
    assert _names("Cochise County, C. W. Roberts and W. P. Sims\nGila County\nJ. F. Hechtman and Alfred Kinney", "senate") == [
        ("Cochise", "C. W. Roberts", None, None),
        ("Cochise", "W. P. Sims", None, None),
        ("Gila", "J. F. Hechtman", None, None),
        ("Gila", "Alfred Kinney", None, None),
    ]
    # 1915: a county and its members with their parties; the committee lists after them are not members
    assert _names(
        "Apache County: Rachael Berry (Mrs.), D.\nGila County: Wm. E. Brooks, D.; W. D. Claypool, D.\n"
        "RULES—The Speaker, Johns, Powers."
    ) == [("Apache", "Rachael Berry", "D", None), ("Gila", "Wm. E. Brooks", "D", None), ("Gila", "W. D. Claypool", "D", None)]
    # 1915 Senate, below the state officers on the same page
    assert _names(
        "Tax Commission: Chas. R. Howe, Tombstone, Arizona\nMEMBERS OF THE SECOND STATE LEGISLATURE\n"
        "SENATE\nNavajo County: D. D. Crabb, R.",
        "senate",
    ) == [("Navajo", "D. D. Crabb", "R", None)]
    # 1917-1921: county, name, party, home; the 1921 Senate's county without "County", "Coehise" as read
    assert _names("Gila County.........James R. Heron. ... ..D..._......_..Globe") == [("Gila", "James R. Heron", "D", "Globe")]
    assert _names("County Name Politics Home Address\nCoehise W. P. Sims.....Dem.....Bisbee", "senate") == [
        ("Cochise", "W. P. Sims", "D", "Bisbee")
    ]


def test_a_member_is_kept_where_two_readings_agree_or_the_vision_readers_are_a_letter_apart():
    m = lambda name, county="Yavapai": {"chamber": "senate", "county": county, "name": name, "party": None, "home": None}
    kept, counts = jr.agree(
        {
            "glm-ocr": [m("A. A. Johns"), m("M. G. Cunniiff"), m("J. L. Hubbell", "Apache")],
            "deepseek-ocr-2": [m("A. A. JOHNS"), m("M. G. Cunniff"), m("J. L. Hubbard", "Apache")],
            "tesseract": [m("Jou~ T. HuGHESs", "Pima")],
        }
    )
    assert [(k["name"], k["read_by"]) for k in kept] == [
        ("A. A. Johns", "glm-ocr+deepseek-ocr-2"),
        ("M. G. Cunniiff", "glm-ocr~deepseek-ocr-2"),
    ]  # Hubbell / Hubbard differ by more than a letter: neither is kept
    assert counts["kept"] == 2 and counts["near"] == 1


def test_a_journal_roster_is_cited_by_each_chambers_journal(tmp_path):
    sdir = tmp_path / "1921" / "5th-legislature-regular-session"
    sdir.mkdir(parents=True)
    members = [
        {"chamber": "senate", "county": "Apache", "name": "W. A. Saunders", "party": "R", "home": "St. Johns", "page": 3},
        {"chamber": "house", "county": "Apache", "name": "John H. Udall", "party": "R", "home": None, "page": 4},
    ]
    journals = [
        ("38746", "1921, Journal of the House", [(4, "house")]),
        ("45213", "1921, Journal of the Senate", [(3, "senate")]),
    ]
    (sdir / "members.md").write_text(jr.render(sdir, journals, members, []), encoding="utf-8")
    assert frontmatter.read(sdir / "members.md")[0]["source"] == "journal"
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, legislature) VALUES ('5th-legislature-regular-session', 1921, 5)")
    index.index_people(con, tmp_path, lambda *a, **k: None)
    [s] = store.get_legislature(con, "1921")["result"]["sessions"]
    assert {(m["name"], m["node_id"]) for m in s["members"]} == {("W. A. Saunders", "45213"), ("John H. Udall", "38746")}
    assert any("1921, Journal of the Senate, PDF p. 3" in c and c.endswith("/nodes/view/45213") for c in s["citations"])


# --- the Arizona Memory journals, 1922-1996: lines as the scans' text layer places their words ---------------------


def _line(spec: str, y: float = 100.0):
    """Words as ``page_lines`` gives them, from "x:word" pairs copied from a page (right edge estimated)."""
    out = []
    for item in spec.split():
        x, word = item.split(":", 1)
        out.append((float(x), float(x) + 4.6 * len(word), word, y))
    return out


def _lines(*specs: str):
    return [_line(s, 100 + 10 * i) for i, s in enumerate(specs)]


def _rows(lines, chamber="house", by_county=None):
    return [(r["name"], r["party"], r["district"], r["counties"]) for r in jr.roster_rows(lines, chamber, 1, by_county)]


def test_a_journal_title_names_its_sessions():
    assert jr.session_slugs("1957, HJ Twenty-Third Leg, 1st RS") == ["23rd-legislature-1st-regular-session"]
    assert jr.session_slugs("1923, HJ Sixth Leg, RS") == ["6th-legislature-regular-session"]
    assert jr.session_slugs("1933, SJ Eleventh Leg, 1st and 2nd SSs") == [
        "11th-legislature-1st-special-session",
        "11th-legislature-2nd-special-session",
    ]
    assert jr.session_slugs("1922, SJ Fifth Leg, First SS") == ["5th-legislature-1st-special-session"]
    assert jr.session_slugs("1964, Journal of the Court of Impeachment, Twenty-Sixth Leg") == []


def test_the_county_rosters_to_1966():
    # 1923 House (38755 p6): county, leaders, name, party; "John R. Bradshaw" keeps his middle initial
    lines = _lines(
        "53:Apache 88:County 121:________________________________ 193:John 217:H. 232:Udall 259:------------ 341:R.",
        "54:Cochise 88:County 121:-----·---------·--··--·--·--·--·Arthur 227:Curlee 259:----·-----.. 341:D.",
        "49:'~Maricopa 97:County 130:----------------------------John 216:R. 229:Bradshaw 273:-------- 341:D.",
    )
    assert _rows(lines, by_county=True) == [
        ("John H. Udall", "R", None, ["Apache"]),
        ("Arthur Curlee", "D", None, ["Cochise"]),
        ("John R. Bradshaw", "D", None, ["Maricopa"]),
    ]
    # 1965 Senate (45509 p4): name first, the party in brackets, then the county and the home
    [r] = jr.roster_rows(
        [_line("73:Kitchel, 109:Dan 130:S. 142:(D) 160:_____________ 191:Cochise 222:_______ 240:Bisbee 341:Retired")],
        "senate",
        4,
        True,
    )
    assert (r["name"], r["party"], r["counties"], r["home"]) == ("Dan S. Kitchel", "D", ["Cochise"], "Bisbee")


def test_a_county_district_and_a_party_not_read():
    # 1953 House (251884 p4-p5): "L" is district 1 as read; a member under the county's first; "n" a D as read; Mary
    # Dwyer's party not read at all, her address where the party column ends
    lines = _lines(
        "64:Cochise 95:________ 118:L 126:__ 130:Fred 152:Dove 173:_________________________ 231:D 239:____ 247:Box",
        "117:2 121:____ 130:Evelyn 163:Anderson 202:_____________ 230:D 239:____ 247:Box 268:733, 288:Warren",
        "114:l6 122:____ 131:w. 146:H. 158:Ridgeway 199:_______________ 232:n 240:____ 248:2319 270:N.",
        "114:2o 123:____ 131:Mary 157:Dwyer__ 189:____________________ 248:Box 268:2774, 292:Phoenix",
        "114:25 123:____ 132:Richard 166:G. 176:Kleindienst. 233:R. 242:___ 249:619 265:T.",
    )
    got = _rows(lines, by_county=True)
    assert [(n, p, c) for n, p, _, c in got] == [
        ("Fred Dove", "D", ["Cochise"]),
        ("Evelyn Anderson", "D", ["Cochise"]),
        ("w. H. Ridgeway", "D", ["Cochise"]),
        ("Mary Dwyer", None, ["Cochise"]),
        ("Richard G. Kleindienst", "R", ["Cochise"]),
    ]


def test_the_district_rosters_from_1967():
    # 1995 House (38706 p7): the district's number on its first member's line, its counties down the column
    lines = _lines(
        "42:2 65:Coconino, 120:Joe 134:Hart 205:R 247:3020 268:Hualiai 302:Mountain 340:Rd.",
        "65:Gila, 247:IGntman 282:8",
        "65:Mohave, 120:John 140:Verkamp 205:R 247:262 268:N. 279:Fremont",
        "65:Navajo, 247:Flagstaff 280:86001",
        "65:Yavapai",
        "42:3 64:Apache, 121:Benjamin 157:W. 171:Hanley 205:D 247:P.O. 265:Box247",
        "65:Coconino, 247:Window 280:Rock 301:86515",
    )
    d2 = ["Coconino", "Gila", "Mohave", "Navajo", "Yavapai"]
    assert _rows(lines, by_county=False) == [
        ("Joe Hart", "R", 2, d2),
        ("John Verkamp", "R", 2, d2),
        ("Benjamin W. Hanley", "D", 3, ["Apache", "Coconino"]),
    ]
    # 1986 Senate (38733 p9): the county and the district's number as read ("Z") run into the name; ".D" as read
    lines = _lines(
        "34:1 47:Mohave 82:& 95:John 117:U, 129:Hays 212:• 224:R 243:P.O. 264:Box 282:395",
        "47:Yavapai 243:Yru-nell 279:85362",
        "34:Z 47:Coconino, 95:'fony 118:Gabaldon 165:• 174:. 184:, 194:, 203:, 213:, 224:.D 243:208",
    )
    assert [(n, p, d) for n, p, d, _ in _rows(lines, "senate", by_county=False)] == [
        ("John U. Hays", "R", 1),
        ("fony Gabaldon", "D", 2),
    ]


def test_a_misread_name_is_cleaned_and_its_surname_read_again():
    assert jr._person("John McCo:rmick") == "John McCormick"
    assert jr._person("C, T. Reddington") == "C. T. Reddington"
    assert jr._person("ROBERT J. McLENDON") == "Robert J. McLendon"
    assert jr._person("Huso, William") == "William Huso"
    assert jr._person("Frank W. Sharpe, Jr.") == "Frank W. Sharpe, Jr."
    # 1929 House (38751 p5): the text layer's "McQuiUan", Tesseract's "McQuillan" in the same box
    row = {"name": "Chas. J. McQuiUan", "page": 5, "box": (190.0, 260.0, 300.0)}
    tess = [[(193.0, 215.0, "Chas.", 301.0), (218.0, 224.0, "J.", 301.0), (227.0, 262.0, "McQuillan", 301.0)]]
    assert jr.reread_name(row, tess) == "Chas. J. McQuillan"


def test_officers_and_leaders():
    lines = _lines(
        "49:Dan 70:P. 82:Jones--------------------·-·----···-··--··········- 300:___Speaker",
        "42:MARK 70:W. 83:KILLIAN 123:.......................................... 276:Speaker 310:of 322:the 340:House",
        "42:Majority 84:Leader 120:................................ 260:J. 272:ERNEST 300:BAIRD",
        "42:NORMAN 76:L. 87:MOORE 128:............................................ 300:Chief 325:Clerk",
    )
    got = [(o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 5)]
    assert got == [
        ("Speaker", "Dan P. Jones"),
        ("Speaker of the House", "Mark W. Killian"),
        ("Majority Leader", "J. Ernest Baird"),
        ("Chief Clerk", "Norman L. Moore"),
    ]


def test_the_journal_against_the_index():
    journal = [
        {"chamber": "house", "name": "R. F. Kelley", "party": "D", "district": None, "counties": ["Gila"]},
        {"chamber": "senate", "name": "Hugo B. Fanner", "party": "D", "district": None, "counties": ["Yuma"]},
        {"chamber": "house", "name": "John McCormick", "party": "R", "district": None, "counties": ["Gila"]},
        {"chamber": "house", "name": "W. T. Witt", "party": "D", "district": None, "counties": ["Gila"]},
    ]
    index_rows = [
        {"chamber": "house", "name": "Roy F. Kelly", "party": "D", "district": "", "counties": "Gila"},
        {"chamber": "senate", "name": "Hugo Farmer", "party": "D", "district": "", "counties": "Yuma"},
        {"chamber": "house", "name": "John McCormick", "party": "D", "district": "", "counties": "Gila"},
        {"chamber": "house", "name": "S. O. Williams", "party": "D", "district": "", "counties": "Graham"},
    ]
    c = jr.compare(journal, index_rows)
    assert [m["name"] for m, _, d in c["diffs"]] == ["R. F. Kelley", "Hugo B. Fanner", "John McCormick"]
    assert c["diffs"][2][2] == ["party R / D"]
    assert [m["name"] for m in c["journal_only"]] == ["W. T. Witt"]
    assert [x["name"] for x in c["index_only"]] == ["S. O. Williams"]


def test_a_senate_roster_without_parties():
    # 1949 Senate (45383 p4): name first, then county, home and occupation; no party column
    [r] = jr.roster_rows(
        [_line("37:Bollinger, 80:C. 93:Clyde 115:.............. 146:Mohave 177:....... 194:Oatman 228:........ 290:Restaurant")],
        "senate",
        4,
        True,
    )
    assert (r["name"], r["party"], r["counties"], r["home"]) == ("C. Clyde Bollinger", None, ["Mohave"], "Oatman")


def test_a_district_number_misread_runs_into_the_name():
    # 1986 Senate (38733 p10): "12" read "lZ", the county and the name after it in one cell
    lines = _lines(
        "42:11 61:Pima 109:Peter 135:Goudinoff 231:.D 257:637 274:E.",
        "61:lZ 72:Pima 109:John 130:T. 142:Mawhinney 181:. 226:R 245:P.O. 266:Box",
    )
    assert _rows(lines, "senate", by_county=False) == [
        ("Peter Goudinoff", "D", 11, ["Pima"]),
        ("John T. Mawhinney", "R", 12, ["Pima"]),
    ]
    assert jr._person("A· C. Bernard") == "A. C. Bernard"


def test_a_leadership_page_over_both_chambers():
    # 1984 Senate journal (45249 p3): one heading over both lists; each list starts with its presiding officer
    lines = _lines(
        "100:SENATE 140:AND 165:HOUSE 195:LEADERSHIP",
        "42:President 90:.......................... 260:STAN 290:TURLEY",
        "42:Majority 84:Leader 120:...................... 260:ROBERT 300:B. 312:USDANE",
        "42:Speaker 90:.......................... 260:FRANK 296:KELLEY",
        "42:Majority 84:Leader 120:...................... 260:BURTON 304:BARR",
    )
    got = [(o["chamber"], o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 3)]
    assert got == [
        ("senate", "President", "Stan Turley"),
        ("senate", "Majority Leader", "Robert B. Usdane"),
        ("house", "Speaker", "Frank Kelley"),
        ("house", "Majority Leader", "Burton Barr"),
    ]
    assert jr._district("ZS") == 25 and jr._person("Patricia D, (Pat) Wright") == "Patricia D. (Pat) Wright"


def test_a_legislature_named_in_words():
    assert [jr.ordinal(w) for w in ("Eighth", "Twentieth", "Twenty-Sixth", "Thirtieth", "Fortieth", "Forty-Second")] == [
        8,
        20,
        26,
        30,
        40,
        42,
    ]


def test_the_journals_officers_fill_what_the_index_lacks(tmp_path):
    from azlex_tools.people import rosters

    sdir = tmp_path / "1934" / "11th-legislature-3rd-special-session"
    sdir.mkdir(parents=True)
    members = [
        {"chamber": "house", "name": "W. G. Rosenbaum", "party": "D", "district": None, "counties": ["Gila"],
         "home": None, "page": 4, "note": None, "role": None},
        {"chamber": "house", "name": "S. A. Spear", "party": "D", "district": None, "counties": ["Maricopa"],
         "home": None, "page": 4, "note": None, "role": None},
        {"chamber": "senate", "name": "Harry H. Hill", "party": "D", "district": None, "counties": ["Pima"],
         "home": None, "page": 3, "note": None, "role": "President"},
    ]  # fmt: skip
    officers = [{"chamber": "senate", "role": "President", "name": "Mr. Speaker, Members Senate", "page": 7}]
    (sdir / "members.md").write_text(rosters.render_session(sdir, members, ["20999 p3"], officers), encoding="utf-8")
    journals = [{"node_id": "38778", "title": "1934, HJ Eleventh Leg, 3rd SS"}]
    rows = [
        {"chamber": "house", "office": "Speaker", "name": "W. G. Rosenbaum", "node": "38778", "page": 3},
        {"chamber": "house", "office": "Chief Clerk", "name": "Lallah Ruth", "node": "38778", "page": 3},
        {"chamber": "senate", "office": "President", "name": "John Smith", "node": "38778", "page": 3},
    ]
    (sdir / jr.MEMORY_OFFICERS).write_text(jr.render_officers(sdir, journals, rows), encoding="utf-8")
    assert jr.load_memory_officers(sdir / jr.MEMORY_OFFICERS) == rows
    assert rosters.load_officers(sdir / "members.md") == []  # the salutation read as the President is no officer
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    said = []
    counts = index.index_people(con, tmp_path, said.append)
    assert con.execute("SELECT name, role FROM members WHERE role IS NOT NULL ORDER BY name").fetchall() == [
        ("Harry H. Hill", "President"),  # the Session Laws' President stands
        ("W. G. Rosenbaum", "Speaker"),
    ]
    assert con.execute("SELECT source_page FROM role_sources").fetchall() == [("38778 p3",)]
    assert con.execute("SELECT body, office, name, source_pages FROM officials").fetchall() == [
        ("House of Representatives", "Chief Clerk", "Lallah Ruth", '["38778 p3"]')
    ]
    assert (counts["journal_officer_roles"], counts["journal_officer_staff"], counts["journal_officers_disagree"]) == (1, 1, 1)
    assert [s for s in said if s.startswith("journal officers")] == [
        "journal officers: 11th-legislature-3rd-special-session senate President: journal John Smith (38778 p3), index Harry H. Hill"
    ]


def test_salutations_specks_and_digit_initials():
    from azlex_tools.people import officials, rosters

    # 1955 1st special session (252941 p6...): the governor's message opens "Mr. President, Mr. Speaker, and Members"
    assert rosters.leadership_line("Mr. President, Mr. Speaker, and Members of the Senate and") is None
    assert rosters.leadership_line("President of the Senate, the Speaker of the House and their") is None
    # 1935 (20956 p6, p9): "LALLAH" is a name, not a leader read as letters; "Speaker's Secretary" is the office
    assert rosters.leadership_line("LALLAH RUTH .................. Chief Clerk") == ("Chief Clerk", "LALLAH RUTH")
    assert rosters.leadership_line("Newcomb, Dorothy ......... Speaker’s Secretary") == ("Secretary", "Newcomb, Dorothy")
    # 1936 (20982 p19): the Tax Commission's chairman, not a chaplain; the dash read as a Z
    assert rosters.leadership_line("Chairman—ZFrank Luke ..................State House") is None
    assert (
        officials.parse_lines(["TAX COMMISSION", "Chairman—ZFrank Luke ..................State House"])[0]["name"] == "Frank Luke"
    )
    # members (1925, 1937, 1939, 1951-1955): specks before the name, a county read into it, digits for initials
    assert [
        rosters.tidy_name(n)
        for n in (
            "i 8 Jack Cummard",
            "i Pima, A. W. Olcott",
            "ima—Henry A. Dalton",
            "G. 0. (Sonny) Biles",
            "L. 8. (Dick) Adams, Jr",
        )
    ] == ["Jack Cummard", "A. W. Olcott", "Henry A. Dalton", "G. O. (Sonny) Biles", "L. S. (Dick) Adams, Jr"]
    assert rosters.tidy_name("Graham, Lisa") == "Graham, Lisa"


def test_one_officer_read_two_ways_is_no_disagreement():
    # the build's journal_officers_disagree pairs (journal / index): the same person each time
    for a, b in [
        ("J\\/L J. Flannon", "M. J. Hannon"),  # 1931 House Speaker (38723 p3)
        ("Marcybyrd", "Marcy Byrd"),
        ("Art Hamil Ton", "Hamilton, Art"),
        ("Johnwettaw", "Wettaw, John"),
        ("MARK W. KlLLIAN", "Killian, Mark W"),
    ]:
        assert jr.same_officer(a, b), (a, b)
    # 1995 House Majority Whip: Groscost until January 16, then Eberhart (the House journal's footnote, 38706 p6)
    assert not jr.same_officer("Jeff Groscost", "David L. Eberhart")
    assert not jr.same_officer("John Smith", "John Smyth")


def test_a_name_read_run_together_takes_the_journals_spelling_elsewhere():
    s1 = {"members": [], "officers": [{"name": "Marcybyrd"}, {"name": "Art Hamil Ton"}, {"name": "MARK W. KlLLIAN"}]}
    s2 = {"members": [{"name": "Mark W. Killian"}], "officers": [{"name": "Marcy Byrd"}, {"name": "Art Hamilton"}]}
    assert jr.canonical_names([s1, s2]) == 3
    assert [o["name"] for o in s1["officers"]] == ["Marcy Byrd", "Art Hamilton", "Mark W. Killian"]
    assert s1["officers"][0]["read_as"] == "Marcybyrd"


def test_a_roster_name_read_without_its_spaces():
    from azlex_tools.people import rosters

    # the 1981 volume's roster (35th Legislature, 1st Regular Session) as read, and 1947-1957 names
    got = [rosters.tidy_name(n) for n in ("Hull,JaneDee", "McConnell,SamA.,Jr", "W.E.Craig", "DeLong,WilliamJ", "S.EarlPugh")]
    assert got == ["Hull, Jane Dee", "McConnell, Sam A., Jr", "W. E. Craig", "DeLong, William J", "S. Earl Pugh"]


def test_the_index_splits_a_one_word_name_as_it_is_printed_elsewhere():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    rows = [("Bob Stump", "senate"), ("BOBSTUMP", None), ("Hayworth", None)]
    con.execute("INSERT INTO members (session_slug, year, chamber, name) VALUES ('s', 1975, 'senate', 'Bob Stump')")
    for name in ("BOBSTUMP", "HAYWORTH"):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name) VALUES ('t', 1980, 'Congress', 'Representative', ?)",
            (name,),
        )
    said = []
    assert index.split_joined_names(con, said.append) == 1 and rows
    assert [r[0] for r in con.execute("SELECT name FROM officials ORDER BY id")] == ["Bob Stump", "HAYWORTH"]
    assert said == ["one-word names not split: ['HAYWORTH']"]


def test_one_officer_written_surname_first_or_a_letter_apart():
    from azlex_tools.journals import journal_rosters as R

    assert R.same_officer("Barr, Burton", "Burton Barr")
    assert R.same_officer("Rios, Peter", "Peter D. Rios")
    assert R.same_officer("LALLUH RUTH", "Lallah Ruth")
    assert not R.same_officer("Smith, John", "John Smyth")
    assert not R.same_officer("Eberhart, David", "Jeff Groscost")


def test_the_journals_the_manifest_holds_elsewhere_are_read_too(tmp_path):
    """The 1943 regular session's journals are held in journals_early/pdf (the manifest's "held:" note), not listed
    among the downloads: --memory reads them from there."""
    from azlex_tools.journals import journal_rosters as jr

    listed = tmp_path / "list.tsv"
    listed.write_text("node_id\tyear\tkind\ttitle\n45410\t1944\tsenate journal\t1944, SJ Sixteenth Leg, 1st SS\n")
    manifest = tmp_path / "manifest.tsv"
    manifest.write_text(
        "priority\tyear\tkind\ttitle\tnode_id\turl\tnote\n"
        "0\t1943\thouse journal\t1943, HJ Sixteenth Leg, RS\t38782\thttps://x/38782\theld: data/research/journals_early/pdf/38782.pdf\n"
        "0\t1943\tgovernor's message\t1943 SOTS Msg\t129787\thttps://x/129787\theld: data/research/x.pdf\n"
        "1\t1944\tsenate journal\t1944, SJ Sixteenth Leg, 1st SS\t45410\thttps://x/45410\t\n"
    )
    root = tmp_path / "ars"
    (root / "1943" / "16th-legislature-1st-regular-session").mkdir(parents=True)
    got = jr.memory_journals(listed, root, manifest)
    assert [j["node_id"] for j in got["16th-legislature-1st-regular-session"]] == ["38782"]
    assert got["16th-legislature-1st-regular-session"][0]["pdf"] == "data/research/journals_early/pdf/38782.pdf"
    assert [j["node_id"] for j in got["16th-legislature-1st-special-session"]] == ["45410"]
    assert jr.memory_journals(listed, root)["16th-legislature-1st-regular-session"] == []


def test_a_roster_page_read_by_two_of_three_readers(tmp_path, monkeypatch):
    """The held journals' roster pages (``VLM_PAGES``): the 1927 House's roll call, its credentials report seating a
    member who missed it; the 1933 House's "D (Resigned)"; the 1943 Senate's credentials list, name then county, its
    end at the sentence after it and a stray stop in a row's leaders."""
    from azlex_tools.journals import journal_rosters as jr

    roll = (
        "Roll call showed the following members-elect present:\n\nApache County ......... Jacob Hamblin\n"
        "Cochise County ......... A. J. Morgan\nPima County ......... John M. Morgan\n"
        "Your Committee on Credentials reports that all members answering the roll call, as well as Mr. Norviel who\n"
        "was absent at time roll was called, are qualified and entitled to their seats.\n"
    )
    senate = (
        "certificates of those elected to the Senate, and finds they are entitled to seats as follows:\n\n"
        "Dan Angius ......... Cochise\nH.H.Baker ......... Yuma\nPaul C. Keefe .......... . Yavapai\n\n"
        "Mr. Henning moved the adoption of the report. The motion was agreed to.\n"
    )
    house = "MEMBERS OF THE HOUSE OF REPRESENTATIVES\nMaricopa County ... J. Lee Loveless ... D (Resigned)\n"
    pages = {("t1927", 1): roll, ("t1943", 6): senate, ("t1933", 4): house}
    monkeypatch.setitem(jr.VLM_PAGES, "t1927", [(1, "house", r"members-elect\s+present:?", r"Committee on Credentials")])
    monkeypatch.setitem(jr.VLM_PAGES, "t1943", [(6, "senate", r"entitled\s+to\s+seats\s+as\s+follows:?", None)])
    monkeypatch.setitem(jr.VLM_PAGES, "t1933", [(4, "house", None, None)])
    monkeypatch.setattr(jr.vlm, "readings", lambda node, page: {(r, None): ({}, pages[(node, page)]) for r in jr.VLM_READERS})
    for node, page in pages:
        (tmp_path / node).mkdir()
        (tmp_path / node / f"p{page:04d}.txt").write_text(pages[(node, page)])
    rows, ps, _ = jr.vlm_roster("t1927", tmp_path / "t1927")
    assert [(r["name"], r["counties"]) for r in rows] == [
        ("Jacob Hamblin", ["Apache"]), ("A. J. Morgan", ["Cochise"]), ("John M. Morgan", ["Pima"]), ("Norviel", []),
    ]  # fmt: skip
    assert rows[-1]["note"] == "absent at the roll call; the credentials report seats him" and ps == [1]
    rows, _, _ = jr.vlm_roster("t1943", tmp_path / "t1943")
    assert [(r["name"], r["counties"]) for r in rows] == [
        ("Dan Angius", ["Cochise"]), ("H. H. Baker", ["Yuma"]), ("Paul C. Keefe", ["Yavapai"]),
    ]  # fmt: skip
    rows, _, _ = jr.vlm_roster("t1933", tmp_path / "t1933")
    assert [(r["name"], r["party"], r["note"]) for r in rows] == [("J. Lee Loveless", "D", "resigned")]
    # the merge of one journal's two members of two counties is no merge (two Morgans, 1927)
    merged, counts = jr.merge_rosters({"n": [
        {"chamber": "house", "name": "A. J. Morgan", "counties": ["Cochise"], "party": None, "district": None, "home": None},
        {"chamber": "house", "name": "John M. Morgan", "counties": ["Pima"], "party": None, "district": None, "home": None},
    ]})  # fmt: skip
    assert counts["house"] == 2


def test_a_journal_roster_loads_as_the_index_reads_a_volume_roster(tmp_path):
    from azlex_tools.journals import journal_rosters

    p = tmp_path / "journal-members.md"
    p.write_text(
        '---\nkind: "journal-members"\nsession: "32nd-legislature-1st-regular-session"\n---\n\nThe members.\n\n'
        "## Senate\n\n| name | party | district | counties | home | node | page | note | read |\n"
        "|---|---|---:|---|---|---|---:|---|---|\n"
        "| Sam Lena | D | 10 | Pima |  | 38701 | 12 |  | text layer |\n\n"
        "## House of Representatives\n\n| name | party | district | counties | home | node | page | note | read |\n"
        "|---|---|---:|---|---|---|---:|---|---|\n"
        "| Carl J. Kunasek | R | 30 | Maricopa, Pinal |  | 38701 | 10 |  | text layer |\n",
        encoding="utf-8",
    )
    rows = journal_rosters.load_memory_members(p)
    assert [(r["chamber"], r["name"], r["district"], r["counties"], r["node"], r["page"]) for r in rows] == [
        ("senate", "Sam Lena", 10, ["Pima"], "38701", 12),
        ("house", "Carl J. Kunasek", 30, ["Maricopa", "Pinal"], "38701", 10),
    ]


def test_a_1915_county_line_run_on_over_the_next_is_joined():
    """1915: "Yavapai County: Francis W. Munds (Mrs.), D.; Morris" over "Goldwater, D." (DeepSeek-OCR-2, its layout
    label "text" between), and GLM-OCR's House line ending "J." over "E. Leeper, D.; O. F. Orthel, D."."""
    senate = "SENATE\nYavapai County: Francis W. Munds (Mrs.), D.; Morris\n\ntext\nGoldwater, D.\n\ntext\nYuma County: J. S. Garvin, D."
    assert _names(senate, "senate") == [
        ("Yavapai", "Francis W. Munds", "D", None),
        ("Yavapai", "Morris Goldwater", "D", None),
        ("Yuma", "J. S. Garvin", "D", None),
    ]
    house = "Yavapai County: John J. Sweeney, D.; A. A. Johns, D.; J.\nE. Leeper, D.; O. F. Orthel, D.\nRULES—The Speaker, Johns."
    assert [n for _, n, _, _ in _names(house)] == ["John J. Sweeney", "A. A. Johns", "J. E. Leeper", "O. F. Orthel"]
    # Tesseract's lines run the page's two columns together: not joined
    assert "Morris Goldwater" not in [m["name"] for m in jr.parse_text(senate, "senate", join=False)]


def test_two_vision_readers_a_given_name_apart_keep_the_longer():
    """1915's Senate: GLM-OCR read "Me Goldwater", DeepSeek-OCR-2 "Morris Goldwater", Tesseract lost the line."""
    m = lambda name: {"chamber": "senate", "county": "Yavapai", "name": name, "party": "D", "home": None}  # noqa: E731
    kept, counts = jr.agree(
        {"glm-ocr": [m("Me Goldwater")], "deepseek-ocr-2": [m("Morris Goldwater")], "tesseract": [m("Francis W. Munds")]}
    )
    assert [(k["name"], k["read_by"]) for k in kept] == [("Morris Goldwater", "glm-ocr~deepseek-ocr-2")]
    assert counts["near"] == 1
