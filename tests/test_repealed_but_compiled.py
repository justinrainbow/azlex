"""get_section_history says so when its last change is a repeal but compilations after the repeal took effect hold the
section (15-751: 2000 Proposition 203 repealed and enacted anew title 15, chapter 7, article 3.1; the index holds the
repeal, not the enactment), and not when a later compilation complete for the title bears the repeal out."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


@pytest.fixture()
def con():
    """36-9001 is repealed by Laws 2018 ch. 3 and in no compilation after; 36-9002 by the same act, yet in 2020 and 2022;
    36-9004 by a repeal that waits on a condition, yet in every compilation after; 36-9005 is amended last; 36-9006 by
    a repeal on a condition, and in no compilation after 2020."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(index.SCHEMA)
    years = (2016, 2020, 2022, 2024)
    c.executemany("INSERT INTO compilations (year) VALUES (?)", [(y,) for y in years])
    c.executemany("INSERT INTO coverage VALUES (?, 36, 'x', ?, 100)", [(2016, 100), (2020, 95), (2022, 40), (2024, 60)])
    snaps = {
        "36-9001": [2016],
        "36-9002": [2016, 2020, 2022],
        "36-9004": [2016, 2020, 2024],
        "36-9005": [2016, 2020],
        "36-9006": [2016, 2020],
    }
    for sec, held in snaps.items():
        c.execute("INSERT INTO sections VALUES (?, 36, ?, NULL, NULL)", (sec, json.dumps(held)))
        for y in held:
            c.execute(
                "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z)"
                " VALUES (?, 36, ?, ?, 'wayback', ?)",
                (sec, y, f"{sec}/{y}", index.z(f"# {sec}")),
            )
    c.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s18', 2018, 'Regular', '2018-08-03', 1)"
    )
    c.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (1, 's18', 2018, 'act', '3', 'HB2001', 'a1', '2018-08-03')"
    )
    c.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date, effective_kind)"
        " VALUES (2, 's18', 2018, 'act', '9', 'HB2009', 'a2', '2018-08-03', 'conditional')"
    )
    c.executemany(
        "INSERT INTO act_sections (act_id, action, section) VALUES (?, ?, ?)",
        [
            (1, "repeal", "36-9001"),
            (1, "repeal", "36-9002"),
            (2, "repeal", "36-9004"),
            (1, "amend", "36-9005"),
            (2, "repeal", "36-9006"),
        ],
    )
    return c


def _said(con, sec):
    return [c for c in store.get_section_history(con, sec)["caveats"] if c["code"] == "repealed_but_compiled"]


def test_a_repeal_the_later_compilations_contradict_is_said(con):
    (c,) = _said(con, "36-9002")
    assert c["text"] == (
        "The history's last change is a repeal (Laws 2018, ch. 3 (HB2001)), but the compilations of 2020-2022 hold the"
        " section, so it was enacted again (an act that repeals and re-enacts a section on one date lists the repeal"
        " last), a later act put the repeal off or cancelled it, or an enactment is missing from the history; the text"
        " served is the compilations'."
    )


def test_not_said_without_a_later_compilation_or_a_last_repeal(con):
    assert not _said(con, "36-9001")  # no compilation after the repeal holds it
    assert not _said(con, "36-9005")  # its last change is an amendment
    assert not _said(con, "36-9004")  # a repeal that waits on its condition is no evidence


def test_not_said_when_a_complete_later_compilation_lacks_it(con):
    con.execute("UPDATE coverage SET archived = 95 WHERE compilation_year = 2024")  # 2024: 95% of title 36, no 36-9002
    assert not _said(con, "36-9002")
    con.execute("UPDATE coverage SET archived = 89 WHERE compilation_year = 2024")  # under 90%: proves nothing
    assert len(_said(con, "36-9002")) == 1


def test_a_repeal_by_a_measure_the_voters_rejected_is_no_repeal(con):
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date)"
        " VALUES (3, 's18', 2018, 'measure', 'PROP-302', 'a3', '2018-08-03')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed) VALUES ('s18', 2018, 302, '2016 General', 0)"
    )
    con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (3, 'repeal', '36-9005')")
    assert not _said(con, "36-9005")  # its last real change is still the amendment
    con.execute("UPDATE ballot_measures SET passed = 1")
    assert len(_said(con, "36-9005")) == 1


def test_a_repeal_of_one_version_is_left_to_its_note():
    out = {
        "events": [
            {"action": "amend", "year": 2023, "chapter": "14", "effective": "2023-10-30"},
            {"action": "repeal", "year": 2024, "chapter": "105", "effective": "2024-09-14", "version_only": {"version": "v"}},
        ],
        "snapshots": [{"compilation_year": 2026}],
    }
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    assert store._repeal_outlived(con, out, [], {}) is None


def test_a_delayed_repeal_a_later_act_put_off_is_named_among_the_cases(con):
    """41-1512: 2016 ch. 372 repealed it from and after December 31, 2023; a later act put the repeal off, and the
    compilations after 2024 still hold it (as "(Rpld. 1/1/32)")."""
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s16', 2016, 'Regular', '2016-08-06', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (4, 's16', 2016, 'act', '372', 'HB2666', 'a4', '2016-08-06')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, action, section, eff_kind, eff_date) VALUES (4, 'repeal', '36-9005', 'stated', '2019-01-01')"
    )
    (c,) = _said(con, "36-9005")
    assert c["text"].startswith(
        "The history's last change is a repeal (Laws 2016, ch. 372 (HB2666)), but the compilations of 2020 "
    )
    assert "a later act put the repeal off or cancelled it" in c["text"]


def _unsettled(con, sec):
    return [c for c in store.get_section_history(con, sec)["caveats"] if c["code"] == "effective_uncertain" and c.get("act")]


def test_a_last_repeal_on_a_condition_the_index_does_not_settle_says_so_in_words(con):
    # 36-9004: Laws 2018 ch. 9 repeals it on a condition the index does not settle, and the 2020 and 2024 compilations
    # hold it
    (c,) = _unsettled(con, "36-9004")
    assert c["text"].startswith("Laws 2018, ch. 9 (HB2009) repealed 36-9004 on a condition and the index does not know")
    assert "cannot say the section was repealed. The date shown, August 3, 2018, is the act's, not the condition's." in c["text"]
    assert "The compilations of 2020 and 2024 still hold 36-9004: the condition may not have been met." in c["text"]
    assert c["text"].endswith("The act's text gives the condition.")
    assert not _unsettled(con, "36-9001") and not _unsettled(con, "36-9005")  # a plain repeal; an amendment last


def test_a_conditional_repeal_of_the_section_s_article_has_no_date_but_its_own(con):
    # 2004 ch. 273 sec. 7 repeals title 49, chapter 6, articles 2 and 3 when a fund has received sixty million dollars:
    # not on the act's general date, and the compilations after it still hold 49-1032
    for y in (2003, 2026):
        con.execute(
            "INSERT INTO section_versions (section, title, chapter, article, compilation_year, path, source, body_z)"
            " VALUES ('49-1032', 49, '6', '2', ?, ?, 'wayback', ?)",
            (y, f"49-1032/{y}", index.z("# 49-1032")),
        )
    con.execute("INSERT INTO sections VALUES ('49-1032', 49, ?, NULL, NULL)", (json.dumps([2003, 2026]),))
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s04', 2004, 'Regular', '2004-08-25', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (3, 's04', 2004, 'act', '273', 'SB1306', 'a3', '2004-08-25')"
    )
    clause = (
        "Section 7 of this act, relating to the repeal of title 49, chapter 6, articles 2 and 3, Arizona Revised"
        " Statutes, is effective on the earlier of the following: 1."
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, scope_article, target_kind,"
        " confidence, eff_kind, eff_clause) VALUES (3, '7', 'repeal', '49', '6', '2', 'ars', 'high', 'conditional', ?)",
        (clause,),
    )
    h = store.get_section_history(con, "49-1032")
    (e,) = [e for e in h["result"]["events"] if e["action"] == "repeal"]
    assert e["effective"] is None and e["effective_kind"] == "conditional"
    (c,) = [c for c in h["caveats"] if c["code"] == "effective_uncertain" and c.get("act")]
    assert "repealed 49-1032 on a condition and the index does not know" in c["text"]
    assert "The compilations of 2026 still hold 49-1032" in c["text"]
    assert c["text"].endswith(f"The condition, as the act prints it: {clause} ...")


def test_a_conditional_repeal_known_only_from_council_s_table_claims_no_words_of_the_condition(con):
    con.execute(
        "UPDATE act_sections SET eff_kind = 'conditional', eff_clause = ? WHERE section = '36-9004'",
        ("Legislative Council's Table of Sections Affected: COND",),
    )
    (c,) = _unsettled(con, "36-9004")
    assert c["text"].endswith(
        "Legislative Council's Table of Sections Affected lists the repeal as conditional; the history holds no words of"
        " the condition, and the act's text may print it."
    )


def test_a_section_the_latest_compilation_lacks_is_given_no_unsettled_condition(con):
    # 36-9006: the same act's repeal on a condition, and the 2024 compilation lacks it: the condition may have been met
    h = store.get_section_history(con, "36-9006")
    assert [e["effective_kind"] for e in h["result"]["events"]] == ["conditional"]
    assert not _unsettled(con, "36-9006")


def test_a_conditional_repeal_with_a_date_of_its_own_says_it_is_from_that_date(con):
    # 2018 ch. 225 sec. 11: "repealed on August 1, 2023 unless ...": the date is the clause's, not the act's; a
    # compilation of a January 1 repeal's own year holds the section after it
    con.execute(
        "UPDATE act_sections SET eff_kind = 'conditional', eff_date = '2020-01-01', eff_clause = 'Section 36-9004 is"
        " repealed from and after December 31, 2019 unless the agency approves.' WHERE section = '36-9004'"
    )
    (c,) = _unsettled(con, "36-9004")
    assert "repealed 36-9004 on a condition, from January 1, 2020, and the index does not know" in c["text"]
    assert "is the act's" not in c["text"]
    assert "The compilations of 2020 and 2024 still hold 36-9004" in c["text"]
