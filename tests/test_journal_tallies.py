from azlex_tools.journals import journal_tallies as jt


def test_the_three_forms_of_a_tally():
    """Lines as the Tesseract cache reads the histories of bills (1962 House, 1964 Senate, 1992 House)."""
    assert jt.tally("Third Reading, passed 64 ayes, 15 nays, 1 not voting.....117, 118") == (64, 15, 1)
    assert jt.tally("Third reading, passed, ayes 25, noes 2, not voting 1...") == (25, 2, 1)
    assert jt.tally("Third Reading--passed amended, 44-9-7 ......................") == (44, 9, 7)
    assert jt.tally("Received from Senate, passed 27 ayes, 1 not voting. .................. 127") == (27, 0, 1)
    # the excused and absent count with not voting (1988 Senate journal)
    assert jt.tally("Passed by House, ayes 49, noes 1, not voting 5, excused 5 .") == (49, 1, 10)
    assert jt.tally("3/10 Passed by House, ayes 48, noes 5, not voting 7") == (48, 5, 7)


def test_two_roll_calls_the_columns_ran_together():
    line = "Third Reading, passed, 42 ayes, 12 nays, 6 not voting Senate passed, 27 ayes, 1 nay, 2 not"
    got = jt.tallies(line)
    assert [t[:3] for t in got] == [(42, 12, 6), (27, 1, 0)]
    assert jt.voter(line[got[0][4] : got[1][4]], "house") == "senate"


def test_the_chamber_that_voted():
    assert jt.voter("Received from Senate, passed 27 ayes", "house") == "senate"
    assert jt.voter("Passed by House on final reading, ayes 42", "senate") == "house"
    assert jt.voter("Senate passed amended, 29-0-1", "house") == "senate"
    assert jt.voter("Third reading, passed, ayes 28", "senate") == "senate"


def _page(lines):
    return "\n".join(lines)


def test_a_history_s_tallies_by_bill():
    pages = [
        (725, _page(["INDEX TO HOUSE JOURNAL", "HOUSE BILL 1, by Mr. Barr", "Third Reading, passed 64 ayes, 15 nays, 1 not voting.....117, 118",
                     "Received from Senate, passed 27 ayes, 1 not", "voting ......... 301",
                     "HOUSE BILL 2, by Mr. Hays", "Third Reading, lost by standing vote, 27 ayes, 38 nays"])),
    ]  # fmt: skip
    got = jt.history_tallies(pages, 1962, "house")
    assert [(g["bill"], g["chamber"], g["yes"], g["no"], g["nv"], g["page"]) for g in got] == [
        ("HB1", "house", 64, 15, 1, 117),
        ("HB1", "senate", 27, 0, 1, 301),
    ]


def test_a_history_line_against_the_floor_votes():
    vote = {"chamber": "house", "bill": "HB1", "yes": 64, "no": 15, "nv": 1, "page": 117, "notes": []}
    other = {"chamber": "house", "bill": "HB35", "yes": 0, "no": 2, "nv": 1, "page": 119, "notes": ["yes count read 1, 77 named"]}
    lines = [
        {"bill": "HB1", "chamber": "house", "motion": "third reading", "yes": 64, "no": 15, "nv": 1, "page": 117},
        {"bill": "HB35", "chamber": "house", "motion": "third reading", "yes": 77, "no": 2, "nv": 1, "page": 119},
        {"bill": "HB9", "chamber": "house", "motion": "third reading", "yes": 70, "no": 0, "nv": 10, "page": None},
    ]
    got = jt.match(lines, [vote, other])
    assert [r["kind"] for r in got["lines"]] == ["confirmed", "differs", "no vote"]
    assert jt.count_read(other)
    r = {**got["lines"][1], "journal": "house", "history_page": 733}
    assert jt.note(r) == "the House journal's history of bills (p. 733) prints 77-2-1; the day page 0-2-1"


def test_a_tally_the_history_read_in_part():
    vote = {"chamber": "house", "bill": "HB2119", "yes": 47, "no": 7, "nv": 6, "page": 625, "notes": []}
    line = {"bill": "HB2119", "chamber": "house", "motion": "final", "yes": 47, "no": 7, "nv": 0, "page": None}
    assert [r["kind"] for r in jt.match([line], [vote])["lines"]] == ["partly read"]


def test_a_session_s_checks_go_on_its_floor_votes(tmp_path):
    """floor-vote-history.md as written, read back, and set as floor_votes.history_check by chamber, date, bill, page
    and counts (the excused counted with not voting)."""
    import sqlite3

    from azlex_tools import index

    sdir = tmp_path / "1985" / "37th-legislature-1st-regular-session"
    sdir.mkdir(parents=True)
    checks = [
        {"chamber": "house", "date": "1985-01-17", "bill": "HB2067", "page": 47, "yes": 57, "no": 0, "nv": 3,
         "kind": "confirmed", "note": "confirmed by the House journal's history of bills (p. 943)"},
        {"chamber": "house", "date": "1985-04-15", "bill": "SB1055", "page": 498, "yes": 55, "no": 0, "nv": 5,
         "kind": "differs", "note": "the House journal's history of bills (p. 1080) prints 55-0-4; the day page 55-0-5"},
    ]  # fmt: skip
    (sdir / jt.OUT_NAME).write_text(jt.render_session(sdir, checks))
    assert jt.load_session(sdir / jt.OUT_NAME) == checks
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for date, bill, page, yes, no, nv, exc in (
        ("1985-01-17", "HB2067", 47, 57, 0, 3, None),
        ("1985-04-15", "SB1055", 498, 55, 0, 4, 1),
    ):
        con.execute(
            "INSERT INTO floor_votes (session_slug, year, chamber, date, measure, yes, no, not_voting, excused, page)"
            " VALUES (?, 1985, 'house', ?, ?, ?, ?, ?, ?, ?)",
            (sdir.name, date, bill, yes, no, nv, exc, page),
        )
    assert index.index_history_checks(con, tmp_path, lambda _: None) == {"confirmed": 1, "differs": 1, "unplaced": 0}
    assert [r[0] for r in con.execute("SELECT history_check FROM floor_votes ORDER BY id")] == [c["note"] for c in checks]


def test_the_other_chamber_s_votes_in_an_entry():
    """1962 Senate journal p. 887, SB 71: the House's actions as a "House Action:" paragraph, their third reading the
    House's; a Senate-sized tally a House history prints as its own (1963 HB 73, 27-0-1) is the Senate's."""
    pages = [
        (887, _page(["INDEX TO SENATE JOURNAL", "SENATE BILL NO. 71, by Majority of Committee on Judiciary,",
                     "Third reading, passed, ayes 21, noes 6 not voting 1.",
                     "House Action: 2/28 received from Senate; first reading,",
                     "3/17 Third reading, passed 60 ayes, 6 nays, 14 not",
                     "voting; 3/19 Senate concurred in House amendments",
                     "SENATE BILL NO. 72, by Senators Goff and Thompson, fees",
                     "Third reading, passed, ayes 25, noes 2, not voting 1"])),
    ]  # fmt: skip
    got = jt.history_tallies(pages, 1962, "senate")
    assert [(g["bill"], g["chamber"], g["yes"]) for g in got] == [
        ("SB71", "senate", 21),
        ("SB71", "house", 60),
        ("SB72", "senate", 25),
    ]
    assert jt.placed("house", 28, 1963) == "senate"
    assert jt.placed("senate", 80, 1963) == "house"
    assert jt.placed("senate", 95, 1963) is None
    assert jt.placed("house", 55, 1985) == "house"  # a House tally whose not voting the OCR lost


def test_a_tally_out_of_the_chamber_s_range_or_of_another_motion_is_noted_nowhere():
    third = {
        "chamber": "senate",
        "bill": "SB71",
        "motion": "third reading",
        "yes": 21,
        "no": 6,
        "nv": 0,
        "page": 255,
        "notes": [],
    }
    lines = [
        {"bill": "SB71", "chamber": "senate", "motion": "final", "yes": 21, "no": 2, "nv": 5, "page": None, "year": 1962},
        {"bill": "SB71", "chamber": "senate", "motion": "third reading", "yes": 9, "no": 1, "nv": 0, "page": None, "year": 1962},
    ]
    assert [r["kind"] for r in jt.match(lines, [third])["lines"]] == ["no vote", "chamber uncertain"]


def test_only_the_history_s_pages_are_read():
    """The 1975-1977 House journals bind the index at the front, their days after it: no day page is a history."""
    from azlex_tools.journals import journal_chapters as jc

    pages = [(5, "INDEX TO HOUSE JOURNAL"), (6, "no head read"), (7, "7 INDEX TO HOUSE JOURNAL"),
             (40, "SENATE BILL 1039, passed amended by a vote of 26 ayes, 4 nays"),
             (1078, "1078 HOUSE HISTORY OF SENATE BILLS")]  # fmt: skip
    assert jc.history_pages(pages) == {5, 6, 7, 1078}


def test_heads_a_history_reads_and_the_one_it_loses():
    """The 1986 Senate journal's history of House bills prints each by its title ("HOUSE BILL 2029, state treasurer;
    pooled investment fund"); a resolution's entry is its own; a second first reading is the next entry's, its head
    lost to the OCR (1995 House p. 676, after HOUSE BILL 2194)."""
    from azlex_tools.journals import journal_chapters as jc

    assert jc._HEAD.match("HOUSE BILL 2029, state treasurer; pooled investment fund")
    assert not jc._HEAD.match("BILL 2007, state treasurer")  # no chamber: a sentence, not a head
    m = jc._OTHER_HEAD.match("SENATE CONCURRENT RESOLUTION 1002, by Senators Hill,")
    assert m and jc.other_measure(m) == "SCR1002"
    pages = [(676, _page(["HISTORY OF HOUSE BILLS", "HOUSE BILL 2194, by Representatives Bowers -- aquifer",
                          "1-12 First Reading--referred to Rules, Env, NRA", "Held in Committees",
                          "1-1 First Reading--referred to Rules, Env", "2-28 Third Reading (Consent Calendar)--passed, 58-0-2",
                          "SENATE CONCURRENT RESOLUTION 1002, by Senators Hill", "Third Reading--passed, 57-1-2",
                          "HOUSE BILL 2195, by Representative Bowers", "First Reading", "Third Reading--passed, 50-5-5"]))]  # fmt: skip
    got = jt.history_tallies(pages, 1995, "house")
    assert [(g["bill"], g["yes"]) for g in got] == [("SCR1002", 57), ("HB2195", 50)]


def test_roll_calls_the_histories_list_each_once():
    """A House roll call both journals' histories print is one; the day pages' votes on the bill match as many."""
    vote = {"chamber": "house", "bill": "HB2011", "yes": 47, "no": 2, "nv": 11, "page": 99, "motion": "third reading"}

    def line(journal, yes, kind):
        return {"bill": "HB2011", "chamber": "house", "motion": "third reading", "yes": yes, "no": 2, "nv": 11,
                "kind": kind, "vote": vote if kind != "no vote" else None, "journal": journal}  # fmt: skip

    results = [
        {"slug": "s", "chamber": "house", "votes": [vote], "lines": [line("house", 47, "confirmed")]},
        {"slug": "s", "chamber": "senate", "votes": [vote], "lines": [line("senate", 46, "no vote")]},
    ]
    assert jt.unique_roll_calls(results)[("s", "house")] == {"unique": 1, "matched": 1, "skipped": 0}
