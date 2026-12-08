"""A staff summary filed under one bill's name that is another bill's (index._summary_of_another)."""

import sqlite3

import pytest

from azlex_tools import index

SLUG = "45th-legislature-1st-regular-session"


@pytest.fixture
def con():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    bills = {  # measure: (prime sponsors, short title)
        "SB1211": (["Bee", "McClure"], "PSPRS; fire fighters; asset transfers"),
        "SB1212": (["Smith"], "statewide technology account; uses"),
        "HB2175": (["Wong"], "international development authority; technical"),
        "HB2526": (["Wong", "Nichols"], "resource technology zones; tax incentives"),
        "SCR1003": (["Hartley"], "veterans' property tax exemption"),
        "SB1188": (["Hartley"], "veterans' property tax exemption amounts"),
        "HB2544": (["Cardamone"], "death penalty; mentally incompetent persons"),
        "SB1266": (["Conner"], "DEQ; backflow control"),
        "SB1277": (["Kaites"], "sexual predators"),
    }
    for bill, (primes, title) in bills.items():
        for name in primes:
            con.execute(
                "INSERT INTO sponsors (session_slug, year, measure, name, role) VALUES (?, 2001, ?, ?, 'prime')",
                (SLUG, bill, name),
            )
        con.execute("INSERT INTO bill_versions (session_slug, year, bill, title) VALUES (?, 2001, ?, ?)", (SLUG, bill, title))
    return con


def _sheet(bill, title, text):
    return {"bill": bill, "title": title, "text": text}


def test_the_sponsor_line_names_the_measure_it_is_of(con):
    r = _sheet("SB1266", "sexual predators", "Bill summary for SB 1277 sexual predators Sponsor: Kaites ...")
    assert index._summary_of_another(con, SLUG, r) == "SB1277"


def test_the_headings_measure_counts_not_one_the_text_cites_later(con):
    # 2001: h.sb1212_3-15-01_eut.doc.htm is "SB 1211 PSPRS fire fighters ... Sponsors: Bee ... As Passed the House HB 2239"
    r = _sheet("SB1212", "PSPRS fire fighters; asset transfers",
               "House of Representatives SB 1211 PSPRS fire fighters; asset transfers Sponsors: Bee, McClure, Graf, et al"
               " As Passed the House HB 2239 allows fire districts ...")  # fmt: skip
    assert index._summary_of_another(con, SLUG, r) == "SB1211"


def test_a_sponsor_of_both_leaves_it_to_the_title_compared_loosely(con):
    # 1999 h.hb2526.itt.htm: "HB 2175 International development authority ; technical correction", Sponsor: Wong
    r = _sheet("HB2526", "International development authority ; technical correction",
               "HB 2175 International development authority ; technical correction Sponsor: Wong ...")  # fmt: skip
    assert index._summary_of_another(con, SLUG, r) == "HB2175"


@pytest.mark.parametrize(
    "bill, title, text",
    [
        # its own title, a companion bill named: a resolution's sheet stays (SCR1003 and SB1188, 2001)
        ("SCR1003", "veterans property tax exemption", "SCR 1003 ... companion SB 1188 ..."),
        ("SCR1003", "veterans property tax exemption", "SB 1188 veterans property tax exemption ..."),
        # a misprinted number of its own (1998 HB2544's "HB 1544"): no such bill, stays
        ("HB2544", "death penalty; mentally incompetent persons", "HB 1544 death penalty; mentally incompetent persons"),
        # the sponsor a prime of its own measure only: stays, whatever the title
        ("SB1212", "PSPRS fire fighters; asset transfers", "SB 1211 PSPRS fire fighters Sponsor: Smith"),
    ],
)
def test_a_sheet_of_its_own_bill_stays(con, bill, title, text):
    assert index._summary_of_another(con, SLUG, _sheet(bill, title, text)) is None
