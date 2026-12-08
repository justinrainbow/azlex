"""Joins a human reviewer found wrong on the 1204 index: measures' ballot numbers, bills of measure reprints, two
acts of one bill, and resolutions carrying another document's bill number."""

import sqlite3

from azlex_tools import index

LOG = lambda *a: None  # noqa: E731


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    return con


def _measures(con, slug, year, rows):
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, note_election)"
        " VALUES (?, ?, ?, 'measure', ?, ?, 'general', ?, ?)",
        [(aid, slug, year, ch, f"p/{aid}", f"{year}-06-01", note) for aid, ch, note in rows],
    )


def _ballot(con, slug, year, rows):
    con.executemany(
        "INSERT INTO ballot_measures (id, session_slug, year, number, election, yes, no, passed, pages, same_as)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(bid, slug, year, *r) for bid, *r in rows],
    )


def test_a_measures_ballot_number_is_the_first_of_its_chapter_and_its_election_decides_a_shared_number():
    con = _con()
    s6, s7, s35 = "6th-legislature-regular-session", "7th-legislature-regular-session", "35th-legislature-1st-regular-session"
    # Laws 1923: two elections of 1922 both numbered 100 and 102, all rejected; 104 only at the special election
    _measures(con, s6, 1923, [(970, "BALLOT-100-101", None), (973, "BALLOT-104-105", None), (1066, "MEASURE-1", None)])
    _ballot(
        con,
        s6,
        1923,
        [
            (51, 100, "1922 Special", 12033, 24422, 0, "[]", None),
            (52, 100, "1922", 22130, 24688, 0, "[]", None),
            (55, 104, "1922 Special", 7487, 25602, 0, "[]", None),
        ],
    )
    _measures(con, s7, 1925, [(1082, "BALLOT-100-101", None)])
    _ballot(con, s7, 1925, [(62, 100, "1924", 8779, 34602, 0, "[]", None)])
    # Laws 1981 prints the 1980 general election's Prop 103 (p. 1320); the special election had a 103 too, approved
    _measures(con, s35, 1981, [(9583, "PROP-103", None), (9585, "PROP-105", None)])
    _ballot(
        con,
        s35,
        1981,
        [
            (300, 103, "1980 General", 318144, 451676, 0, '["session-laws/p1320"]', None),
            (301, 103, "1980 Special", 1, 0, 1, "[]", None),
            (302, 105, "1980 General", 2, 1, 1, '["session-laws/p1322"]', None),
            (303, 105, "1980 Special", 2, 1, 1, "[]", None),
        ],
    )
    # a note naming the election decides between two approved contests of one number
    s8 = "8th-legislature-2nd-special-session"
    _measures(con, s8, 1927, [(1327, "BALLOT-100-101-102-103", "1927 Special")])
    _ballot(
        con,
        s8,
        1927,
        [(523, 100, "1925 Special", 11879, 9078, 1, "[]", None), (524, 100, "1927 Special", 9377, 3191, 1, "[]", None)],
    )
    index.fix_measure_effective(con, LOG)
    got = {r[0]: r[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_note FROM acts ORDER BY id")}
    assert got[970][:2] == ("rejected", None) and "1922 Special or 1922 election:" in got[970][2]
    assert got[973][:2] == ("rejected", None) and "(7,487 yes, 25,602 no)" in got[973][2]
    assert got[1082][:2] == ("rejected", None) and "1924 election (8,779 yes" in got[1082][2]
    # the volume's count of measures, no ballot number: no result found, so not taken as approved
    assert got[1066][:2] == (None, None) and "not known" in got[1066][2]
    assert got[9583][:2] == ("rejected", None) and "1980 General" in got[9583][2]
    assert got[9585][:2] == ("proclamation", "1980-11-04")  # the general election's day, not 1980-01-01
    assert got[1327][:2] == ("proclamation", "1927-01-01") and "1927 Special election" in got[1327][2]


def _acts(con, rows):
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, signed_date, units_total, path)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(*r, f"p/{r[0]}") for r in rows],
    )


def test_a_measure_reprint_is_not_the_act_of_its_bill_number(tmp_path):
    from azlex_tools.bill_status import bill_status_fiscal_notes as fn

    con = _con()
    s = "54th-legislature-1st-regular-session"
    _acts(
        con,
        [
            # Prop 305 of 2018, printed in the 2019 volume: Laws 2017 ch. 139 (SB 1431) again, under its bill
            (23821, s, 2019, "measure", "PROP-305", "SB1431", "2017-04-06", 6),
            # 2019's SJR 1001: chaptered (ch. 2) and printed with the resolutions
            (23582, s, 2019, "act", "2", "SJR1001", "2019-01-31", 2),
            (23827, s, 2019, "resolution", "SJR-1001", "SJR1001", "2019-01-31", 2),
        ],
    )
    note = {"title": "x", "sponsor": None, "status": None, "requested_by": None, "prepared_by": None, "revised": False}
    rows = [
        {"bill": b, **note, "text": "t", "file": f"{b}.pdf", "url": f"https://example.invalid/{b}.pdf"}
        for b in ("SB1431", "SJR1001")
    ]
    d = tmp_path / "2019" / s
    d.mkdir(parents=True)
    (d / fn.OUT_NAME).write_text(fn.render(s, 2019, rows, "fiscal"))
    index.index_fiscal_notes(con, tmp_path, LOG)
    got = dict(con.execute("SELECT bill, act_id FROM fiscal_notes"))
    assert got == {"SB1431": None, "SJR1001": 23827}


def test_of_two_acts_of_one_bill_the_one_signed_first_on_or_after_the_record_else_none():
    con = _con()
    s52, s54 = "20th-legislature-2nd-regular-session", "21st-legislature-2nd-regular-session"
    s01 = "45th-legislature-1st-regular-session"
    _acts(
        con,
        [
            (3681, s52, 1952, "act", "3", "HB12", "1952-02-26", 1),
            (3709, s52, 1952, "act", "55", "HB12", "1952-03-18", 2),
            (4073, s54, 1954, "act", "64", "SB1", None, 0),  # the stub: no approval, no sections
            (4112, s54, 1954, "act", "appendix-a", "SB1", "1954-03-24", 596),
            (17137, s01, 2001, "act", "8", "SB1007", "2001-03-14", 3),
            (17333, s01, 2001, "measure", "PROP-301", "SB1007", None, 5),
        ],
    )
    hb12, sb1, sb1007 = index._BillActs(con, s52), index._BillActs(con, s54), index._BillActs(con, s01)
    assert hb12.get("HB12", "1952-02-08") == 3681 and hb12.get("HB12", "1952-02-25") == 3681
    assert hb12.get("HB12", "1952-03-07") == 3709 and hb12.get("HB12", "1952-03-12") == 3709
    assert hb12.get("HB12") is None and "HB12" not in hb12  # undated: either, so neither
    assert hb12.get("HB12", "1952-04-01") is None  # after both
    assert sb1.get("SB1") == 4112 and sb1.get("SB1", "1954-01-20") == 4112
    assert sb1007.get("SB1007") == 17137


def test_a_resolutions_bill_is_its_own_number_not_a_bill_its_heading_names():
    rb = index._resolution_bill
    # 1948's HCR 9 "requesting the return of House Bill No. 4": HB 4's vetoes are not its
    assert rb("HCR-9", "HB4", "heading") == ("HCR9", "the resolution's number")
    assert rb("HR-2001", "HB1", "heading") == ("HR2001", "the resolution's number")
    assert rb("HCM-2006", "SB2183", "heading") == ("HCM2006", "the resolution's number")  # a bill of Congress
    assert rb("SJR-1001", "SJR1001", "heading") == ("SJR1001", "heading")
    assert rb("HJM-2", None, None) == ("HJM2", "the resolution's number")
    assert rb("1", "HB7", "heading") == (None, None)
