"""Conditions on another bill's becoming law, settled by the chapter that bill became (bill_conditions). Modelled on
Laws 1995, ch. 197, sec. 8 and Laws 1997, ch. 220, sec. 109; the acts' own words, cut."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import bill_conditions, conditions

S = "42nd-legislature-1st-regular-session"
WHOLE = (
    "Sec. 8. Conditional enactment\n\nThis act is effective only if Senate Bill 1158, forty-second legislature, first"
    " regular session, relating to fees assessed against juveniles adjudicated delinquent, is enacted into law.\n\n"
    "Approved by the Governor April 19, 1995."
)
ROWS = (
    "Sec. 109. Conditional enactment\n\nSections 2 and 5 of this act are effective from and after June 30, 1996 only if"
    " Senate Bill 1158, forty-second legislature, first regular session, relating to juvenile fees, is enacted into law."
)


def _db(clause: str = WHOLE, bill: str = "SB1158", signed: str | None = "1995-04-14") -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.executescript(conditions.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1995, '1995-07-13')", (S,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind, effective_date)"
        " VALUES (1, ?, 1995, 'act', 'a1', '101', ?, ?, 'emergency', ?)",
        (S, bill, signed, signed),
    )
    whole = clause is WHOLE
    flat = " ".join(clause.split("\n\n")[1].split())
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind, effective_date,"
        " effective_clause, effective_uncertain) VALUES (2, ?, 1995, 'act', 'a2', '197', 'SB1149', '1995-04-19', ?, ?, ?, ?)",
        (S, "conditional" if whole else "general", None if whole else "1995-07-13", flat if whole else None, int(whole)),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (2, '8', 'conditional', 'Conditional enactment', ?)",
        (zlib.compress(clause.encode()),),
    )
    for sid, unit in ((10, "2"), (11, "3")):
        waits = not whole and unit == "2"
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_clause,"
            " eff_uncertain, basis) VALUES (?, 2, ?, 'amend', ?, 'ars', ?, ?, ?, 'as amended by this act')",
            (sid, unit, f"8-{sid}", "conditional" if waits else None, flat[:300] if waits else None, int(waits)),
        )
    return con


def test_an_act_waiting_on_a_bill_that_became_law_takes_the_general_date_with_a_note():
    con = _db()
    stats = bill_conditions.apply(con, lambda *_: None)
    kind, date, uncertain, note = con.execute(
        "SELECT effective_kind, effective_date, effective_uncertain, effective_note FROM acts WHERE id = 2"
    ).fetchone()
    assert (kind, date, uncertain) == ("conditional", "1995-07-13", 0)
    assert note == (
        "In force July 13, 1995, the session's general effective date: the bill this act waited on, S.B. 1158, became law"
        " as Laws 1995, ch. 101 (approved April 14, 1995); not a date the act prints."
    )
    assert con.execute("SELECT condition_act_id, passed, measure_id FROM act_conditions").fetchall() == [(1, 1, None)]
    assert len(stats["acts_met"]) == 1


def test_a_bill_of_another_session_does_not_settle_it():
    con = _db()
    con.execute("UPDATE acts SET session_slug = '41st-legislature-2nd-regular-session' WHERE id = 1")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT effective_date, effective_uncertain FROM acts WHERE id = 2").fetchone() == (None, 1)
    assert stats["acts_held"] and "is not one chapter" in stats["acts_held"][0]


def test_a_named_chapter_with_no_approval_date_is_held():
    con = _db(signed=None)
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT effective_date FROM acts WHERE id = 2").fetchone() == (None,)
    assert "no approval date" in stats["acts_held"][0]


def test_rows_waiting_alone_take_the_clause_date_and_a_note_before_the_date_note():
    con = _db(clause=ROWS)
    con.execute("UPDATE act_sections SET basis = basis || '; effective date from sec. 109 of this act' WHERE id = 10")
    bill_conditions.apply(con, lambda *_: None)
    index.date_note_last(con, lambda *_: None)
    kind, date, uncertain, basis = con.execute(
        "SELECT eff_kind, eff_date, eff_uncertain, basis FROM act_sections WHERE id = 10"
    ).fetchone()
    assert (kind, date, uncertain) == ("conditional", "1996-07-01", 0)
    assert basis.split("; ") == [
        "as amended by this act",
        "condition met: S.B. 1158 became law as Laws 1995, ch. 101 (approved April 14, 1995), in force July 1, 1996, the"
        " date the clause prints",
        "effective date from sec. 109 of this act",
    ]
    assert con.execute("SELECT eff_kind, eff_date FROM act_sections WHERE id = 11").fetchone() == (None, None)


def test_a_condition_that_a_bill_not_become_law_is_held():
    con = _db(clause=ROWS.replace("is enacted into law", "does not become law"))
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date, eff_uncertain FROM act_sections WHERE id = 10").fetchone() == (None, 1)
    assert "does not become law" in stats["rows_held"][0]


def test_a_condition_on_one_section_of_the_bill_is_held_where_the_chapter_lacks_it():
    con = _db(clause=ROWS.replace("Senate Bill 1158, forty", "Senate Bill 1158, section 4, forty"))
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date FROM act_sections WHERE id = 10").fetchone() == (None,)
    assert "the index holds no section 4 of the chapter" in stats["rows_held"][0]


def test_a_condition_on_one_section_of_the_bill_is_met_where_the_chapter_has_it_and_no_item_veto():
    # 2013 ch. 231 sec. 5: "Sections 3 and 4 of this act are not effective unless senate bill 1223, section 24, ...
    # becomes law"
    con = _db(clause=ROWS.replace("Senate Bill 1158, forty", "Senate Bill 1158, section 4, forty"))
    con.execute("INSERT INTO act_units (act_id, number, kind) VALUES (1, '4', 'amend')")
    bill_conditions.apply(con, lambda *_: None)
    date, basis = con.execute("SELECT eff_date, basis FROM act_sections WHERE id = 10").fetchone()
    assert date == "1996-07-01"
    assert basis.endswith(
        "condition met: S.B. 1158 section 4 became law in Laws 1995, ch. 101 (approved April 14, 1995), in force July 1,"
        " 1996, the date the clause prints"
    )
    assert (
        "its section 4 is in that chapter as the index holds it, with no item veto"
        in con.execute("SELECT basis FROM act_conditions").fetchone()[0]
    )
    # an item veto of that section holds it again
    con = _db(clause=ROWS.replace("Senate Bill 1158, forty", "Senate Bill 1158, section 4, forty"))
    con.execute("INSERT INTO act_units (act_id, number, kind) VALUES (1, '4', 'amend')")
    con.execute("INSERT INTO item_vetoes (act_id, act_section, action, section) VALUES (1, '4', 'amend', '8-1')")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date FROM act_sections WHERE id = 10").fetchone() == (None,)
    assert "item veto" in stats["rows_held"][0]


def test_a_bill_described_on_another_subject_than_its_chapter_is_held():
    # 1995 ch. 271 sec. 13: "Senate Bill 1184, ..., relating to motor carriers"; the session's S.B. 1184 is the lottery's
    con = _db(clause=ROWS.replace("juvenile fees", "motor carriers"))
    con.execute("UPDATE acts SET title_text = 'AMENDING SECTIONS 5-502 AND 5-504; RELATING TO THE STATE LOTTERY' WHERE id = 1")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date FROM act_sections WHERE id = 10").fetchone() == (None,)
    assert "described as relating to motor carriers" in stats["rows_held"][0]
    assert stats["described"] == ["Laws 1995, ch. 197: relating to motor carriers (another subject)"]
    con = _db(clause=ROWS)
    con.execute("UPDATE acts SET title_text = 'RELATING TO JUVENILES; PRESCRIBING FEES' WHERE id = 1")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date FROM act_sections WHERE id = 10").fetchone() == ("1996-07-01",)
    assert stats["described"] == ["Laws 1995, ch. 197: relating to juvenile fees (title)"]


def test_a_whole_act_takes_the_date_it_prints_in_another_unit():
    # 1983 1st S.S. ch. 15: sec. 2 waits on S.B. 1027; sec. 3 "This act is effective from and after June 30, 1984"
    con = _db()
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (2, '9', 'effective_date', 'Effective date', ?)",
        (zlib.compress(b"Sec. 9. Effective date\n\nThis act js effective from and after June 30, 1996."),),
    )
    stats = bill_conditions.apply(con, lambda *_: None)
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 2").fetchone()
    assert date == "1996-07-01"
    assert note.startswith("In force July 1, 1996, the date the act prints:")
    assert stats["acts_met"][0].startswith("Laws 1995, ch. 197: 1996-07-01 (the date the act prints)")


def test_a_bill_filed_after_passing_over_the_veto_meets_a_condition_on_its_filing():
    # 1981 7th S.S. ch. 2: "unless house bill 2002, ..., is filed in the office of the secretary of state after final
    # action by the governor or following adoption of house bill 2002 notwithstanding his objection"
    clause = WHOLE.replace(
        "is enacted into law.",
        "is filed in the office of the secretary of state after final action by the governor or following adoption of"
        " senate bill 1158 notwithstanding his objection as provided in Article V, § 7, Constitution of Arizona.",
    )
    con = _db(clause=clause, signed=None)
    con.execute(
        "UPDATE acts SET effective_kind = 'conditional', effective_date = NULL, effective_uncertain = 1, effective_clause = ?"
        " WHERE id = 2",
        (" ".join(clause.split("\n\n")[1].split()),),
    )
    con.execute(
        "UPDATE acts SET over_veto = 1, vetoed_date = '1995-04-10', overridden_date = '1995-04-12',"
        " title_text = 'RELATING TO JUVENILES; PRESCRIBING FEES ASSESSED AGAINST JUVENILES' WHERE id = 1"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (1, '2', 'other', ?)",
        (zlib.compress(b"Sec. 2. ... Filed in the Office of the Secretary of State, April 13, 1995."),),
    )
    bill_conditions.apply(con, lambda *_: None)
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 2").fetchone()
    assert date == "1995-07-13"
    assert (
        "(passed over the Governor's veto April 12, 1995, filed in the Office of the Secretary of State April 13, 1995)" in note
    )


def test_two_changes_of_one_statute_are_told_apart_by_the_act_section_each_part_names():
    # 2021 ch. 265 sec. 3: A waits on H.B. 2521 not becoming law (sec. 1's version), B on its becoming law (sec. 2's)
    clause = (
        "Sec. 109. Conditional enactment\n\nA. Section 8-10, Arizona Revised Statutes, as amended by section 2 of this"
        " act, becomes effective only if Senate Bill 1158, forty-second legislature, first regular session, does not"
        " become law. B. Section 8-10, Arizona Revised Statutes, as amended by section 3 of this act, becomes effective"
        " only if Senate Bill 1158, forty-second legislature, first regular session, becomes law."
    )
    con = _db(clause=clause)
    flat = " ".join(clause.split("\n\n")[1].split())
    con.execute(
        "UPDATE act_sections SET section = '8-10', eff_kind = 'conditional', eff_clause = ?, eff_uncertain = 1", (flat[:300],)
    )
    stats = bill_conditions.apply(con, lambda *_: None)
    rows = con.execute("SELECT act_section, eff_date FROM act_sections ORDER BY id").fetchall()
    assert rows == [("2", None), ("3", "1995-07-13")]
    assert "does not become law" in stats["rows_held"][0]
    assert stats["rows_unmatched"] == []


def test_rows_holding_their_own_lettered_part_are_settled_by_it():
    # 2021 ch. 265 sec. 3 as the parts are now held: each row's clause is its own part, and B opens with the words sec.
    # 2's amending sentence opens with ("Section 36-2939, ..., as amended by House Bill 2521, section 4 ...")
    by_bill = "Section 8-10, Arizona Revised Statutes, as amended by Senate Bill 1158, section 4, forty-second legislature"
    part_a = (
        "Section 8-10, Arizona Revised Statutes, as amended by section 2 of this act, becomes effective only if Senate"
        " Bill 1158, forty-second legislature, first regular session, does not become law."
    )
    part_b = (
        f"{by_bill}, first regular session, and as amended by section 3 of this act, becomes effective only if Senate"
        " Bill 1158, forty-second legislature, first regular session, becomes law."
    )
    con = _db(clause=f"Sec. 109. Conditional enactment\n\nA. {part_a} B. {part_b}")
    con.execute(
        "INSERT INTO act_units (id, act_id, number, kind, heading, body_z) VALUES (0, 2, '3', 'amendment', NULL, ?)",  # before the clause
        (zlib.compress(f"Sec. 3. {by_bill}, first regular session, is amended to read: 8-10. Text".encode()),),
    )
    con.execute("UPDATE act_sections SET section = '8-10', eff_kind = 'conditional', eff_uncertain = 1")
    con.execute("UPDATE act_sections SET eff_clause = ? WHERE act_section = '2'", (part_a,))
    con.execute("UPDATE act_sections SET eff_clause = ? WHERE act_section = '3'", (part_b,))
    bill_conditions.apply(con, lambda *_: None)
    rows = con.execute("SELECT act_section, eff_date FROM act_sections ORDER BY id").fetchall()
    assert rows == [("2", None), ("3", "1995-07-13")]


def test_an_emergency_act_takes_the_later_approval_not_the_general_date():
    con = _db()
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (2, '9', 'emergency', 'Emergency', ?)",
        (zlib.compress(b"To preserve the public peace, health and safety ..."),),
    )
    bill_conditions.apply(con, lambda *_: None)
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 2").fetchone()
    assert date == "1995-04-19"
    assert note.startswith("In force April 19, 1995, the day the act was approved (an emergency measure): the bill")


def test_lettered_subsections_each_settle_their_own_statutes_with_their_own_bill():
    clause = (
        "Sec. 109. Conditional enactment\n\nA. Section 8-210, Arizona Revised Statutes, as amended by this act, does not"
        " become effective unless Senate Bill 1158, forty-second legislature, first regular session, becomes law."
        " B. Section 8-211, Arizona Revised Statutes, as amended by this act, does not become effective unless House Bill"
        " 2001, forty-second legislature, first regular session, becomes law."
    )
    con = _db(clause=clause)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind, effective_date)"
        " VALUES (3, ?, 1995, 'act', 'a3', '150', 'HB2001', '1995-05-01', 'general', '1995-07-13')",
        (S,),
    )
    con.execute("UPDATE act_sections SET section = '8-2' || substr(section, 3)")
    con.execute(
        "UPDATE act_sections SET eff_kind = 'conditional', eff_clause = (SELECT eff_clause FROM act_sections WHERE id = 10)"
    )
    bill_conditions.apply(con, lambda *_: None)
    notes = dict(con.execute("SELECT section, basis FROM act_sections"))
    assert "S.B. 1158 became law as Laws 1995, ch. 101" in notes["8-210"] and "H.B." not in notes["8-210"]
    assert "H.B. 2001 became law as Laws 1995, ch. 150" in notes["8-211"] and "S.B." not in notes["8-211"]


def _served(con: sqlite3.Connection, tmp_path, section: str) -> list[dict]:
    path = tmp_path / f"index-{section}.sqlite"
    con.commit()
    con.execute("VACUUM INTO ?", (str(path),))
    result = store.get_section_history(store.open_db(path), section)["result"]
    return [e for e in result["events"] if e["act_id"] == 2]


def test_a_row_the_step_settles_serves_where_its_date_came_from_and_how_the_condition_was_met(tmp_path):
    con = _db(clause=ROWS)
    bill_conditions.apply(con, lambda *_: None)
    (e,) = _served(con, tmp_path, "8-10")
    assert (e["effective"], e["uncertain"]) == ("1996-07-01", 0)
    assert e["effective_source"] == "the act's own effective-date clause, whose condition was met"
    assert e["condition_met"] == "Senate Bill 1158 became law as Laws 1995, ch. 101"


def test_every_row_of_a_whole_act_the_step_settles_serves_both_fields(tmp_path):
    con = _db()
    bill_conditions.apply(con, lambda *_: None)
    for section in ("8-10", "8-11"):
        (e,) = _served(con, tmp_path, section)
        assert (e["effective"], e["uncertain"]) == ("1995-07-13", 0)
        assert e["effective_source"] == e["condition_met"] == "Senate Bill 1158 became law as Laws 1995, ch. 101"


def test_a_row_settled_on_one_section_of_the_bill_serves_that_section(tmp_path):
    con = _db(clause=ROWS.replace("Senate Bill 1158, forty", "Senate Bill 1158, section 4, forty"))
    con.execute("INSERT INTO act_units (act_id, number, kind) VALUES (1, '4', 'amend')")
    bill_conditions.apply(con, lambda *_: None)
    (event,) = [e for e in _served(con, tmp_path, "8-10") if e["act_id"] == 2]
    assert event["condition_met"] == "Senate Bill 1158 section 4 became law in Laws 1995, ch. 101"
