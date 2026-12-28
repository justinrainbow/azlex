"""An act "effective from and after December 31, 2010" is in force on January 1, 2011, the day Legislative Council lists:
every date the parser reads after "from and after" (an act's, a section's, a delayed repeal's, a retroactive one's) is
stored as the next day, and the clause is kept as printed. Checked at the boundary day with the real acts' words."""

import datetime as dt
import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import acts


@pytest.mark.parametrize(
    "text,day",
    [
        ("This act is effective from and after December 31, 2010.", dt.date(2011, 1, 1)),  # Laws 2010, ch. 172, sec. 13
        ("This act is effective retroactively to from and after May 1, 2006.", dt.date(2006, 5, 2)),  # 2006 ch. 255
        ("This act applies retroactively to from and after February 29, 2024.", dt.date(2024, 3, 1)),  # 2024 ch. 16
        ("are effective fram and after June 30, 1989.", dt.date(1989, 7, 1)),  # OCR's "fram"
        ("apply retroactively to from and_ after September 28, 2021.", dt.date(2021, 9, 29)),
        # the day itself
        ("This act is effective on and after July 1, 2000.", dt.date(2000, 7, 1)),
        ("This act is effective January 1, 2011.", dt.date(2011, 1, 1)),
        # "after" alone means the same as "from and after" (Laws 1994, ch. 290); "on or after" names the day itself
        ("This act is effective after December 31, 1994.", dt.date(1995, 1, 1)),
        ("This act applies to claims arising on or after July 1, 1998.", dt.date(1998, 7, 1)),
        # the tax years a change applies to, not its first day in force (Laws 1962, ch. 66)
        (
            "The provisions of this act shall be effective for taxable years beginning after December 31, 1961.",
            dt.date(1961, 12, 31),
        ),
    ],
)
def test_the_first_day_in_force(text, day):
    assert acts.effective_day(text) == day


def test_an_act_from_and_after_a_day_is_in_force_the_next():
    # Laws 2010, ch. 172 (act 20197), sec. 13: Council's table gives its 12 sections "1/1/11"
    clause = "This act is effective from and after December 31, 2010."
    units = [acts.classify_unit(acts.Unit(number="13", kind="", text=f"Sec. 13. Delayed effective date\n\n{clause}"))]
    eff = acts.parse_effective(units, dt.date(2010, 7, 29), dt.date(2010, 4, 26), [])
    assert (eff.kind, eff.date, eff.clause) == ("stated", dt.date(2011, 1, 1), clause)  # the words as printed
    # Laws 2006, ch. 255, sec. 2: the act applies from the day after May 1
    units = [
        acts.classify_unit(
            acts.Unit(
                number="2",
                kind="",
                text="Sec. 2. Retroactivity\n\nThis act is effective retroactively to from and after May 1, 2006.",
            )
        )
    ]
    assert acts.parse_effective(units, dt.date(2006, 9, 21), dt.date(2006, 5, 4), []).applies_from == dt.date(2006, 5, 2)


def test_a_delayed_repeal_from_and_after_a_day_is_council_s_day():
    # Laws 2008, ch. 128, sec. 2: "repealed from and after September 30, 2018"; Council lists "repeal 10/1/18"
    u = acts.classify_unit(
        acts.Unit(
            number="2",
            kind="",
            text="Sec. 2. Delayed repeal\n\nSection 15-1650.01, Arizona Revised Statutes, as added by this act, is repealed "
            "from and after September 30, 2018.",
        )
    )
    [c] = [c for c in acts.parse_unit_changes(u) if c.action == "repeal"]
    assert (c.section, c.eff_kind, c.eff_date) == ("15-1650.01", "stated", dt.date(2018, 10, 1))
    assert c.eff_clause is not None and "from and after September 30, 2018" in c.eff_clause
    assert c.eff_date is not None and index.council_effective("10/1/18") == ("stated", c.eff_date.isoformat())


S10 = "49th-legislature-2nd-regular-session"


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, 'Regular Session', ?, 1)",
        [(f"s{y}", y, f"{y}-09-15") for y in range(2008, 2020) if y != 2010] + [(S10, 2010, "2010-07-29")],
    )
    return con


def test_a_section_of_2010_ch_172_as_of_the_boundary_day():
    """32-2501, amended by Laws 2010, ch. 172, sec. 1, the act effective from and after December 31, 2010: as of
    December 31 the 2009 text stands; as of January 1, 2011 the act has changed it."""
    con = _db()
    day = acts.effective_day("This act is effective from and after December 31, 2010.")
    assert day is not None
    con.execute("INSERT INTO compilations (year, path) VALUES (2009, '2009/s')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, effective_clause)"
        " VALUES (20197, ?, 2010, 'act', '172', 'p', 'stated', ?, 'This act is effective from and after December 31, 2010.')",
        (S10, day.isoformat()),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (20197, '1', 'amend', '32-2501', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z) VALUES ('32-2501', 32, 2009,"
        " '2009/s/32-2501.md', 'wayback', ?)",
        (index.z("# 32-2501. Definitions"),),
    )
    con.execute("INSERT INTO sections VALUES ('32-2501', 32, ?, 20197, 20197)", (json.dumps([2009]),))

    def gap(as_of):
        r = store.get_section(con, "32-2501", as_of=as_of)
        assert r["result"]["compilation_year"] == 2009
        [c] = [c for c in r["caveats"] if c["code"] == "snapshot_gap"]
        return [(a["chapter"], a["effective"]) for a in c.get("acts") or []]

    assert gap("2010-12-31") == []  # the 2009 text, unchanged that day
    assert gap("2011-01-01") == [("172", "2011-01-01")]  # in force: the 2009 text is no longer the law
    a = store.get_act(con, 2010, chapter="172")["result"]
    assert a["effective_date"] == "2011-01-01" and a["effective_clause"].endswith("December 31, 2010.")


def test_a_delayed_repeal_as_of_the_boundary_day():
    """Laws 2008, ch. 128 adds 15-1650.01 and repeals it from and after September 30, 2018: repealed as of
    October 1, 2018, not September 30 (a text filed under 2007 stands in for the section's last snapshot)."""
    con = _db()
    con.execute("INSERT INTO compilations (year, path) VALUES (2007, '2007/s')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, 's2008', 2008, 'act', '128', 'p', 'general', '2008-09-15')"
    )
    rep = acts.effective_day("is repealed from and after September 30, 2018")
    assert rep is not None
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date, eff_clause)"
        " VALUES (1, '1', 'add', '15-1650.01', 'ars', 'high', NULL, NULL, NULL),"
        " (1, '2', 'repeal', '15-1650.01', 'ars', 'high', 'stated', ?, 'is repealed from and after September 30, 2018')",
        (rep.isoformat(),),
    )
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z) VALUES ('15-1650.01', 15,"
        " 2007, '2007/s/15-1650.01.md', 'wayback', ?)",
        (index.z("# 15-1650.01. Fund"),),
    )
    con.execute("INSERT INTO sections VALUES ('15-1650.01', 15, ?, 1, 1)", (json.dumps([2007]),))

    def repealed(as_of):
        r = store.get_section(con, "15-1650.01", as_of=as_of)
        return [c["act"]["effective"] for c in r["caveats"] if c["code"] == "repealed"]

    assert repealed("2018-09-30") == []
    assert repealed("2018-10-01") == ["2018-10-01"]
    events = [dict(e) for e in con.execute("SELECT * FROM events WHERE section = '15-1650.01'")]
    assert store._repealed_after([e for e in events if e["effective"] is None or e["effective"] <= "2018-09-30"]) is None
    last = store._repealed_after([e for e in events if e["effective"] is None or e["effective"] <= "2018-10-01"])
    assert last is not None and last["effective"] == "2018-10-01"


def test_a_date_printed_in_capitals_is_read():
    """New language an amendment prints in capitals (1997 2nd special session ch. 4 sec. 44: "BEGINNING ON JULY 1, 1998,
    title 8, chapter 2, articles 6 and 7 ... are transferred and renumbered"); a capitalised word that is no month is
    not one."""
    import datetime as dt

    from azlex_tools.session_laws import acts

    assert acts.effective_day("BEGINNING ON JULY 1, 1998, title 8") == dt.date(1998, 7, 1)
    assert acts.effective_day("FROM AND AFTER DECEMBER 31, 2010") == dt.date(2011, 1, 1)
    assert acts.effective_day("SECTION 12, 1998") is None
    assert acts.effective_day("beginning on July 1, 1998") == dt.date(1998, 7, 1)
