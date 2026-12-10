import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index

MEMO = "Legislative Council's election results memo"


def test_a_contest_printed_by_the_memo_and_a_volume_is_one_row_with_the_volume_beside_it():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    rows = [
        ("39th-legislature-1st-regular-session", 1989, 103, "1988", 876727, 210013, MEMO),
        ("39th-legislature-2nd-regular-session", 1990, 103, "1988 General", 876737, 210013, "page OCR"),  # one slip
        ("39th-legislature-2nd-regular-session", 1990, 101, "1988 General", 360908, 713172, "page OCR"),  # no memo row
        ("32nd-legislature-1st-regular-session", 1975, 106, "1974", 225488, 237659, MEMO),
        ("32nd-legislature-1st-special-session", 1976, 106, None, 225488, None, "page OCR"),  # 1974's, printed again
        ("40th-legislature-1st-regular-session", 1991, 103, "1990 General", 354733, 1, "page OCR"),  # another 103
    ]
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, pages)"
        " VALUES (?,?,?,?,?,?,?,'[]')",
        rows,
    )
    assert index._same_measures(con) == 2
    got = store.get_ballot_measures(con)["result"]["measures"]
    assert [(m["number"], m["election"], m["yes"]) for m in got] == [
        (106, "1974", 225488),
        (103, "1988 General", 876727),
        (101, "1988 General", 360908),
        (103, "1990 General", 354733),
    ]
    # the volume's 876,737 yes is the OCR's slip for the memo's 876,727: left out, and said so
    assert got[1]["also_printed"][0]["yes"] is None and got[1]["also_printed"][0]["misread"] == ["yes"]
    assert got[1]["also_printed"][0]["no"] == 210013 and got[0]["also_printed"][0]["year"] == 1976
    assert got[0]["also_printed"][0]["yes"] == 225488 and "misread" not in got[0]["also_printed"][0]


def test_a_referred_resolution_s_note_takes_the_memo_s_figures_not_the_reprint_s():
    """1973 S.C.R. 1022 (act 7602), Proposition 101 of 1974: linked to the 1976 volume's reprint, whose page reads
    242,959 yes for Council's memo's 242,952. Its note gives the memo's figures and election."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source, pages)"
        " VALUES (?,?,?,?,?,?,1,?,'[]')",
        [("32nd-legislature-1st-regular-session", 1975, 101, "1974", 242952, 226914, MEMO),
         ("32nd-legislature-1st-special-session", 1976, 101, None, 242959, 226914, "vision-model-3+glm-ocr")],
    )  # fmt: skip
    assert index._same_measures(con) == 1
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, title_text, path, effective_kind, measure_year,"
        " measure_number) VALUES (7602, '31st-legislature-1st-regular-session', 1973, 'resolution', 'SCR-1022', 'x',"
        " 'a', 'general', 1976, 101)"
    )
    index.fix_referred_resolution_effective(con, lambda *a: None)
    note = con.execute("SELECT effective_note FROM acts WHERE id = 7602").fetchone()[0]
    assert "approved at the 1974 election (Proposition 101, 242,952 yes, 226,914 no)" in note
    assert "242,959" not in note


def test_a_memo_subject_over_two_lines_keeps_its_number_and_votes():
    from azlex_tools.elections.council_elections import _ENTRY, unwrap

    flat = ("1998 Initiative and referendum measures; prohibitions; X 476,770 435,520 requirements (Prop. 105) "
            "1996 Juvenile justice (Prop. 102) X 844,922 496,720")  # fmt: skip
    got = [m.groups() for m in _ENTRY.finditer(unwrap(flat)) if m[3]]
    assert [(g[2], g[3], g[4]) for g in got] == [("105", "476,770", "435,520"), ("102", "844,922", "496,720")]
    assert got[0][1].startswith("Initiative and referendum measures; prohibitions;")


def test_a_misread_number_printing_another_measures_votes_points_at_it():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug, slug93 = "35th-legislature-1st-regular-session", "41st-legislature-1st-regular-session"
    memo_filled = "page OCR; yes from the memo, no from the memo (" + MEMO + ")"
    rows = [
        # 1981's volume: the proclamation's "Proposition 800" is Proposition 300 (its own page), the memo's too
        (slug, 1981, 300, "1980 General", 434162, 354421, memo_filled, "Legislative salaries", None),
        (slug, 1981, 800, "1980 General", 434162, 354421, "page OCR", None, "Recommendations of the Commission"),
        # 1993's volume: "PROPOSITION 166" under HCR 2061 is 100 misread, its votes held back by the reading
        (slug93, 1993, 100, "1992 General", 927913, 455712, "page OCR", "Certain state officers", None),
        (slug93, 1993, 166, "1992 General", None, None, None, None,
         "[votes not shown: read the same as Proposition 100's, one number misread] A concurrent resolution"),
        (slug93, 1993, 106, "1992 General", 481854, 874163, "page OCR", "School district debt capacity", None),
    ]  # fmt: skip
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, subject, description,"
        " pages) VALUES (?,?,?,?,?,?,?,?,?,'[]')",
        rows,
    )
    assert index._same_measures(con) == 2
    same = dict(con.execute("SELECT number, same_as FROM ballot_measures WHERE same_as IS NOT NULL").fetchall())
    ids = dict(con.execute("SELECT number, id FROM ballot_measures").fetchall())
    assert same == {800: ids[300], 166: ids[100]}
    got = store.get_ballot_measures(con, slug)["result"]["measures"]
    assert [m["number"] for m in got] == [300] and got[0]["also_printed"][0]["yes"] == 434162


def test_a_measure_kept_off_the_ballot_says_why_and_has_no_votes():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, description, subject, votes_source, pages,"
        " not_on_ballot) VALUES ('20th-legislature-1st-regular-session', 1951, 310, '1950', ?, ?, ?, '[]',"
        " 'Ruled off ballot')",
        ("Workmen's compensation", "Workmen's compensation", MEMO),
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source, pages)"
        " VALUES ('20th-legislature-1st-regular-session', 1951, 308, '1950', 67023, 87822, 0, ?, '[]')",
        (MEMO,),
    )
    got = {m["number"]: m for m in store.get_ballot_measures(con, 1950)["result"]["measures"]}
    assert got[310]["not_on_ballot"] == "Ruled off ballot" and got[310]["yes"] is None and got[310]["passed"] is None
    assert "not_on_ballot" not in got[308]


def test_a_session_s_measures_take_the_memo_s_subject_kind_and_note_of_their_own_election(tmp_path):
    from azlex_tools.elections import council_elections, elections

    sdir = tmp_path / "1951" / "20th-legislature-1st-regular-session"
    sdir.mkdir(parents=True)

    def row(n, election, yes, no, desc):
        return {"number": n, "election": election, "yes": yes, "no": no, "passed": None if yes is None else yes > no,
                "votes_from": MEMO, "description": desc, "pages": []}  # fmt: skip

    memo = [
        row(100, "1950", 61196, 91067, "Liability of bank stockholders"),
        row(100, "1950 Special", 57201, 58001, "Legislature; membership"),
        row(310, "1950", None, None, "Workmen's compensation"),
    ]
    kinds = {"100": "constitutional amendment, initiated by petition",
             "100 Special": "constitutional amendment, referred by the Legislature", "310": "initiative"}  # fmt: skip
    extra = {"measure_kinds": json.dumps(kinds), "measure_notes": json.dumps({"310": "Ruled off ballot"})}
    (sdir / council_elections.OUT_NAME).write_text(elections.render(sdir, memo, extra))
    volume = [row(100, "1950 General", 61196, 91067, "A concurrent resolution"), *memo[1:]]
    (sdir / elections.OUT_NAME).write_text(elections.render(sdir, volume))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    assert index._index_session_measures(con, sdir, sdir.name, 1951) == 3
    got = con.execute("SELECT number, election, subject, kind, not_on_ballot FROM ballot_measures ORDER BY id").fetchall()
    assert got == [
        (100, "1950 General", "Liability of bank stockholders", "constitutional amendment, initiated by petition", None),
        (100, "1950 Special", "Legislature; membership", "constitutional amendment, referred by the Legislature", None),
        (310, "1950", "Workmen's compensation", "initiative", "Ruled off ballot"),
    ]


def test_every_measure_is_listed_past_five_hundred_rows():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, pages) VALUES (?,?,?,?,1,2,'[]')",
        [(f"s{y}", y, 100 + k, str(y - 1)) for y in range(1915, 2027) for k in range(5)],
    )
    got = store.get_ballot_measures(con)["result"]["measures"]
    assert len(got) == 560 and got[-1]["year"] == 2026


def test_a_number_two_elections_of_a_volume_share_keeps_its_act_on_the_measure_the_volume_printed():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "35th-legislature-1st-regular-session"
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, pages)"
        " VALUES (?,1981,100,?,?,?,?,?)",
        [(slug, "1980 General", 540605, 241625, "page OCR", '["session-laws/p1300"]'),
         (slug, "1980 Special", 185454, 60574, MEMO, "[]")],
    )  # fmt: skip
    con.execute(
        "INSERT INTO acts (session_slug, year, chapter, kind, path, page_first, page_last) VALUES"
        " (?, 1981, 'PROP-100', 'measure', 'x', 1, 1)",
        (slug,),
    )
    got = {m["election"]: m for m in store.get_ballot_measures(con, slug)["result"]["measures"]}
    assert got["1980 General"]["act"]["chapter"] == "PROP-100" and "act" not in got["1980 Special"]


def test_votes_a_human_reviewer_checked_replace_the_figures_as_read(tmp_path):
    from azlex_tools.elections import elections

    def row(n, election, yes, no):
        return {"number": n, "election": election, "yes": yes, "no": no, "passed": yes > no, "votes_from": "page OCR",
                "description": None, "pages": []}  # fmt: skip

    s17, s11 = "53rd-legislature-1st-regular-session", "50th-legislature-1st-regular-session"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for year, slug, rows in (
        # 2016's Prop 123: no 518,349 as the page OCR read it; 124 as read stands
        (2017, s17, [row(123, "2016 Special", 536365, 518349), row(124, "2016 Special", 719554, 302195)]),
        # 2010's Prop 112: the canvass's figures, before the recount
        (2011, s11, [row(112, "2010 General", 792697, 792825)]),
    ):
        sdir = tmp_path / str(year) / slug
        sdir.mkdir(parents=True)
        (sdir / elections.OUT_NAME).write_text(elections.render(sdir, rows))
        index._index_session_measures(con, sdir, slug, year)
    got = {r[0]: r[1:] for r in con.execute("SELECT number, yes, no, passed, votes_source FROM ballot_measures")}
    assert got[123][:3] == (536365, 516949, 1) and "518,349" in got[123][3] and "human reviewer" in got[123][3]
    assert got[124][:3] == (719554, 302195, 1) and got[124][3] == "page OCR"
    assert got[112][:3] == (792664, 792858, 0) and "792,697 yes and 792,825 no" in got[112][3]
    assert "recount" in got[112][3]


def test_a_description_read_from_the_canvass_furniture_is_not_shown():
    """2022's Prop 310 and 2016's Prop 123: the OCR read the canvass's county heading and compiler's line as the
    description. Not shown (description_source "unread"); the memo's subject stays."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "56th-legislature-1st-regular-session"
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, subject, description,"
        " votes_source, pages) VALUES (?, 2023, ?, '2022 General', 1, 2, 0, ?, ?, 'page OCR', '[]')",
        [(slug, 310, "Fire districts; funding; TPT increment",
          "Rating to taxation barefiteg Are dein dts VES Wiss mom Aes ALLL) “ 1x8 130 Tom nm ELE RL RAL * Where Yon"
          " Yuma TOTAL 2022 General Election - Nov 08, 2022 Compiled and Issued by the Arizona Secretary of"),
         (slug, 308, "Tuition; postsecondary education",
          "of the Constitution of the State of Arizona, Sections 16-648 and 19-126 of the Arizona Revised Statutes; and"
          " WHEREAS, Proposition 308 is an amendment to the Arizona Revised Statutes referred by the Le"),
         (slug, 309, "Voter identification; requirements",
          "Amending sections 16-579 and 16-584, Arizona Revised Statutes; relating to early voting in Maricopa")],
    )  # fmt: skip
    got = {m["number"]: m for m in store.get_ballot_measures(con, slug)["result"]["measures"]}
    assert (got[310]["description"], got[310]["description_source"]) == (None, "unread")
    assert (got[308]["description"], got[308]["description_source"]) == (None, "unread")
    assert got[310]["subject"] == "Fire districts; funding; TPT increment"
    assert got[309]["description_source"] == "printed results (OCR)"  # one county named: the measure's own words


def test_a_description_from_the_secretary_of_state_s_canvass_says_so():
    """2024's Prop 314: votes and wording both from the canvass file, with no printed page to check."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "57th-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, subject, description,"
        " votes_source, pages) VALUES (?, 2025, 314, '2024 General', 1949529, 1165237, 1, ?, ?, ?, '[]')",
        (slug, "Border; benefits; fentanyl; illegal entry",
         "Referred To The People By The Legislature Relating To Responses To Harms At The Border",
         "Secretary of State canvass (county sum) https://apps.azsos.gov/election/2024/ge/canvass/x.pdf"),
    )  # fmt: skip
    got = store.get_ballot_measures(con, slug)["result"]["measures"][0]
    assert got["description_source"] == "ballot wording (Secretary of State's canvass)"


def test_a_reprint_takes_its_contests_election_and_every_filter_lists_it():
    # the 1978 special session's volume prints the 1976 general's results under no heading the reader takes
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, pages)"
        " VALUES (?,?,?,?,?,?,?,'[]')",
        [
            ("33rd-legislature-1st-regular-session", 1977, 100, "1976", 368505, 190326, MEMO),
            ("33rd-legislature-2nd-special-session", 1978, 100, None, 368505, 190326, "page OCR"),
        ],
    )
    index._same_measures(con)
    assert con.execute("SELECT election FROM ballot_measures WHERE year = 1978").fetchone()[0] == "1976"
    for asked in ("1976", "1977", "1978", "33rd-legislature-1st-regular-session"):
        (m,) = store.get_ballot_measures(con, asked)["result"]["measures"]
        assert [p["year"] for p in m["also_printed"]] == [1978], asked


def test_asking_for_a_misread_number_says_whose_contest_answers():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, subject, pages)"
        " VALUES (?,?,?,?,?,?,?,?,'[]')",
        [
            ("35th-legislature-1st-regular-session", 1981, 300, "1980 General", 434162, 354421, MEMO, "Salaries"),
            ("35th-legislature-1st-regular-session", 1981, 800, "1980 General", 434162, 354421, "page OCR", None),
        ],
    )
    index._same_measures(con)
    (m,) = store.get_ballot_measures(con, number=800)["result"]["measures"]
    assert m["number"] == 300 and "misreading of Proposition 300" in m["note"]
    assert m["also_printed"][0]["number"] == 800 and m["also_printed"][0]["misread"] == ["number"]
    (m,) = store.get_ballot_measures(con, number=300)["result"]["measures"]
    assert "note" not in m


def test_a_reprints_election_reaches_the_resolution_it_was_and_the_measures_citation():
    # 1974's S.C.R. 1012 was put to the 1974 general; the 1976 1st special session's volume printed it again, as Prop 106,
    # under no election heading: the resolution's referred_as election and the reprint's citation take the memo's
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, pages)"
        " VALUES (?,?,?,?,?,?,?,'[]')",
        [
            ("32nd-legislature-1st-regular-session", 1975, 106, "1974", 225488, 237659, MEMO),
            ("32nd-legislature-1st-special-session", 1976, 106, None, 225488, None, "page OCR"),
        ],
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, measure_year, measure_number)"
        " VALUES (1, '31st-legislature-2nd-regular-session', 1974, 'resolution', 'SCR-1012', 'a', 1976, 106)"
    )
    index._same_measures(con)
    assert (store._referred(con, 1) or {}).get("election") == "1974"
    label = store._act_label(con, {"chapter": "PROP-106", "year": 1976, "session_slug": "32nd-legislature-1st-special-session"})
    assert label == "Proposition 106 (1974)"


def test_a_measure_asked_for_by_its_election_year_finds_the_reprint_that_now_names_that_election():
    # 1978's Proposition 100 (H.C.R. 2024, school district debt limits) is printed in the 1979 1st special session's
    # volume with no election heading; with the memo's election it answers a question about 1978
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "34th-legislature-1st-special-session"
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, votes_source, pages)"
        " VALUES (?,?,?,?,?,?,?,'[]')",
        [
            ("34th-legislature-1st-regular-session", 1979, 100, "1978", 173163, 312919, MEMO),
            (slug, 1979, 100, None, 173163, 312919, "page OCR"),
        ],
    )
    con.execute(
        f"INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, '{slug}', 1979, 'measure', 'PROP-100', 'a')"
    )
    assert store._measure_filed_next_year(con, 1978, "PROP-100", None)[0] == []
    index._same_measures(con)
    rows, why = store._measure_filed_next_year(con, 1978, "PROP-100", None)
    assert [r["session_slug"] for r in rows] == [slug] and why and why["code"] == "redirected"
