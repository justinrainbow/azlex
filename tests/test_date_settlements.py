"""Effective dates settled by reading the acts' own words (data/review/date_settlements.tsv, never_in_force). The acts'
own words, cut."""

import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import date_settlements
from azlex_tools.session_laws.amended_dates import UNREAD_NOTE

HEADER = "\t".join(date_settlements.COLUMNS)
MR = "read by machine, not checked by a person (the act's words, as the index holds them)"
S03, S04 = "46th-legislature-1st-regular-session", "46th-legislature-2nd-regular-session"
UNREAD = (
    "Laws 2003, 2nd S.S., ch. 7, sec. 6 amended the section that dates this change (Laws 2003, ch. 212, sec. 16), but"
    " the amendment could not be read in full: it leaves another change of the act with no date that can be read. The"
    " date shown is the one that section gave before the amendment, and may not be the date this change took effect."
)


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for i, slug, y, ch, bill, kind, date in (
        (1, S03, 2003, "212", "SB1351", "stated", "2006-01-01"),
        (2, S04, 2004, "148", "HB2516", "general", "2004-08-25"),
    ):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, effective_kind, effective_date)"
            " VALUES (?, ?, ?, 'act', ?, ?, ?, ?, ?)",
            (i, slug, y, f"a{i}", ch, bill, kind, date),
        )
    rows = [
        (10, 1, "1", "amend", "6-246", None, None, f"as amended by Laws 2002; {UNREAD}"),
        (11, 1, "13", "add", "14-10101", None, None, None),
        (12, 1, "13", "add", "14-10102", None, None, None),
        (13, 1, "3", "amend", "14-1201", None, None, None),
    ]
    for rid, aid, asec, action, sec, kind, date, basis in rows:
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_date, basis,"
            " eff_uncertain) VALUES (?, ?, ?, ?, ?, 'ars', ?, ?, ?, 1)",
            (rid, aid, asec, action, sec, kind, date, basis),
        )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, basis) VALUES (20, 2, '1',"
        " 'repeal', '6-246', 'ars', 'as amended by Laws 2003, chapter 212, section 1')"
    )
    return con


def _tsv(tmp_path, *rows: str):
    p = tmp_path / "settlements.tsv"
    p.write_text("# a comment\n" + "\n".join([HEADER, *rows]) + "\n")
    return p


def _row(*cells: str) -> str:
    return "\t".join([*cells, MR])


def test_a_change_repealed_before_its_day_is_served_never_in_force(tmp_path):
    con = _db()
    words = (
        'Laws 2004, ch. 148, sec. 1: "Section 6-246, Arizona Revised Statutes, as amended by Laws 2003, chapter 212, section 1."'
    )
    path = _tsv(
        tmp_path, _row("2003", "regular", "212", "1", "6-246", "amend", "never in force", "Laws 2004 regular ch 148 § 1", words)
    )
    stats = date_settlements.apply(con, lambda *_: None, path)
    assert (stats["never_in_force"], stats["unmatched"]) == (1, [])
    basis, unc = con.execute("SELECT basis, eff_uncertain FROM act_sections WHERE id = 10").fetchone()
    assert not UNREAD_NOTE.search(basis)  # the settlement takes the unread note's place
    assert basis.endswith(f"effective date settled by reading the act's words, {MR}: {words}") and unc == 0
    e = {"act_id": 1, "act_section": "1", "action": "amend", "section": "6-246"}
    assert store._settled_never_in_force(con, e) == {"by": "Laws 2004, ch. 148 (HB2516)", "effective": "2004-08-25"}
    assert store._settled_never_in_force(con, {**e, "section": "14-1201"}) is None


def test_a_star_covers_every_change_of_the_act_section(tmp_path):
    con = _db()
    path = _tsv(
        tmp_path,
        _row(
            "2003", "regular", "212", "13", "*", "add", "never in force", "Laws 2004 regular ch 148 § 1", '"Title 14, chapter 10"'
        ),
    )
    date_settlements.apply(con, lambda *_: None, path)
    got = con.execute("SELECT section FROM never_in_force ORDER BY section").fetchall()
    assert got == [("14-10101",), ("14-10102",)]


def test_a_star_reaches_the_repeal_of_an_article(tmp_path):
    con = _db()
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, scope_title, scope_chapter,"
        " scope_article, eff_kind, eff_date, eff_uncertain) VALUES (30, 1, '15', 'repeal', NULL, 'ars', '14', '10', '1',"
        " 'stated', '2008-07-01', 0)"
    )
    row = _row("2003", "regular", "212", "15", "*", "repeal", "uncertain", "", '"the delayed repeal was itself repealed"')
    stats = date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    assert (stats["uncertain"], stats["unmatched"]) == (1, [])
    assert con.execute("SELECT eff_uncertain FROM act_sections WHERE id = 30").fetchone() == (1,)
    # a dated row reaches it too (Laws 1966, ch. 95, sec. 14's repeal of an article takes its own day)
    row = _row("2003", "regular", "212", "15", "*", "repeal", "date 2009-01-01 stated", "", '"words"')
    stats = date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    assert (stats["dated"], stats["unmatched"]) == (1, [])
    assert con.execute("SELECT eff_date, eff_kind, eff_uncertain FROM act_sections WHERE id = 30").fetchone() == (
        "2009-01-01",
        "stated",
        0,
    )
    # a never-in-force or note row naming every section does not
    for form, by in (("never in force", "Laws 2004 regular ch 148 § 1"), ("note", "")):
        row = _row("2003", "regular", "212", "15", "*", "repeal", form, by, '"words"')
        assert date_settlements.match(con, date_settlements.load(_tsv(tmp_path, row))[0]) == []


def test_a_never_in_force_row_reaching_a_change_with_no_section_is_refused(tmp_path, monkeypatch):
    con = _db()
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, scope_title) VALUES (31, 1,"
        " '16', 'repeal', NULL, 'ars', '14')"
    )
    monkeypatch.setattr(date_settlements, "match", lambda con, row: [(31, None)])
    row = _row("2003", "regular", "212", "16", "*", "repeal", "never in force", "Laws 2004 regular ch 148 § 1", '"w"')
    with pytest.raises(ValueError, match="no section"):
        date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))


def test_a_date_and_an_uncertain_mark_are_set(tmp_path):
    con = _db()
    path = _tsv(
        tmp_path,
        _row("2003", "regular", "212", "3", "14-1201", "amend", "date 2004-01-01 conditional uncertain", "", '"the words"'),
        _row("2003", "regular", "212", "1", "6-246", "amend", "note", "", '"a note"'),
    )
    stats = date_settlements.apply(con, lambda *_: None, path)
    assert (stats["dated"], stats["noted"]) == (1, 1)
    assert con.execute("SELECT eff_date, eff_kind, eff_uncertain FROM act_sections WHERE id = 13").fetchone() == (
        "2004-01-01",
        "conditional",
        1,
    )


def test_a_change_waiting_on_a_condition_with_no_day_loses_its_day(tmp_path):
    con = _db()
    con.execute("UPDATE act_sections SET eff_uncertain = 0 WHERE id = 13")
    row = _row("2003", "regular", "212", "3", "14-1201", "amend", "conditional uncertain", "", '"only on the occurrence"')
    stats = date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    assert (stats["uncertain"], stats["already"]) == (1, [])
    got = con.execute("SELECT eff_date, eff_kind, eff_uncertain FROM act_sections WHERE id = 13").fetchone()
    assert got == (None, "conditional", 1)
    assert date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))["already"]


def test_not_retroactive_drops_the_day_the_change_was_read_to_apply_from(tmp_path):
    con = _db()
    con.execute("UPDATE act_sections SET eff_kind = 'retroactive', applies_from = '1997-01-02' WHERE id = 13")
    words = '"was denied by the court of appeals after January 1, 1997": who may appeal, not the change'
    row = _row("2003", "regular", "212", "3", "14-1201", "amend", "date 2004-01-01 general not retroactive", "", words)
    date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    got = con.execute("SELECT eff_date, eff_kind, eff_uncertain, applies_from FROM act_sections WHERE id = 13").fetchone()
    assert got == ("2004-01-01", "general", 0, None)


def test_an_unmatched_row_is_reported_not_applied(tmp_path):
    con = _db()
    path = _tsv(tmp_path, _row("2003", "regular", "212", "99", "1-101", "amend", "note", "", '"words"'))
    assert len(date_settlements.apply(con, lambda *_: None, path)["unmatched"]) == 1


@pytest.mark.parametrize(
    "row",
    [
        _row("2003", "regular", "212", "1", "6-246", "amend", "never in force", "", '"words"'),  # no repealing act
        _row("2003", "regular", "212", "1", "6-246", "amend", "date soon", "", '"words"'),  # no reading of the date
        "\t".join(["2003", "regular", "212", "1", "6-246", "amend", "note", "", '"words"', "a human reviewer"]),
        _row("2003", "regular", "212", "1", "6-246", "amend", "note", "", " "),  # no words quoted
        _row("2003", "regular", "212", "1", "6-246", "amend", "date 2004-13-45 stated", "", '"words"'),  # no such day
        _row("2003", "regular", "212", "1", "6-246", "amend", "date 2004-01-01 soonish", "", '"words"'),  # no such kind
    ],
)
def test_a_row_out_of_form_is_refused(tmp_path, row):
    with pytest.raises(ValueError):
        date_settlements.load(_tsv(tmp_path, row))


@pytest.mark.parametrize(
    "second",
    [
        _row("2003", "regular", "212", "13", "14-10101", "add", "note", "", '"other words"'),  # the same change again
        _row("2003", "regular", "212", "13", "*", "add", "note", "", '"other words"'),  # every change of its act section
    ],
)
def test_two_rows_on_one_change_are_refused(tmp_path, second):
    first = _row("2003", "regular", "212", "13", "14-10101", "add", "date 2004-01-01 stated", "", '"words"')
    with pytest.raises(ValueError, match="a second row"):
        date_settlements.load(_tsv(tmp_path, first, second))


def test_a_change_a_person_reviewed_is_left_as_they_read_it(tmp_path):
    con = _db()
    con.execute("UPDATE act_sections SET basis = 'reviewed against the page: p. 12', eff_date = '2003-09-18' WHERE id = 13")
    row = _row("2003", "regular", "212", "3", "14-1201", "amend", "date 2004-01-01 stated", "", '"words"')
    stats = date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    assert len(stats["reviewed"]) == 1 and stats["dated"] == 0
    assert con.execute("SELECT eff_date, basis FROM act_sections WHERE id = 13").fetchone() == (
        "2003-09-18",
        "reviewed against the page: p. 12",
    )


def test_a_row_the_rules_already_give_is_reported(tmp_path):
    con = _db()
    con.execute("UPDATE act_sections SET eff_date = '2004-01-01', eff_kind = 'stated', eff_uncertain = 0 WHERE id = 13")
    row = _row("2003", "regular", "212", "3", "14-1201", "amend", "date 2004-01-01 stated", "", '"words"')
    stats = date_settlements.apply(con, lambda *_: None, _tsv(tmp_path, row))
    assert len(stats["already"]) == 1 and stats["dated"] == 1  # still applied, and named so the row can leave the file


def test_the_file_is_applied_after_every_rule_that_dates_a_row():
    """The order index.build applies the dating steps in: the reviewed rows first, the settlements after the rules."""
    import inspect

    src = inspect.getsource(index.build)
    steps = [
        'validation["reviewed"] =',
        'validation["council_event_days"] =',
        'validation["bill_conditions"] =',
        'validation["amended_dates"] =',
        'validation["retroactive_in_part"] =',
        'validation["date_settlements"] =',
        'people["conditions"] =',  # the ballot-measure conditions, after: they mark a change, not its day
    ]
    assert all(src.count(s) == 1 for s in steps)
    at = [src.index(s) for s in steps]
    assert at == sorted(at)


def test_the_held_file_has_the_same_form_and_is_not_applied():
    held = date_settlements.load(date_settlements.PATH.with_name("date_settlements_held.tsv"))
    applied = {tuple(r[k] for k in date_settlements.COLUMNS[:6]) for r in date_settlements.load()}
    assert held and not applied & {tuple(r[k] for k in date_settlements.COLUMNS[:6]) for r in held}


def test_the_file_loads_and_every_row_quotes_its_words():
    rows = date_settlements.load()
    assert rows and all(
        r["words"].strip() and r["settled_by"].startswith("read by machine, not checked by a person") for r in rows
    )
