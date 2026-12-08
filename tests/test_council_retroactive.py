"""Council's "(RET)" sections take the act's own retroactive date only from a whole-act clause matched on its wording."""

import sqlite3
import zlib

from azlex_tools.index import fill_council_retroactive

RET = "Legislative Council's Table of Sections Affected: G (RET)"


def _db(units: list[str], known: str | None):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, applies_from TEXT)")
    con.execute("CREATE TABLE act_units (act_id INTEGER, number TEXT, body_z BLOB)")
    con.execute(
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, section TEXT,"
        " eff_kind TEXT, eff_date TEXT, eff_clause TEXT, applies_from TEXT, basis TEXT)"
    )
    con.execute("INSERT INTO acts VALUES (1, ?)", (known,))
    for i, text in enumerate(units, 1):
        con.execute("INSERT INTO act_units VALUES (1, ?, ?)", (str(i), zlib.compress(text.encode())))
    con.execute(
        "INSERT INTO act_sections VALUES (1, 1, '1', '48-505', 'retroactive', NULL, ?, NULL,"
        " 'listed by Legislative Council''s Table of Sections Affected; not read from the act''s text')",
        (RET,),
    )
    return con


def _filled(con) -> tuple:
    assert fill_council_retroactive(con, lambda *_: None) in (0, 1)
    return con.execute("SELECT applies_from, basis FROM act_sections WHERE id = 1").fetchone()


def test_the_plain_whole_act_form_fills():
    con = _db(
        ["Sec. 1. ...", "Sec. 2. Retroactivity This act is effective retroactively to from and after June 30, 2004. Approved"],
        "2004-07-01",
    )
    day, basis = _filled(con)
    assert day == "2004-07-01"
    assert basis.endswith('own clause, sec. 2: "This act is effective retroactively to from and after June 30, 2004"')
    assert basis.startswith("listed by Legislative Council's")  # the basis before is kept


def test_a_date_without_from_and_after_is_the_day_itself():
    con = _db(["Sec. 2. Retroactivity This act applies retroactively to September 30, 2009. Approved"], "2009-09-30")
    assert _filled(con)[0] == "2009-09-30"


def test_the_taxable_years_form_fills():
    for wording in ("taxable years", "taxable periods", "tax years", "tax periods"):
        con = _db(
            [f"Sec. 3. Retroactivity This act applies retroactively to {wording} beginning from and after December 31, 2005."],
            "2006-01-01",
        )
        assert _filled(con)[0] == "2006-01-01"


def test_a_statutes_own_retroactive_words_are_not_a_second_clause():
    con = _db(
        [
            "Sec. 1. ... the effective date of withdrawal shall be retroactive to the last day of actual attendance.",
            "Sec. 10. Retroactivity This act applies retroactively to from and after June 30, 2009. Sec. 11.",
        ],
        "2009-07-01",
    )
    assert _filled(con)[0] == "2009-07-01"


def test_a_clause_naming_what_it_reaches_does_not_match():
    # 2016 ch. 9: the date is a condition on the districts, not the day the act applies from
    con = _db(["Sec. 3. Retroactivity This act applies retroactively to any districts for which the city or town council"
               " has not adopted a boundary map by January 1, 2016."], "2016-01-01")  # fmt: skip
    assert _filled(con) == (None, "listed by Legislative Council's Table of Sections Affected; not read from the act's text")
    # 2014 ch. 54: a construction date for a class of facilities
    con = _db(["Sec. 9. Retroactivity This act applies retroactively to refining facilities constructed in this state"
               " from and after December 31, 2013."], "2014-01-01")  # fmt: skip
    assert _filled(con)[0] is None


def test_a_second_clause_about_the_act_leaves_the_rows_empty():
    # 2016 ch. 128: sec. 133 has its own date beside the whole act's
    con = _db(["Sec. 133. B. ... this section is effective retroactively to from and after April 30, 2016.",
               "Sec. 138. Retroactivity This act is effective retroactively to from and after June 30, 2016."], "2016-07-01")  # fmt: skip
    assert _filled(con)[0] is None
    # 2021 ch. 413: a subsection's other date, which the act's known dates miss
    con = _db(["Sec. 9. A. Except as provided in subsection B of this section, this act applies retroactively to from and"
               " after June 30, 2021. B. Section 28-2007, Arizona Revised Statutes, as amended by this act, applies"
               " retroactively to from and after June 29, 2021."], "2021-07-01")  # fmt: skip
    assert _filled(con)[0] is None


def test_a_conditional_clause_does_not_match():
    # 2008 ch. 43: retroactive only if the general effective date falls after September 1, 2008
    con = _db(["Sec. 3. This act is effective from and after August 31, 2008, except that if the general effective date"
               " ... is after September 1, 2008 this act applies retroactively to from and after August 31, 2008."], "2008-09-01")  # fmt: skip
    assert _filled(con)[0] is None


def test_the_clauses_date_must_be_the_acts_known_one():
    con = _db(["Sec. 2. Retroactivity This act applies retroactively to from and after June 30, 2016."], "2016-05-01")
    assert _filled(con)[0] is None
    con = _db(["Sec. 2. Retroactivity This act applies retroactively to from and after June 30, 2016."], None)
    assert _filled(con)[0] is None  # no known date at all: nothing to bear the clause out
