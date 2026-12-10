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
    assert [x["chapter"] for x in sorted(e, key=store._era_order)] == ["150", "5", "314"]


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


def _ev(chapter, sec, action, basis="", eff="2026-09-12", year=2026):
    return {
        "year": year,
        "chapter": str(chapter),
        "act_id": f"{year}-{chapter}",
        "act_section": sec,
        "action": action,
        "basis": basis,
        "effective": eff,
        "session_slug": "s",
    }


def _sorted(*events):
    out = list(events)
    store._history_sort(out)
    return [(e["chapter"], e["act_section"], e["action"]) for e in out]


def test_an_act_that_repeals_one_version_and_amends_another_ends_on_the_amendment():
    # 2026 ch. 184 of 48-261: sec. 9 amends the 2017 version, sec. 10 repeals the 2025 one; the section goes on
    got = _sorted(
        _ev(184, 9, "amend", "as amended by Laws 2017, chapter 46, section 1"),
        _ev(184, 10, "repeal", "as amended by Laws 2025, chapter 61, section 1"),
    )
    assert got[-1] == ("184", 9, "amend")


def test_an_act_whose_every_event_removes_the_section_comes_after_the_acts_that_amend_it():
    # 1996 of 12-2454.01: chs. 170 and 351 repeal one version and amend the other; ch. 192 renumbers one and repeals
    # the other
    v94, v95 = "as amended by Laws 1994, chapter 374, section 12", "as amended by Laws 1995, chapter 270, section 8"
    got = _sorted(
        _ev(170, 6, "amend", v94, "1996-07-20", 1996),
        _ev(170, 7, "repeal", v95, "1996-07-20", 1996),
        _ev(192, 8, "renumber", v94, "1996-07-20", 1996),
        _ev(192, 9, "repeal", v95, "1996-07-20", 1996),
        _ev(351, 6, "amend", v94, "1996-07-20", 1996),
        _ev(351, 7, "repeal", v95, "1996-07-20", 1996),
    )
    assert [g[0] for g in got[-2:]] == ["192", "192"]


def test_acts_that_only_add_or_only_remove_go_by_chapter():
    # 41-3027.02: 2022 ch. 21 repeals, ch. 366 adds another; 22-248: 2021 ch. 401 repeals ch. 172's add
    assert (
        _sorted(_ev(366, 3, "add", eff="2022-09-24", year=2022), _ev(21, 2, "repeal", eff="2022-09-24", year=2022))[-1][0]
        == "366"
    )
    assert (
        _sorted(_ev(401, 4, "repeal", eff="2021-09-29", year=2021), _ev(172, 1, "add", eff="2021-09-29", year=2021))[-1][0]
        == "401"
    )
    # chapters that sort apart as text and as numbers ("251" before "38" as text; 0.1.0 put 1986 ch. 251's add of
    # 42-1495 first): two acts that only add go by chapter number, whichever is read first
    a38, a251 = _ev(38, 1, "add", eff="1986-08-13", year=1986), _ev(251, 5, "add", eff="1986-08-13", year=1986)
    assert [c for c, _, _ in _sorted(a251, a38)] == ["38", "251"]
    assert [c for c, _, _ in _sorted(dict(a38), dict(a251))] == ["38", "251"]
    # an act that only amends comes before one that only removes, whatever the chapters (38-956, 2014 chs. 44, 215)
    assert (
        _sorted(_ev(44, 6, "repeal", eff="2014-07-24", year=2014), _ev(215, 9, "amend", eff="2014-07-24", year=2014))[-1][0]
        == "44"
    )


def test_an_acts_amendment_and_its_removal_of_the_section_go_in_its_section_order():
    assert _sorted(_ev(119, 7, "repeal", year=2014, eff="2014-07-24"), _ev(119, 1, "amend", year=2014, eff="2014-07-24"))[-1] == (
        "119",
        7,
        "repeal",
    )
    # 1965's measure 2: sec. 3 repeals paragraphs of 40-881, sec. 4 amends the section
    got = _sorted(
        _ev("MEASURE-2", 4, "amend", eff="1965-01-01", year=1965), _ev("MEASURE-2", 3, "repeal", eff="1965-01-01", year=1965)
    )
    assert got[-1] == ("MEASURE-2", 4, "amend")


def test_a_renumbering_away_as_amended_by_this_act_ends_an_act_that_renumbered_a_section_in():
    # 1997 ch. 220 of 8-230.01: sec. 22 moves the old section to 8-230, sec. 25 puts 8-230.02 under the number and
    # amends it, sec. 51 moves it on to 8-322
    got = _sorted(
        _ev(220, 51, "renumber", "as amended by this act", "1997-07-21", 1997),
        _ev(220, 25, "renumber_in", "", "1997-07-21", 1997),
        _ev(220, 25, "amend", "as so renumbered, is amended", "1997-07-21", 1997),
        _ev(220, 22, "renumber", "as amended by Laws 1997, chapter 79, section 2", "1997-07-21", 1997),
    )
    assert got[-1] == ("220", 51, "renumber")
    assert got[0] == ("220", 22, "renumber")


def test_chapters_of_one_date_go_by_number():
    assert [g[0] for g in _sorted(_ev(10, 1, "amend"), _ev(9, 1, "amend"))] == ["9", "10"]


def test_another_acts_amendment_of_the_date_of_the_only_add_comes_after_it():
    # 1997 ch. 266 amends 15-1071 the day 1997 ch. 4 adds it, with no "as added by" in the basis
    got = _sorted(_ev(4, 2, "add", eff="1997-07-21", year=1997), _ev(266, 9, "amend", eff="1997-07-21", year=1997))
    assert got == [("4", 2, "add"), ("266", 9, "amend")]
    # nor before it when its own date is earlier: 1997 ch. 266 (July 1) amends it "as added by Laws 1997, chapter 4" (July 21)
    amend = _ev(266, 3, "amend", "as added by Laws 1997, chapter 4, section 8", "1997-07-01", 1997)
    assert _sorted(amend, _ev(4, 8, "add", eff="1997-07-21", year=1997)) == [("4", 8, "add"), ("266", 3, "amend")]
    assert amend["effective"] == "1997-07-01"
    assert amend["takes_effect_with"] == {
        "act": "Laws 1997, ch. 4",
        "act_section": "8",
        "action": "add",
        "effective": "1997-07-21",
    }
    # with an earlier history the amendment may be the old section's: the usual order holds (an amend-only act first)
    older = _ev(1, 1, "amend", eff="1990-09-27", year=1990)
    got = _sorted(older, _ev(4, 2, "add", eff="1997-07-21", year=1997), _ev(266, 9, "amend", eff="1997-07-21", year=1997))
    assert got[-1] == ("4", 2, "add")


def test_a_version_repeal_names_the_next_acts_amendment_as_what_shows_the_section_went_on(monkeypatch):
    monkeypatch.setattr(store, "_act_label", lambda con, a: f"Laws {a['year']}, ch. {a['chapter']}")
    events = [
        {**_ev(10, 2, "repeal", "as amended by Laws 2014, chapter 1, section 1", "2015-07-03", 2015), "section": "15-905"},
        {**_ev(20, 7, "repeal", "as amended by Laws 2015, chapter 9, section 2", "2016-08-06", 2016), "section": "15-905"},
        {**_ev(20, 6, "amend", "as amended by Laws 2015, chapter 10, section 2", "2016-08-06", 2016), "section": "15-905"},
    ]
    store._mark_version_repeals(sqlite3.connect(":memory:"), events, [])
    assert events[0]["version_only"]["section_continued"] == {"act": "Laws 2016, ch. 20", "action": "amend"}
    # the reused-number eras read the act's first change, as before
    for e in events:
        e.pop("version_only", None)
    store._mark_version_repeals(sqlite3.connect(":memory:"), events, [], plainest=False)
    assert events[0]["version_only"]["section_continued"]["action"] == "repeal"


def test_two_acts_that_add_a_number_on_one_date_are_both_named(monkeypatch):
    adds = [_ev(38, 1, "add", eff="1986-08-13", year=1986), _ev(251, 5, "add", eff="1986-08-13", year=1986)]
    monkeypatch.setattr(store, "get_section_history", lambda con, sec: {"result": {"events": adds}})
    got = store._origin_pointer(sqlite3.connect(":memory:"), "42-1495", [])
    assert "Laws 1986, ch. 38, § 1 and ch. 251, § 5" in got


def test_what_shows_a_section_went_on_after_a_version_repeal(monkeypatch):
    monkeypatch.setattr(store, "_act_label", lambda con, a: f"Laws {a['year']}, ch. {a['chapter']}")
    con = sqlite3.connect(":memory:")
    v = "as amended by Laws 2020, chapter 1, section 1"

    def cont(*events):
        evs = [dict(e) for e in events]
        store._mark_version_repeals(con, evs, [])
        return (evs[0].get("version_only") or {}).get("section_continued"), evs[0].get("note")

    # an act that adds the section without amending it begins it again (13-604.01: 2026 ch. 109)
    assert cont(_ev(5, 1, "repeal", v, "2021-09-29", 2021), _ev(9, 2, "add", eff="2026-09-12"), _ev(9, 3, "repeal", v))[0] is None
    # another act's add of that day is looked past (36-436.03: 1981 ch. 320), to the next amendment
    got = cont(
        _ev(98, 20, "repeal", v, "1981-07-25", 1981),
        _ev(320, 3, "add", eff="1981-07-25", year=1981),
        _ev(316, 2, "amend", eff="1982-07-24", year=1982),
    )[0]
    assert got == {"act": "Laws 1982, ch. 316", "action": "amend"}
    # a later act's amendment is named over a nearer act's repeal of another version (15-342)
    got = cont(
        _ev(344, 1, "repeal", v, "2011-07-20", 2011),
        _ev(238, 2, "repeal", v, "2011-07-20", 2011),
        _ev(167, 3, "amend", eff="2012-08-02", year=2012),
    )[0]
    assert got == {"act": "Laws 2012, ch. 167", "action": "amend"}
    # another act's amendment of that day, read before the repeal, where nothing later shows it (38-921)
    evs = [_ev(172, 1, "amend", eff="1973-05-08", year=1973), _ev(157, 50, "repeal", v, "1973-05-08", 1973)]
    store._mark_version_repeals(con, evs, [])
    assert evs[1]["version_only"]["section_continued"] == {"act": "Laws 1973, ch. 172", "action": "amend"}
    assert evs[1]["note"].endswith("(Laws 1973, ch. 172 amended it the same day)")


def test_a_version_repeals_note_never_names_the_change_it_repealed(monkeypatch):
    monkeypatch.setattr(store, "_act_label", lambda con, a: f"Laws {a['year']}, ch. {a['chapter']}")
    con = sqlite3.connect(":memory:")
    assert store._versions_named("as amended by Laws 1980, second special session, chapter 9, sections 61 and 62") == {
        (1980, "9", "61"),
        (1980, "9", "62"),
    }
    named = "as amended by Laws 1994, chapter 323, section 25"
    # 42-177: 1995 ch. 249 sec. 19 repeals the version 1994 ch. 323 sec. 25 made (in effect the same day); sec. 18
    # amends the other version
    evs = [
        _ev(323, 25, "amend", eff="1996-01-01", year=1994),
        _ev(249, 19, "repeal", named, "1996-01-01", 1995),
        _ev(249, 18, "amend", "as amended by Laws 1994, chapter 232, section 2", "1996-01-01", 1995),
    ]
    store._mark_version_repeals(con, evs, [])
    assert evs[1]["note"].endswith("(the same act amended another version of it)")
    # where a compilation holds it, that shows it rather than the act's own amendment
    evs = [dict(e) for e in evs]
    for e in evs:
        e.pop("note", None)
        e.pop("version_only", None)
    store._mark_version_repeals(con, evs, [{"compilation_year": 1997}])
    assert evs[1]["note"].endswith("(the 1997 compilation holds it)")


def test_an_act_that_repeals_the_section_by_number_before_adding_it_anew_shows_it_stood(monkeypatch):
    monkeypatch.setattr(store, "_act_label", lambda con, a: f"Laws {a['year']}, ch. {a['chapter']}")
    con = sqlite3.connect(":memory:")
    v = "as amended by Laws 1988, chapter 190, section 11"
    # 32-1432: 1989 ch. 93 repeals a version; 1990 ch. 339 sec. 15 repeals the section, sec. 16 adds a new one
    evs = [
        _ev(93, 6, "repeal", v, "1989-09-15", 1989),
        _ev(339, 15, "repeal", "", "1990-09-27", 1990),
        _ev(339, 16, "add", "", "1990-09-27", 1990),
    ]
    store._mark_version_repeals(con, evs, [])
    assert evs[0]["note"].endswith("(Laws 1990, ch. 339 repealed it later)")

    # 13-604.01: an act that adds the section and repeals it from a later date (2026 ch. 109 secs. 1 and 2, October 1,
    # 2028) ends the section it adds, which shows nothing of the old one
    evs = [
        _ev(93, 6, "repeal", v, "1989-09-15", 1989),
        _ev(339, 1, "add", "", "1990-09-27", 1990),
        _ev(339, 2, "repeal", "", "1992-10-01", 1990),
    ]
    store._mark_version_repeals(con, evs, [])
    assert "repealed it later" not in (evs[0].get("note") or "")


def test_a_ballot_measure_takes_its_own_date_though_filed_under_the_next_year():
    prop = {"effective": "1996-11-05", "year": 1997, "chapter": "PROP-200", "act_kind": "measure"}
    amend = {"effective": "1997-07-21", "year": 1997, "chapter": "246", "act_kind": "act"}
    retro = {"effective": "1982-12-31", "year": 2001, "chapter": "314", "act_kind": "act"}
    assert store._history_order(prop) < store._history_order(amend)
    assert store._era_order(prop) < store._era_order(amend)
    assert store._history_order(retro)[0] == "2001-99"  # an act's retroactive date stays at its own year


def test_headings_of_one_number_differ_only_when_their_subjects_do():
    assert not store._headings_differ(
        "Certified public accountant; qualifications", "Certified public accountants; qualifications"
    )
    assert store._headings_differ("Commission for postsecondary education", "Water infrastructure finance authority of Arizona")
    assert not store._headings_differ(
        "Parental consent: definition: violation: classification",
        "Parental consent; violation; classification; definitions",
        words=True,
    )


def test_a_heading_shares_the_old_ones_subject_by_a_word_not_of_its_form():
    # 12-115: 2003 ch. 200 repeals "Surcharge on filing and appearance fees; deposit" and adds "Additional filing, ..."
    assert store._share_subject(
        "Surcharge on filing and appearance fees; deposit", "Additional filing, appearance and answer or response fees; deposit"
    )
    # 15-1601: 1982 ch. 229 repeals "Definitions" and enacts another section under the number
    assert not store._share_subject("Definitions", "State universities; location; faculty powers")
    assert not store._share_subject(
        "Purposes for which district may be organized", "Establishment of Gila river maintenance area"
    )


def test_one_act_repealing_and_adding_a_section_alone_rewrites_it_and_a_run_of_them_does_not():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_sections (act_id, section, action, basis, scope_title, scope_chapter)")
    con.execute("CREATE TABLE section_versions (section, compilation_year, title, chapter, article)")
    add = {"year": 2003, "session_slug": "s", "chapter": "200", "act_id": 1, "effective": "2003-09-18", "action": "add",
           "act_section": "2"}  # fmt: skip
    rep = {**add, "action": "repeal", "basis": None, "act_section": "1"}
    con.executemany(
        "INSERT INTO act_sections VALUES (1, ?, ?, NULL, NULL, NULL)",
        [("12-115", "repeal"), ("12-115", "add"), ("21-222", "repeal"), ("21-222", "add")],
    )
    con.executemany(
        "INSERT INTO section_versions VALUES (?, 2026, '12', '1', '6')", [("12-115",)]
    )  # 21-222 sits in another title
    assert store._single_rewrite(con, "12-115", add, [rep, add])
    assert not store._single_rewrite(con, "12-115", add, [add])  # no repeal by the act: not a rewrite
    # a neighbour of the same article repealed and added again by the act: a run (1982 ch. 332's 15-781 and 15-783)
    con.executemany("INSERT INTO act_sections VALUES (1, ?, ?, NULL, NULL, NULL)", [("12-117", "repeal"), ("12-117", "add")])
    con.execute("INSERT INTO section_versions VALUES ('12-117', 2026, '12', '1', '6')")
    assert not store._single_rewrite(con, "12-115", add, [rep, add])
    # a chapter repealed by the act: a run (1985 ch. 298's title 42, chapter 8)
    con.execute("DELETE FROM act_sections WHERE section = '12-117'")
    con.execute("INSERT INTO act_sections VALUES (1, NULL, 'repeal', NULL, '12', '3')")
    assert not store._single_rewrite(con, "12-115", add, [rep, add])


def test_a_version_repeal_in_an_earlier_era_is_said_of_the_earlier_section():
    # 13-4518: 2002 ch. 267 sec. 5 repealed one version of the section 2017 ch. 59 later added the number for again
    con = sqlite3.connect(":memory:")
    rep = {
        "act_id": 1,
        "year": 2002,
        "chapter": "267",
        "bill": "HB2351",
        "act_section": "5",
        "note": "repealed the version of 13-4518 as amended by Laws 1999, chapter 164, section 2; the section continued",
    }
    assert store._versions_text(con, [rep], []).startswith("Laws 2002, ch. 267 (HB2351), sec. 5 repealed the version")
    era = {"until": 2017, "events": [rep]}
    assert store._versions_text(con, [rep], [era]).startswith(
        "Of the earlier section under this number (before 2017), Laws 2002, ch. 267 (HB2351), sec. 5 repealed"
    )
    # what shows the section went on must lie in that era: 42-136's earlier section ends in 1985, and Laws 1987, ch. 181's
    # amendment is of the section added again then, so no note is said of the earlier one
    later = {"year": 1987, "chapter": "181", "action": "amend"}
    rep["_continued_by"] = later
    assert store._versions_text(con, [rep], [{"until": 1985, "events": [rep]}]) == ""
    assert store._versions_text(con, [rep], [{"until": 1987, "events": [rep, later]}]).startswith("Of the earlier")
    assert store._versions_text(con, [rep], [{"until": 1986, "events": [rep, later]}]) == ""  # in the era, but after its end
    rep["_continued_by"] = 2010  # a compilation's year
    assert store._versions_text(con, [rep], [era]).startswith("Of the earlier section under this number (before 2017)")
    assert store._versions_text(con, [rep], [{"until": 2010, "events": [rep]}]) == ""


def test_a_histories_working_marks_are_removed_wherever_its_events_went():
    """ "_continued_by" is read while the history is built; an earlier section's events (28-1807's first held 1995 ch. 132
    sec. 1) carried it out: get_section_history strips every key beginning with "_" from the whole result."""
    by = {"year": 1995, "chapter": "132", "action": "repeal"}
    shared = {"action": "repeal", "_continued_by": by}
    result = {
        "events": [shared, {"action": "amend", "_continued_by": 2010}],
        "earlier_section_with_this_number": {"events": [shared, {"action": "add", "_x": 1, "fine": [{"_y": 2}]}]},
        "reused_number_eras": [{"events": [shared]}],
    }
    store._strip_private(result)
    assert "_continued_by" not in repr(result) and "'_" not in repr(result)
    assert result["earlier_section_with_this_number"]["events"][1] == {"action": "add", "fine": [{}]}


def test_events_of_one_date_from_two_sessions_go_by_the_sessions_approval():
    # 42-1482: 1990 3rd S.S. ch. 3 amends it (approved July 2); 1990 ch. 408 amends it (approved July 10); both in force
    # September 27, 1990. The slug alone put the regular session first
    ss = {**_ev(3, 14, "amend", "", "1990-09-27", 1990), "act_id": 1, "session_slug": "39th-legislature-3rd-special-session"}
    reg = {**_ev(408, 9, "amend", "", "1990-09-27", 1990), "act_id": 2, "session_slug": "39th-legislature-2nd-regular-session"}
    assert _sorted({**ss, "_approved": "1990-07-02"}, {**reg, "_approved": "1990-07-10"})[-1] == ("408", 9, "amend")
    assert _sorted({**ss, "_approved": "1990-07-12"}, {**reg, "_approved": "1990-07-10"})[-1] == ("3", 14, "amend")
    # within one session nothing changes: the chapters' order
    same = {**ss, "session_slug": reg["session_slug"]}
    assert _sorted({**reg, "_approved": "1990-07-10"}, {**same, "_approved": "1990-07-12"})[0] == ("3", 14, "amend")


def test_three_sessions_of_one_date_go_by_approval_and_a_tie_by_the_sessions_order():
    def ev(ch, slug, approved):
        e = {**_ev(ch, 1, "amend", "", "1980-07-01", 1980), "act_id": ch, "session_slug": slug, "_approved": approved}
        return e

    reg, s3, s4 = (
        "34th-legislature-2nd-regular-session",
        "34th-legislature-3rd-special-session",
        "34th-legislature-4th-special-session",
    )
    got = _sorted(ev(9, reg, "1980-06-20"), ev(1, s3, "1980-05-01"), ev(2, s4, "1980-06-01"))
    assert [c for c, _, _ in got] == ["1", "2", "9"]
    # 32-1121: 1980 3rd and 4th special sessions' acts both approved June 12: the sessions' own order
    got = _sorted(ev(2, s4, "1980-06-12"), ev(1, s3, "1980-06-12"))
    assert [c for c, _, _ in got] == ["1", "2"]


def test_an_act_with_no_approval_date_takes_its_sessions_last_day():
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, sine_die) VALUES ('s3', 1990, '1990-07-15')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, signed_date) VALUES (1, 's3', 1990, 'act', '3', 'a', NULL)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, signed_date) VALUES (2, 's3', 1990, 'act', '4', 'b', '1990-07-02')"
    )
    events = [{"act_id": 1}, {"act_id": 2}, {"act_id": None}]
    store._approval_days(con, events)
    assert [e["_approved"] for e in events] == ["1990-07-15", "1990-07-02", None]


def test_a_rewrite_repeals_a_standing_section_before_adding_it_and_not_by_the_acts_own_later_repeal():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id, effective_date)")
    con.execute(
        "CREATE TABLE act_sections (act_id, section, action, basis, scope_title, scope_chapter, target_kind,"
        " target_act_id, target_section, eff_date)"
    )
    con.execute("CREATE TABLE section_versions (section, compilation_year, title, chapter, article)")
    con.executemany("INSERT INTO acts VALUES (?, ?)", [(1, "2004-01-01"), (2, "1998-01-01")])
    add = {"year": 2003, "session_slug": "s", "chapter": "200", "act_id": 1, "effective": "2004-01-01", "action": "add",
           "act_section": "1"}  # fmt: skip
    own = {**add, "action": "repeal", "basis": None, "act_section": "13"}
    act = (2003, "s", "200")
    # 12-115: 2003 ch. 200 sec. 13 repeals, from the day sec. 1 adds it, the section sec. 1 adds: not a rewrite
    assert not store._rewriting_repeal(con, own, add, act, [add, own])
    assert store._rewriting_repeal(con, {**own, "act_section": "0"}, add, act, [add])
    assert not store._rewriting_repeal(con, {**own, "act_section": "0", "basis": "as added by this act"}, add, act, [])
    # a section an earlier act had repealed already (1997 ch. 79 sec. 6, from 1998) is not standing to be rewritten
    gone = {"year": 1997, "session_slug": "s", "chapter": "79", "act_id": 2, "effective": "1998-01-01",
            "action": "repeal", "act_section": "6", "basis": None}  # fmt: skip
    first = {**own, "act_section": "0"}
    assert not store._rewriting_repeal(con, first, add, act, [gone, add, first])
    # unless a session-law repeal in force by then undid that repeal (1987 ch. 68 sec. 4 of 1986 ch. 331 sec. 2)
    con.execute("INSERT INTO act_sections VALUES (1, NULL, 'repeal', NULL, NULL, NULL, 'session_law', 2, '6', NULL)")
    assert store._rewriting_repeal(con, first, add, act, [gone, add, first])
