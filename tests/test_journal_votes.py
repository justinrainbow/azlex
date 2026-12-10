from collections.abc import Sequence

import pymupdf

from azlex_tools.journals import journal_votes as J

SENATORS = (
    "Allen S, Alston, Borrelli, Bowie, Boyer, Bradley, Brophy McGee, Carter, Contreras, Dalessandro, Farnsworth D (16), "
    "Farnsworth E (12), Gonzales, Gowan, Gray, Kerr, Leach, Livingston, Mendez, Mesnard, Navarrete, Otondo, Pace, "
    "Peshlakai, Pratt, Quezada, Rios, Steele, Ugenti-Rita, President Fann"
).split(", ")


def _lines(names: Sequence[str], width: int = 6) -> list[str]:
    """A tally's names over several lines, as the journal sets them."""
    out = []
    for i in range(0, len(names), width):
        out.append(", ".join(names[i : i + width]) + ("," if i + width < len(names) else ""))
    return out


def _pdf(tmp_path, pages: list[list[str]], name="senate-2019.pdf"):
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=1224, height=792)  # wide enough for a tally on one line
        for i, t in enumerate(text):
            page.insert_text((72, 40 + 13 * i), t or " ", fontsize=8)
    pdf = tmp_path / name
    doc.save(pdf)
    return pdf


def test_floor_votes_from_a_senate_journal(tmp_path):
    ayes, noes = SENATORS[:27], SENATORS[27:]
    head = lambda day, n: ["JOURNAL OF THE SENATE", day, str(n), "First Regular Session"]
    names = _lines(ayes)
    page1 = head("Thursday, January 31, 2019", 64) + [
        "ROLL CALL",
        "",
        "PRESENT 30: " + ", ".join(SENATORS[:10]) + ",",
        ", ".join(SENATORS[10:]),
        "",
        "THIRD READING OF BILLS",
        "",
        "The following bills were read on Third Reading by number and title, passed on roll call and",
        "signed in open session:",
        "",
        "Senate Bill 1227: An Act amending title 45, chapter 1, article 1, ARS; relating to",
        "water.",
        "",
        f"AYES 27: {names[0]}",
        *names[1:3],
    ]
    # the list runs over the page break, under the next page's running head
    page2 = head("Thursday, January 31, 2019", 65) + [
        *names[3:],
        "",
        "NOES 3: " + ", ".join(noes),
        "",
        "(Senate Bill 1227 passed with the emergency.)",
        "",
        "The following bill was read on Third Reading by number and title and failed to pass on roll call:",
        "",
        "Senate Bill 1056: An Act relating to local government powers.",
        "",
        "AYES 15: " + ", ".join(SENATORS[:15]),
        "NOES 11: " + ", ".join(SENATORS[15:26]),
        "NOT VOTING 4: " + ", ".join(SENATORS[26:]),
        "",
        "Senate Bill 1127: An Act relating to local governments.",
        "",
        "AYES 16: " + ", ".join(SENATORS[:16]),
        "NOES 10: " + ", ".join(SENATORS[16:26]),
        "NOT VOTING 4: " + ", ".join(SENATORS[26:]),
        "",
        "COMMITTEE OF THE WHOLE",
        "",
        "Senate Bill 1038, do pass amended",
        "",
        "Senator Mendez moved the portion of the Committee of the Whole report that Senate Bill 1038",
        "do pass amended be amended to include the Mendez floor amendment and requested a roll call",
        "vote. The motion failed by the following vote:",
        "",
        "AYES 12: " + ", ".join(SENATORS[:12]),
        "NOES 16: " + ", ".join(SENATORS[12:28]),
        "NOT VOTING 2: " + ", ".join(SENATORS[28:]),
    ]
    # a special session's pages follow, under their own running head; one count the names disagree with
    page3 = [
        "JOURNAL OF THE SENATE",
        "Tuesday, February 5, 2019",
        "66",
        "FIRST SPECIAL SESSION",
        "THIRD READING OF BILLS",
        "",
        "The following bill was read on Third Reading by number and title, passed on roll call and signed:",
        "",
        "Senate Bill 1001: An Act relating to drought.",
        "",
        "AYES 29: " + _lines(SENATORS[:28])[0],
        *_lines(SENATORS[:28])[1:],
        "NOES 1: " + SENATORS[29],
    ]
    votes = J.from_pdf(_pdf(tmp_path, [page1, page2, page3]))
    got = [(v["measure"], v["motion"], v["outcome"], v["outcome_basis"]) for v in votes]
    assert got == [
        ("SB1227", "third reading", "passed", "stated"),
        # the failing its own heading prints (the count agrees)
        ("SB1056", "third reading", "failed", "journal"),
        # the sentence before SB 1056 was written for it alone: SB 1127's 16 ayes pass it
        ("SB1127", "third reading", "passed", "count"),
        ("SB1038", "committee of the whole", "failed", "journal"),
        ("SB1001", "third reading", "passed", "count"),
    ]
    first = votes[0]
    assert first["date"] == "2019-01-31" and first["page"] == 1 and first["emergency"]
    assert first["title"] == "An Act amending title 45, chapter 1, article 1, ARS; relating to water."
    assert first["tallies"][0]["names"] == ayes and first["tallies"][1]["names"] == noes
    assert first["checks"] == [] and first["session"] == "54th-legislature-1st-regular-session"
    assert votes[3]["context"].startswith("Senator Mendez moved")
    assert votes[4]["session"] == "54th-legislature-1st-special-session" and votes[4]["date"] == "2019-02-05"
    assert votes[4]["checks"] == ["yes: 29 printed, 28 named"]
    assert all(v["checks"] == [] for v in votes[:4])


def test_a_house_vacancy_and_a_name_broken_after_the_speakers_title():
    rows = [
        (1, "2024-03-19", None, s)
        for s in [
            "FINAL PASSAGE",
            "",
            "The following measure, as amended by the Senate, was read the final time by number and title,",
            "PASSED on roll call vote and signed in open session by Speaker Pro Tempore Travis Grantham:",
            "",
            "House Bill 2016: An Act providing for an application extension for grandfathered water rights.",
            "",
            "AYES 58: " + ", ".join(f"Member{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(57)) + ", Speaker",
            "Toma",
            "",
            "NOT VOTING 1: Parker J",
            "",
            "VACANT 1: District 8",
            "",
            "(Emergency)",
        ]
    ]
    (v,) = J.parse(rows, "house", 2024)
    assert v["motion"] == "final reading" and v["measure"] == "HB2016" and v["emergency"]
    assert v["tallies"][0]["names"][-1] == "Speaker Toma" and v["checks"] == []
    assert v["tallies"][2] == {"kind": "vacant", "count": 1, "names": ["District 8"]}
    assert v["outcome"] == "passed"  # 58 of 60: past the two-thirds an emergency needs


def test_floor_votes_render_and_load(tmp_path):
    rows = [
        (3, "2019-01-30", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, passed on roll call vote:",
            "",
            "House Bill 2116: An Act providing expenditure authority.",
            "",
            "AYES 31: " + ", ".join(f"Rep{chr(65 + i)}" for i in range(26)) + ", Allen J, Hernandez A, Farnsworth E,",
            "Gray, Speaker Bowers",
            "",
            "NAYS 28: " + ", ".join(f"Nay{chr(65 + i)}" for i in range(26)) + ", Ugenti-",
            "Rita, Powers Hannley",
            "",
            "NOT VOTING 1: Chávez",
        ]
    ]
    votes = J.parse(rows, "house", 2019)
    assert votes[0]["tallies"][1]["names"][-2:] == ["Ugenti-Rita", "Powers Hannley"]
    path = tmp_path / J.OUT_NAME
    src = [{"chamber": "house", "year": 2019, "url": "https://example.test/j.pdf", "sha256": "0" * 64}]
    path.write_text(J.render("54th-legislature-1st-regular-session", 2019, votes, src))
    fm, back = J.load_session(path)
    assert fm["votes"] == 1 and fm["checks_failed"] == 0
    (b,) = back
    for k in ("chamber", "date", "measure", "motion", "outcome", "outcome_basis", "title", "tallies", "page"):
        assert b[k] == votes[0][k], k


def test_a_failed_section_is_not_a_failed_bill_and_a_reconsidered_vote_has_its_outcome():
    names = lambda n, tag: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    rows = [
        (1, "2019-02-05", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read on Third Reading by number and title, passed on roll call:",
            "",
            "Senate Bill 1024: An Act relating to medical marijuana.",
            "",
            "AYES 17: " + names(17, "A"),
            "NOES 13: " + names(13, "N"),
            "",
            "(Senate Bill 1024 passed without the emergency and Section 36-2806 failed to obtain the three-fourths vote.)",
            "",
            "MOTION TO RECONSIDER",
            "",
            "Upon motion of Senator Gray, the Senate reconsidered the vote by which Senate Bill 1024 passed. The bill",
            "passed on reconsideration by the following roll call vote:",
            "",
            "AYES 30: " + names(30, "A"),
        ]
    ]
    first, again = J.parse(rows, "senate", 2019)
    assert (first["outcome"], first["outcome_basis"]) == ("passed", "stated")
    assert (again["measure"], again["motion"], again["outcome"]) == ("SB1024", "reconsider", "passed")


def test_names_mend_the_2007_ocrs_commas():
    assert J.names("Cheuvront, Flal,e, Garcia; Gorman, Gr~r, C, Miranda, O'Halleran. Pesquiera, Waring") == [
        "Cheuvront",
        "Flale",
        "Garcia",
        "Gorman",
        "Gr~r C",
        "Miranda",
        "O'Halleran",
        "Pesquiera",
        "Waring",
    ]


def test_two_agreeing_readings_mend_a_tally_the_ocr_misreads(tmp_path):
    from azlex_tools import frontmatter

    ayes = [f"Sen{chr(65 + i)}" for i in range(28)]
    page = [
        "Senate Bill 1060: An Act relating to retirement.",
        "",
        "AYES 28: " + ", ".join(ayes),
        "NOT VOTING 2: Burton Cahill, Hale",
    ]
    for reader in J.READERS:
        f = tmp_path / "senate-journal-2007" / f"p0101.{reader}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(frontmatter.dump({"reader": reader}) + "\n" + "\n".join(page))
    v = {
        "chamber": "senate",
        "year": 2007,
        "page": 101,
        "date": "2007-02-20",
        "measure": "SB1060",
        "tallies": [],
        "checks": ["yes: 28 printed, 29 named"],
    }
    got = J.reread(v, "senate-journal-2007", root=tmp_path)
    assert got is not None
    assert [(t["kind"], t["count"], len(t["names"])) for t in got] == [("yes", 28, 28), ("not voting", 2, 2)]
    # readers that disagree mend nothing
    (tmp_path / "senate-journal-2007" / "p0101.glm-ocr.md").write_text("AYES 28: " + ", ".join(ayes[:27]) + ", Hale")
    assert J.reread(v, "senate-journal-2007", root=tmp_path) is None
    # DeepSeek-OCR-2's region labels, alone ("sub_title") or before a tally ("text | NOT VOTING 2: ..."), are not text
    labelled = ["sub_title", "Fiftieth Day", "text", *page[:3], "text | " + page[3]]
    for reader, lines in zip(J.READERS, (page, labelled)):
        (tmp_path / "senate-journal-2007" / f"p0101.{reader}.md").write_text(
            frontmatter.dump({"reader": reader}) + "\n" + "\n".join(lines)
        )
    got = J.reread(v, "senate-journal-2007", root=tmp_path)
    assert got is not None
    assert [t["count"] for t in got] == [28, 2]


def test_a_voter_by_the_day_the_vote_and_the_ocrs_misreadings():
    roster = [
        {"id": 1, "surname_key": "crandell", "name_key": "chester crandell", "district": 6, "from": None},
        {
            "id": 2,
            "surname_key": "crandell",
            "name_key": "alice crandell",
            "district": 6,
            "from": J.seated_from("Swommn in September 24, 2014 to replace Senator Chester Crandell"),
        },
        {"id": 3, "surname_key": "allen", "name_key": "carolyn s allen", "district": 8, "from": None},
        {"id": 4, "surname_key": "allen", "name_key": "sylvia allen", "district": 5, "from": None},
        {"id": 5, "surname_key": "burns", "name_key": "robert burns", "district": 4, "from": None},
        {"id": 6, "surname_key": "aguirre", "name_key": "amanda aguirre", "district": 24, "from": None},
    ]
    assert J.resolve("Crandell", roster, "2014-03-01") == 1  # the widow was sworn in after the session
    assert J.resolve("Allen", roster, "2008-03-01") is None  # two Allens
    assert J.resolve("Allen S", roster) == 4
    assert J.resolve("Allen", roster, "2008-03-01", {4}) == 3  # the vote names Allen S besides
    assert J.resolve("Bums", roster) == 5 and J.resolve("A~irre", roster) == 6


def test_a_requirement_one_vote_records_judges_the_measures_other_votes():
    t = lambda k, c: {"kind": k, "count": c, "names": []}
    note = "Senate Bill 1121 passed with the three-fourths vote required pursuant to article IV"
    votes = [
        {
            "measure": "SB1121",
            "chamber": "senate",
            "motion": "third reading",
            "outcome": "passed",
            "outcome_basis": "stated",
            "notes": [note],
            "tallies": [t("yes", 25)],
        },
        {
            "measure": "SB1121",
            "chamber": "house",
            "motion": "third reading",
            "outcome": "passed",
            "outcome_basis": "count",
            "notes": [],
            "tallies": [t("yes", 40), t("no", 20)],
        },
        {
            "measure": "SB1121",
            "chamber": "house",
            "motion": "final reading",
            "outcome": "passed",
            "outcome_basis": "count",
            "notes": [],
            "tallies": [t("yes", 46)],
        },
    ]
    assert J.apply_thresholds(votes) == 2
    # a majority short of a requirement another vote records stays passed, with the caveat (a mark alone never
    # unmakes a majority the journal prints no failing of)
    assert votes[1]["outcome"] == "passed" and "short of the three-fourths" in votes[1]["outcome_basis"]
    assert any("another vote of the measure records it needs the three-fourths" in n for n in votes[1]["notes"])
    assert votes[2]["outcome"] == "passed" and votes[2]["outcome_basis"].startswith("count: past the three-fourths")


def test_an_emergency_measure_short_of_two_thirds_passes_without_the_clause():
    rows = [
        (1, "2019-04-03", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, passed on roll call vote:",
            "",
            "House Bill 2001: An Act relating to water.",
            "",
            "AYES 35: " + ", ".join(f"Rep{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(35)),
            "NAYS 25: " + ", ".join(f"Nay{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(25)),
            "",
            "(Emergency)",
        ]
    ]
    (v,) = J.parse(rows, "house", 2019)
    assert v["emergency"] and v["outcome"] == "passed" and v["outcome_basis"].endswith("passed without it")


def test_a_journals_sworn_in_day_is_kept_with_the_votes(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "*Jake Flake deceased June 8, 2008. Sylvia Allen sworn in June 16, 2008.", fontsize=9)
    assert J.sworn_in(doc) == ["Sylvia Allen 2008-06-16"]
    path = tmp_path / J.OUT_NAME
    src = [{"chamber": "senate", "year": 2008, "url": "u", "sha256": "s", "sworn_in": ["Sylvia Allen 2008-06-16"]}]
    path.write_text(J.render("48th-legislature-2nd-regular-session", 2008, [], src))
    assert J.load_session(path)[0]["sworn_in"] == ["Sylvia Allen 2008-06-16"]


def test_what_a_roll_call_decided():
    q = lambda motion, ctx, measure="SB1729": J.question({"motion": motion, "context": ctx, "measure": measure})
    assert q("third reading", None) == ("measure", None)
    assert q(
        "committee of the whole",
        "Senator Miranda moved the portion of the Committee of the Whole report that Senate Bill 1729 do pass be "
        "amended to include the Miranda floor amendment and requested a roll call vote. Failed by the following vote:",
    ) == ("amendment", "Miranda")
    assert (
        q("committee of the whole", "Senator Gould made a substitute motion ... to include the Gould floor amendment #3")[1]
        == "Gould"
    )
    assert (
        q("committee of the whole", "Motion to amend the report of the Committee of the Whole FAILED by the following vote:")[0]
        == "amendment"
    )
    assert q(
        "third reading", "Majority Leader Borrelli moved that the Senate adjourn Sine Die and requested a roll call vote."
    ) == ("procedure", None)
    assert q("third reading", "adding section 15-1781.01; amending title 15, ARS; relating to universities.") == ("measure", None)
    assert q("committee of the whole", "Failed by the following vote:") == (None, None)


def test_a_bare_result_line_keeps_the_motion_above_it():
    rows = [
        (5, "2023-03-01", None, s)
        for s in [
            "COMMITTEE OF THE WHOLE",
            "",
            "Senator Miranda moved that Senate Bill 1729 be amended to include the Miranda floor amendment.",
            "",
            "Failed by the following vote:",
            "",
            "AYES 14: " + ", ".join(f"A{chr(97 + i)}" for i in range(14)),
            "NOES 16: " + ", ".join(f"N{chr(97 + i)}" for i in range(16)),
        ]
    ]
    (v,) = J.parse(rows, "senate", 2023)
    assert v["context"].startswith("Senator Miranda moved") and v["outcome"] == "failed"
    assert J.question(v) == ("amendment", "Miranda") and v["measure"] == "SB1729"


def test_a_name_with_two_initials():
    assert J.voter("Weiers JP") == ("weiers", "JP", None) and J.voter("Campbell CH") == ("campbell", "CH", None)
    roster = [
        {"id": 1, "surname_key": "campbell", "name_key": "chad campbell", "district": 24},
        {"id": 2, "surname_key": "campbell", "name_key": "cloves campbell", "district": 16},
        {"id": 3, "surname_key": "weiers", "name_key": "james p weiers", "district": 10},
        {"id": 4, "surname_key": "weiers", "name_key": "jerry p weiers", "district": 12},
    ]
    assert J.resolve("Campbell CH", roster) == 1 and J.resolve("Campbell CL", roster) == 2
    # both are J. P.: the House clerk's labels tell them apart ("Weiers J" Jim, "Weiers JP" Jerry)
    assert J.resolve("Weiers J", roster) == 3 and J.resolve("Weiers JP", roster) == 4
    assert J.resolve("Weiers JP", roster[3:]) == 4  # one Weiers on the roster: the label is not needed


def test_2009s_misreadings_link():
    roster = [
        {"id": 1, "surname_key": "leski", "name_key": "debbie leski", "district": 9},  # the roster's misreading
        {"id": 2, "surname_key": "mclain", "name_key": "nancy mclain", "district": 3},
        {"id": 3, "surname_key": "campbell", "name_key": "chad campbell", "district": 14},
        {"id": 4, "surname_key": "campbell", "name_key": "cloves c campbell", "district": 16},
    ]
    assert J.resolve("Lesko", roster) == 1 and J.resolve("cLain", roster) == 2
    assert J.resolve("Campbell Ch", roster) == 3 and J.resolve("Campbell Cl", roster) == 4
    assert J.voter("Jackson Jr") == ("jackson", None, None)  # a suffix, not an initial


def test_a_member_who_left_before_the_roster_links_to_the_year_befores_entry():
    from azlex_tools.index import _resolve

    roster = [{"id": 1, "surname_key": "antenori", "name_key": "frank r antenori", "district": 30, "from": "2010-03-04"}]
    earlier = [{"id": 7, "surname_key": "paton", "name_key": "jonathan paton", "district": 30, "from": None}]
    assert _resolve("Paton", roster, earlier) == 7  # resigned February 2010; the 2009 roster has him
    assert _resolve("Antenori", roster, earlier) == 1  # the session's own roster first
    assert _resolve("Patron", roster, earlier) is None  # the year before's only by the exact surname


def test_a_long_surname_two_letters_off_links_where_it_is_the_only_one_that_close():
    roster = [
        {"id": 1, "surname_key": "pesquiera", "name_key": "charlene pesquiera", "district": 13},
        {"id": 2, "surname_key": "verschoor", "name_key": "thayer verschoor", "district": 22},
        {"id": 3, "surname_key": "konopnicki", "name_key": "bill konopnicki", "district": 5},
        {"id": 4, "surname_key": "kavanagh", "name_key": "john kavanagh", "district": 8},
    ]
    assert J.resolve("Pesqmera", roster) == 1 and J.resolve("Versclioor", roster) == 2
    assert J.resolve("navanagh Konopnic", roster) is None  # two names run together
    assert J.resolve("Flake", roster) is None  # short and far from all


def test_the_2007_scans_marks_initials_and_married_names():
    m = lambda i, s, given, d=None: {"id": i, "surname_key": s, "name_key": f"{given} {s}", "district": d}
    roster = [
        m(1, "huppenthal", "john"),
        m(2, "arzberger", "marsha"),
        m(3, "gray", "chuck"),
        m(4, "gray", "linda"),
        m(5, "rios", "rebecca"),
        m(6, "biggs", "andy"),
        m(7, "halleran", "tom o"),
        m(8, "ugenti", "michelle"),
        m(9, "campbell", "chad"),
        m(10, "campbell", "cloves"),
    ]
    # a mark for no letter, or for a misread one
    assert J.resolve("Hu_ppenthal", roster) == 1 and J.resolve("HuJ?penthal", roster) == 1
    assert J.resolve("Arzberg_er", roster) == 2 and J.resolve("Arzber~r", roster) == 2
    # an initial set off by a mark, in lower case, or an L read as I
    assert [J.resolve(n, roster) for n in ("Gray-C", 'Gray "C', "Gray c", "Gray I", "Grar L")] == [3, 3, 3, 4, 4]
    assert J.resolve("Campbell CI", roster) == 10
    assert J.resolve("Rlos", roster) == 5 and J.resolve("Bigs", roster) == 6  # l for i, a doubled letter once
    assert J.resolve("O’Halleran", roster) == 7  # a curly apostrophe
    assert J.resolve("Ugenti-Rita", roster) == 8  # the name she married into, on a roster of the one before
    assert J.names("Carter, Farnsworth, D (16), Farnsworth, E (12), Gowan") == [
        "Carter",
        "Farnsworth D (16)",
        "Farnsworth E (12)",
        "Gowan",
    ]


def test_two_readers_neither_whole_mend_tally_by_tally(tmp_path):
    from azlex_tools import frontmatter

    ayes = [f"Sen{chr(65 + i)}" for i in range(28)]
    glm = ["Senate Bill 1060: An Act relating to retirement.", "", "AYES 28: " + ", ".join(ayes), "NAYS 2: Hale Jones"]
    deepseek = [*glm[:2], "AYES 28: " + ", ".join(ayes[:27]) + " " + ayes[27], "NAYS 2: Hale, Jones"]
    for reader, lines in zip(J.READERS, (glm, deepseek)):
        f = tmp_path / "senate-journal-2007" / f"p0101.{reader}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(frontmatter.dump({"reader": reader}) + "\n" + "\n".join(lines))
    v = {"chamber": "senate", "year": 2007, "page": 101, "date": "2007-02-20", "measure": "SB1060", "tallies": []}
    got = J.reread({**v, "checks": ["yes: 28 printed, 27 named"]}, "senate-journal-2007", root=tmp_path)
    assert got is not None
    assert [(t["kind"], len(t["names"])) for t in got] == [("yes", 28), ("no", 2)]


def test_the_2015_scans_ocr_misreadings():
    m = J._TALLY.match("NOT VOTING I: Pierce")
    assert m is not None and m.group(2) == "I"
    m = J._TALLY.match("NOT VOTING Ingram")
    assert m is not None and m.group(2) is None  # a name, not a count
    assert J.names("Burges, Driggs: Farnsworth D, Griffin") == ["Burges", "Driggs", "Farnsworth D", "Griffin"]
    rows = [
        (175, "2015-03-06", None, x)
        for x in ("Senate Bill 1469: An Act making appropriations.", "AYES 1: Allen", "NOT VOTING I: Pierce")
    ]
    (v,) = J.parse(rows, "senate", 2015)
    assert [(t["kind"], t["count"]) for t in v["tallies"]] == [("yes", 1), ("not voting", 1)]


def test_an_initial_set_on_the_line_after_the_count_is_reached():
    ayes = ["Allen", "Barto", "Biggs", "Burges", "Crandall", "Driggs", "Gould", "Gray", "Griffin", "Klein"]
    rows = [
        (126, "2012-02-09", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "Senate Bill 1061: An Act amending section 15-242, ARS; relating to the department of",
            "education.",
            "",
            "AYES 11: " + ", ".join(ayes) + ", President Pierce",
            "S",
            "",
            "NOES 18: " + ", ".join(f"Sen{chr(65 + i)}" for i in range(18)),
            "",
            "NOT VOTING 1: Antenori",
        ]
    ]
    (v,) = J.parse(rows, "senate", 2012)
    assert v["measure"] == "SB1061" and v["checks"] == []
    assert v["tallies"][0]["names"][-1] == "President Pierce S"


def test_a_name_too_garbled_for_the_roster_reads_against_the_members_the_vote_has_not_named():
    roster = [
        {"id": 1, "surname_key": "flake", "name_key": "jake flake", "district": 5},
        {"id": 2, "surname_key": "hale", "name_key": "albert hale", "district": 2},
    ]
    assert J.resolve("Flalce", roster) is None  # Hale is three letters off, too near to tell
    assert J.resolve("Flalce", [r for r in roster if r["id"] != 2]) == 1  # Hale named elsewhere in the vote


def test_a_sponsor_with_a_note_or_the_bills_subject_after_the_name():
    from azlex_tools.index import _sponsor_name

    m = lambda i, s, full: {"id": i, "surname_key": s, "name_key": full, "district": None}
    roster = [
        m(1, "waring", "jim waring"),
        m(2, "gray", "linda gray"),
        m(3, "gray", "chuck gray"),
        m(4, "hamilton", "stephanie stahl hamilton"),
        m(5, "farnsworth", "david farnsworth"),
    ]
    assert _sponsor_name("Farnsworth D (introduced with permission of Committee on Rules)", roster) == "Farnsworth D"
    assert _sponsor_name("Waringappropriation", roster) == "Waring"
    assert _sponsor_name("Gray Ltechnical correction", roster) == "Gray L"
    assert _sponsor_name("Gray C · planned communities", roster) == "Gray C"
    assert _sponsor_name("Waring- 2007 tax corrections act", roster) == "Waring"
    assert _sponsor_name("Stahl", roster) == "Stahl hamilton"
    assert _sponsor_name("Gray", roster) == "Gray"  # on the roster as printed


def test_a_letter_added_to_a_short_surname():
    m = lambda i, s: {"id": i, "surname_key": s, "name_key": f"x {s}", "district": None}
    roster = [m(1, "yee"), m(2, "tsosie"), m(3, "lesko")]
    assert J.resolve("Yees", roster) == 1  # 2015's DeepSeek-OCR-2 reading of "Yee,"
    assert J.resolve("Tsosi", roster) == 2
    assert J.resolve("Yees", roster + [m(4, "bee")]) is None  # another surname within two letters


def test_a_tally_word_on_a_line_of_its_own():
    rows = [
        (412, "2009-06-30", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "Senate Bill 1047: An Act relating to child protective services.",
            "",
            "AYES 2: Ableser, Barnes",
            "NAYS",
            "1: Antenori",
        ]
    ]
    (v,) = J.parse(rows, "house", 2009)
    assert [(t["kind"], t["count"], t["names"]) for t in v["tallies"]] == [
        ("yes", 2, ["Ableser", "Barnes"]),
        ("no", 1, ["Antenori"]),
    ]


def test_two_readers_that_set_the_tallies_in_different_orders(tmp_path):
    from azlex_tools import frontmatter

    head = ["Senate Bill 1047: An Act relating to child protective services.", ""]
    ayes = "AYES 58: " + ", ".join(f"Member{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(58))
    glm = [*head, ayes, "", "NOT VOTING 1: Brown", "", "NAYS 1: Antenori"]
    deepseek = [*head, ayes, "", "NAYS 1: Antenori", "", "NOT VOTING 1: Brown"]
    for reader, lines in zip(J.READERS, (glm, deepseek)):
        f = tmp_path / "house-journal-2009" / f"p0412.{reader}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(frontmatter.dump({"reader": reader}) + "\n" + "\n".join(lines))
    v = {"chamber": "house", "year": 2009, "page": 412, "date": "2009-06-30", "measure": "SB1047", "checks": ["x"]}
    got = J.reread({**v, "tallies": []}, "house-journal-2009", root=tmp_path)
    assert got is not None
    assert [t["kind"] for t in got] == ["yes", "no", "not voting"]


def test_a_vote_the_ocr_reads_whole_takes_only_the_names_both_readers_read_alike():
    t = lambda kind, names: {"kind": kind, "count": len(names), "names": names}
    ocr = [t("yes", ["A~irre", "Goodale", "Ruppenthal"]), t("no", ["Hale"])]
    glm = [t("no", ["Hale"]), t("yes", ["Aguirre", "Goodman", "Huppenthal"])]  # another order of kinds
    deepseek = [t("yes", ["Aguirre", "Goodale", "Huppenthal"]), t("no", ["Gale"])]
    got = J._mend(ocr, {"glm-ocr": glm, "deepseek-ocr-2": deepseek})
    assert got == ([t("yes", ["Aguirre", "Goodale", "Huppenthal"]), t("no", ["Hale"])], [])
    assert J._mend(ocr, {"glm-ocr": ocr, "deepseek-ocr-2": ocr}) is None  # nothing to mend
    other = [t("yes", ["Aguirre", "Goodale"]), t("no", ["Hale"])]
    assert J._mend(ocr, {"glm-ocr": other, "deepseek-ocr-2": deepseek}) is None  # other counts


def test_the_last_word_of_a_two_word_surname_on_the_line_before_the_next_tally():
    rows = [
        (157, "2009-03-11", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "House Bill 2001: An Act relating to schools.",
            "",
            "AYES 1: Adams",
            "NAYS",
            "2: Tovar, Young",
            "Wright",
            "NOT VOTING",
            "1: Bradley",
        ]
    ]
    (v,) = J.parse(rows, "house", 2009)
    assert [(t["kind"], t["names"]) for t in v["tallies"]] == [
        ("yes", ["Adams"]),
        ("no", ["Tovar", "Young Wright"]),
        ("not voting", ["Bradley"]),
    ]


def test_a_name_the_ocr_plainly_misread_takes_a_whole_readers_reading():
    t = lambda kind, names: {"kind": kind, "count": len(names), "names": names}
    ocr = [t("yes", ["eza", "Goodale", "MUP"])]
    glm = [t("yes", ["Meza", "Goodman", "Murphy"])]
    deepseek = [{"kind": "yes", "count": 3, "names": ["Meza Goodale", "Murphy"]}]  # runs two together: no guide
    got = J._mend(ocr, {"glm-ocr": glm, "deepseek-ocr-2": deepseek})
    assert got == ([t("yes", ["Meza", "Goodale", "Murphy"])], ["Meza (glm-ocr)", "Murphy (glm-ocr)"])
    assert not J._garbled("Brophy McGee") and not J._garbled("Campbell CL") and J._garbled("Konopnic ki")


def test_a_readers_markup_and_a_first_letter_set_apart():
    assert J.voter(r"Tovar \( ^{1} \)") == ("tovar", None, None)
    assert J.voter("W eiers JP") == ("weiers", "JP", None) and J.voter("w eiers J") == ("weiers", "J", None)


def test_a_running_head_set_on_two_lines_is_no_voter():
    from azlex_tools.journals.journal_votes import lines

    class Page:
        def get_text(self):
            return "One Hundred Thirteenth \n \nMonday, April 30, 2018 Day \n \n380\nSalman, Shope, Stringer, Syms, Thorpe,\nSmith\nsection 6,\nForty-ninth\nLegislature\n"

    got = lines([Page()])
    assert [l[3] for l in got if l[3]] == [
        "Salman, Shope, Stringer, Syms, Thorpe,",
        "Smith",
        "section 6,",
        "Forty-ninth",
        "Legislature",
    ]
    assert next(l for l in got if l[3].startswith("Salman"))[1] == "2018-04-30"


def test_a_departed_member_of_a_sitting_members_surname_links_by_initial():
    from azlex_tools.index import _resolve

    roster = [{"id": 1, "surname_key": "miranda", "name_key": "catherine miranda", "district": 16, "from": None}]
    earlier = [
        {"id": 5, "surname_key": "miranda", "name_key": "catherine h miranda", "district": 16, "from": None},
        {"id": 6, "surname_key": "miranda", "name_key": "richard miranda", "district": 13, "from": None},
    ]
    assert _resolve("Miranda R", roster, earlier) == 6
    assert _resolve("Miranda C", roster, earlier) == 1
    assert _resolve("Miranda", roster, earlier) == 1
    # a surname two sitting members share, printed bare, is not guessed from the year before
    two = roster + [{"id": 2, "surname_key": "miranda", "name_key": "richard miranda", "district": 13, "from": None}]
    assert _resolve("Miranda", two, earlier) is None


def test_a_head_misprinting_the_year_is_the_journals_year():
    from azlex_tools.journals.journal_votes import lines

    class Page:
        def __init__(self, t):
            self.t = t

        def get_text(self):
            return self.t

    got = lines([Page("Thursday, March 2, 2016 \n221\nAYES 30: Allen\n"), Page("Monday, December 4, 2016\nNAYS 0\n")], 2017)
    assert [l[1] for l in got if l[3]] == ["2017-03-02", "2016-12-04"]


def test_a_long_title_run_onto_the_next_page_keeps_its_tally():
    rows = [
        (134, "2018-02-19", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "Senate Bill 1293: An Act amending sections 5-401, 10-11202,",
            "42-14305, 43-323 and 43-401, ARS; amending sections 43-1021 and 43-1022, ARS;",
        ]
    ] + [
        (135, "2018-02-19", None, s)
        for s in [
            "",
            "repealing section 43-1032, ARS; relating to the department of revenue.",
            "",
            "AYES 29: Allen S, Barto",
            "",
            "NOT VOTING 1: Bradley",
            "",
        ]
    ]
    (v,) = J.parse(rows, "senate", 2018)
    assert (v["measure"], v["tallies"][0]["count"]) == ("SB1293", 29)
    assert v["title"].endswith("relating to the department of revenue.")


def test_a_measure_heading_with_a_note_before_its_colon():
    m = J._MEASURE.match("Senate Bill 1825(Substituted for HB 2897): An Act amending Title 3, chapter 1, article 3, ARS")
    assert m is not None
    assert J.measure(m) == "SB1825" and m.group(6).startswith("An Act")
    assert J._MEASURE.match("Senate Bill 1043, do pass amended") is None


def test_a_reconsidered_passage_heading_is_left_to_the_reconsideration_rule():
    assert J._MEASURE.match("House Bill 2026 (On Reconsideration): An Act amending sections 9-500.14") is None
    assert J._MEASURE.match("Senate Bill 1836(Substituted for HB 2907On Reconsideration): An Act amending") is None


def test_the_ocr_is_a_third_reading_where_neither_reader_gives_a_vote_whole(tmp_path):
    from azlex_tools import frontmatter

    ayes = [f"Rep{chr(65 + i)}{chr(97 + j)}" for i in range(7) for j in range(7)]  # 49 names
    nv = [f"Mem{chr(65 + i)}" for i in range(9)]
    head = ["Senate Bill 1146: An Act relating to schools.", ""]
    # GLM-OCR runs names together on the ayes; DeepSeek-OCR-2 is whole on them but drops the NOT VOTING line
    glm = [*head, "AYES 49: " + ", ".join(ayes[:45]) + " " + " ".join(ayes[45:]), "NAYS 2: Hale, Jones",
           "NOT VOTING 9: " + ", ".join(nv[:7]) + " " + " ".join(nv[7:])]  # fmt: skip
    deepseek = [*head, "AYES 49: " + ", ".join(ayes), "NAYS 2: Hale, Jones"]
    for reader, lines in zip(J.READERS, (glm, deepseek)):
        f = tmp_path / "house-journal-2009" / f"p0372.{reader}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(frontmatter.dump({"reader": reader}) + "\n" + "\n".join(lines))
    ocr = [
        {"kind": "yes", "count": 49, "names": ayes[:48]},
        {"kind": "no", "count": 2, "names": ["Hale", "Jones"]},
        {"kind": "not voting", "count": 9, "names": nv},
    ]
    v = {"chamber": "house", "year": 2009, "page": 372, "date": "2009-06-01", "measure": "SB1146", "tallies": ocr}
    v["checks"] = J.check(v)
    readers: dict = {}
    assert J.reread(v, "house-journal-2009", root=tmp_path, readers=readers) is None
    got = J.with_ocr(v, {r: readers[r]["tallies"] for r in J.READERS})
    assert got is not None
    tallies, alone = got
    assert [(t["kind"], len(t["names"])) for t in tallies] == [("yes", 49), ("no", 2), ("not voting", 9)]
    assert tallies[0]["names"] == ayes and tallies[2]["names"] == nv
    assert alone == []
    # counts the sources print otherwise are no guide
    bad = {**readers["deepseek-ocr-2"], "tallies": [{**readers["deepseek-ocr-2"]["tallies"][0], "count": 48}]}
    assert J.with_ocr(v, {"glm-ocr": readers["glm-ocr"]["tallies"], "deepseek-ocr-2": bad["tallies"]}) is None


def test_a_failed_house_amendment_motion_and_a_senate_motion_to_reconsider():
    # the House's motion to amend the Committee of the Whole report: "do pass" is the report's, "Failed" the motion's
    house = (
        "Motion by Mr. Clark that the motion by Mr. Montenegro be amended that the portion of the Committee of the "
        "Whole report that Senate Bill 1516 be given a do pass recommendation be rejected and that Senate Bill 1516 be "
        "given a do pass amended recommendation, including the Clark #1 floor amendment to the bill. Members Clark and "
        "Larkin called for a roll call vote. Failed by the following vote:"
    )
    assert J._outcome(house) == "failed"
    assert J._outcome(house.replace("Failed", "Passed")) == "passed"
    assert J._outcome("... requested a roll call vote. The motion Jailed by the following vote:") == "failed"
    # a motion to reconsider the bill's failed final reading is a procedural motion, decided by those voting
    sen = (
        "Senator Barto moved that the Senate reconsider its action whereby it failed to pass Senate Bill 1457 on Final "
        "Reading on April 7, 2021. Senator Quezada requested a roll call vote. The motion passed by the following vote:"
    )
    assert J._motion(sen, None) == "reconsider"
    assert J._outcome(sen) == "passed"
    assert J.question({"context": sen, "motion": "reconsider", "measure": "SB1457"}) == ("procedure", None)


def test_a_sitting_past_midnight_dates_its_later_votes_by_the_calendar_day(tmp_path):
    doc = pymupdf.open()
    for text in (
        "Tuesday, June 22, 2021\nThe Senate stood at recess.\n",
        "Tuesday, June 22, 2021\nThe President called the Senate to order at 12:18 a.m., Wednesday, June 23, 2021.\n"
        "Senate Bill 1823 was read the third time.\n",
        "Thursday, June 24, 2021\nThe Senate convened.\n",
    ):
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=10)
    got = {(p, d) for p, d, _, s in J.lines(doc, 2021) if s}
    assert got == {(1, "2021-06-22"), (2, "2021-06-23"), (3, "2021-06-24")}


def test_ocr_specks_a_misread_one_and_a_count_after_the_colon():
    rows = [
        (425, "2009-07-01", None, s)
        for s in [
            "FINAL PASSAGE",
            "The following bill was read the final time, passed on roll call vote:",
            "House Bill 2458: An Act relating to dogs and cats.",
            "AYES 3]: Ash, Barnes, Boone",
            "NAYS 2: Antenori,",
            "-",
            "Stevens",
            "a",
            "NOT VOTING 1: Ableser",
        ]
    ]
    (v,) = J.parse(rows, "house", 2009)
    got = {t["kind"]: (t["count"], len(t["names"])) for t in v["tallies"]}
    assert got == {"yes": (31, 3), "no": (2, 2), "not voting": (1, 1)}
    m = J._TALLY.match("AYES: 30 Barton, Biasiucci")
    assert m is not None and m.group(2) == "30" and m.group(3).startswith("Barton")


def test_an_original_motion_named_after_a_substitute_motion_is_that_members():
    names = lambda n, tag: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    rows = [
        (259, "2014-04-01", None, s)
        for s in [
            "Senator McComish moved the portion of the Committee of the Whole report that House Bill",
            "2705 do pass amended be amended to exclude the Pierce floor amendment.",
            "",
            "Senator Gallardo made a substitute motion to postpone the vote until June 30. The appeal of the chair's",
            "ruling failed. Senator McComish's original motion passed by the following vote:",
            "",
            "AYES 16: " + names(16, "A"),
            "NOES 14: " + names(14, "N"),
        ]
    ]
    (v,) = J.parse(rows, "senate", 2014)
    assert v["measure"] == "HB2705" and J.question(v)[0] == "amendment"


def test_an_amendment_s_mover_is_not_the_floor_amendment_the_motion_leaves_out():
    # 2016 House, HB2695: the failed motion was Clark's #1, not Olson's (the validator, 2026-11-15)
    ctx = ("Motion by Mr. Clark that the motion by Mr. Livingston be amended that the portion of the Committee of the "
           "Whole report that House Bill 2695 be given a do pass amended recommendation be rejected and that House Bill "
           "2695 be given a do pass amended recommendation, excluding the Olson floor amendment and including the "
           "Clark #1 floor amendment to the bill.")  # fmt: skip
    assert J.question({"motion": "committee of the whole", "context": ctx, "measure": "HB2695"}) == ("amendment", "Clark")


def test_a_motion_on_the_calendar_is_procedure_but_not_a_veto_override():
    # 2024 House, HB2677 (the validator, 2026-11-15)
    q = lambda motion, ctx: J.question({"motion": motion, "context": ctx, "measure": "HB2677"})[0]
    assert q("committee of the whole", "Substitute motion that House Bill 2677 be placed on the Active Calendar of "
             "Committee of the Whole immediately FAILED by the following vote:") == "procedure"  # fmt: skip
    assert q("third reading", "Motion by Member Gress that, notwithstanding any other House Rule or committee "
             "assignments, House Bill 2677 be calendared for Third Reading of Bills immediately") == "procedure"  # fmt: skip
    assert q("third reading", "Motion by Speaker Pro Tempore Grantham that, pursuant to Article V, Section 7 of the "
             "Constitution of Arizona, that House Bill 2509 become law notwithstanding the objections") is None  # fmt: skip


def test_an_amendment_vote_is_credited_to_the_floor_amendment_s_author():
    # 2018 Senate, SB1520: Quezada moved Mendez's amendment (decided 2026-11-15)
    ctx = ("Senator Quezada moved the portion of the Committee of the Whole report that Senate Bill 1520 do pass amended "
           "be amended to include the Mendez #2 floor amendment and requested a roll call vote.")  # fmt: skip
    assert J.question({"motion": "committee of the whole", "context": ctx, "measure": "SB1520"}) == ("amendment", "Mendez")
    # no amendment named: the mover
    ctx = "Senator Murphy moved that the portion of the Committee of the Whole report be amended. Failed by the following vote:"
    assert J.question({"motion": "committee of the whole", "context": ctx, "measure": "SB1486"})[1] == "Murphy"


def test_an_original_motion_voted_after_a_substitutes_own_roll_call_keeps_its_bill():
    # 2008 Senate, HB2211 (the validator, 2026-11-15): Cheuvront moved, Gould's substitute failed by roll call,
    # then "Senator Cheuvront's original motion failed"
    ayes = "AYES 10: " + ", ".join(f"A{chr(97 + i)}" for i in range(10))
    noes = "NOES 16: " + ", ".join(f"N{chr(97 + i)}" for i in range(16))
    lines = [
        "Senator Cheuvront moved the portion of the Committee of the Whole report that House Bill 2211 do pass "
        "amended be amended to include the Gould #4, #5, #6 and #7 floor amendments and requested a roll call vote.",
        "",
        "Senator Gould made a substitute motion that the portion of the Committee of the Whole report that House "
        "Bill 2391 do pass amended be amended to include the Gould floor amendment #3. The substitute motion failed by "
        "the following vote:",
        "",
        ayes,
        noes,
        "",
        "Senator Cheuvront's original motion failed by the following vote:",
        "",
        ayes,
        noes,
    ]
    votes = J.parse([(447, "2008-06-25", None, s) for s in lines], "senate", 2008)
    assert [v["measure"] for v in votes] == ["HB2391", "HB2211"]
    assert J.question(votes[1]) == ("amendment", "Gould")


def test_an_amendments_author_from_a_list_of_its_numbers_and_a_motion_by():
    # 2025 House, SB1739 (the validator, 2026-11-15)
    ctx = ("Motion by Member Kolodin that the motion by Member Carbone be amended and ... that Senate Bill 1739 be given a "
           "do pass amended recommendation, including the Kolodin #1, #2 and #3 floor amendments to the bill.")  # fmt: skip
    assert J.question({"motion": "committee of the whole", "context": ctx, "measure": "SB1739"}) == ("amendment", "Kolodin")


def test_a_members_motion_naming_a_bills_subject_is_not_the_measures_passage():
    # 2024 Senate, the original motion voted after a substitute: the late introduction of a bill repealing 13-3603
    ctx = ("Senator Hernandez moved that in light of the Arizona Supreme Court ruling, notwithstanding 14C, I move for "
           "permission to be deemed granted by the Senate Rules Committee to allow for the late introduction of a bill "
           "relating to the repeal of ARS 13-3603. Senator Hernandez's original motion carried by the following vote:")  # fmt: skip
    assert J.question({"motion": "third reading", "context": ctx, "measure": None})[0] == "procedure"


def test_a_conference_committees_member_list_does_not_run_on_through_the_next_order_of_business():
    # 2007 Senate, HB2515 (the validator, 2026-11-15): the vote was a third reading, not a conference report
    lines = [
        "CONFERENCE COMMITTEE APPOINTMENTS",
        "Senate Bill 1582 -- Members Biggs, Kavanagh, Sinema",
        "THIRD READING OF BILLS",
        "The following bill was read on Third Reading by number and title, passed on roll call and signed in open session:",
        "House Bill 2515: An Act amending section 42-5029, ARS; relating to tax incentives.",
        "AYES 18: " + ", ".join(f"A{chr(97 + i)}" for i in range(18)),
        "NOES 8: " + ", ".join(f"N{chr(97 + i)}" for i in range(8)),
    ]
    (v,) = J.parse([(432, "2007-06-19", None, s) for s in lines], "senate", 2007)
    assert (v["measure"], v["motion"]) == ("HB2515", "third reading")


def test_a_bill_passed_on_reconsideration_is_its_passage():
    # 2024 House, SB1047 (the validator, 2026-11-15)
    ctx = "Senate Bill 1047 (On Reconsideration): An Act amending section 13-2910, ARS; relating to animal cruelty."
    assert J.question({"motion": "reconsider", "context": ctx, "measure": "SB1047"}) == ("measure", None)


def test_a_vote_s_motion_is_its_own_sentence_s():
    from azlex_tools.journals import journal_votes as jv

    # 2015 Senate, HB2190: the paragraph's earlier sentence names Third Reading; the vote is the COW's
    text = ("Senator Griffin moved the report of the Committee of the Whole be adopted and the bills be properly assigned. "
            "The motion carried and the bills reported do pass were placed under Third Reading of Bills. "
            "*House Bill 2190 failed to pass Committee of the Whole by the following vote:")  # fmt: skip
    assert jv._motion(text, None) == "committee of the whole"
    assert jv._motion("The following bill was read the third time and passed by the following vote:", None) == "third reading"


def test_an_overview_action_is_not_read_as_the_journal_s_prose():
    from azlex_tools.journals import journal_votes as jv

    v = {"context": "the overview: RET ON CAL", "motion": "committee of the whole", "measure": "HB2001"}
    assert jv.question(v) == (None, None)


def test_appeals_motions_to_amend_and_reconsidered_readings_are_named_as_the_site_does():
    from azlex_tools.journals.journal_votes import _motion

    appeal = "Mr. Lieberman appealed the ruling of the Chair, seconded by Ms. Salman. Failed by the following vote"
    assert _motion(appeal, "THIRD READING OF BILLS") == "miscellaneous motion"
    amend = "Motion by Member De Los Santos that the motion by Member Biasiucci be amended and the portion of the report"
    assert _motion(amend, "COMMITTEE OF THE WHOLE") == "cow motion to amend"
    again = "House Bill 2209 (On Reconsideration): An Act amending sections 23-108.03 and 23-408, ARS"
    assert _motion(again, "THIRD READING OF BILLS") == "third reading"


def test_a_misprinted_second_ayes_is_the_nays():
    # 2019 House, SB1498: the journal prints "AYES 12" where its NAYS heading belongs
    rows: list[tuple[int, str | None, str | None, str]] = [
        (339, "2019-04-16", None, x)
        for x in [
            "THIRD READING OF BILLS",
            "",
            "Senate Bill 1498: An Act amending sections 3-710 and 3-717, ARS; relating to the state egg promotion program.",
            "",
            "AYES 48: " + ", ".join(f"Member{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(47)) + ", Speaker",
            "Bowers",
            "",
            "AYES 12: Andrade, Blanc, Cano, Degrazia, Fernandez, Meza, Peten, Powers Hannley, Salman, Teller, Terán, Tsosie",
            "",
        ]
    ]
    (v,) = J.parse(rows, "house", 2019)
    assert [(t["kind"], t["count"]) for t in v["tallies"]] == [("yes", 48), ("no", 12)]


# Arizona Memory Project journals (1997-2013): one session's journal per item, scanned, its text layer the library's
# OCR. Each case below is a line from one of those pages.


class _Page:
    """A page whose text is given (``lines`` with a ``text`` reader)."""

    def __init__(self, text: str):
        self.text = text

    def get_text(self, *args, **kwargs):
        return self.text


def _scan(pages: list[list[str]], year: int, session=("first", "regular")):
    doc = [_Page("\n".join(p) + "\n") for p in pages]
    return J.lines(doc, year, lambda p: p.get_text(), session)


def test_scan_text_breaks_paragraphs_where_the_space_between_lines_is_wider(tmp_path):
    # 2003 House p. 74: lines 8.4 points apart, paragraphs 16.8
    doc = pymupdf.open()
    page = doc.new_page(width=410, height=655)
    y = 72.0
    for text, gap in [
        ("The following bills were read the third time by number and title, passed on roll call", 8.4),
        ("vote and signed signed in open session by Speaker Pro Tempore Robson:", 16.6),
        ("House Bill 2002: An Act amending section 28-3318, ARS; relating to driver license", 8.7),
        ("regulation.", 16.2),
        ("AYES 53: Allen J, Alvarez, Arnold, Barnes, Biggs, Boone, Bradle)', Bustamante,", 8.7),
    ]:
        page.insert_text((14, y), text, fontsize=7)
        y += gap
    got = J.scan_text(doc[0]).splitlines()
    assert got == [
        "The following bills were read the third time by number and title, passed on roll call",
        "vote and signed signed in open session by Speaker Pro Tempore Robson:",
        "",
        "House Bill 2002: An Act amending section 28-3318, ARS; relating to driver license",
        "regulation.",
        "",
        "AYES 53: Allen J, Alvarez, Arnold, Barnes, Biggs, Boone, Bradle)', Bustamante,",
    ]


def test_a_scans_broken_tally_words_and_counts_in_letters():
    assert J._scan_tally("A YES 54: Allen J, Alvarez, Arnold") == "AYES 54: Allen J, Alvarez, Arnold"  # 2003 House p. 74
    assert J._scan_tally("VA CANT I: District 24") == "VACANT I: District 24"  # _TALLY reads the lone I as 1
    assert J._scan_tally("NAYS IO: Cardamone, Foster, Gonzales") == "NAYS 10: Cardamone, Foster, Gonzales"  # 1997 House
    assert J._scan_tally("NOT VOTING I 0: Aldridge, Clark, Daniels") == "NOT VOTING 10: Aldridge, Clark, Daniels"
    assert J._scan_tally("NAYS 1 : Overton") == "NAYS 1: Overton"
    # a measure's number broken or read in letters (1997 House pp. 142, 307, 441)
    assert J._scan_tally("House Bill 203 7: An Act amending section 11-144, ARS").startswith("House Bill 2037: An Act")
    assert J._scan_tally("Senate Bill II 68: An Act amending sections 15-919").startswith("Senate Bill 1168: An Act")
    assert J._scan_tally("Senate Bill 1 I 84: An Act amending Laws 1993").startswith("Senate Bill 1184: An Act")
    # a number printed plainly is left as printed, its space before a note kept (2019 House)
    assert J._scan_tally("House Bill 2026 (On Reconsideration): An Act") == "House Bill 2026 (On Reconsideration): An Act"
    assert J._scan_tally(". NOT VOTING I: Henderson") == "NOT VOTING I: Henderson"  # 1998 Senate p. 122
    assert J._scan_tally("Failed by the follovving vote:") == "Failed by the following vote:"
    assert J._scan_tally("passed by the foIJowing vote:") == "passed by the following vote:"


def test_a_scans_garbled_page_heads():
    assert J._head_day("l\\1onday,Februaryl0, 1997") == "1997-02-10"  # 1997 House p. 124
    assert J._head_day("Monday,AprilB,2002") == "2002-04-08"  # 2002 House p. 269
    assert J._head_day("Monday,AprillS,2002") == "2002-04-15"
    assert J._head_day("Tuesday, March, 16, 2004") == "2004-03-16"
    assert J._head_day("Thursday, January 20, 200?") == "0000-01-20"  # the year left to the journal's
    assert J._head_day("On May 20, the Governor approved:") is None
    assert J._head_day("February 10, 1997.") is None  # a sentence's end, no weekday
    rows = _scan([["Thursday, January 20, 200?", "", "Ninth Day", "", "AYES 60: x"]], 2005)
    assert rows == [(1, "2005-01-20", ("first", "regular"), "AYES 60: x")]


def test_a_scans_page_heads_with_specks_and_a_paragraph_run_over_the_page():
    # 1997 House pp. 476-477: a title runs over a page whose number the OCR read "468."; 2001 Senate p. 284, 1999
    # Senate's first special session p. 17
    rows = _scan(
        [
            [
                "Wednesday, March 14, 2001",
                "",
                "Senate Bill 1392: An Act amending sections 8-514.02, 8-526 and 8-806, ARS; relating to child",
                "welfare and placement.",
                "",
                "AYES 2: Gerard, Hellon",
                "",
                "-----------------------------------",  # 1999 Senate p. 377
            ],
            [
                "------______ ,_, __",  # 1998 Senate p. 276
                "",
                "274",
                "JOURNAL OF THE SENATE .",
                "Wednesday, March 14, 2001",
                "Eighth.Day",
                "",
                "NOES 27: " + ", ".join(SENATORS[:27]),
                "",
                "· ··",
                "",
                "NOT VOTING 1: Verkamp",
            ],
        ],
        2001,
    )
    assert [r[3] for r in rows if r[0] == 2][:1] == ["NOES 27: " + ", ".join(SENATORS[:27])]
    (v,) = J.parse(rows, "senate", 2001)
    assert v["measure"] == "SB1392"
    assert [(t["kind"], t["count"]) for t in v["tallies"]] == [("yes", 2), ("no", 27), ("not voting", 1)]
    assert not v["checks"]
    rows = _scan(
        [
            ["Thursday, April 17, 1997", "", "House Bill 2494: An Act amending sections 49-290 and 49-290.01,"],
            ["468.", "Thursday, April 17, 1997", "", "Ninety-fifth Day", "", "ARS; relating to water quality control.", ""],
        ],
        1997,
    )
    assert [r[3] for r in rows] == [
        "House Bill 2494: An Act amending sections 49-290 and 49-290.01,",
        "ARS; relating to water quality control.",
        "",
    ]


def test_the_houses_note_on_majorities_is_not_the_motion():
    # 1997 House p. 129: "Third Reading and Final Passage" in the note is not a final reading
    rows = [
        "Motion by Mr. Smith that the motion by Ms. Daniels be amended and the portion of the",
        "Committee of the Whole report that House Bill 2016 be given a do pass amended",
        "recommendation be rejected and that House Bill 2016 be given a do pass as amended",
        "recommendation to exclude the Newman floor amendment to the bill. Members Smith",
        "and Carruthers called for a roll call vote. (A majority of the elected Members--31--is",
        "required on roll call votes on Third Reading and Final Passage of Bills. Only a majority",
        "vote--a quorum being present--is required for passage of other motions.)",
        "",
        "Passed by the following vote:",
        "",
        "AYES 28: " + ", ".join(f"M{i}" for i in range(28)),
        "",
        "NAYS 25: " + ", ".join(f"N{i}" for i in range(25)),
        "",
        "NOT VOTING 7: " + ", ".join(f"P{i}" for i in range(7)),
    ]
    (v,) = J.parse([(129, "1997-02-10", None, s) for s in rows], "house", 1997)
    # (not "cow motion to amend": "Mr." and "Ms." end that pattern's sentence, left as the validator has checked it)
    assert (v["measure"], v["motion"], v["outcome"]) == ("HB2016", "committee of the whole", "passed")


def test_the_committee_of_the_wholes_report_read_as_a_list():
    # 1997 House p. 222: the roll call is on the list's last item (bill status: HB2094's Committee of the Whole)
    rows = [
        "HB 2274, do pass amended",
        "HB 2033, do pass amended",
        "HB 2061, be retained on the Calendar",
        "HB 2094, do pass amended",
        "Failed by standing vote, 18 ayes, 20 nays; passed by the following roll call vote:",
        "(In accordance with Rule 12 -- when a motion to recommend is defeated -- only a majority of those",
        "present required for passage in Committee of the Whole)",
        "",
        "AYES 29: " + ", ".join(f"M{i}" for i in range(29)),
        "",
        "NAYS 25: " + ", ".join(f"N{i}" for i in range(25)),
        "",
        "NOT VOTING 6: " + ", ".join(f"P{i}" for i in range(6)),
    ]
    rows = ["COMMITTEE OF THE WHOLE", "", *rows]
    (v,) = J.parse([(222, "1997-03-04", None, s) for s in rows], "house", 1997)
    assert (v["measure"], v["motion"]) == ("HB2094", "committee of the whole")


def test_a_measure_named_in_a_motion_with_its_number_broken():
    # 1997 House p. 260 ("House Bill 253 7"), p. 274 ("House bill 2555")
    for printed, want in [("House Bill 253 7", "HB2537"), ("House bill 2555", "HB2555"), ("Senate Bill I 087", "SB1087")]:
        rows = [
            f"Motion by Mrs. Knaperek that the motion by Ms. Daniels be amended and the portion of the Committee of the Whole report that {printed} be given a do pass amended recommendation be rejected.",
            "",
            "Failed by the following vote:",
            "",
            "AYES 29: " + ", ".join(f"M{i}" for i in range(29)),
            "NAYS 31: " + ", ".join(f"N{i}" for i in range(31)),
        ]
        (v,) = J.parse([(260, "1997-03-10", None, s) for s in rows], "house", 1997)
        assert v["measure"] == want


def test_a_suffix_set_off_by_a_comma_and_a_vacant_seats_district():
    # 2003 House p. 129 ("Jackson, Jr"), p. 74 ("VACANT 1: District 24")
    assert J.names("Gallardo, Jackson, Jr, Landrum Taylor") == ["Gallardo", "Jackson Jr", "Landrum Taylor"]
    v = {
        "chamber": "house",
        "tallies": [
            {"kind": "yes", "count": 53, "names": [f"M{i}" for i in range(53)]},
            {"kind": "not voting", "count": 6, "names": [f"N{i}" for i in range(6)]},
            {"kind": "vacant", "count": 1, "names": ["District 24"]},
        ],
    }
    assert J.check(v) == []


def test_names_mended_against_the_journals_other_tallies():
    # 2010 House p. 229: "Seel Stevens" for Seel, Stevens; 2003 House p. 320: "Ca, ero Bedford" for Cajero Bedford
    full = ["Seel", "Stevens", "Cajero Bedford", "Ash", "Barto"]
    vote = lambda names: {"chamber": "house", "tallies": [{"kind": "yes", "count": 5, "names": names}], "notes": [], "checks": []}
    votes = [vote(list(full)) for _ in range(3)]
    votes += [
        vote(["Seel Stevens", "Cajero Bedford", "Ash", "Barto"]),
        vote(["Seel", "Stevens", "Ca", "ero Bedford", "Ash", "Barto"]),
    ]
    assert J.mend_names(votes) == 2
    assert votes[-2]["tallies"][0]["names"] == full and votes[-1]["tallies"][0]["names"] == full
    assert votes[-2]["notes"] == ["names mended against the journal's other tallies: Seel Stevens as Seel, Stevens"]
    assert votes[-1]["notes"] == ["names mended against the journal's other tallies: Ca, ero Bedford as Cajero Bedford"]
    # a name the journal prints nowhere else is left as printed
    odd = vote(["Seel Stevens", "Cajero Bedford", "Ash", "Barto"])
    odd["tallies"][0]["names"][0] = "Smith Jones"
    assert J.mend_names(votes[:3] + [odd]) == 0


def test_manifest_journals_and_merge(tmp_path):
    manifest = tmp_path / "m.tsv"
    manifest.write_text(
        "priority\tyear\tkind\ttitle\tnode_id\turl\tnote\n"
        "1\t2003\thouse journal\t2003, HJ Forty-Sixth Leg, 1st RS\t38792\thttps://azmemory.azlibrary.gov/nodes/view/38792\t\n"
        "1\t2010\tsenate journal\t2010, SJ Forty-Ninth Leg, 7th SS\t252192\thttps://azmemory.azlibrary.gov/nodes/view/252192\t\n"
        "1\t2003\tgovernor's message\t2003 SOTS\t1\tx\t\n"
    )
    got = J.manifest_journals(manifest, tmp_path, range(1997, 2014))
    assert [(j["chamber"], j["year"], j["session"], j["item"]) for j in got] == [
        ("house", 2003, ("first", "regular"), "38792"),
        ("senate", 2010, ("seventh", "special"), "252192"),
    ]
    vote = lambda chamber: {
        "chamber": chamber,
        "date": "2007-02-01",
        "page": 10,
        "measure": "HB2001",
        "motion": "third reading",
        "outcome": "passed",
        "title": None,
        "context": None,
        "order": None,
        "emergency": False,
        "outcome_basis": "count",
        "notes": [],
        "tallies": [{"kind": "yes", "count": 60 if chamber == "house" else 30, "names": []}],
        "checks": [],
        "url": "https://azmemory.azlibrary.gov/nodes/view/38802" if chamber == "house" else None,
    }
    src = lambda chamber: {"chamber": chamber, "year": 2007, "item": "38802", "url": "u", "sha256": "h", "sworn_in": []}
    slug = "48th-legislature-1st-regular-session"
    path = tmp_path / "floor-votes.md"
    path.write_text(J.render(slug, 2007, [vote("senate")], [{"chamber": "senate", "year": 2007, "url": "s", "sha256": "x"}]))
    # the Senate the file holds from its journal is kept; the House is added
    text, done = J.merge(path, slug, 2007, [vote("senate"), vote("house")], [src("senate"), src("house")])
    assert done == {"senate": "kept the file's 1, the journal's 1 left out", "house": "the journal's 1 added"}
    path.write_text(text)
    fm, votes = J.load_session(path)
    assert fm["source"] == "the Senate journal (2007); the House journal (2007), Arizona Memory Project item 38802"
    assert [v["chamber"] for v in votes] == ["senate", "house"]
    assert votes[1]["url"] == "https://azmemory.azlibrary.gov/nodes/view/38802"
    # nothing to add: nothing written
    assert J.merge(path, slug, 2007, [vote("house")], [src("house")])[0] is None


def test_a_misread_page_head_between_a_votes_tallies():
    # 2007 House pp. 357-358: "One Hundredth Pay" for the head's "One Hundredth Day", the NAYS over the page
    rows = _scan(
        [
            [
                "Monday, April 16, 2007",
                "",
                "Senate Bill 1184: An Act amending section 36-2934.01, ARS; relating to the",
                "Arizona health care cost containment system.",
                "",
                "AYES 54: " + ", ".join(f"M{i}" for i in range(54)),
            ],
            [
                "346",
                "Tuesday. April 17, 2007",
                "",
                "One Hundredth Pay",
                "",
                "NAYS 4: Biggs, Burges, Farnsworth, Kavanagh",
                "",
                "NOT VOTING 2: Campbell CI, Grae",
            ],
        ],
        2007,
    )
    (v,) = J.parse(rows, "house", 2007)
    assert v["measure"] == "SB1184"
    assert [(t["kind"], t["count"]) for t in v["tallies"]] == [("yes", 54), ("no", 4), ("not voting", 2)]
    assert not v["checks"]


# --- 1977-1986: the Arizona Memory journals as Tesseract read them (the OCR cache) ---------------------------------

HOUSE_1978 = [
    "Abril, Akers, Bahill, Barr, Bradford, Cajero, Carlson, Carrillo,",
    "Cooper, Corpstein, Dunn, C. (13), Dunn, P. (18), Elliott, English, Everett,",
    "Flynn, Goudinoff, Guerrero, Harelson, Hartdegen, Hawke, Hays, Holman,",
    "Humphreys, Jeffers, Jones, Jordan, Kay, Kenney, Kromko, Kunasek,",
    "Lewis, Marin, McCarthy, McLoughlin, Moore, Pacheco, Peaches, Phillips,",
    "Ratliff, Rigel, Rockwell, Rosenbaum, Skelly, Sossaman, Steiner, Stewart,",
    "VillaVerde, Vukcevich, West, Wettaw, Wilcox, Woodward, Wright, Speaker",
]


def test_the_1978_house_capitals_heading_the_vote_sentence_and_the_count_after_the_names():
    # 1978 House journal (Arizona Memory 38699) p. 111
    rows: list = [
        (111, "1978-01-19", ("second", "regular"), s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "HOUSE BILL 2076, An Act relating to transportation; requiring that",
            "certain disability tests be satisfied for persons to be issued number plates",
            "bearing the intemational wheelchair symbol and amending section",
            "28-308.01, Arizona Revised Statutes.",
            "",
            "On roll call HOUSE BILL 2076 passed the House by the following vote:",
            "",
            "AYES: " + HOUSE_1978[0],
            *HOUSE_1978[1:],
            "Kelley-55.",
            "",
            "NOT VOTING: Goodwin, Hamilton, Hanley, McConnell, Thompson-5.",
            "",
            "House Bill 2076 was signed in open session by Speaker Kelley.",
        ]
    ]
    (v,) = J.parse(rows, "house", 1978)
    assert v["measure"] == "HB2076" and v["motion"] == "third reading" and v["outcome"] == "passed"
    yes, nv = v["tallies"]
    assert (yes["count"], len(yes["names"]), yes["names"][-1]) == (55, 55, "Speaker Kelley")
    assert "Dunn C. (13)" in yes["names"] and (nv["count"], nv["names"][-1]) == (5, "Thompson")
    assert v["checks"] == []
    assert J.total("Wright, Speaker Kelley--5 5.") == 55
    assert J._scan_tally("SENATE BILL.1105: An Act relating to public health").startswith("Senate Bill 1105: An Act")


def test_a_page_head_with_its_number_and_a_district_on_the_next_line(tmp_path):
    # 1981 Senate journal (45525) pp. 127-128: "A. Gutierrez" / "(23), ..." and the NOES over the page under the
    # head "124 Thursday, February 5, 1981"
    pages = [
        [
            "Thursday, February 5, 1981",
            "Twenty-fifth Day",
            "",
            "123",
            "",
            "Senate Bill 1042: An Act relating to transportation; prescribing definition",
            "and classification for certain traffic offenses.",
            "",
            "AYES 22: Gabaldon, Getzwiller, J. Gutierrez (11), Hardt, Hill,",
            "Kay, Kimball, Kolbe, Lindeman, Lunn, Mack, Mawhinney, Pena,",
            "Pritzlaff, Rottas, Runyan, Steiner, Swink, Taylor, Turley, Usdane,",
            "President Corbet",
            "",
            "NOES 6: Alston, Gonzales, A. Gutierrez",
            "(23), Hubbard, Tenney, Weeks",
        ],
        [
            "124 Thursday, February 5, 1981",
            "",
            "Twenty-fifth Day",
            "",
            "NOT VOTING 2: Osborn, Sawyer",
            "Senate Bill 1042 was signed in open session and transmitted to the House.",
        ],
    ]
    folder = tmp_path / "ocr"
    folder.mkdir()
    for i, text in enumerate(pages, 1):
        (folder / f"p{i:04d}.txt").write_text("\n".join(text) + "\n\n", encoding="utf-8")
    pdf = _pdf(tmp_path, [["x"], ["x"]], "45525.pdf")
    (v,) = J.from_scan(pdf, "senate", 1981, ("first", "regular"), ocr_dir=folder)
    assert v["measure"] == "SB1042" and v["date"] == "1981-02-05" and v["checks"] == []
    assert [(t["kind"], t["count"]) for t in v["tallies"]] == [("yes", 22), ("no", 6), ("not voting", 2)]
    assert "A. Gutierrez (23)" in v["tallies"][1]["names"]


def test_tesseracts_slips_in_a_head_a_tally_and_a_title():
    # 1986 House journal (38733): "Thowsday, Jamary 30, 1986 77" (p. 89), "WAYS 23 Cooper, Franks" for "NAYS 2:"
    # (p. 155), a title broken by a blank line (p. 436), "Sepate Bill 1307" (p. 640); not "WAYS AND MEANS"
    assert J._misread_head("Thowsday, Jamary 30, 1986 77") == "1986-01-30"
    assert J._scan_tally("WAYS 23 Cooper, Franks") == "NAYS 23 Cooper, Franks"
    assert J._scan_tally("WAYS AND MEANS") == "WAYS AND MEANS"
    assert J._scan_tally("Sepate Bill 1307: An Act making an appropriation").startswith("Senate Bill 1307:")
    rows: list = [
        (436, "1986-04-02", ("second", "regular"), s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "House Bill 2008: An Act relating to state lands; providing for",
            "exchange of state lands, and amending section 37-604, ARS,",
            "",
            "ARS.",
            "",
            "AYES 52: " + ", ".join(f"M{i}" for i in range(51)) + ", Speaker Sossaman",
            "",
            "WAYS 23 Cooper, Franks",
            "",
            "NOT VOTING 6: Barr, Hermon, Higuera, Johnson, Pacheco, Resnick",
        ]
    ]
    (v,) = J.parse(rows, "house", 1986)
    assert v["measure"] == "HB2008" and [(t["kind"], t["count"]) for t in v["tallies"]] == [
        ("yes", 52),
        ("no", 2),
        ("not voting", 6),
    ]
    assert v["checks"] == []


def test_a_manifest_title_over_two_years_or_two_sessions():
    two_years = J._TITLE_ITEM.match("1979-1980, HJ Thirty-Fourth Leg, 2nd SS")
    two_sessions = J._TITLE_ITEM.match("1981, HJ Thirty-Fifth Leg, 5th and 6th SS")
    assert two_years and two_years.group(1, 2, 3, 4) == ("1979", "H", "2", "SS")
    assert two_sessions and two_sessions.group(3) == "5"


def test_the_1991_house_s_longer_tally_words():
    """1991 House p. 176: a member excused under a rule, and the seats the year's resignations left, counted."""
    assert J._tally_words("EXCUSED FROM VOTING PURSUANT TO RULE 14D 1: Baird") == "EXCUSED 1: Baird"
    assert J._tally_words("VACANCIES IN DISTRICTS 6, 25 AND 26: 3") == "VACANT 3: Districts 6, 25 And 26"
    assert J._tally_words("NOT VOTING 4: Jackson, Kromko") == "NOT VOTING 4: Jackson, Kromko"


# --- 1957-1976 ----------------------------------------------------------------------------------------------------


def test_the_1968_senates_prose_and_its_tallies_in_small_letters():
    # 1968 Senate journal (Arizona Memory 45480) p. 113: the measure and the counts in the sentence, the names after
    rows: list = [
        (113, "1968-02-02", ("second", "regular"), s)
        for s in [
            "Senate Bill No. 34, by a Majority of the Committee on Judiciary,",
            "entitled: “An Act relating to limitations of actions,” was read in full on",
            "third reading and passed on roll call which resulted: Ayes 28, Noes 1,",
            "Not voting 1, as follows:",
            "",
            "Ayes: Blansett, Burgess, Campbell, Cardella, Castillo, Conlan,",
            "Crowley, Garfield, Gibbings, Giss, Goetze, Goldberg, Gregovich,",
            "Halacy, Holsclaw, Jacquin, Johnson, Kitchel, Knoles, Lewis, Ong,",
            "Porter, Spikes, Stump, Tenney, Thode, Wilcox, President Humphrey.",
            "",
            "Noes: Huso.",
            "Not voting: Kret.",
        ]
    ]
    (v,) = J.parse(rows, "senate", 1968)
    assert v["measure"] == "SB34" and v["motion"] == "third reading" and v["checks"] == []
    assert [(t["kind"], t["count"], len(t["names"])) for t in v["tallies"]] == [
        ("yes", 28, 28),
        ("no", 1, 1),
        ("not voting", 1, 1),
    ]
    # 1969 Senate (45461): "Ayes 30, as follows: Burgess, ..."; "Campbell and Kret" are two
    assert J._scan_tally("Ayes, 30, as follows: Burgess, Campbell") == "AYES 30: Burgess, Campbell"
    assert J.names("Campbell and Kret") == ["Campbell", "Kret"]


def test_the_1960s_house_counts_after_a_dash_and_a_county_on_the_next_line():
    # 1966 House (38734) p. 89: "Brown" / "(Apache), Buehl"; 1962 House (38719): "—717" for "—77" (Tesseract)
    ayes = ", ".join(f"Member{i}" for i in range(74))
    rows: list = [
        (89, "1966-01-20", ("second", "regular"), s)
        for s in [
            "HOUSE BILL NO. 12, relating to education.",
            "",
            "On roll call HOUSE BILL NO. 12 passed the House by the following vote:",
            "",
            "AYES: Adams, Alexander, Brown",
            "(Apache), " + ayes + ", Speaker",
            "Haugh—718.",
            "",
            "NOT VOTING: Jones, Smith—3.",
        ]
    ]
    (v,) = J.parse(rows, "house", 1966)
    assert v["measure"] == "HB12" and v["tallies"][0]["names"][2] == "Brown (Apache)"
    assert v["tallies"][0]["count"] == 78 and v["tallies"][1]["count"] == 2
    assert v["notes"] == ["not voting count read 3, 2 named"]  # the names fill the 80 seats: their counts stand
    assert v["checks"] == [] and J.seats("house", 1966) == 80 and J.seats("house", 1967) == 60
    assert J.seats("senate", 1946) is None and J.seats("senate", 1950) == 19  # 1947-1954 from the roll calls


def test_before_1947_the_seats_are_unknown_and_the_outcome_is_ayes_over_noes():
    rows: list = [
        (5, "1945-02-01", ("first", "regular"), s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "House Bill 10: An Act relating to roads.",
            "",
            "AYES 12: " + ", ".join(f"Member{i}" for i in range(12)),
            "",
            "NOES 3: Abbott, Baker, Cole",
        ]
    ]
    (v,) = J.parse(rows, "house", 1945)
    assert v["outcome"] == "passed" and "seats unknown" in v["notes"] and v["checks"] == []


def test_a_vote_s_title_loses_the_journal_s_sentence_after_it():
    """1949 House, HB108: the title ran on into "was read the third time in full, and passed the House by the
    following vote:"; azlex-web saw it as the bill's subject."""
    from azlex_tools.index import vote_title

    assert (
        vote_title(
            "An Act, relating to education, and declaring an emergency, was read the third time in full, and passed "
            "the House by the following vote:"
        )
        == "An Act, relating to education, and declaring an emergency"
    )
    assert (
        vote_title("An Act relating to water; amending section 45-101.") == "An Act relating to water; amending section 45-101."
    )
    assert vote_title(None) is None


def test_not_voting_as_tesseract_misreads_it():
    """1962 Senate p. 256, SB 71's third reading: "Note voting: Richards." is the not-voting tally, not a name in the
    noes; a correct "NOT VOTING 3;" (1986 House) and "Not voting 2, as follows:" (1967-1970 Senate) stay as read."""
    assert J._scan_tally("Note voting: Richards.") == "NOT VOTING: Richards."
    assert J._scan_tally("Not Voting: Blansett and Richards.") == "NOT VOTING: Blansett and Richards."
    assert J._scan_tally("NOt VOLING: Kret.") == "NOT VOTING: Kret."
    assert J._scan_tally("NOT VOTING 3; Hermon, Kelley, Mills") == "NOT VOTING 3; Hermon, Kelley, Mills"
    assert J._scan_tally("Note voting is not a tally") == "Note voting is not a tally"
    rows = [(1, None, None, "Simms, Steiger, Thompson Note voting: Richards.")]
    assert [r[3] for r in J.split_tally_words(rows)] == ["Simms, Steiger, Thompson", "Note voting: Richards."]
    rows: list = [
        (256, "1962-02-27", ("second", "regular"), s)
        for s in [
            "Senate Bill No. 71, by Majority of Committee on Judiciary, was read the third time and passed on roll",
            "call which resulted: Ayes 21, Noes 6, Not voting 1, as follows:",
            "",
            "Ayes: " + ", ".join(f"Member{i}" for i in range(21)) + ".",
            "Noes: Anderson, Mecham, Mickelson, Simms, Steiger, Thompson.",
            "Note voting: Richards.",
        ]
    ]
    (v,) = J.parse(rows, "senate", 1962)
    assert {b["kind"]: (b["count"], len(b["names"])) for b in v["tallies"]} == {
        "yes": (21, 21),
        "no": (6, 6),
        "not voting": (1, 1),
    }


def test_the_1971_1979_journals_measures_districts_and_initials():
    """1971 Senate: "Senate Bill 9, An Act ..." names its bill; 1979 Senate: a district's line run on ("A. Gutierrez" /
    "(Dist. 23), J. Gutierrez (Dist. 11), ...") and one with no comma after it; 1977 House: "Dunn, C:: (13)"."""
    m = J._MEASURE_IN_TEXT.search("Senate Bill 9, An Act relating to state government")
    assert m and m.group(5) == "9"
    m = J._MEASURE_IN_TEXT.search("Senate Concurrent Resolution 2, A Concurrent Resolution requesting Congress")
    assert m and (m.group(2), m.group(5)) == ("Concurrent Resolution", "2")
    assert J.names("Alston, A. Gutierrez (Dist. 23) J. Gutierrez (Dist. 11), Hardt") == [
        "Alston", "A. Gutierrez (Dist. 23)", "J. Gutierrez (Dist. 11)", "Hardt",
    ]  # fmt: skip
    assert J.names("Corpstein, Dunn, C:: (13), Dunn P. (18), Elliott") == ["Corpstein", "Dunn C. (13)", "Dunn P. (18)", "Elliott"]
    rows: list = [
        (131, "1979-02-01", ("first", "regular"), s)
        for s in [
            "Senate Bill 1038 was read the third time and passed on the following roll call:",
            "",
            "AYES 24: Alston, Camping, Farr, Gabaldon, A. Gutierrez",
            "(Dist. 23), J. Gutierrez (Dist. 11), Hardt, Hill, Hubbard, Kolbe,",
            "Lindeman, Mack, Mawhinney, McMullin, Osborn, Pritzlaff, Rottas, Runyan,",
            "Sawyer, Stump, Taylor, Tenney, Usdane, President Corbet",
            "",
            "NOES 4: Gonzales, Kimball, Pena, Turley",
            "",
            "NOT VOTING 2: Getzwiller, Swink",
        ]
    ]
    (v,) = J.parse(rows, "senate", 1979)
    assert {b["kind"]: (b["count"], len(b["names"])) for b in v["tallies"]} == {
        "yes": (24, 24), "no": (4, 4), "not voting": (2, 2),
    }  # fmt: skip
    assert v["checks"] == []


def _vote(day, counts, chamber="house", year=1952, checks=None):
    tallies = [{"kind": k, "count": n, "names": [f"{k}{i}" for i in range(n)]} for k, n in counts.items()]
    v = {"chamber": chamber, "year": year, "date": day, "tallies": tallies, "notes": []}
    v["checks"] = J.check(v) if checks is None else checks
    return v


def test_a_vacancy_inferred_from_the_totals():
    """1952 House (72 seats): from March 20 on (the day the Speaker announced Mr. Riley's death) the roll calls fill 71."""
    votes = [_vote("1952-03-1" + str(d % 10), {"yes": 70, "no": 2}) for d in range(5)]
    votes += [_vote(f"1952-03-{20 + d}", {"yes": 69, "no": 2}) for d in range(12)]
    assert J.infer_vacancy(votes) == "1952-03-20"
    assert all(v["checks"] == [] for v in votes)
    assert votes[-1]["notes"] == ["one seat vacant from 1952-03-20, inferred from the totals"]
    # a few short ones are no vacancy
    few = [_vote(f"1952-03-{10 + d}", {"yes": 70, "no": 2}) for d in range(12)] + [_vote("1952-03-25", {"yes": 69, "no": 2})]
    assert J.infer_vacancy(few) is None and few[-1]["checks"] == ["counts add up to 71, not 72"]


def test_vacant_seats_named_by_their_districts():
    """1991 House: "VACANT 3: Districts 6, 25 And 26" is three seats, not the two pieces its comma leaves."""
    v = {"chamber": "house", "year": 1991, "tallies": [{"kind": "yes", "count": 57, "names": ["m"] * 57},
                                                       {"kind": "vacant", "count": 3, "names": ["Districts 6", "25 And 26"]}]}  # fmt: skip
    assert J.check(v) == []
    v["tallies"][1]["count"] = 2
    assert J.check(v)[0] == "vacant: 2 printed, 3 named"


def test_a_spaced_colon_and_a_small_journal_s_names():
    """1995 2nd SS House: "Jordan, King :" / "Knaperek, ..."; 1995 3rd SS House (one roll call): "Grace Groscost" split
    against the names its legislature's other House journals print."""
    assert J.names("Jordan, King : Knaperek, Lynch") == ["Jordan", "King", "Knaperek", "Lynch"]
    v = {"chamber": "house", "year": 1995, "notes": [], "checks": ["yes: 3 printed, 2 named"],
         "tallies": [{"kind": "yes", "count": 3, "names": ["Gerard", "Grace Groscost"]}]}  # fmt: skip
    import collections

    assert J.mend_names([v]) == 0  # its own one tally knows no member
    assert J.mend_names([v], collections.Counter({"Grace": 5, "Groscost": 5, "Gerard": 5})) == 1
    assert v["tallies"][0]["names"] == ["Gerard", "Grace", "Groscost"]


def test_a_deceased_member_s_tally():
    rows: list = [(658, None, None, "Deceased: Riley—1.")]
    assert J.tidy_1947(rows)[0][3] == "VACANT: Riley—1."


def test_a_vacancy_for_a_stretch_of_days():
    """1967 Senate (30 seats): Senator Carpenter "deceased on February 7, 1967", his successor seated after; the days
    between fill 29. One day of votes one short is a member absent, not a seat."""
    votes = [_vote("1967-02-0" + str(d), {"yes": 28, "no": 2}, "senate", 1967) for d in range(1, 7)]
    votes += [_vote(f"1967-02-{d:02d}", {"yes": 27, "no": 2}, "senate", 1967) for d in (9, 9, 10, 10, 13, 13, 13, 13)]
    votes += [_vote("1967-02-2" + str(d), {"yes": 28, "no": 2}, "senate", 1967) for d in range(0, 6)]
    assert J.infer_vacancy(votes) is None
    assert J.infer_vacancy_window(votes) == ("1967-02-09", "1967-02-13")
    assert votes[6]["notes"] == ["one seat vacant from 1967-02-09 to 1967-02-13, inferred from the totals"]
    one_day = [_vote("1967-02-0" + str(d), {"yes": 28, "no": 2}, "senate", 1967) for d in range(1, 7)]
    one_day += [_vote("1967-02-09", {"yes": 27, "no": 2}, "senate", 1967) for _ in range(9)]
    one_day += [_vote("1967-02-2" + str(d), {"yes": 28, "no": 2}, "senate", 1967) for d in range(0, 6)]
    assert J.infer_vacancy_window(one_day) is None


def test_a_heading_misread_and_the_bill_the_journal_names_after_the_vote():
    """1961 Senate p. 295: "Senate Bill No. 167" read "1687" in the heading; the closing line, "The President announced
    the signing in open session of Senate Bill No. 167", names the bill the session has. A closing line misread instead
    (1963 Senate p. 377: "Senate Bill No. 59" for 99, both bills the session's) leaves the heading, noted."""
    assert (
        J.named_after(["The President announced the signing in open session of Senate", "Bill No. 167 and directed"]) == "SB167"
    )
    assert J.named_after(["Senate Bill 1300 was signed in open session and transmitted to the House."]) == "SB1300"
    assert J.named_after(["The motion carried."]) is None
    tallies = [{"kind": "yes", "count": 27, "names": []}, {"kind": "not voting", "count": 1, "names": []}]
    v = {"measure": "SB1687", "tallies": tallies, "notes": [], "_named_after": "SB167"}
    assert J.heading_check([v], {"SB167", "SB166"}) == 1
    assert (v["measure"], v["notes"]) == ("SB167", ["measure read SB1687 in the heading; the journal names SB167 after the vote"])
    v = {"measure": "SB99", "tallies": tallies, "notes": [], "_named_after": "SB59"}
    assert J.heading_check([v], {"SB99", "SB59"}) == 0
    assert (v["measure"], v["notes"]) == ("SB99", ["the heading reads SB99; the journal names SB59 after the vote"])
    v = {"measure": "SB99", "tallies": tallies, "notes": [], "_named_after": "SB59"}
    assert (
        J.heading_check([v], {"SB99", "SB59"}, {"SB59": {(27, 0, 1)}, "SB99": {(20, 5, 3)}}) == 1
    )  # the histories' tally fits the later
    v = {"measure": "HB82", "tallies": tallies, "notes": [], "_named_after": "SB135"}
    assert J.heading_check([v], {"SB135"}) == 0 and not v["notes"]  # another kind of measure: another item's line


def test_a_heading_moves_only_to_a_number_one_misread_away():
    """ "1687" for 167 and "118" for 113 are misreadings; SB1013 and SB1036 (1977 House p. 843) are two bills, the line
    after the vote another item's."""
    assert J._one_digit_apart("1687", "167") and J._one_digit_apart("118", "113") and J._one_digit_apart("3890", "390")
    assert not J._one_digit_apart("1013", "1036") and not J._one_digit_apart("2308", "2481")
    tallies = [{"kind": "yes", "count": 46, "names": []}, {"kind": "no", "count": 3, "names": []}]
    v = {"measure": "SB1013", "tallies": tallies, "notes": [], "_named_after": "SB1036"}
    assert J.heading_check([v], {"SB1036"}) == 0 and v["measure"] == "SB1013" and not v["notes"]


def test_a_heading_moves_further_where_the_vote_s_own_sentence_names_the_later_bill():
    """1962 Senate p. 192: SB 61's signing line ran into SB 80's sentence, the vote read as SB 61's."""
    tallies = [{"kind": "yes", "count": 28, "names": []}]
    ctx = "The President announced the signing in open session of Senate Bill No. 61 and directed the Secretary to transmit the bill to the House, Senate Bill No. 80, by Senators Corbett and Wine, entitled: ..."
    v = {"measure": "SB61", "tallies": tallies, "notes": [], "_named_after": "SB80", "context": ctx}
    assert J.heading_check([v], {"SB61", "SB80"}) == 1 and v["measure"] == "SB80"


def test_a_vote_with_no_measure_takes_the_bill_signed_after_it():
    # 1978 House (Arizona Memory 38699) p. 111: a third reading whose heading was not read, then "House Bill 2076 was
    # signed in open session by Speaker Kelley."; filled where the session has the bill, and not for a vote that is no
    # passage, nor for a bill the session does not have
    def vote(motion="third reading"):
        return {
            "measure": None,
            "motion": motion,
            "context": None,
            "tallies": [{"kind": "yes", "count": 55, "names": []}, {"kind": "not voting", "count": 5, "names": []}],
            "notes": [],
            "_named_after": "HB2076",
        }

    filled, procedural, unknown = vote(), vote("committee of the whole"), vote()
    assert J.heading_check([filled, procedural], {"HB2076"}) == 1
    assert filled["measure"] == "HB2076" and filled["notes"] == [
        "no measure read before the vote; the journal names HB2076 after it"
    ]
    assert procedural["measure"] is None
    assert J.heading_check([unknown], set()) == 0 and unknown["measure"] is None
    # the histories' tally for the bill, on a divided count, is enough without the bill among the known
    divided = vote()
    assert J.heading_check([divided], set(), {"HB2076": {(55, 0, 5)}}) == 1


def _names(prefix: str, n: int) -> str:
    return ", ".join(f"{prefix}{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(n))


def test_a_motion_declining_an_override_is_a_majority_motion():
    # 2006 House p. 119 (Arizona Memory item 38798): Mr. Tully's motion speaks of an override only to decline one; it
    # carried 37-18, a majority, not a failed override (validator round 92)
    rows = [
        (119, "2006-02-02", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "Motion by Mr. Tully:",
            "",
            "Whereas, the House declines to entertain an attempt to override the Governor's",
            "purported line-item veto of House Bill 2661, because it believes that this veto is wholly",
            "outside the Governor's constitutional line-item veto power.",
            "",
            "Therefore, as the Court suggested in its conclusion in Bennett v. Napolitano, 1 move",
            "that the House of Representatives, Forty-seventh Legislature join with the Senate to",
            "bring a legal challenge to the Governor's line-item veto of House Bill 2661 and to",
            "accomplish this the House authorizes the Speaker to represent the interests of the",
            "House of Representatives. Carried by the following roll call vote:",
            "",
            "Passed by the following roll call vote:",
            "",
            "AYES 37: " + _names("A", 37),
            "",
            "NAYS 18: " + _names("N", 18),
            "",
            "NOT VOTING 4: " + _names("V", 4),
            "",
            "VACANT 1: District 7",
        ]
    ]
    (v,) = J.parse(rows, "house", 2006)
    assert v["motion"] == "miscellaneous motion"
    assert (v["outcome"], v["outcome_basis"]) == ("passed", "journal")
    assert v["measure"] == "HB2661"


def test_a_legal_challenge_moved_before_the_vote_is_a_majority_motion():
    # 2006 Senate p. 108 (item 45516): Senator Bee's motion, its roll call two paragraphs on; not the third reading
    rows = [
        (108, "2006-02-02", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "MOTION TO AUTHORIZE LEGAL CHALLENGE OF GOVERNOR'S",
            "LINE ITEM VETO OF HOUSE BILL 2661",
            "",
            "Senator Bee made the following motion:",
            "",
            "Whereas, the Senate declines to entertain an attempt to override the Governor's purported",
            "line-item veto of House Bill 2661, because it believes that this veto is wholly outside of the",
            "Governor's constitutional line-item veto power.",
            "",
            "Therefore, as the Court suggested in its conclusion in Bennett v. Napolitano, I move that the",
            "Senate, Forty-seventh Legislature join with the House to bring a legal challenge to the",
            "Governor's line-item veto of House Bill 2661.",
            "",
            "Senator Bee reguested a roll call vote. Request for a roll call vote was supported by Senator",
            "Tibshraeny. Tfie motion passed by the following vote:",
            "",
            "AYES 18: " + _names("A", 18),
            "",
            "NOES 10: " + _names("N", 10),
            "",
            "NOT VOTING 2: " + _names("V", 2),
        ]
    ]
    (v,) = J.parse(rows, "senate", 2006)
    assert v["motion"] == "miscellaneous motion" and (v["outcome"], v["outcome_basis"]) == ("passed", "journal")
    assert v["measure"] == "HB2661"


def test_an_override_takes_the_bill_its_motion_names_before_the_vote():
    # 2021 Senate p. 474 (June 24): the motion, a substitute motion to adjourn and its roll call, the motion again, then
    # the President's announcement and the override's roll call; the override is SB1635's, the adjournment no bill's
    rows = [
        (482, "2021-06-24", None, s)
        for s in [
            "MOTION TO OVERRIDE GOVERNOR'S VETO",
            "",
            "Senator Pace moved the passage of Senate Bill 1635 to override the Governor's veto and",
            "requested a roll call vote.",
            "",
            "MOTION TO ADJOURN",
            "",
            "Senator Gray moved a substitute motion that the Senate stand adjourned until Monday, June 28, 2021",
            "at 11:00 a.m.  Senator Ugenti-Rita requested a roll call vote. Request for a roll call vote",
            "supported by Senator Borrelli.  The motion failed by the following vote:",
            "",
            "AYES 12: " + _names("A", 12),
            "",
            "NOES 18: " + _names("N", 18),
            "",
            "Senator Pace moved the passage of Senate Bill 1635 to override the Governor's veto and",
            "requested a roll call vote.",
            "",
            "The President announced the motion required a two-thirds vote to override the Governor's",
            "veto. The motion carried by the following vote:",
            "",
            "AYES 25: " + _names("A", 25),
            "",
            "NOES 5: " + _names("N", 5),
        ]
    ]
    adjourn, override = J.parse(rows, "senate", 2021)
    assert adjourn["measure"] is None and adjourn["motion"] != "veto override" and adjourn["outcome"] == "failed"
    assert override["measure"] == "SB1635" and override["motion"] == "veto override" and override["outcome"] == "passed"


def test_an_override_after_its_heading_takes_the_bill_moved():
    # 2003 Senate p. 428 (item 45577): HB2378, overridden in the House 40-19 on May 15, failed here 14-15
    rows = [
        (428, "2003-06-19", None, s)
        for s in [
            "OVERRJDE OF GOVERNOR'S VETO",
            "",
            "Senator Bee moved the passage of House Bill 2378 to override the Governor's veto.",
            "",
            "President Bennett announced that the motion required a two-thirds vote to override the",
            "Governor's veto. The motion failed to pass by the following roll call vote:",
            "",
            "AYES 14: " + _names("A", 14),
            "",
            "NOES 15: " + _names("N", 15),
            "",
            "NOT VOTING 1: Brotherton",
        ]
    ]
    (v,) = J.parse(rows, "senate", 2003)
    assert (v["measure"], v["motion"], v["outcome"]) == ("HB2378", "veto override", "failed")


def test_override_wordings_and_the_measures_they_name():
    m = lambda s: J.override_measure([s])
    is_override = lambda s: J._motion(s, "THIRD READING OF BILLS") == "veto override"
    # 1964 House p. 240: a bill of two digits, no "No."
    s = "Motion by Mr. Gilbert, seconded by Mr. Moody, that House Bill 19 become law the Governor's veto to the contrary notwithstanding. Lost by the following vote:"
    assert is_override(s) and m(s) == "HB19"
    s = "Motion by Mr. Gray that the House override the Governors veto of House Bill 2378. Motion passed by the following roll call vote:"
    assert is_override(s) and m(s) == "HB2378"
    s = "Mr. McDaniel moved the passage of House Bill No. 309, the Gov- ernor’s veto notwithstanding. The motion was agreed to on roll call"
    assert is_override(s) and m(s) == "HB309"
    assert is_override(
        "that Senate Bill No. 47 becorne law, the governor’s veto to the contrary notwithstand- ing. Lost by the following vote:"
    )
    assert is_override(
        "Motion by Mr. Barr, seconded by Mr. Sossaman, that House Bill 2002 be passed. overriding the Governor's veto."
    )
    assert is_override("Mr. Kimball moved the passage of Senate Bill No. 47, the Governor’s veto nctwithstanding.")
    # a bill's title, not an override (1977 Senate HB2025)
    assert not is_override("House Bill 2025, school district budget override elections; temporary suspension")
    assert not is_override("Senate Bill 1735: An Act amending sections 15-302 and 15-481, ARS; relating to override elections.")
    assert is_override(
        "Senator Gutierrez moved the passage of House Bill 2002. On the roll call vote the override failed to pass."
    )


_HB2509_2023 = [
    "BUSINESS ON THE SPEAKER'S DESK",
    "",
    "Motion by Speaker Pro Tempore Grantham that, pursuant to Article V, Section 7 of the Constitution",
    "of Arizona, that House Bill 2509 become law notwithstanding the Governor's objections. */**",
    "",
    "FAILED by the following roll call vote:",
    "",
    "AYES 35: Biasiucci, Bliss, Carbone, Carter, Chaplik, Cook, Diaz, Dunn, Gillette,",
    "Grantham, Gress, Griffin, Heap, Hendrix, Hernandez A, Hernandez C, Hernandez L,",
    "Hernandez M, Jones, Kolodin, Livingston, Marshall, Martinez, McGarr, Montenegro,",
    "Nguyen, Parker B, Parker J, Payne, Peña, Pingerelli, Smith, Tsosie, Wilmeth,",
    "Speaker Toma",
    "",
    "NAYS 23: Aguilar, Austin, Blattman, Bravo, Cano, Contreras L, Contreras P,",
    "De Los Santos, Gutierrez, Longdon, Mathis, Ortiz, Pawlik, Peshlakai, Quiñonez, Salman,",
    "Sandoval, Schwiebert, Seaman, Stahl Hamilton, Sun, Terech, Travers",
    "",
    "NOT VOTING 1: Shah",
    "",
    "VACANT 1: District 13",
    "",
]


def test_an_override_worded_notwithstanding_the_governors_objections():
    # 2023 House p. 407 (April 25): HB2509's override, under the Speaker's desk, the order of business before it the
    # third reading; filed as a third reading passed 35-23 until the motion's wording was read (validator, 2026-12-02)
    rows = [(407, "2023-04-25", None, s) for s in ["THIRD READING OF BILLS", "", *_HB2509_2023]]
    rows.append((407, "2023-04-25", None, "(Failed to obtain the required two-thirds vote)"))
    (v,) = J.parse(rows, "house", 2023)
    assert (v["measure"], v["motion"]) == ("HB2509", "veto override")
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "stated")
    assert (
        J._motion(
            "that House Bill 2509 become law notwithstanding the Governor's objections. */** FAILED by the following roll call vote:",
            "THIRD READING OF BILLS",
        )
        == "veto override"
    )
    # a rule set aside is not a veto: "notwithstanding Senate Rule 16" (2022 Senate SB1546), "notwithstanding any House Rule"
    assert not J._motion("and notwithstanding Senate Rule 16, that SB 1546 be placed on Third Reading", None) == "veto override"
    assert not J._motion("that, notwithstanding any other House Rule or committee assignments, House Bill 2677", None) == (
        "veto override"
    )


def test_an_override_keeps_the_result_the_journal_prints():
    # the same motion without the note after the tally: the printed FAILED stands (35 of the 40 needed agrees)
    (v,) = J.parse([(407, "2023-04-25", None, s) for s in _HB2509_2023], "house", 2023)
    assert (v["motion"], v["outcome"], v["outcome_basis"]) == ("veto override", "failed", "journal")
    assert v["notes"] == []
    # printed "Carried" on a count short of two-thirds (35 of the 40 needed): the two disagree, the outcome is left
    # blank and both noted
    carried = [s.replace("FAILED by", "Carried by") for s in _HB2509_2023]
    (v,) = J.parse([(407, "2023-04-25", None, s) for s in carried], "house", 2023)
    assert (v["outcome"], v["outcome_basis"]) == (None, "printed and count disagree")
    assert v["notes"] == ["printed passed; count 35-23, 40 ayes needed"]


def test_an_emergency_measure_s_override_is_judged_against_three_fourths():
    # HB2509's motion (2023 House p. 407) with an emergency mark after the tally: three-fourths of 60 is 45
    names = lambda tag, n: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))

    def vote(word: str, ayes: int) -> dict:
        rows = [*_HB2509_2023[:5], f"{word} by the following roll call vote:", "", f"AYES {ayes}: {names('Aye', ayes)}", "",
                f"NAYS {60 - ayes}: {names('Nay', 60 - ayes)}", "", "(Emergency)", ""]  # fmt: skip
        (v,) = J.parse([(407, "2023-04-25", None, s) for s in rows], "house", 2023)
        assert v["emergency"] and v["motion"] == "veto override"
        return v

    v = vote("FAILED", 46)  # past three-fourths: the printed FAILED and the count disagree
    assert (v["outcome"], v["notes"][-1]) == (None, "printed failed; count 46-14, 45 ayes needed")
    v = vote("FAILED", 42)  # between two-thirds and three-fourths: either word fits, the printed one stands
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "journal")
    v = vote("PASSED", 42)
    assert (v["outcome"], v["outcome_basis"]) == ("passed", "journal")
    v = vote("PASSED", 38)  # short of two-thirds
    assert (v["outcome"], v["notes"][-1]) == (None, "printed passed; count 38-22, 40 ayes needed")


def test_an_override_needs_two_thirds_rounded_up():
    # 1948 House (58 seats): SB47's 38-9 was "Lost" (39 needed); 1948 Senate (19): HB11's 12-3 "failed" (13)
    assert J.override_need(58) == 39 and J.override_need(19) == 13
    assert J.override_need(60) == 40 and J.override_need(30) == 20 and J.override_need(80) == 54


def test_a_vacant_district_the_ocr_split_with_a_space():
    # 2006 Senate pp. 245-304 "VACANT 1: District 1 9"; 2003 House p. 106 "District 2 9": one seat, not two
    vote = lambda chamber, n, district: {
        "chamber": chamber,
        "tallies": [
            {"kind": "yes", "count": n - 1, "names": [f"M{i}" for i in range(n - 1)]},
            {"kind": "vacant", "count": 1, "names": [district]},
        ],
    }
    assert J.check(vote("senate", 30, "District 1 9")) == []
    assert J.check(vote("house", 60, "District 2 9")) == []
    # the districts the 1991 House prints still count each ("VACANT 3: Districts 6, 25 and 26")
    assert J._vacant_seats_named("Districts 6, 25 and 26", 3) == 3
    # no district past 30, and two printed with two named stay two
    assert J._vacant_seats_named("District 4 7", 1) == 2
    assert J._vacant_seats_named("Districts 1 9", 2) == 2


def test_name_slips_the_regenerated_files_showed():
    # 1948 Senate, fifth special session p. 142: a mark before the county's parenthesis
    assert J.column_names('Farmer Herron "(Pinal) Townsend') == ["Farmer", "Herron (Pinal)", "Townsend"]
    # 2006 Senate p. 396: "Gray :C" (Gray L misread) stays as printed, not a second "Gray C"
    assert J.names("Flake, Garcia, Gray C, Gray :C, Hale") == ["Flake", "Garcia", "Gray C", "Gray :C", "Hale"]
    assert J.names("Jordan, King :") == ["Jordan", "King"]  # (1995 2nd SS House, the rule it guards)
    # 1964 House p. 412: "—=66." and "—2:" are counts
    rows: list = [
        (412, "1964-03-18", ("second", "regular"), s)
        for s in [
            "On roll call HOUSE BILL 191 passed the House by the following vote:",
            "",
            "AYES: Attaway, Biles, Bowling, Brayton, Brewer, Brown (Apache),",
            "Brown: (Maricopa), Burgess, Burke, Carrillo, Chambers, Cook,",
            "Crosby, DeWitt, Eliot, Elliott, Ellis, Gilbert, Glancy, Goetze, Hathaway,",
            "Haugh, Hawkins, Hays, Henry, Higgins, Holley, Holmes, Holsclaw,",
            "Hoopes, Humphrey, Hutcheson, Jenks, Johnson, Kret, Martin, Miniken,",
            "Moody, Ogden, Oldham, Peck, Porter, Pritzlaff, Reese, Rhodes, Rosen-",
            "baum, Ryan, Sechrist, Shelley, Sherrill, Simer, Slane, Smith, Thompson,",
            "Toscano, Van Dyke, Vanlandingham, Varn, Vipperman, Walker, Web-",
            "ster, Wessler, Wilcox, Ybarra, Young, Speaker Barkley—=66.",
            "",
            "NAYS: Pugh, Tenney—2:",
            "",
            "NOT VOTING: Burson, Campbell, De Concini, Eubank, Frantz, Getz-",
            "willer, Herbert, Hutto, King, Pearce, Scudder, Stump—12.",
        ]
    ]
    (v,) = J.parse(rows, "house", 1964)
    assert [(t["kind"], t["count"], len(t["names"])) for t in v["tallies"]] == [
        ("yes", 66, 66),
        ("no", 2, 2),
        ("not voting", 12, 12),
    ]
    assert v["tallies"][0]["names"][-1] == "Speaker Barkley" and v["tallies"][1]["names"] == ["Pugh", "Tenney"]
    # 1977 House p. 189: "-. Kromko", a dash and a stop before the name
    rows = [
        (189, "1977-02-10", ("first", "regular"), s)
        for s in [
            "On roll call HOUSE CONCURRENT RESOLUTION 2005, as amended,",
            "passed the House by the following vote:",
            "",
            "AYES: Akers, Bahill, Barr, Bradford, Cajero, Carlson, Cartillo, Cooper,",
            "Corpstein,. Dunn, C. (13), Dunn, P. (18), Elliott, English, Everett, Flynn,",
            "Goodwin, Goudinoff, ‘Guerrero, ‘Hanley, Harelson, Hartdegen, Hawke,",
            "Hays, Holman, Hubbard, Humphreys, Jeffers, Jones, Jordan, :Kay,",
            "-. Kromko, ‘Kunasek, Marin, McCarthy, McConnell, McLoughlin, Moore,",
            "Pacheco, Peaches, Phillips, Ratliff, Rigel, Rockwell, Rosenbaum, Skelly,",
            "Sossaman, Steiner, Stewart, Thompson, Villaverde, Vukcevich, West,",
            "Wettaw, Wilcox, Woodward, Wright, Speaker Kelley--57.",
            "",
            "NOT VOTING: Abril, Hamilton, Lewis--3.",
        ]
    ]
    (v,) = J.parse(rows, "house", 1977)
    yes = v["tallies"][0]["names"]
    assert "Kromko" in yes and not [n for n in yes if not n[:1].isalpha()] and v["checks"] == []


def test_merge_holds_a_journal_before_1997_to_the_bar(tmp_path):
    # a --years 1948 rerun added the 1948 House seventh special session (53 roll calls) the bar kept out
    def vote(chamber: str, flagged: bool) -> dict:
        return {
            "chamber": chamber,
            "date": "1948-09-15",
            "page": 23,
            "measure": "SJR1",
            "motion": "third reading",
            "outcome": "passed",
            "title": None,
            "context": None,
            "order": None,
            "emergency": False,
            "outcome_basis": "count",
            "notes": [],
            "tallies": [{"kind": "yes", "count": 19, "names": []}],
            "checks": ["counts add up to 18, not 19"] if flagged else [],
            "url": None,
        }

    src = lambda chamber: {"chamber": chamber, "year": 1948, "item": "1", "url": "u", "sha256": "h", "sworn_in": []}
    slug = "18th-legislature-7th-special-session"
    path = tmp_path / "floor-votes.md"
    senate = [vote("senate", i < 1) for i in range(10)]  # 10%: in
    house = [vote("house", i < 3) for i in range(20)]  # 15%: out
    # a first run (no file) and a rerun alike
    text, done = J.merge(path, slug, 1948, senate + house, [src("senate"), src("house")])
    assert done == {
        "senate": "the journal's 10 added",
        "house": "the journal's 20 left out: 3 fail their checks, over the 15% bar",
    }
    assert text is not None
    path.write_text(text)
    assert J.merge(path, slug, 1948, senate + house, [src("senate"), src("house")])[0] is None
    # after 1996 no bar
    assert not J.over_bar(house, 2003) and J.over_bar(house, 1948) and not J.over_bar(senate, 1948)


def test_a_tallys_full_given_name_district_and_county_are_read():
    assert J.voter_parts("Wayne Gardner") == ("gardner", None, None, ("wayne",), None)  # 2000 House
    assert J.voter_parts("Goodwin (District 27)")[2] == 27 and J.voter("Goodwin (District 27)") == ("goodwin", None, 27)
    assert J.voter_parts("Harper (Dist. 4}")[2] == 4
    assert J.voter_parts("Smith (Santa Cruz)")[4] == "santa cruz"  # 1956 Senate
    assert J.voter_parts("Simms( Greenlee)")[4] == "greenlee" and J.voter_parts("Sims (Maricopa")[4] == "maricopa"
    assert J.voter_parts("Flake (Jake)")[3] == ("jake",)
    assert J.voter_parts('Robert "Bob" Burns')[3] == ("robert", "bob")
    # no given name from a misread surname or a suffix, nor from two names run together
    assert J.voter_parts("Hu_ppenthal")[3] == () and J.voter_parts("Jackson Jr")[3] == ()
    assert J.voter_parts("Crandal( Crump")[:4] == ("crump", None, None, ())


def _m(i, surname, given, district=None, counties=None, name=None):
    return {"id": i, "surname_key": surname, "name_key": f"{given} {surname}", "district": district,
            "counties": counties, "name": name, "from": None}  # fmt: skip


def test_two_printed_names_on_one_member_are_not_both_linked():
    from azlex_tools.index import _floor_vote_member_ids, _one_name_each

    # 44th 2nd R. (2000) House, HB2079: "Mike Gardner" yes, "Wayne Gardner" no; the roster has Mike Gardner alone
    house = [_m(8461, "gardner", "mike", 27), _m(8463, "gleason", "lowell s", name="Gleason, Mike")]
    got = _floor_vote_member_ids(["Mike Gardner", "Wayne Gardner", "Lowell S. Gleason"], house, [], "2000-02-15", False)
    assert got == [8461, None, 8463]  # the given name settles Mike's; a roster's "Mike" Gleason is still Lowell S.
    # 1951 House: "Simms" and "Sims" on Carl Sims (M. L. Simms is not on the regular session's roster): neither
    house51 = [_m(1628, "sims", "carl", counties="Maricopa", name="Carl Sims, Sr")]
    assert _floor_vote_member_ids(["Simms", "Sims"], house51, [], "1951-03-02", False) == [None, None]
    # a committee roll call alike (2000 House, the bill status pages)
    assert _one_name_each(["Mike Gardner", "Wayne Gardner"], [8461, 8461], house) == [8461, None]
    # the same name printed twice is one name
    assert _one_name_each(["Sims", "Sims "], [1628, 1628], house51) == [1628, 1628]


def test_a_county_or_district_qualifier_rules_a_namesake_out():
    # 22nd 2nd R. (1956) Senate: Jim Smith of Graham; the Santa Cruz senator Smith is not on the roster
    senate = [_m(2665, "smith", "jim", counties="Graham")]
    assert J.resolve("Smith (Graham)", senate) == 2665 and J.resolve("Smith (Santa Cruz)", senate) is None
    # 31st 2nd R. (1974) House: Tom Goodwin of district 12 only
    house = [_m(5777, "goodwin", "thomas n", 12, name="Thomas N. “Tom” Goodwin")]
    assert J.resolve("Goodwin (District 12)", house) == 5777 and J.resolve("Goodwin (District 27)", house) is None
    # 21st 1st R. (1953) House, HB190: the journal printed both "Simms", the county telling them apart
    from azlex_tools.index import _floor_vote_member_ids

    house53 = [_m(1968, "simms", "m l", counties="Greenlee"), _m(1988, "sims", "carl", counties="Maricopa")]
    assert _floor_vote_member_ids(["Simms (Greenlee)", "Simms (Maricopa)"], house53, [], "1953-03-26", False) == [1968, 1988]
    # of two of a surname, a given name printed in full (44th 1st R., 1999)
    house99 = [_m(8371, "gardner", "mike"), _m(8372, "gardner", "wayne l")]
    assert J.resolve("Wayne Gardner", house99) == 8372 and J.resolve("Mike Gardner", house99) == 8371
    # a nickname in brackets in the roster's name
    two = [_m(1, "flake", "jeff"), _m(2, "flake", "franklin l", name="Franklin L. (Jake) Flake")]
    assert J.resolve("Flake (Jake)", two) == 2


def test_a_hyphened_name_the_roster_runs_together_links():
    # 40th 1st R. (1991) House roster: "McCune–Davis, Debbie", its en dash keyed run together
    assert J.resolve("McCune-Davis", [_m(7582, "mccunedavis", "debbie")]) == 7582


def test_a_journal_s_county_after_a_name_is_still_set_apart_when_its_file_is_read_back(tmp_path):
    # 1951 House p. 377: "Simms (Greenlee) Sutherland" is two members, the county with the first (the status pages'
    # nickname inside a name, "Franklin L. (Jake) Flake", is kept whole only in their own files)
    vote = {
        "chamber": "house", "date": "1951-03-01", "measure": "HB1", "motion": "third reading", "outcome": "passed",
        "title": None, "context": None, "order": None, "emergency": False, "outcome_basis": "journal",
        "notes": [], "checks": [], "page": 377,
        "tallies": [{"kind": "yes", "count": 4, "names": ["Simms (Greenlee) Sutherland", "Goodwin (District 27) Kret"]}],
    }  # fmt: skip
    path = tmp_path / J.OUT_NAME
    src = [{"chamber": "house", "year": 1951, "url": "https://example.test/j.pdf", "sha256": "0" * 64}]
    path.write_text(J.render("20th-legislature-1st-regular-session", 1951, [vote], src))
    _, (back,) = J.load_session(path)
    assert back["tallies"][0]["names"] == ["Simms (Greenlee)", "Sutherland", "Goodwin (District 27)", "Kret"]


def _house_rows(page, day, year_session, lines, ayes, nays, not_voting=0):
    names = lambda tag, n: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    tally = [f"AYES: {names('Aye', ayes)}—{ayes}.", "", f"NAYS: {names('Nay', nays)}—{nays}."]
    if not_voting:
        tally += ["", f"NOT VOTING: {names('Nv', not_voting)}—{not_voting}."]
    return [(page, day, year_session, s) for s in [*lines, *tally]]


def test_a_motion_to_reconsider_made_by_a_member_is_no_third_reading_and_keeps_its_printed_result():
    # 1957 House p. 463: "re- consider" broken at the line, "Third Reading of Bills" in the motion's words; "Carried"
    # at 37 of the 80 seats (the count had made it a third reading that failed)
    rows = _house_rows(
        463,
        "1957-03-14",
        ("first", "regular"),
        [
            "THIRD READING OF BILLS",
            "",
            "Motion by Mr. Wilson, seconded by Mr. Bagnall, that the House re-",
            "consider its action whereby on Third Reading of Bills, it failed to",
            "pass Senate Bill No. 186. Carried by the following vote:",
            "",
        ],
        37,
        31,
        12,
    )
    (v,) = J.parse(rows, "house", 1957)
    assert (v["measure"], v["motion"], v["outcome"], v["outcome_basis"]) == ("SB186", "reconsider", "passed", "journal")


def test_a_motion_that_names_no_reading_is_a_miscellaneous_motion_not_the_order_of_business():
    # 1953 House p. 220 under THIRD READING OF BILLS: an editorial inserted in the Journal, "Carried" 40-31
    rows = _house_rows(
        220,
        "1953-02-24",
        ("first", "regular"),
        [
            "THIRD READING OF BILLS",
            "",
            "Motion by Mr. Miles, seconded by Mr. Johnson, that an editorial",
            "published in the Arizona Republic, Friday, February 20, 1953, entitled",
            "“A Right of the People” be inserted in the Journal. Carried by the",
            "following vote:",
            "",
        ],
        40,
        31,
        9,
    )
    (v,) = J.parse(rows, "house", 1953)
    assert (v["motion"], v["outcome"], v["outcome_basis"]) == ("miscellaneous motion", "passed", "journal")


def test_a_substitute_motion_to_adjourn_is_no_third_reading():
    # 2024 House p. 439, under THIRD READING OF BILLS: 30-29, "carried" (the count had said failed, 30 of 60)
    names = lambda tag, n: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    rows: list = [
        (439, "2024-04-10", None, s)
        for s in [
            "THIRD READING OF BILLS",
            "",
            "Substitute motion that the House stand adjourned carried by the following vote at 1:28 p.m.:*",
            "",
            f"AYES 30: {names('Aye', 30)}",
            f"NAYS 29: {names('Nay', 29)}",
            f"NOT VOTING 1: {names('Nv', 1)}",
        ]
    ]
    (v,) = J.parse(rows, "house", 2024)
    assert (v["motion"], v["outcome"], v["outcome_basis"]) == ("miscellaneous motion", "passed", "journal")


def test_a_conference_report_carried_short_of_a_majority_of_the_seats_is_left_blank():
    # 1959 House p. 672: "Carried" at 38 ayes of the 80 seats: the journal's word and the count disagree, both noted
    rows = _house_rows(
        672,
        "1959-03-20",
        ("first", "regular"),
        [
            "Motion by Mrs. Thode, seconded by Mr. Hathaway, that the House adopt",
            "the report of the Free Joint Conference Committee on Senate Bill No.",
            "48. Carried by the following vote:",
            "",
        ],
        38,
        33,
        9,
    )
    (v,) = J.parse(rows, "house", 1959)
    assert (v["measure"], v["motion"], v["outcome"]) == ("SB48", "conference report", None)
    assert v["outcome_basis"] == "printed and count disagree"
    assert "printed passed; count 38-33, 41 ayes needed" in v["notes"]


def test_a_request_for_a_free_conference_is_a_motion_not_a_conference_report():
    # 1987 House: a refusal to concur and a request for a conference, "Failed" (it had been a conference report)
    rows = _house_rows(
        900,
        "1987-04-20",
        ("first", "regular"),
        [
            "Motion by Ms. K. English, seconded by Mr. Hamilton, that the House do not concur in the Senate",
            "amendments to House Bill 2412 and a Free Conference Committee be appointed to meet with a like",
            "committee from the Senate on the disagreement. Ms. K. English called for a roll call vote. Failed by the",
            "following vote:",
            "",
        ],
        25,
        32,
        3,
    )
    (v,) = J.parse(rows, "house", 1987)
    assert (v["motion"], v["outcome"]) == ("miscellaneous motion", "failed")


def test_a_bill_passed_after_a_motion_to_concur_is_still_its_final_passage():
    # 1951 House: "Motion by Mrs. McRae ... that the House concur in the Senate amendments to House Bill No. 81. Carried,
    # and House Bill No. 81, as amended by the Senate, was read in full, and passed the House, on Final Passage, by the
    # following vote:" (the roll call is the bill's)
    rows = _house_rows(
        700,
        "1951-03-10",
        ("first", "regular"),
        [
            "Motion by Mrs. McRae, seconded by Mr. Webster, that the House concur in the Senate amendments",
            "to House Bill No. 81. Carried, and House Bill No. 81, as amended by the Senate, was read in full,",
            "and passed the House, on Final Passage, by the following vote:",
            "",
        ],
        48,
        0,
        24,
    )
    (v,) = J.parse(rows, "house", 1951)
    assert (v["measure"], v["motion"]) == ("HB81", "final reading")


def test_a_title_that_runs_on_into_final_passage_is_a_final_reading_under_the_third_readings_heading():
    # 1953 House p. 592: HB 273's heading under THIRD READING OF BILLS, its title running on into the vote's sentence
    rows = _house_rows(
        592,
        "1953-03-31",
        ("first", "regular"),
        [
            "THIRD READING OF BILLS",
            "",
            "HOUSE BILL NO. 273, general appropriation bill, as amended by the Free",
            "Joint Conference Committee, was read in full and passed the House on",
            "Final Passage by the following vote:",
            "",
        ],
        64,
        4,
        12,
    )
    (v,) = J.parse(rows, "house", 1953)
    assert (v["measure"], v["motion"], v["outcome"]) == ("HB273", "final reading", "passed")


def test_a_heading_whose_act_the_vote_s_subject_fits_stands_against_a_later_bill_with_no_act():
    """1953 Senate p. 418: "House Bill No. 118, relating to minimum age for game and fish licenses" is HB 118's act
    (ch. 37, "RELATING TO GAME AND FISH COMMISSION; PRE- SCRIBING MINIMUM AGE FOR LICENSES"); the closing line names
    HB 113 (no act), whose history's tally the count fits: the heading stands, noted."""
    tallies = [{"kind": "yes", "count": 17, "names": []}, {"kind": "not voting", "count": 2, "names": []}]
    context = (
        "House Bill No. 118, relating to minimum age for game and fish licenses, was read the third time in full, and"
        " passed on roll call, which resulted: Ayes 17, not voting 2, as follows:"
    )
    act = "RELATING TO GAME AND FISH COMMISSION; PRE- SCRIBING MINIMUM AGE FOR LICENSES; AND AMENDING SECTION 57-117"
    v = {"measure": "HB118", "context": context, "tallies": tallies, "notes": [], "_named_after": "HB113"}
    assert J.heading_check([v], {"HB118", "HB113"}, {"HB113": {(17, 0, 2)}}, {"HB118": act}) == 0
    assert (v["measure"], v["notes"]) == (
        "HB118",
        ["the heading reads HB118, the act of that title; the journal names HB113 after the vote"],
    )
    # without the acts' titles, the tally's fit moves it (as before)
    v = {"measure": "HB118", "context": context, "tallies": tallies, "notes": [], "_named_after": "HB113"}
    assert J.heading_check([v], {"HB118", "HB113"}, {"HB113": {(17, 0, 2)}}) == 1 and v["measure"] == "HB113"


def test_a_reading_printed_passed_that_the_seat_count_says_failed_is_left_blank():
    # 1988 House (31674, 31727) and 1994 House (39649): "Passed by the following vote:" under THIRD READING OF BILLS at
    # 30 and 28 ayes of 60; 1970 House (13216): "On roll call HOUSE BILL 352 passed the House" at 26 ayes
    names = lambda tag, n: ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))
    for year, ayes, nays, sentence in [
        (1988, 30, 25, "Passed by the following vote:"),
        (1994, 30, 28, "Passed by the following vote:"),
    ]:
        rows: list = [
            (300, f"{year}-03-01", ("second", "regular"), s)
            for s in ["THIRD READING OF BILLS", "", sentence, "", f"AYES {ayes}: {names('Aye', ayes)}",
                      f"NAYS {nays}: {names('Nay', nays)}", f"NOT VOTING {60 - ayes - nays}: {names('Nv', 60 - ayes - nays)}"]
        ]  # fmt: skip
        (v,) = J.parse(rows, "house", year)
        assert (v["outcome"], v["outcome_basis"]) == (None, "printed and count disagree"), year
        assert f"printed passed; count {ayes}-{nays}, 31 ayes needed" in v["notes"]
    rows = _house_rows(
        210,
        "1970-03-10",
        ("second", "regular"),
        ["THIRD READING OF BILLS", "", "On roll. call HOUSE BILL 352 passed the House by the following vote:", ""],
        26,
        20,
        14,
    )
    (v,) = J.parse(rows, "house", 1970)
    assert (v["motion"], v["outcome"]) == ("third reading", None)
    # where the count agrees, the printed word stands
    rows = _house_rows(
        210,
        "1970-03-10",
        ("second", "regular"),
        ["THIRD READING OF BILLS", "", "On roll. call HOUSE BILL 352 passed the House by the following vote:", ""],
        40,
        6,
        14,
    )
    (v,) = J.parse(rows, "house", 1970)
    assert (v["outcome"], v["outcome_basis"]) == ("passed", "journal")


def test_an_n_with_a_tilde_read_as_fi_or_ti_or_f_before_a_vowel_is_the_roster_s_n():
    # 1987-1996 Senate: Peña printed "Pefia", "Petia", "Peria", "Peiia", "Pefa" (3,175 names unlinked in v2026.12.08)
    senate = [_m(1, "pena", "manuel", name='Peña, Manuel "Lito", Jr'), _m(2, "pierce", "steve")]
    assert [J.resolve(p, senate) for p in ("Pefia", "Petia", "Peria", "Peiia", "Pefa")] == [1] * 5
    # not where the letters spell no roster surname, nor before a consonant
    assert J.resolve("Pefis", senate) is None and J.resolve("Griffin", [_m(3, "grinn", "a")]) is None


def test_the_one_name_unread_on_a_full_roll_call_is_the_one_member_it_leaves_unnamed_where_alike():
    from azlex_tools.index import _floor_vote_member_ids

    # 1985 Senate, HB 2450's final reading: every senator named, "Tilarelson" ("H" read as "Til") the one unread
    senate = [_m(1, "harelson", "juanita"), _m(2, "hardt", "bill"), _m(3, "hays", "jacque")]
    assert _floor_vote_member_ids(["Hardt", "Tilarelson", "Hays"], senate, [], "1985-05-06", False) == [2, 1, 3]
    # not on a vote whose checks fail, nor one naming fewer than are seated, nor a name unlike the member left
    assert _floor_vote_member_ids(["Hardt", "Tilarelson", "Hays"], senate, [], "1985-05-06", True)[1] is None
    assert _floor_vote_member_ids(["Hardt", "Tilarelson"], senate, [], "1985-05-06", False)[1] is None
    assert _floor_vote_member_ids(["Hardt", "Quimby", "Hays"], senate, [], "1985-05-06", False)[1] is None
