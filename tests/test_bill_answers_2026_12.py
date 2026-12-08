"""Bill answers for the December 2026 release: version order, titles without journal cross-references, ISO veto
days, committee votes' heading notes and engrossed PDFs' short titles; each from real rows or text."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.bill_status import bill_texts
from azlex_tools.journals import bill_histories, committee_minutes


def _mem() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


def test_a_senate_bills_senate_engrossed_version_comes_before_its_house_one():
    # 1999 SB1298 as held: introduced, House engrossed, Senate engrossed (the House capture is the later one, but the
    # Senate version was printed first); a House bill keeps House before Senate
    con = _mem()
    slug = "44th-legislature-1st-regular-session"
    for bill, version, ts in [("SB1298", "p", "20010309024105"), ("SB1298", "h", "20010427065443"),
                              ("SB1298", "s", "20010308170200"), ("SB1298", "c", "20010101000000"),
                              ("HB2081", "s", "20010101000000"), ("HB2081", "h", "20010202000000"),
                              ("HB2081", "p", "20010303000000")]:  # fmt: skip
        con.execute(
            "INSERT INTO bill_versions (session_slug, year, bill, version, timestamp) VALUES (?, 1999, ?, ?, ?)",
            (slug, bill, version, ts),
        )
    got = store.get_bill_versions(con, "SB1298", 1999)["result"]["versions"]
    assert [v["version"] for v in got] == ["p", "s", "h", "c"]
    got = store.get_bill_versions(con, "HB2081", 1999)["result"]["versions"]
    assert [v["version"] for v in got] == ["p", "h", "s"]


def test_a_historys_short_title_drops_the_journals_cross_references(tmp_path):
    # rows of 2017's and 2024's bill-sponsors.md as written from the House journal's history of bills
    p = tmp_path / bill_histories.OUT_NAME
    p.write_text(
        '---\nkind: "bill-sponsors"\nsession: "53rd-legislature-1st-regular-session"\nyear: 2017\n---\n'
        "| HB2006 | house | 612 | Cardenas | house | prime | elderly homeowners; class six property  - See HB 2028;"
        " SB 1475, Ch 222 |\n"
        "| HCR2024 | house | 1186 | Kolodin | house | prime | jury trials; administrative proceedings - See HB 2388 |\n"
        "| HB2001 | house | 1 | Smith | house | prime | groundwater pumping; measuring; reporting - .Identical to SB 1314 |\n"
        "| HB2002 | house | 2 | Smith | house | prime | AHCCCS; dental services; Native Americans - see HB's 2052 and"
        " 2727 |\n"
    )
    _, rows = bill_histories.load_session(p)
    assert [r["title"] for r in rows] == [
        "elderly homeowners; class six property",
        "jury trials; administrative proceedings",
        "groundwater pumping; measuring; reporting",
        "AHCCCS; dental services; Native Americans",
    ]
    # a strike-everything's new title is the measure's own, and stays
    assert bill_histories.short_title("water adequacy provisions - now: water provisions; adequacy") == (
        "water adequacy provisions - now: water provisions; adequacy"
    )
    # the writer drops them as it reads a head
    names, title = bill_histories.head_parts("Representative Cardenas - elderly homeowners; class six property  - See HB 2028")
    assert bill_histories.short_title(title) == "elderly homeowners; class six property"


def test_a_veto_row_carries_its_letters_date_as_a_day():
    # 2000's letters as read ("April 7 2000"), and a vetoed bill printed in full in 1939 with no letter's date
    con = _mem()
    slug = "44th-legislature-2nd-regular-session"
    for bill, date in [("HB2053", "April 7 2000"), ("HB2150", "April 28 2000"), ("HB2999", "February 30 2000")]:
        con.execute(
            "INSERT INTO vetoes (session_slug, year, kind, bill, date, addressee, line_item, pages)"
            " VALUES (?, 2000, 'letter', ?, ?, 'Dear Speaker Groscost', 0, '[]')",
            (slug, bill, date),
        )
    con.execute(
        "INSERT INTO vetoes (session_slug, year, kind, bill, pages) VALUES"
        " ('14th-legislature-1st-regular-session', 1939, 'bill_printed', 'HB1', '[]')"
    )
    rows = store.get_vetoes(con, 2000, include_summaries=False)["result"]["vetoes"]
    assert [(r["date"], r["day"]) for r in rows] == [
        ("April 7 2000", "2000-04-07"),
        ("April 28 2000", "2000-04-28"),
        ("February 30 2000", None),
    ]
    (row,) = store.get_vetoes(con, 1939, include_summaries=False)["result"]["vetoes"]
    assert row["date"] is None and row["day"] is None


# the Senate Government Committee's minutes of February 11, 2026 and Natural Resources' of March 24, 2026, as printed
_GOV_2026 = (
    "ARIZONA STATE SENATE 57th LEGISLATURE SECOND REGULAR SESSION MINUTES OF COMMITTEE ON GOVERNMENT DATE: February "
    "11, 2026 TIME: 9:00 A.M. ROOM: SHR 1 CHAIRMAN: Senator Jake Hoffman VICE-CHAIRMAN: Senator Wendy Rogers ANALYST: "
    "Anna Nguyen ATTENDANCE BILLS Committee Members Pr Ab Ex Bill Number Disposition Senator Bravo X SB 1433 DP "
    "Senator Diaz X SB 1434 DP Senator Farnsworth X SB 1435 DPA Senator Kavanagh X SB 1567 DPA Senator Kuby X SB 1571 "
    "HELD Senator Mesnard* X SB 1686 DP Senator Rogers, Vice-Chairman X SB 1745 DPA Senator Hoffman, Chairman X SCR "
    "1024 DP SCR 1025 DP Committee on Government 2 February 11, 2026 Chairman Hoffman called the meeting to order at "
    "9:22 a.m. and attendance was taken. CONSIDERATION OF BILLS SB 1571 – school districts budgets; two years – HELD "
    "Senator Hoffman announced that SB 1571 would be HELD. SB 1745 – local excise taxes; rate limit – (continued) "
    "Molly Graver, Finance Committee Research Analyst, explained SB 1745 and the 2-page Hoffman amendment to SB 1745 "
    "dated 02/09/2026 at 3:52 p.m. (Attachment A). Committee on Government 3 February 11, 2026 Chairman Hoffman "
    "announced the vote would be taken for the following bills: Senate Bills 1745, 1686 and 1567. SB 1745 – local "
    "excise taxes; rate limit – DO PASS AMENDED (continued) Senator Rogers moved SB 1745 receive a DO PASS "
    "recommendation. Senator Rogers moved the 2-page Hoffman amendment to SB 1745 dated 02/09/2026 at 3:52 p.m. "
    "(Attachment A) be ADOPTED. The motion CARRIED by voice vote. Senator Rogers moved SB 1745 AS AMENDED be returned "
    "with a DO PASS recommendation. The motion CARRIED with a roll call vote of 4-3-0 (Attachment 1)."
)
_NR_2026 = (
    "ARIZONA STATE SENATE 57TH LEGISLATURE SECOND REGULAR SESSION MINUTES OF COMMITTEE ON NATURAL RESOURCES DATE: "
    "March 24, 2026 TIME: 1:30 P.M. ATTENDANCE BILLS Committee Members Pr Ab Ex Bill Number Disposition Senator "
    "Carroll X HB 2014 DPA Senator Gabaldón X HB 2055 DP Senator Gowan X HB 2145 FAILED HB 2787 DP HCR 2038 HELD "
    "Committee on Natural Resources 2 March 24, 2026 Chairman Shope called the meeting to order at 1:44 p.m. and "
    "attendance was noted. CONSIDERATION OF BILLS HCR 2038 – Colorado River; seven-state agreement – HELD Chairman "
    "Shope announced that HCR 2038 would be HELD. HB 2787 – federal nullification; Mexican wolf; reintroduction – DO "
    "PASS Skylin Flores, Natural Resources Committee Research Intern, explained HB 2787. Senator Dunn moved that HB "
    "2787 receive a DO PASS recommendation. The motion CARRIED with a roll call vote of 4-3-1 (Attachment 1). HB 2055 "
    "– brackish groundwater recovery program – FAILED* Skylin Flores, Natural Resources Committee Research Intern, "
    "explained HB 2055. Senator Dunn moved that HB 2055 receive a DO PASS recommendation. The motion FAILED with a "
    "roll call vote of 2-4-2 (Attachment 2)."
)


def test_a_vote_under_another_bills_heading_is_noted_only_where_the_table_does_not_bear_it_out():
    # SB1745's motion names it and the table records SB1745 DPA: SB1571's heading (held) before it is nothing to note
    (v,) = committee_minutes.votes(_GOV_2026)
    assert (v["bill"], v["recommendation"], v["counts"], v["notes"]) == ("SB1745", "DPA", [4, 3, 0], [])
    # HB2055's motion failed where the table prints DP (it passed on reconsideration): the heading is kept, in words
    first, second = committee_minutes.votes(_NR_2026)
    assert (first["bill"], first["notes"]) == ("HB2787", [])
    assert (second["bill"], second["outcome"]) == ("HB2055", "failed")
    assert second["notes"] == ["the minutes print this vote under the heading of HB2787"]


def test_an_engrossed_pdfs_short_title_under_its_label_is_read(tmp_path, monkeypatch):
    # the first lines of the engrossed PDFs as pdf_text reads them
    body = "\nHouse of Representatives\nFifty-seventh Legislature\nSecond Regular Session\n2026\nHOUSE BILL 2116\nAN ACT\n"
    texts = {
        # 57leg_2R HB2116H.pdf
        "HB2116H.pdf": "House Engrossed\nappropriation; Colorado River litigation fund\nState of Arizona" + body,
        # 55leg_2R HB2181H.pdf: a strike-everything's new title under the reference title
        "HB2181H.pdf": "House Engrossed\ntechnical correction; game; fish; facilities\n(now: game and fish; taking wolves)\n"
        "State of Arizona" + body,
        # 57leg_1R HB2611S.pdf: a note over the label
        "HB2611S.pdf": "*Sponsorship has changed since the bill was introduced\nSenate Engrossed House Bill\naggravated "
        "assault; accomplices; classification\nState of Arizona" + body,
        # 49leg_2R hb2116h.pdf prints none; 52leg_1R sb1330s.pdf a stray period
        "hb2116h.pdf": "House Engrossed\nState of Arizona" + body,
        "sb1330s.pdf": "Senate Engrossed\n.\nState of Arizona" + body,
    }
    monkeypatch.setattr(bill_texts, "pdf_text", lambda p: texts[p.name])
    got = {}
    for name in texts:
        (tmp_path / name).write_bytes(b"")
        r = bill_texts.parse_file(tmp_path / name)
        assert r is not None
        got[name] = r["title"]
    assert got == {
        "HB2116H.pdf": "appropriation; Colorado River litigation fund",
        "HB2181H.pdf": "technical correction; game; fish; facilities",
        "HB2611S.pdf": "aggravated assault; accomplices; classification",
        "hb2116h.pdf": None,
        "sb1330s.pdf": None,
    }


def test_an_undated_veto_letter_says_so():
    # Laws 2007 vol. 2 p. 719: the SB 1019 letter's letterhead prints "DATE"
    con = _mem()
    con.execute(
        "INSERT INTO vetoes (session_slug, year, kind, bill, date, line_item, subject, pages) VALUES"
        " ('48th-legislature-1st-regular-session', 2007, 'letter', 'SB1019', NULL, 0,"
        " 'date: none read, the letterhead prints \"DATE\" where its date would be', '[]')"
    )
    out = store.get_vetoes(con, 2007, include_summaries=False)
    assert out["result"]["vetoes"][0]["day"] is None
    assert any(c["text"].startswith("SB1019: the letter's date is not read") for c in out["caveats"])
