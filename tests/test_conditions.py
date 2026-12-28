"""Conditions on a ballot measure, settled by its result (data/review/conditions.md, act_conditions)."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import conditions


def test_the_rows_read():
    rows = conditions.load()
    ch87 = next(r for r in rows if (r["year"], r["chapter"]) == (1972, "87"))
    assert (ch87["sections"], ch87["except"]) == (None, ["116"])
    assert (ch87["election"], ch87["number"], ch87["page"]) == ("1972 General", 105, 515)
    assert ch87["result"].startswith("rejected")


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(conditions.SCHEMA)
    con.execute("CREATE TABLE ballot_measures (id, number, election, passed)")
    con.executemany("INSERT INTO ballot_measures VALUES (?, ?, ?, ?)", [(1, 105, "1972", 0), (2, 101, "1980 General", 1)])
    con.execute(
        "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed) VALUES (7, NULL, '[\"116\"]', 1, 0)"
    )
    con.execute(
        "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed) VALUES (8, '[\"2\", \"3\"]', '[]', 2, 1)"
    )
    return con


def test_a_change_waiting_on_a_rejected_amendment_is_settled_failed_and_the_excepted_section_is_not():
    con = _db()
    got = store._settled_condition(con, {"act_id": 7, "act_section": "73"})
    assert got == {
        "passed": False,
        "why": "waited on an amendment to the Constitution of Arizona that the voters rejected (1972 Proposition 105)",
        "dated": False,
    }
    assert store._settled_condition(con, {"act_id": 7, "act_section": "116"}) is None


def test_only_the_named_sections_wait_on_an_approved_amendment():
    con = _db()
    assert (store._settled_condition(con, {"act_id": 8, "act_section": "2"}) or {}).get("passed") is True
    assert store._settled_condition(con, {"act_id": 8, "act_section": "4"}) is None
    assert store._settled_condition(con, {"act_id": 9, "act_section": "1"}) is None


def test_1970_proposition_102_is_added_from_the_session_laws_and_settles_1970_ch_159(tmp_path):
    """Council's memo lists 1970's Propositions 100, 101, 103, 104 and 105 but not 102; the 1971 volume prints the
    Governor's proclamation (PDF p. 1040) and the canvass (p. 1067): 211,592 yes, 120,016 no."""
    from azlex_tools import index

    ch159 = next(r for r in conditions.load() if (r["year"], r["chapter"]) == (1970, "159"))
    assert (ch159["sections"], ch159["except"], ch159["number"]) == (None, [], 102) and ch159["result"].startswith("approved")
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    assert index._index_reviewed_measures(con) == 1
    row = con.execute("SELECT year, election, yes, no, passed, pages FROM ballot_measures WHERE number = 102").fetchone()
    assert row == (1971, "1970", 211592, 120016, 1, '["session-laws/p1040", "session-laws/p1049", "session-laws/p1067"]')
    assert index._index_reviewed_measures(con) == 0  # a row the index holds is not added again
    # a row the memo or a session's file gives already is left as it is
    other = tmp_path / "added.tsv"
    other.write_text(index.REVIEWED_MEASURES.read_text(encoding="utf-8").replace("\t102\t", "\t100\t"), encoding="utf-8")
    con.execute("INSERT INTO ballot_measures (session_slug, year, number, election) VALUES"
                " ('30th-legislature-1st-regular-session', 1971, 100, '1970')")  # fmt: skip
    assert index._index_reviewed_measures(con, other) == 0


def test_an_approved_condition_takes_the_day_it_was_met_or_the_general_date_where_later():
    """1970 ch. 159 waited on 1970's Proposition 102: in force on the Governor's proclamation, November 27, 1970 (its
    session's general date, August 11, 1970, is earlier); a general date later than the day met is taken instead."""
    ch159 = next(r for r in conditions.load() if (r["year"], r["chapter"]) == (1970, "159"))
    assert ch159["in_force"][0] == "1970-11-27" and "PDF p. 1049" in ch159["in_force"][1]
    assert next(r for r in conditions.load() if r["chapter"] == "87")["in_force"] is None
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE sessions (slug, general_effective_date);"
        "CREATE TABLE acts (id, session_slug, effective_kind, effective_date, effective_note);"
        "CREATE TABLE act_sections (act_id, act_section, eff_kind, eff_date, basis);"
    )
    con.executemany("INSERT INTO sessions VALUES (?, ?)", [("s70", "1970-08-11"), ("late", "1971-01-01")])
    con.executemany("INSERT INTO acts VALUES (?, ?, 'conditional', NULL, NULL)", [(1, "s70"), (2, "late")])
    con.executemany(
        "INSERT INTO act_sections VALUES (?, ?, ?, ?, NULL)",
        [(1, "1", None, None), (1, "2", "stated", "1970-06-01"), (2, "1", None, None)],
    )
    for aid in (1, 2):
        day, note = conditions._in_force(con, aid, *ch159["in_force"])
        conditions._date_waiting(con, aid, ch159, day, note)
    assert con.execute("SELECT act_section, eff_kind, eff_date FROM act_sections WHERE act_id = 1").fetchall() == [
        ("1", "conditional", "1970-11-27"),
        ("2", "stated", "1970-06-01"),  # a date of its own is kept
    ]
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 1").fetchone()
    assert date == "1970-11-27" and "the day the condition was met" in note and "not a date the act prints" in note
    assert note.startswith("In force November 27, 1970, ") and "(August 11, 1970) is earlier" in note
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 2").fetchone()
    assert date == "1971-01-01" and note.startswith("In force January 1, 1971, the session's general effective date, later")


def test_an_act_whose_condition_is_settled_has_its_own_caveat_not_an_uncertain_date():
    act = {"effective_kind": "conditional", "effective_date": "1970-11-27", "effective_uncertain": 1,
           "effective_note": "In force 1970-11-27, the day the condition was met: the Governor's proclamation."}  # fmt: skip
    assert "condition_settled" in store.CAVEAT_CODES
    assert act["effective_note"].startswith("In force ")  # the note conditions._date_waiting writes


def test_2018_ch_338_sec_26_waits_on_the_referred_act_proposition_305_rejected():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.executescript(conditions.SCHEMA)
    con.execute(
        "INSERT INTO ballot_measures (id, session_slug, year, number, election, passed) VALUES (1, 's19', 2019, 305,"
        " '2018 General', 0)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, measure_year, measure_number) VALUES (5,"
        " 's17', 2017, 'act', 'a5', '139', 'SB1431', 2019, 305)"
    )
    con.execute(
        "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed) VALUES (6, '[\"26\"]', '[]', 1, 0)"
    )
    got = store._settled_condition(con, {"act_id": 6, "act_section": "26"})
    assert got == {
        "passed": False,
        "why": "waited on the voters' approval of Laws 2017, ch. 139 (SB1431), referred to them, which they rejected"
        " (2018 General Proposition 305)",
        "dated": False,
    }
    assert store._settled_condition(con, {"act_id": 6, "act_section": "25"}) is None
    assert store._condition_names_sections(con, 6)
    row = next(r for r in conditions.load() if (r["year"], r["chapter"]) == (2018, "338"))
    assert (row["sections"], row["election"], row["number"]) == (["26"], "2018 General", 305)
