"""A Wayback snapshot filed under year Y but captured after the next session's laws took effect may hold the next
year's text: 13-3112's 2010 snapshot, captured 2011-07-29, carries Laws 2011 ch. 85 (effective 2011-07-20)."""

import json
import sqlite3
import zlib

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


def test_a_change_on_a_condition_with_no_date_of_its_own_is_shown_with_none_unless_something_dates_it():
    # 2026 ch. 237 sec. 5 repeals 36-2979 three years after a federal approval: not on the act's general date
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_sections (act_id, act_section, action, section, new_number, eff_date, eff_kind)")
    con.execute("CREATE TABLE council_sections (act_id, section, act_section, effective)")
    con.execute("CREATE TABLE acts (id, signed_date)")
    con.execute("CREATE TABLE act_units (act_id, number, kind, body_z)")
    con.executemany(
        "INSERT INTO act_sections VALUES (?, ?, 'repeal', ?, NULL, NULL, 'conditional')",
        [
            (7, "5", "36-2979"),
            (8, "1", "36-2979"),
            (9, "1", "36-2979"),
            (10, "1", "36-2979"),
            (11, "1", "36-2979"),
            (12, "2", "36-2979"),
        ],
    )
    con.executemany(
        "INSERT INTO council_sections VALUES (?, '36-2979', '1', ?)",
        [(8, "G"), (9, "E (P108)"), (10, "7/1/20"), (11, "(Condition met)")],
    )
    con.execute("INSERT INTO acts VALUES (9, '2008-04-30')")

    def ev(act, sec="1", clause=None):
        return {
            "act_id": act,
            "act_section": sec,
            "action": "repeal",
            "effective": "2026-09-12",
            "effective_kind": "conditional",
            "clause": clause,
        }

    own, general, emergency, printed, met = ev(7, "5"), ev(8), ev(9), ev(10), ev(11)
    dated = ev(12, "2", "Sections 2 and 3 are effective from and after June 30, 1998 only if House Bill 2255 ... becomes law")
    add = {"act_id": 7, "act_section": "4", "action": "add", "effective": "2026-09-12", "effective_kind": "general"}
    store._undate_conditional(con, "36-2979", {"events": [add, own, general, emergency, printed, met, dated]})
    assert own["effective"] is None and add["effective"] == "2026-09-12"
    assert general["effective"] == "2026-09-12" and general["effective_source"].endswith(": G")
    assert emergency["effective"] == "2008-04-30" and printed["effective"] == "2020-07-01"
    assert met["effective"] is None and "condition met" in met["condition_met"]
    assert dated["effective"] == "1998-07-01" and "condition" in dated["effective_source"]


def test_a_condition_that_a_bill_of_the_session_becomes_law_or_does_not_is_read_from_the_index():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id, session_slug, year, chapter, bill, kind, effective_date)")
    slug = "55th-legislature-1st-regular-session"
    con.executemany(
        "INSERT INTO acts VALUES (?, ?, 2021, ?, ?, 'act', '2021-09-29')",
        [(1, slug, "265", "HB2009"), (2, slug, "86", "HB2521"), (3, slug, "404", "HB2002"), (4, slug, "415", "HB2035")],
    )
    failed = (
        "A. Section 36-2939, Arizona Revised Statutes, as amended by section 1 of this act, becomes effective only if "
        "House Bill 2521, fifty-fifth legislature, first regular session, relating to the Arizona long-term care "
        "system, does not become law. B. Section 36-2939"
    )
    ev = {"act_id": 1, "session_slug": slug, "act_section": "1", "clause": failed}
    assert store._bill_condition(con, ev) == (False, "House Bill 2521 became law as Laws 2021, ch. 86", None)
    assert store._bill_condition(con, {**ev, "act_section": "2"}) is None  # subsection A conditions sec. 1 only
    met = (
        "Section 15-711.01, Arizona Revised Statutes, as added by this act, does not become effective unless House "
        "Bill 2035, fifty-fifth legislature, first regular session, relating to parental rights, becomes law."
    )
    ev = {"act_id": 3, "session_slug": slug, "act_section": "21", "clause": met}
    assert store._bill_condition(con, ev) == (True, "House Bill 2035 became law as Laws 2021, ch. 415", "2021-09-29")
    # a bill of another session is not looked up in this one
    assert store._bill_condition(con, {**ev, "clause": met.replace("fifty-fifth", "fifty-fourth")}) is None
    # a bill whose act has no date of its own gives none (1993 ch. 1 on House Bill 2003, ch. 3, itself conditional)
    con.execute("UPDATE acts SET effective_date = NULL WHERE id = 4")
    assert store._bill_condition(con, ev) == (True, "House Bill 2035 became law as Laws 2021, ch. 415", None)


def test_a_conditional_clauses_date_is_not_given_to_a_section_it_excepts():
    clause = (
        "This act is effective from and after June 30, 2020, except section 28-4301, Arizona Revised Statutes, as amended"
        " by this act, and section 41-3451, Arizona Revised Statutes, as amended by this act, become effective on the date"
        " the director notifies the director of the Arizona legislative council"
    )
    assert store._clause_date({"clause": clause, "act_section": "31"}, "28-4301") is None
    assert store._clause_date({"clause": clause, "act_section": "57"}, "41-3451") is None
    assert store._clause_date({"clause": clause, "act_section": "2"}, "28-101") == "2020-07-01"
    # a negative condition with an alternative is not settled by the bill's chapter alone
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id, session_slug, year, chapter, bill, kind, effective_date)")
    slug = "43rd-legislature-1st-regular-session"
    con.executemany(
        "INSERT INTO acts VALUES (?, ?, 1997, ?, ?, 'act', '1997-07-21')",
        [(1, slug, "222", "HB2255"), (2, slug, "220", "SB1446")],
    )
    either = (
        "Sections 5, 7 and 10 of this act are effective from and after June 30, 1998 only if Senate Bill 1446, forty-third"
        " legislature, first regular session, relating to juvenile justice is not enacted into law or is enacted into law"
        " but does not amend title 8, chapter 3"
    )
    assert store._bill_condition(con, {"act_id": 1, "session_slug": slug, "act_section": "5", "clause": either}) is None


def test_a_repeal_on_two_dated_conditions_takes_the_date_the_election_settles():
    # Laws 2017, ch. 76, sec. 19 of 35-319, on the amendments put to the May 17, 2016 special election
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_units (act_id, number, body_z)")
    con.execute("CREATE TABLE ballot_measures (number, election, passed, kind, same_as, not_on_ballot)")
    body = (
        "Sec. 19. Delayed repeal Section 35-319, Arizona Revised Statutes, is repealed: 1. From and after August 6, 2016, "
        "if the amendments to article X, section 7, Constitution of Arizona, and article XI, Constitution of Arizona, are "
        "not approved by a vote of the people at the special election conducted on May 17, 2016. 2. From and after June "
        "30, 2025, if the amendments to article X, section 7, Constitution of Arizona, and article XI, Constitution of "
        "Arizona, are approved by a vote of the people at the special election conducted on May 17, 2016."
    )
    con.execute("INSERT INTO act_units VALUES (1, '19', ?)", (zlib.compress(body.encode()),))
    amendment = "constitutional amendment, referred by the Legislature"
    con.executemany(
        "INSERT INTO ballot_measures VALUES (?, '2016 Special', ?, ?, NULL, NULL)", [(123, 1, amendment), (124, 1, amendment)]
    )
    ev = {"act_id": 1, "act_section": "19"}
    got = store._branch_condition(con, ev)
    assert got is not None
    day, why = got
    assert day == "2025-07-01"
    assert why.startswith("the voters approved every constitutional amendment of the 2016 Special election (Propositions 123")
    # one amendment of the election rejected: the index does not say which the act means
    con.execute("UPDATE ballot_measures SET passed = 0 WHERE number = 124")
    assert store._branch_condition(con, ev) == (
        None,
        "the act's two dated conditions wait on the 2016 Special election's amendments, which the index does not settle",
    )
    # every one rejected: the other branch
    con.execute("UPDATE ballot_measures SET passed = 0")
    assert (store._branch_condition(con, ev) or ("",))[0] == "2016-08-07"
    assert store._branch_condition(con, {"act_id": 1, "act_section": "18"}) is None  # no such unit
    # the pamphlet's titles say which amendments the clause names: article X, section 7 and article XI are Proposition
    # 123's alone (124 amends article XXIX), so 124's result does not count
    con.execute("CREATE TABLE pamphlet_measures (number, election, language, official_title)")
    con.executemany(
        "INSERT INTO pamphlet_measures VALUES (?, '2016 Special', 'en', ?)",
        [(123, "... AMENDING ARTICLE X, SECTION 7, CONSTITUTION OF ARIZONA; AMENDING ARTICLE XI, CONSTITUTION OF ARIZONA ..."),
         (124, "... AMENDING ARTICLE XXIX, SECTION 1, CONSTITUTION OF ARIZONA; RELATING TO PUBLIC RETIREMENT SYSTEMS.")],
    )  # fmt: skip
    con.execute("UPDATE ballot_measures SET passed = (number = 123)")
    assert store._branch_condition(con, ev) == (
        "2025-07-01",
        "the voters approved the amendment the act names (Proposition 123, 2016 Special election): the act's condition 2 applies",
    )
