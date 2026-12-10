import sqlite3

import pytest

from azlex_tools.index import SCHEMA
from azlex_tools.session_laws import reviewed

HEAD = "| # | year | chapter | act sec. | action | section as read | why | hint | page | says | settled by | corrected |\n"


def _db():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, '7th-legislature-regular-session', 1925, 'act', 20, 'a')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (2, '6th-legislature-regular-session', 1923, 'act', 51, 'b')"
    )
    for sec, conf in (("RS1913 Civil 3008", "low"), ("RS1913 Civil 3004", "low"), ("RS1913 Civil 3005", "high")):
        con.execute("INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
                    " VALUES (1, '13', 'repeal', ?, 'rs1913', ?)", (sec, conf))  # fmt: skip
    return con


def test_parse_change():
    assert reviewed.parse_change("renumber 32-741.04 > 32-730.06") == {
        "action": "renumber", "kind": "ars", "section": "32-741.04", "new_number": "32-730.06"}  # fmt: skip
    c = reviewed.parse_change("amend Laws 1993 special-2 ch 6 § 35")
    assert (c["target_year"], c["target_session"], c["target_chapter"], c["target_section"]) == (1993, "special-2", "6", "35")
    assert reviewed.parse_change("repeal Laws 1923 regular ch 51")["target_section"] is None
    c = reviewed.parse_change("add_chapter title 45 chapter 6")
    assert (c["section"], c["scope_title"], c["scope_chapter"], c["scope_article"]) == (None, "45", "6", None)
    with pytest.raises(ValueError):
        reviewed.parse_change("repeal section three")


def test_apply_replaces_misreadings(tmp_path):
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD
        + "| 346 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | you | repeal RS1913 Civil 3003; repeal RS1913 Civil 3004; repeal RS1913 Civil 3005; repeal Laws 1923 regular ch 51 |\n"
        + "| 347 | 1925 | 20 | 13 | repeal | RS1913 Civil 3004 | x |  | p |  | covered | see #346 |\n")  # fmt: skip
    con = _db()
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["not_found"] == [] and stats["deleted"] == 2
    got = con.execute("SELECT section, confidence, target_act_id FROM act_sections ORDER BY id").fetchall()
    assert ("RS1913 Civil 3008", "low", None) not in got
    assert {(s, c) for s, c, _ in got} == {("RS1913 Civil 3005", "high"), ("RS1913 Civil 3003", "high"),
                                          ("RS1913 Civil 3004", "high"), (None, "high")}  # fmt: skip
    assert (None, "high", 2) in got  # the repealed chapter, linked to its act


def test_only_list_drops_other_readings(tmp_path):
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD
        + "| 1 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | you | only: repeal RS1913 Civil 3003; repeal RS1913 Civil 3005 |\n")  # fmt: skip
    con = _db()
    reviewed.apply(con, log=lambda *_: None, path=p)
    got = {s for (s,) in con.execute("SELECT section FROM act_sections")}
    assert got == {"RS1913 Civil 3003", "RS1913 Civil 3005"}  # the misread 3004 reading is gone too


def test_only_the_user_is_reviewed_against_the_page():
    assert reviewed.basis_of("your reading of the page", 1).startswith("reviewed against the page by a human reviewer")
    assert reviewed.basis_of("covered by #285's page sentence", 2).startswith("reviewed against the page by a human reviewer")
    for machine in ("read by machines (glm-ocr and deepseek-ocr-2 agree, matching our OCR)",
                    "both vision readers (GLM-OCR, DeepSeek-OCR-2), matching the OCR",
                    "covered by #85's sentence (the volume's text layer)"):  # fmt: skip
        assert reviewed.basis_of(machine, 3).startswith("read by machines, not checked by a person")
    assert reviewed.basis_of("Council's Table of Sections Affected", 4).startswith("settled by Legislative Council")


def test_expire_change():
    c = reviewed.parse_change("expire 43-1031 on 1985-01-01")
    assert (c["action"], c["section"], c["eff_date"]) == ("expire", "43-1031", "1985-01-01")


def test_missing_row_adds_what_the_page_prints(tmp_path):
    # an act section the parser read nothing from (1977 ch. 142 secs. 18-34): its changes are added, once
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 578 | 1925 | 20 | 14 | missing |  | x |  | p |  | your reading of the page | repeal RS1913 Civil 3010; repeal title 13 chapter 2 article 27 |\n")  # fmt: skip
    con = _db()
    for _ in range(2):
        reviewed.apply(con, log=lambda *_: None, path=p)
    got = con.execute("SELECT section, scope_article, confidence FROM act_sections WHERE act_section = '14'").fetchall()
    assert sorted(got, key=str) == sorted([("RS1913 Civil 3010", None, "high"), (None, "27", "high")], key=str)


def test_a_high_confidence_row_is_replaced_on_two_agreeing_machine_readers(tmp_path):
    def row(n, why, by):
        return f"| {n} | 1925 | 20 | 13 | repeal | RS1913 Civil 3005 | {why} |  | p |  | {by} | repeal RS1913 Civil 3006 |\n"

    order = "high-confidence reading out of the act's order, read as RS1913 Civil 3005"
    title = "high-confidence reading the act's title prints otherwise"
    two = "read by machines (text layer and glm-ocr agree; the act's order)"
    one = "read by machines (text layer only; the act's order)"
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + row(1, order, two) + row(2, order, one) + row(3, title, two) + row(4, order, "your reading of the page"))
    got = {r["n"]: r["replace_high"] for r in reviewed.load(p)}
    assert got == {1: True, 2: False, 3: True, 4: True}
    con = _db()
    p.write_text(HEAD + row(1, order, two))
    reviewed.apply(con, log=lambda *_: None, path=p)
    got = {s for (s,) in con.execute("SELECT section FROM act_sections WHERE confidence = 'high'")}
    assert "RS1913 Civil 3006" in got and "RS1913 Civil 3005" not in got


def test_a_repealed_range_covers_the_decimal_sections_known_inside_it(tmp_path):
    from azlex_tools import index

    assert reviewed.parse_change("range 13-133 through 13-144") == {
        "action": "range",
        "kind": "ars",
        "lo": "13-133",
        "hi": "13-144",
    }
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 9 | 1925 | 20 | 14 | missing |  | x |  | p |  | your reading of the page | repeal 13-133; repeal 13-134; range 13-133 through 13-144 |\n")  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (3, '7th-legislature-regular-session', 1925, 'act', 90, 'c')"
    )
    for act, sec in ((2, "13-135.01"), (2, "13-144.01"), (3, "13-136.01")):  # an earlier act's; past the range; a later chapter's
        con.execute("INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (?, '1', 'add', ?, 'ars', 'high')", (act, sec))  # fmt: skip
    reviewed.apply(con, log=lambda *_: None, path=p)
    stats = index.range_repeals(con, lambda *_: None, reviewed.load(p))
    got = con.execute(
        "SELECT section, act_section, basis FROM act_sections WHERE act_id = 1 AND action = 'repeal' AND section LIKE '13-%.%'"
    ).fetchall()
    assert stats["added"] == 1 and [g[:2] for g in got] == [("13-135.01", "14")]
    assert got[0][2].startswith("inferred from the range the act repeals (13-133 through 13-144)")


def test_an_item_vetoed_act_section_is_no_change(tmp_path):
    # 1992 ch. 312 secs. 6-10: struck out in the volume, "Item vetoed. See Governor's veto message"
    by = "item vetoed (struck out on p. 581; the Governor's letter of July 18, 1992 names section 6)"
    assert reviewed.basis_of(by, 9).startswith("item vetoed by the Governor")
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD
        + f"| 9 | 1925 | 20 | 13 | repeal | RS1913 Civil 3005 | high-confidence reading of an item-vetoed act section |  | p |  | {by} | none |\n"
    )
    con = _db()
    reviewed.apply(con, log=lambda *_: None, path=p)
    assert not con.execute("SELECT 1 FROM act_sections WHERE section = 'RS1913 Civil 3005'").fetchone()


def test_a_saved_pages_double_tildes_mark_item_vetoed_act_sections():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "review_pages", Path(__file__).parent.parent / "scripts" / "review" / "review_pages.py"
    )
    assert spec is not None and spec.loader is not None
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    raw = (
        "Sec. 5. Section 35-316, Arizona Revised Statutes, is amended to read:\n\nA sentence with ~struck words~ in it.\n\n"
        "~~Sec. 6. Section 37-521, Arizona Revised Statutes, is amended to read:\n\n37-521. Permanent state school fund\n\n"
        "Sec. 7. Section 37-522, Arizona Revised Statutes, is amended to read:~~\n\nSec. 11. Section 41-173 is amended."
    )
    assert rp.vetoed_sections(raw) == {"6", "7"}


def test_a_dated_change_carries_its_own_effective_date(tmp_path):
    # 1985 Prop. 301 sec. 2: "are repealed from and after April 14, 1986"
    c = reviewed.parse_change("repeal title 33 chapter 1 article 2 from 1996-12-31")
    assert (c["scope_title"], c["scope_article"], c["eff_date"]) == ("33", "2", "1997-01-01")  # the next day, in force
    assert c["printed"] == "1996-12-31"
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 7 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | your reading of the page | repeal RS1913 Civil 3004 from 1926-04-14; repeal RS1913 Civil 3009 from 1926-04-14 |\n")  # fmt: skip
    con = _db()
    reviewed.apply(con, log=lambda *_: None, path=p)
    got = dict(
        con.execute("SELECT section, eff_date FROM act_sections WHERE section IN ('RS1913 Civil 3004', 'RS1913 Civil 3009')")
    )
    assert got == {"RS1913 Civil 3004": "1926-04-15", "RS1913 Civil 3009": "1926-04-15"}  # one raised, one added
    clauses = {
        r[0]
        for r in con.execute("SELECT eff_clause FROM act_sections WHERE section IN ('RS1913 Civil 3004', 'RS1913 Civil 3009')")
    }
    assert clauses == {"from and after 1926-04-14 (review row 7)"}  # the day as printed


def test_an_item_vetoed_act_section_is_kept_on_record(tmp_path):
    by = "item vetoed (the Governor's letter names section 13)"
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD
        + f"| 9 | 1925 | 20 | 13 | repeal | RS1913 Civil 3005 | high-confidence reading of an item-vetoed act section |  | p |  | {by} | none |\n"
        + f"| 10 | 1925 | 20 | 14 | missing |  | x |  | p |  | {by} | vetoed: amend 37-521 |\n")  # fmt: skip
    con = _db()
    reviewed.apply(con, log=lambda *_: None, path=p)
    got = con.execute("SELECT act_section, action, section, basis FROM item_vetoes ORDER BY id").fetchall()
    assert [g[:3] for g in got] == [("13", "repeal", "RS1913 Civil 3005"), ("14", "amend", "37-521")]
    assert got[0][3].startswith("item vetoed by the Governor")
    assert not con.execute("SELECT 1 FROM act_sections WHERE section IN ('RS1913 Civil 3005', '37-521')").fetchone()


def test_a_reviewed_row_finds_its_act_by_resolution_volume_and_page():
    # rows 134 (a resolution), 781 (two sessions' ch. 6) and 112 (one volume binding four sessions)
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    acts = [(1, "36th-legislature-2nd-regular-session", 1984, "6", "act", 60, 75),
            (2, "36th-legislature-2nd-special-session", 1984, "6", "act", 900, 910),
            (3, "36th-legislature-2nd-special-session", 1984, "HCR-2001", "resolution", 920, 921),
            (4, "38th-legislature-1st-regular-session", 1987, "2", "act", 45, 61),
            (5, "38th-legislature-1st-special-session", 1987, "2", "act", 1577, 1636)]  # fmt: skip
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, chapter, kind, page_first, page_last, path) VALUES (?,?,?,?,?,?,?, 'p' || ?)",
        [(*a, a[0]) for a in acts],
    )
    con.executemany("INSERT INTO volumes (session_slug, dir, node_id) VALUES (?, ?, ?)",
                    [("36th-legislature-2nd-regular-session", "a", "20920"), ("38th-legislature-1st-regular-session", "b", "20910"),
                     ("38th-legislature-1st-special-session", "c", "20910")])  # fmt: skip
    row = lambda **k: {"year": 1984, "chapter": "6", "session": None, "act_section": "1", "action": "repeal",
                       "as_read": None, "node": None, "page": None, **k}  # fmt: skip
    assert reviewed._act(con, row(chapter="HCR-2001"), []) == 3
    assert reviewed._act(con, row(node="20920"), []) == 1
    assert reviewed._act(con, row(year=1987, chapter="2", node="20910", page=47), []) == 4
    assert reviewed._act(con, row(session="3"), []) is None  # a session named that holds no such chapter


def test_a_change_the_page_dates_on_and_after_a_day_is_in_force_that_day_and_says_so(tmp_path):
    # 1945 ch. 37 sec. 1: "On and after July 1, 1945, the provisions of section 70-224, Arizona Code of 1939, are repealed"
    c = reviewed.parse_change("repeal AC1939 70-224 on and after 1945-07-01")
    assert (c["section"], c["eff_date"], c["clause"]) == ("AC1939 70-224", "1945-07-01", "on and after 1945-07-01")
    assert reviewed.parse_change("repeal AC1939 70-224 from 1945-06-30")["clause"] == "from and after 1945-06-30"


def test_a_settled_by_cell_that_says_read_by_machines_is_not_said_twice():
    got = reviewed.basis_of("read by machines (text layer, glm-ocr and deepseek-ocr-2 agree)", 1348)
    assert got == "read by machines, not checked by a person (text layer, glm-ocr and deepseek-ocr-2 agree); review row 1348"


def test_a_change_the_page_dates_on_a_day_is_gone_that_day():
    # 1991 ch. 175 sec. 6: "... as added by this act, are repealed on December 31, 1992"
    c = reviewed.parse_change("repeal 38-781.43 on 1992-12-31")
    assert (c["action"], c["section"], c["eff_date"], c["clause"]) == ("repeal", "38-781.43", "1992-12-31", "on 1992-12-31")
    assert reviewed.parse_change("expire 43-1031 on 1985-01-01")["action"] == "expire"


def test_a_misread_date_the_page_gives_dates_the_scope_repeal_for_certain(tmp_path):
    # 1988 ch. 239 sec. 4: "Title 37, chapters 1 and 2 ... are repealed on Janvary 1, 1999" in our OCR
    con = _db()
    for ch in ("1", "2"):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, target_kind, confidence,"
            " eff_kind, eff_uncertain) VALUES (2, '4', 'repeal', '37', ?, 'ars', 'high', 'stated', 1)",
            (ch,),
        )
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD + "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| 1 | 1923 | 51 | 4 | repeal |  | date misread |  |  |  | read by machines |"
        " repeal title 37 chapter 1 on 1999-01-01; repeal title 37 chapter 2 on 1999-01-01 |\n"
    )
    reviewed.apply(con, log=lambda *a: None, path=p)
    assert con.execute(
        "SELECT scope_chapter, eff_kind, eff_date, eff_uncertain FROM act_sections WHERE act_id = 2 ORDER BY scope_chapter"
    ).fetchall() == [("1", "stated", "1999-01-01", 0), ("2", "stated", "1999-01-01", 0)]


def test_a_misread_title_of_a_scope_repeal_is_replaced_on_two_agreeing_machine_readers(tmp_path):
    # 1990 ch. 374 sec. 448 repeals title 3, chapter 1, article 1 (the department of agriculture) on January 1, 2002;
    # the text layer reads title 8, putting the repeal on the juvenile code. Both vision readers print title 3
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, page_first, page_last)"
        " VALUES (1, '39th-legislature-2nd-regular-session', 1990, 'act', 374, 'a', 481, 736)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence) VALUES (1, '448', 'repeal', NULL, '8', '1', '1', 'ars', 'high')"
    )
    rows = [r for r in reviewed.load(reviewed.PATH) if r["n"] == 1370]
    assert len(rows) == 1 and rows[0]["replace_high"]
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + next(line for line in reviewed.PATH.read_text().splitlines() if line.startswith("| 1370 |")) + "\n")
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert (stats["deleted"], stats["added"]) == (1, 1)
    got = con.execute(
        "SELECT scope_title, scope_chapter, scope_article, eff_kind, eff_date, confidence FROM act_sections"
    ).fetchall()
    assert got == [("3", "1", "1", "stated", "2002-01-01", "high")]


def test_row_1368_replaces_the_repeal_as_read_before_the_impossible_number_repair(tmp_path):
    """1991 ch. 175 sec. 6 repeals 38-843.01 "as added by this act"; our OCR read 88-843.01. The review rows apply
    before repair_impossible_numbers makes that reading a mention, so the row names the repeal as read, at high
    confidence: written as a mention, it matched nothing and the index held no repeal of 38-843.01."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, page_first, page_last)"
        " VALUES (1, '40th-legislature-1st-regular-session', 1991, 'act', 175, 'a', 724, 727)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date,"
        " basis) VALUES (1, '6', 'repeal', '88-843.01', 'ars', 'high', 'stated', '1992-12-31', 'as added by this act')"
    )
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + next(line for line in reviewed.PATH.read_text().splitlines() if line.startswith("| 1368 |")) + "\n")
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["not_found"] == [] and stats["not_found_unsettled"] == []
    got = con.execute("SELECT action, section, eff_date, confidence FROM act_sections").fetchall()
    assert got == [("repeal", "38-843.01", "1992-12-31", "high")]
