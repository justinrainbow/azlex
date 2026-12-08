"""Legislative Council's Table of Sections Affected dates each version of a statute an act amends twice; the index
gives each of its rows Council's value for its version, matched positively (Council's act section, its note against
the row's amending words, the action, or the one row amending the act's own earlier version), never by position, and
never a row a person reviewed. The rows are the acts' own (2005 ch. 273, 2011 ch. 281, 2008 ch. 290)."""

import sqlite3
import zlib

from azlex_tools import index

SLUG = "47th-legislature-1st-regular-session"


def _db(chapter: str, units: dict[str, str], rows: list[tuple], council: list[tuple]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, general_effective_date) VALUES (?, '2005-08-12')", (SLUG,))
    aid = con.execute(
        "INSERT INTO acts (session_slug, year, kind, chapter, path) VALUES (?, 2005, 'act', ?, 'x')", (SLUG, chapter)
    ).lastrowid
    for n, text in units.items():
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (?,?,?)", (aid, n, zlib.compress(text.encode())))
    for asec, action, section, basis, kind, day in rows:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, basis, eff_kind, eff_date) VALUES (?,?,?,?,?,?,?)",
            (aid, asec, action, section, basis, kind, day),
        )
    for section, action, effective, note in council:
        con.execute(
            "INSERT INTO council_sections (session_slug, year, section, action, chapter, effective, note, act_id)"
            " VALUES (?, 2005, ?, ?, ?, ?, ?, ?)",
            (SLUG, section, action, chapter, effective, note, aid),
        )
    return con


def _dates(con) -> dict[str, tuple]:
    return {a: (k, d) for a, k, d in con.execute("SELECT act_section, eff_kind, eff_date FROM act_sections ORDER BY id")}


def test_the_version_amending_the_acts_own_takes_the_delayed_date():
    # Laws 2005, ch. 273: sec. 2 amends 11-952, sec. 3 amends it "as amended by section 2 of this act" from 2010; the
    # index had Council's 1/1/10 on both
    con = _db(
        "273",
        {
            "2": "Sec. 2. Section 11-952, Arizona Revised Statutes, is amended to read:",
            "3": "Sec. 3. Section 11-952, Arizona Revised Statutes, as amended by section 2 of this act, is amended to read:",
        },
        [("2", "amend", "11-952", None, "stated", "2010-01-01"), ("3", "amend", "11-952", None, "stated", "2010-01-01")],
        [("11-952", "amend", "G", None), ("11-952", "amend", "1/1/10", None)],
    )
    got = index.council_version_dates(con, lambda *a: None)
    assert got["rows_changed"] == 1
    assert _dates(con) == {"2": ("general", "2005-08-12"), "3": ("stated", "2010-01-01")}
    (basis,) = con.execute("SELECT basis FROM act_sections WHERE act_section = '2'").fetchone()
    assert "Legislative Council's Table of Sections Affected" in basis


def test_a_note_naming_this_act_matches_the_version_it_amends():
    # Laws 2011, ch. 281 (here as 2005's chapter 281 for the note): "(L05, ch 281, sec 1)" is the version sec. 50 amends
    con = _db(
        "281",
        {
            "1": "Section 1. Section 3-108, Arizona Revised Statutes, is amended to read:",
            "50": "Sec. 50. Section 3-108, Arizona Revised Statutes, as amended by this act, is amended to read:",
        },
        [("1", "amend", "3-108", None, None, None), ("50", "amend", "3-108", None, None, None)],
        [("3-108", "amend", "G", None), ("3-108", "amend", "1/1/13", "(L05, ch 281, sec 1)")],
    )
    index.council_version_dates(con, lambda *a: None)
    assert _dates(con) == {"1": ("general", "2005-08-12"), "50": ("stated", "2013-01-01")}


def test_versions_with_different_actions_match_by_action():
    # Laws 2008, ch. 290's shape: an amendment from one date, a repeal from another
    con = _db(
        "290",
        {"2": "Sec. 2. Section 43-1168 is amended to read:", "5": "Sec. 5. Section 43-1168 is repealed."},
        [("2", "amend", "43-1168", None, "stated", "2018-01-01"), ("5", "repeal", "43-1168", None, "stated", "2018-01-01")],
        [("43-1168", "amend", "1/1/10", None), ("43-1168", "repeal", "1/1/18", None)],
    )
    index.council_version_dates(con, lambda *a: None)
    assert _dates(con) == {"2": ("stated", "2010-01-01"), "5": ("stated", "2018-01-01")}


def test_rows_that_cannot_be_matched_positively_are_left_and_reported():
    said = []
    con = _db(
        "273",
        {"2": "Sec. 2. Section 11-952 is amended to read:", "3": "Sec. 3. Section 11-952 is amended to read:"},
        [("2", "amend", "11-952", None, "stated", "2010-01-01"), ("3", "amend", "11-952", None, "stated", "2010-01-01")],
        [("11-952", "amend", "G", None), ("11-952", "amend", "1/1/10", None)],
    )
    got = index.council_version_dates(con, said.append)
    assert got["unmatched"] == 1 and any("11-952" in s for s in said)
    assert set(_dates(con).values()) == {("stated", "2010-01-01")}  # no match by position


def test_a_reviewed_row_is_never_overridden():
    con = _db(
        "273",
        {
            "2": "Sec. 2. Section 11-952, Arizona Revised Statutes, is amended to read:",
            "3": "Sec. 3. Section 11-952, Arizona Revised Statutes, as amended by section 2 of this act, is amended to read:",
        },
        [
            ("2", "amend", "11-952", "reviewed against the page 431", "stated", "2010-01-01"),
            ("3", "amend", "11-952", None, "stated", "2010-01-01"),
        ],
        [("11-952", "amend", "G", None), ("11-952", "amend", "1/1/10", None)],
    )
    index.council_version_dates(con, lambda *a: None)
    assert _dates(con)["2"] == ("stated", "2010-01-01")


def test_emergency_retroactive_and_conditional_values_are_left_alone():
    con = _db(
        "273",
        {"2": "Sec. 2. Section 11-952 is amended to read:", "3": "Sec. 3. Section 11-952 is repealed."},
        [("2", "amend", "11-952", None, None, None), ("3", "repeal", "11-952", None, None, None)],
        [("11-952", "amend", "G", None), ("11-952", "repeal", "G (RET)", None)],
    )
    assert index.council_version_dates(con, lambda *a: None)["pairs"] == 0
