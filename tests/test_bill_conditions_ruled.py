"""The two condition rows ruled on 2026-12-12 to follow the server's reading (Laws 1998, ch. 289, sec. 13 and Laws 2021,
ch. 265, sec. 1), from the acts' own sentences; the rule is confined to them."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import bill_conditions, conditions

S98 = "43rd-legislature-2nd-regular-session"
S21 = "55th-legislature-1st-regular-session"
C98 = (
    "Section 13-3601, Arizona Revised Statutes, as amended by this act, is effective only if House Bill 2142, relating"
    " to domestic violence, is enacted into law."
)
C21 = (
    "Section 36-2939, Arizona Revised Statutes, as amended by section 1 of this act, becomes effective only if House"
    " Bill 2521, fifty-fifth legislature, first regular session, relating to the Arizona long-term care system, does not"
    " become law."
)


def _db(
    slug: str, year: int, general: str, chapter: str, clause: str, section: str, bill: tuple, unit: str
) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.executescript(conditions.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, ?, ?)", (slug, year, general))
    code, bchapter, signed, title = bill
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind, effective_date,"
        " title_text) VALUES (1, ?, ?, 'act', 'a1', ?, ?, ?, 'general', ?, ?)",
        (slug, year, bchapter, code, signed, general, title),
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind, effective_date)"
        " VALUES (2, ?, ?, 'act', 'a2', ?, 'HB9999', ?, 'general', ?)",
        (slug, year, chapter, signed, general),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (2, '14', 'conditional', 'Conditional"
        " enactment', ?)",
        (zlib.compress(f"Sec. 14. Conditional enactment\n\n{clause}".encode()),),
    )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_clause,"
        " eff_uncertain, confidence) VALUES (10, 2, ?, 'amend', ?, 'ars', 'conditional', ?, 1, 'high')",
        (unit, section, clause),
    )
    return con


def _1998(slug: str = S98) -> sqlite3.Connection:
    return _db(slug, 1998, "1998-08-21", "289", C98, "13-3601",
               ("HB2142", "294", "1998-06-01", "AN ACT ... RELATING TO DOMESTIC VIOLENCE."), "13")  # fmt: skip


def _2021(slug: str = S21) -> sqlite3.Connection:
    return _db(slug, 2021, "2021-09-29", "265", C21, "36-2939",
               ("HB2521", "86", "2021-03-23", "AN ACT ... RELATING TO THE ARIZONA LONG-TERM CARE SYSTEM."), "1")  # fmt: skip


def _served(con: sqlite3.Connection, tmp_path, section: str) -> tuple[dict, list[dict]]:
    path = tmp_path / f"i-{section}.sqlite"
    con.commit()
    con.execute("VACUUM INTO ?", (str(path),))
    out = store.get_section_history(store.open_db(path), section)
    return next(e for e in out["result"]["events"] if e["act_id"] == 2), out["caveats"]


def test_a_condition_naming_no_session_is_met_by_the_acts_own_session_for_the_ruled_row(tmp_path):
    con = _1998()
    stats = bill_conditions.apply(con, lambda *_: None)
    date, uncertain, basis = con.execute("SELECT eff_date, eff_uncertain, basis FROM act_sections WHERE id = 10").fetchone()
    assert (date, uncertain) == ("1998-08-21", 0)
    assert basis == (
        "condition met: H.B. 2142 became law as Laws 1998, ch. 294 (approved June 1, 1998), in force August 21, 1998,"
        " the session's general effective date"
    )
    assert stats["rows_held"] == []
    # served as the other met rows are
    e, _ = _served(con, tmp_path, "13-3601")
    assert (e["effective"], e["uncertain"]) == ("1998-08-21", 0)
    assert "H.B. 2142 became law as Laws 1998, ch. 294" in e["basis"]


def test_the_no_session_rule_reaches_no_other_act():
    # the same sentence in another act (1996 ch. 284 is of this form) stays held
    con = _1998(slug="42nd-legislature-2nd-regular-session")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT eff_date, eff_uncertain FROM act_sections WHERE id = 10").fetchone() == (None, 1)
    assert "the session the bill is named in is not read" in stats["rows_held"][0]


def test_a_bill_that_was_not_to_become_law_and_did_leaves_the_ruled_change_never_in_force(tmp_path):
    con = _2021()
    stats = bill_conditions.apply(con, lambda *_: None)
    date, uncertain, basis = con.execute("SELECT eff_date, eff_uncertain, basis FROM act_sections WHERE id = 10").fetchone()
    assert (date, uncertain) == (None, 0)  # settled: nothing about it is uncertain
    assert basis == (
        "condition failed: H.B. 2521 became law as Laws 2021, ch. 86 (approved March 23, 2021): this change never took effect"
    )
    assert len(stats["rows_failed"]) == 1
    # the section's page keys on the event's sentence, the act's page on the basis: both say it
    e, caveats = _served(con, tmp_path, "36-2939")
    assert e["condition_failed"] == "This change never took effect: House Bill 2521 became law as Laws 2021, ch. 86."
    assert e["effective"] is None
    assert not e.get("uncertain")
    assert "condition failed: H.B. 2521" in e["basis"]
    assert any(c["code"] == "never_took_effect" for c in caveats)


def test_the_negative_rule_reaches_no_other_act():
    con = _2021(slug="54th-legislature-1st-regular-session")
    stats = bill_conditions.apply(con, lambda *_: None)
    assert con.execute("SELECT basis FROM act_sections WHERE id = 10").fetchone() == (None,)
    assert "does not become law" in stats["rows_held"][0]
