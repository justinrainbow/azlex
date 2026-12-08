"""A Wayback snapshot filed under year Y but captured after the next session's laws took effect may hold the next
year's text: 13-3112's 2010 snapshot, captured 2011-07-29, carries Laws 2011 ch. 85 (effective 2011-07-20)."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


@pytest.fixture()
def con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(2010,), (2012,)])
    rows = [
        ("13-3112", 2010, "20110729110749"),  # after Laws 2011 ch. 85 took effect
        ("13-3112", 2012, "20130101000000"),
        ("13-3113", 2010, "20110729110749"),  # same capture date, but no 2011 act touched it
        ("13-3114", 2010, "20110719000000"),  # touched in 2011, captured the day before it took effect
    ]
    for sec, year, ts in rows:
        con.execute(
            "INSERT INTO section_versions (section, title, compilation_year, path, source, wayback_timestamp, body_z)"
            " VALUES (?, 13, ?, ?, 'wayback', ?, ?)",
            (sec, year, f"{sec}/{year}", ts, index.z(f"# {sec}")),
        )
    for sec in ("13-3112", "13-3113", "13-3114"):
        years = sorted({y for s, y, _ in rows if s == sec})
        con.execute("INSERT INTO sections VALUES (?, 13, ?, NULL, NULL)", (sec, json.dumps(years)))
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s11', 2011, 'Regular', '2011-07-20', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (1, 's11', 2011, 'act', '85', 'HB2146', 'a1', '2011-07-20')"
    )
    for sec in ("13-3112", "13-3114"):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, section, action, confidence) VALUES (1, '1', ?, 'amend', 'high')",
            (sec,),
        )
    return con


def late(caveats):
    return [c for c in caveats if c["code"] == "snapshot_gap" and "was captured on" in c["text"]]


def test_a_capture_after_the_next_session_took_effect_is_flagged(con):
    r = store.get_section(con, "13-3112", compilation_year=2010)
    [c] = late(r["caveats"])
    assert c["captured"] == "2011-07-29" and [a["chapter"] for a in c["acts"]] == ["85"]
    assert "Laws 2011, ch. 85" in c["text"] and "2011 text" in c["text"]
    d = store.diff_section(con, "13-3112", 2010, 2012)
    assert len(late(d["caveats"])) == 1
    assert len(late(store.get_section_history(con, "13-3112")["caveats"])) == 1


def test_untouched_or_earlier_captures_are_not(con):
    assert not late(store.get_section(con, "13-3113", compilation_year=2010)["caveats"])
    assert not late(store.get_section(con, "13-3114", compilation_year=2010)["caveats"])
    assert not late(store.get_section(con, "13-3112", compilation_year=2012)["caveats"])


def test_an_outgoing_governors_proclamations_do_not_split_the_successors_term():
    """Pyle's proclamations are printed in the 1955 volume beside McFarland's messages; asked from 1955 the two
    looked equally new and McFarland's term came back split around Pyle. The holder of the year before goes first."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, session, convened) VALUES (?, ?, 'Regular', ?)",
        [("s53", 1953, "1953-01-12"), ("s55", 1955, "1955-01-10"), ("s56", 1956, "1956-01-09")],
    )
    con.executemany(
        "INSERT INTO governor_messages (year, session_slug, governor, governor_from, date, source_pages)"
        " VALUES (?, ?, ?, 'heading', ?, '[]')",
        [(1953, "s53", "Howard Pyle", "January 12, 1953"), (1955, "s55", "Ernest W. McFarland", "January 10, 1955"),
         (1956, "s56", "Ernest W. McFarland", "January 9, 1956")],
    )  # fmt: skip
    con.execute(
        "INSERT INTO governor_signatures (year, session_slug, name, pages, proclaims) VALUES (1955, 's55', 'Howard Pyle', '[]', 1)"
    )
    for lo in (None, 1955):
        hs = store.get_officeholders(con, "Governor", lo, 1962)["result"]["holders"]
        names = [(h["name"], h["first_year"], h["last_year"]) for h in hs]
        assert names[-1] == ("Ernest W. McFarland", 1955, 1956), names
        assert [n for n, *_ in names].count("Ernest W. McFarland") == 1
        assert not hs[-1].get("partial_term")


def test_an_outgoing_governors_proclamation_reprinted_in_the_next_session_is_not_his():
    """1967's first special session prints Goddard's proclamation of the 1966 election ("I, Samuel P. Goddard,
    Governor ... Date: November 29, 1966") while its message names Williams: the session is not Goddard's."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, session, convened) VALUES (?, ?, ?, ?)",
        [("s65", 1965, "Regular", "1965-01-11"), ("s67", 1967, "Regular", "1967-01-09"),
         ("s67s1", 1967, "1st Special", "1967-05-31")],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO governor_messages (year, session_slug, governor, governor_from, date, source_pages)"
        " VALUES (?, ?, ?, ?, ?, '[]')",
        [(1965, "s65", "Samuel P. Goddard", "heading", "January 11, 1965"),
         (1967, "s67", "Jack Williams", "heading", "January 9, 1967"), (1967, "s67s1", "Jack Williams", "officials", None)],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO governor_signatures (year, session_slug, name, pages, proclaims) VALUES (?, ?, ?, '[]', ?)",
        [(1965, "s65", "SAMUEL P. GODDARD", 0), (1967, "s67s1", "Samuel P. Goddard", 1)],
    )
    hs = store.get_officeholders(con, "Governor", 1967, 1967)["result"]["holders"]
    assert [(h["name"], h["sessions"]) for h in hs] == [("Jack Williams", ["s67"])]
    hs = store.get_officeholders(con, "Governor")["result"]["holders"]
    assert [(h["name"], h["first_year"], h["last_year"]) for h in hs] == [
        ("Samuel P. Goddard", 1965, 1965),
        ("Jack Williams", 1967, 1967),
    ]


def test_a_session_no_message_names_takes_its_governor_from_its_veto_letters_or_its_signatures():
    """1937's special sessions print Stanford's proclamations and no message; 2025's veto letters are Hobbs's: each is
    the session's governor, with a note saying where it comes from. A session with neither stays null, said so."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, session, convened) VALUES (?, ?, ?, ?)",
        [
            ("13s2", 1937, "2nd Special", "1937-09-01"),
            ("57r1", 2025, "Regular", "2025-01-13"),
            ("12s1", 1936, "1st Special", None),
        ],
    )
    for slug, year in (("13s2", 1937), ("57r1", 2025), ("12s1", 1936)):
        con.execute(
            "INSERT INTO volumes (session_slug, dir, year, title) VALUES (?, 'session-laws', ?, 'Session laws')", (slug, year)
        )
    con.executemany(
        "INSERT INTO governor_signatures (year, session_slug, name, pages, proclaims) VALUES (1937, '13s2', ?, ?, 1)",
        [("R. C. STANFORD", '["session-laws/p0004"]'), ("R. C. Stanford", '["session-laws/p0008"]')],
    )
    con.executemany(
        "INSERT INTO vetoes (session_slug, year, kind, bill, date, signer) VALUES ('57r1', 2025, 'letter', ?, ?, 'Katie Hobbs')",
        [("SB1001", "February 18, 2025"), ("HB2001", "July 1, 2025")],
    )

    def gov(slug):
        x = store.get_legislature(con, slug)["result"]["sessions"][0]
        return x["governor"], x["governor_from"], x["governor_note"]

    name, how, note = gov("13s2")
    assert (name, how) == ("R. C. Stanford", "signatures") and "session-laws/p0004, session-laws/p0008" in note
    name, how, note = gov("57r1")
    assert (name, how) == ("Katie Hobbs", "veto letters") and "signed its veto letters (2 letters" in note
    name, how, note = gov("12s1")
    assert (name, how) == (None, None) and note.startswith("No opening message or officials list")


def test_a_retroactive_amendment_sorts_at_its_own_years_act():
    """Laws 2001 ch. 314 applies "retroactive to December 31, 1982": its event belongs after the 1997 act that made
    the section, not decades before it."""
    e = [
        {"effective": "1982-12-31", "year": 2001, "chapter": "314"},
        {"effective": "1998-12-31", "year": 1997, "chapter": "150"},
        {"effective": None, "year": 1999, "chapter": "5"},
    ]
    assert [x["chapter"] for x in sorted(e, key=store._history_order)] == ["150", "5", "314"]


def test_a_bill_title_term_matches_at_the_start_of_a_word():
    assert store._word_start("residential leases; rental housing", "rental")
    assert store._word_start("corporate taxation", "tax")
    assert not store._word_start("abortion; parental consent", "rental")
    assert not store._word_start(None, "tax")
