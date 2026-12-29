import re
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


def test_row_1552_drops_the_article_repeals_read_from_a_heading_repeal(tmp_path):
    """1986 ch. 330 sec. 54 repeals the headings of title 32, chapter 10.1, articles 1 and 2, not the articles: the act's
    own sections move their sections to title 41, chapter 16. The two scope rows read from it go, and nothing else."""
    con = _one_act_db(1986, "330", "37th-legislature-2nd-regular-session")
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, scope_title, scope_chapter,"
        " scope_article, target_kind, confidence) VALUES (1, ?, ?, ?, ?, ?, ?, ?, 'ars', 'high')",
        [("54", "repeal", None, None, "32", "10.1", "1"), ("54", "repeal", None, None, "32", "10.1", "2"),
         ("11", "renumber", "32-1172", "41-2142", "41", "16", "1")],
    )  # fmt: skip
    rows = [r for r in reviewed.load(reviewed.PATH) if r["n"] == 1552]
    assert len(rows) == 1 and rows[0]["replace_high"] and rows[0]["changes"] == []
    assert reviewed.basis_of(rows[0]["settled_by"], 1552).startswith("read by machines, not checked by a person")
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + next(line for line in reviewed.PATH.read_text().splitlines() if line.startswith("| 1552 |")) + "\n")
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert (stats["deleted"], stats["added"], stats["not_found"]) == (2, 0, [])
    assert con.execute("SELECT act_section, action, section, new_number FROM act_sections").fetchall() == [
        ("11", "renumber", "32-1172", "41-2142")
    ]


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


def test_rows_1371_on_replace_the_misread_numbers_two_readers_agree_on():
    """Rows 1371 to 1396, settled by GLM-OCR and DeepSeek-OCR-2 agreeing: each replaces a high-confidence reading
    (a misread number, or a list or range the index holds in part), and the three ranges cover their decimal sections."""
    rows = {r["n"]: r for r in reviewed.load() if 1371 <= r["n"] <= 1396}
    assert len(rows) == 26
    for r in rows.values():
        assert r["replace_high"] and r["as_read"], r["n"]
        assert reviewed.basis_of(r["settled_by"], r["n"]).startswith("read by machines, not checked by a person"), r["n"]
    assert [c["section"] for c in rows[1386]["changes"]] == ["13-3601", "13-3602"]  # 1980 ch. 113 sec. 1
    assert rows[1385]["as_read"] == "15-408" and [c["section"] for c in rows[1385]["changes"]] == [
        "16-408"
    ]  # the page's misprint
    assert [r["ranges"] for n, r in rows.items() if r["ranges"]] == [
        [("36-212", "36-216")],
        [("32-1156", "32-1159")],
        [("12-1584", "12-1587")],
    ]


def test_a_title_only_row_the_review_raises_takes_the_reviews_basis(tmp_path):
    """2001 ch. 135, row 1384: the add the readers settle was already held as read from the act's title; its basis names
    the readers, keeping what follows the title-only words."""
    con = _db()
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, basis) VALUES (1, '',"
        " 'repeal', 'RS1913 Civil 3006', 'rs1913', 'high', 'cited in the act''s title only; read from a chaptered copy')"
    )
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD + "| 9 | 1925 | 20 | 13 | repeal | RS1913 Civil 3005 | high-confidence reading out of the act's order |  | p |  |"
        " read by machines (glm-ocr and deepseek-ocr-2 agree) | repeal RS1913 Civil 3006 |\n"
    )
    reviewed.apply(con, log=lambda *_: None, path=p)
    (basis,) = con.execute("SELECT basis FROM act_sections WHERE section = 'RS1913 Civil 3006'").fetchone()
    assert basis.startswith("read by machines") and "review row 9" in basis
    assert basis.endswith("; read from a chaptered copy") and "title only" not in basis


def test_a_change_a_missing_row_moves_to_its_own_act_section_takes_the_rows_basis_where_it_had_none(tmp_path):
    """Row 602 (1977 ch. 142): our OCR ran sec. 12 into sec. 9; its article repeals, read there with no basis, move to
    sec. 12 and say what settled them."""
    import zlib

    con = _db()
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '12', ?)",
        (zlib.compress(b"Sec. 12. Repeals Sections 3004, RS 1913, are repealed. Sec. 13. Repeals Section 3006 ..."),),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '12', 'repeal', 'RS1913 Civil 3006', 'rs1913', 'high')"
    )
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD + "| 9 | 1925 | 20 | 13 | missing |  | no unit of its own |  | p |  | read by machines (glm-ocr and"
        " deepseek-ocr-2 agree) | repeal RS1913 Civil 3006 |\n"
    )
    reviewed.apply(con, log=lambda *_: None, path=p)
    sec, basis = con.execute("SELECT act_section, basis FROM act_sections WHERE section = 'RS1913 Civil 3006'").fetchone()
    assert sec == "13" and basis.startswith("read by machines") and "review row 9" in basis


def _one_act_db(year: int, chapter: str, slug: str = "x-legislature-regular-session") -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, ?, 'act', ?, 'a')", (slug, year, chapter)
    )
    return con


def _put(con: sqlite3.Connection, changes) -> None:
    for c in changes:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, new_number, scope_title, scope_chapter,"
            " scope_article, basis, target_kind, confidence) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (c.act_section, c.action, c.section, c.new_number, c.scope_title, c.scope_chapter, c.scope_article, c.basis,
             c.target_kind, c.confidence),
        )  # fmt: skip


def _unit(con: sqlite3.Connection, number: str, text: str) -> None:
    import zlib

    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, ?, ?)", (number, zlib.compress(text.encode())))


def test_a_review_of_a_sentences_mention_replaces_the_list_rows_read_from_it(tmp_path):
    """1984 ch. 77, sec. 29 (row 483): the parser reads "articles 10 and 11 ... are transferred" as one scope row each,
    where it read a mention the reviewer settled as the nine section renumberings; the review's reading stands, each
    renumbering under the sentence's chapter, not the first row's article."""
    from azlex_tools.session_laws import acts

    con = _one_act_db(1984, "77")
    text = (
        "Sec. 29. Transfer and renumber Title 44, chapter 14, articles 10 and 11, Arizona Revised Statutes, are transferred"
        " for placement in title 47, Arizona Revised Statutes, as chapter 10, with"
    )
    got = acts.parse_act("", [acts.Unit(number="29", text=text)], None).changes
    assert {(c.scope_chapter, c.scope_article) for c in got if c.listed} == {("14", "10"), ("14", "11")}
    _put(con, got)
    _unit(con, "29", text)
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD + f"| 483 | 1984 | 77 | 29 | mention |  | {text[9:120]} |  | [p. 1](x) |  | your reading of the page |"
        " renumber 44-3201 > 47-10101; renumber 44-3301 > 47-11101 |\n"
    )
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["not_found"] == []
    held = con.execute("SELECT action, section, scope_chapter, scope_article FROM act_sections ORDER BY section").fetchall()
    assert held == [("renumber", "44-3201", "14", None), ("renumber", "44-3301", "14", None)]


def test_a_missing_sections_change_moves_to_it_where_the_neighbours_text_keeps_only_its_catchline(tmp_path):
    """1977 ch. 142 (row 602): our OCR ran sec. 12 into sec. 9 with its "Sec." lost (". 12. Repeals Title 13, ...")."""
    import zlib

    con = _one_act_db(1977, "142")
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '9', ?), (1, '13', ?)",
        (zlib.compress(b"Sec. 9. Repeals Sections 13-312, ARS, are repealed. . 12. Repeals Title 13, chapter 2, articles"
                       b" 15 and 16, Arizona Revised Statutes, are repealed."), zlib.compress(b"Sec. 13. Repeals")),
    )  # fmt: skip
    for art in ("15", "16"):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, scope_article, target_kind,"
            " confidence) VALUES (1, '9', 'repeal', '13', '2', ?, 'ars', 'high')", (art,)
        )  # fmt: skip
    p = tmp_path / "reviewed.md"
    p.write_text(
        HEAD + "| 602 | 1977 | 142 | 12 | missing |  | no unit of its own |  | [p. 729](x) |  | your reading of the page |"
        " repeal title 13 chapter 2 article 15; repeal title 13 chapter 2 article 16 |\n"
    )
    reviewed.apply(con, log=lambda *_: None, path=p)
    assert {s for (s,) in con.execute("SELECT act_section FROM act_sections")} == {"12"}


def test_every_reviewed_mention_still_applies_to_what_the_parser_reads_from_its_sentence(tmp_path):
    """Each reviewed row that settles an act section's mention, applied to the parse of the sentence it quotes: where the
    parser reads that sentence as a mention or as list rows, the row finds it, and none of the list rows outlive it
    (a parser change that re-reads such a sentence must not leave a review row behind: rows 382, 483, 557)."""
    from azlex_tools.session_laws import acts

    lines = [line for line in reviewed.PATH.read_text().splitlines() if re.match(r"^\| \d+ \|", line)]
    checked = 0
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[4] != "mention" or cells[5] or not cells[3] or not re.search(r"\b(?:Title|Sections?)\s+\d", cells[6]):
            continue
        row = next(r for r in reviewed.load_lines([line]))
        if "see" in row or row.get("session"):
            continue
        unit = acts.Unit(number=cells[3], text=f"Sec. {cells[3]}. {cells[6]}")
        got = acts.parse_act("", [unit], None).changes
        if not any(c.action == "mention" or c.listed for c in got):
            continue
        con = _one_act_db(row["year"], row["chapter"])
        _put(con, got)
        _unit(con, cells[3], unit.text)
        p = tmp_path / "reviewed.md"
        p.write_text(HEAD + line + "\n")
        stats = reviewed.apply(con, log=lambda *_: None, path=p)
        assert row["n"] not in stats["not_found"], (row["n"], cells[6])
        scopes = acts.list_scopes(acts.Unit(number=cells[3], text=unit.text))
        left = [
            r for r in con.execute("SELECT action, scope_title, scope_chapter, scope_article FROM act_sections") if r in scopes
        ]
        assert not left, (row["n"], left)
        checked += 1
    assert checked >= 9  # rows 382, 383, 431, 432, 452-454, 460, 461, 483, 557 among them


def test_a_missing_row_whose_changes_are_held_is_applied_not_lost(tmp_path):
    # a "missing" row has no reading to replace (1962 ch. 101 sec. 5's expiry): it is applied, not "not found"
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD
        + "| 578 | 1925 | 20 | 14 | missing |  | x |  | p |  | your reading of the page | repeal RS1913 Civil 3010; expire 13-101 on 1926-01-01 |\n"
        + "| 579 | 1925 | 20 | 13 | repeal | RS1913 Civil 3099 | x |  | p |  | you | repeal RS1913 Civil 3011 |\n")  # fmt: skip
    con = _db()
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    # 578 is applied; 579's reading is gone and its change is not held, so it is the one left to look into
    assert stats["not_found"] == [579] and stats["not_found_unsettled"] == [579]
    assert con.execute("SELECT eff_date FROM act_sections WHERE action = 'expire' AND section = '13-101'").fetchone() == (
        "1926-01-01",
    )


def test_a_missing_row_whose_changes_are_not_held_is_lost(tmp_path, monkeypatch):
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 578 | 1925 | 20 | 14 | missing |  | x |  | p |  | your reading of the page | repeal RS1913 Civil 3010 |\n")  # fmt: skip
    con = _db()
    monkeypatch.setattr(reviewed, "_held", lambda *_: False)  # as if a later step had dropped what the row adds
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["not_found"] == [578] and stats["not_found_unsettled"] == [578]


def test_a_letter_inside_the_number():
    # "47-4A503": UCC article 4A (review row 1484); a trailing letter stays unreadable
    assert reviewed.parse_change("add 47-4A503 in title 47")["section"] == "47-4A503"
    with pytest.raises(ValueError):
        reviewed.parse_change("add 47-4501A")


def test_a_session_laws_mention_with_no_target_read_is_the_reviewed_reading(tmp_path):
    # row 1486 (1994 ch. 294 sec. 10): "Laws 1992, chapter 208. section 20." read as a mention with no target
    con = _db()
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence) VALUES (1, '10', 'mention', 'session_law', 'low')"
    )
    con.execute("INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, confidence)"
                " VALUES (1, '10', 'mention', 'session_law', 1921, 'low')")  # fmt: skip
    row = {"act_section": "10", "action": "mention", "as_read": None}
    got = reviewed._as_read(con, 1, row, [])
    assert [r["target_year"] for r in got] == [None]  # the mention naming its target stays


def test_a_mention_row_stands_for_the_low_reading_not_yet_made_a_mention(tmp_path):
    # rows 1580 and 1589: "68-1203" is a low-confidence repeal when the review rows are applied, and becomes a mention
    # only in a later step of the build; the row, queued as a mention from the finished index, removes it all the same
    con = _db()
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '25', 'repeal', '68-1203', 'ars', 'low')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '25', 'repeal', '48-1203', 'ars', 'high')"
    )
    row = {"act_section": "25", "action": "mention", "as_read": "68-1203"}
    assert [(r["action"], r["section"]) for r in reviewed._as_read(con, 1, row, [])] == [("repeal", "68-1203")]
    con.execute("UPDATE act_sections SET confidence = 'high' WHERE section = '68-1203'")  # no title 68: at any confidence
    row = {"act_section": "25", "action": "mention", "as_read": "68-1203"}
    assert [(r["action"], r["section"]) for r in reviewed._as_read(con, 1, row, [])] == [("repeal", "68-1203")]
    row = {"act_section": "25", "action": "mention", "as_read": "48-1203"}  # a high-confidence reading is not its
    assert reviewed._as_read(con, 1, row, []) == []
    row = {"act_section": "25", "action": "amend", "as_read": "68-1203"}  # and a row of another action finds its own
    assert reviewed._as_read(con, 1, row, []) == []


def test_a_reviewers_later_reading_withdraws_the_earlier_rows_correction(tmp_path):
    # rows 724 and 1628 (1986 ch. 281 sec. 2): the first reading replaced the parser's 9-1262 with 9-1252; the page read
    # again prints 9-1262, so the first row is not applied and the parser's reading stands
    p = tmp_path / "reviewed.md"
    why = "high-confidence reading inside a renumbering list"
    p.write_text(
        HEAD
        + f"| 724 | 1925 | 20 | 2 | renumber | 9-1262 | {why} |  | p |  | your reading of the page | renumber 9-1252 > 35-822 |\n"
        + f"| 1628 | 1925 | 20 | 2 | renumber | 9-1252 | {why} |  | p |  | your reading of the page | renumber 9-1262 > 35-822 |\n"
    )
    con = _db()
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence)"
        " VALUES (1, '2', 'renumber', '9-1262', '35-822', 'ars', 'high')"
    )
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    got = con.execute("SELECT section, new_number, confidence FROM act_sections WHERE act_section = '2'").fetchall()
    assert got == [("9-1262", "35-822", "high")]
    assert stats["withdrawn"] == [724] and stats["not_found_unsettled"] == []


def test_a_change_the_review_raises_carries_its_basis(tmp_path):
    # row 1469: nineteen of its twenty adds were held already; each corrected row says which review settled it
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 346 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | you | repeal RS1913 Civil 3005 |\n")
    con = _db()
    reviewed.apply(con, log=lambda *_: None, path=p)
    (basis,) = con.execute("SELECT basis FROM act_sections WHERE section = 'RS1913 Civil 3005'").fetchone()
    assert basis.endswith("review row 346")
    reviewed.apply(con, log=lambda *_: None, path=p)  # applied again, it is not said twice
    (again,) = con.execute("SELECT basis FROM act_sections WHERE section = 'RS1913 Civil 3005'").fetchone()
    assert again == basis


def test_the_review_basis_follows_a_date_note_already_on_the_row(tmp_path):
    # council_version_dates runs before reviewed.apply in the build: its note stays where it is, the review's after it
    from azlex_tools.index import _COUNCIL_VERSION_BASIS

    p = tmp_path / "reviewed.md"
    p.write_text(HEAD + "| 346 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | you | repeal RS1913 Civil 3005 |\n")
    con = _db()
    con.execute(
        "UPDATE act_sections SET basis = ? WHERE section = 'RS1913 Civil 3005'", (f"Civil Code; {_COUNCIL_VERSION_BASIS}",)
    )
    reviewed.apply(con, log=lambda *_: None, path=p)
    (basis,) = con.execute("SELECT basis FROM act_sections WHERE section = 'RS1913 Civil 3005'").fetchone()
    assert (
        basis
        == f"Civil Code; {_COUNCIL_VERSION_BASIS}; reviewed against the page by a human reviewer (the reviewer); review row 346"
    )


def test_an_article_the_review_corrects_carries_the_act_sections_adds(tmp_path):
    # row 1470: 1981 ch. 320 sec. 3 adds title 36, chapter 4, article 7, read as article 1
    con = _db()
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (3, '35th-legislature-1st-regular-session', 1981, 'act', 320, 'c')")  # fmt: skip
    con.execute("INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, scope_article, target_kind,"
                " confidence) VALUES (3, '3', 'add_article', '36', '4', '1', 'ars', 'high')")  # fmt: skip
    for sec, art in (("36-447", None), ("36-447.01", "1"), ("36-1001", None)):
        con.execute("INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
                    " target_kind, confidence) VALUES (3, '3', 'add', ?, ?, ?, ?, 'ars', 'high')",
                    (sec, sec.split("-")[0] if sec != "36-1001" else "36", "4" if sec != "36-1001" else "9", art))  # fmt: skip
    path = tmp_path / "reviewed.md"
    path.write_text(HEAD + "| 1470 | 1981 | 320 | 3 | add_article |  | high-confidence reading of article 1 | x | p |  | you |"
                    " add_article title 36 chapter 4 article 7 |\n")  # fmt: skip
    reviewed.apply(con, log=lambda *_: None, path=path)
    got = dict(con.execute("SELECT section, scope_article FROM act_sections WHERE act_id = 3 AND action = 'add'").fetchall())
    assert got == {"36-447": "7", "36-447.01": "7", "36-1001": None}
    assert con.execute("SELECT scope_article FROM act_sections WHERE act_id = 3 AND action = 'add_article'").fetchall() == [
        ("7",)
    ]


def test_a_row_raised_in_another_act_section_keeps_its_own_basis(tmp_path):
    # row 747 (1977 ch. 142 sec. 68, run into its neighbour) settles "renumber 13-652 > 13-1412; amend 13-1412"; sec. 135's
    # "as so renumbered" amendment of 13-1412, which the index moves to 13-3892 by its basis, keeps that basis
    con = _db()
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (4, '33rd-legislature-1st-regular-session', 1977, 'act', 142, 'c')")  # fmt: skip
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (4, '67', NULL), (4, '135', NULL)")
    so = "section 13-1412 is renumbered as section 13-3892, and as so renumbered, is amended"
    con.execute("INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, confidence) VALUES"
                " (4, '135', 'amend', '13-1412', ?, 'ars', 'high'), (4, '67', 'amend', '13-1412', NULL, 'ars', 'low')", (so,))  # fmt: skip
    path = tmp_path / "reviewed.md"
    path.write_text(HEAD + "| 747 | 1977 | 142 | 68 | missing |  | run into a neighbour |  | p |  | you |"
                    " renumber 13-652 > 13-1412; amend 13-1412 |\n")  # fmt: skip
    reviewed.apply(con, log=lambda *_: None, path=path)
    (basis,) = con.execute(
        "SELECT basis FROM act_sections WHERE act_id = 4 AND act_section = '135' AND action = 'amend'"
    ).fetchone()
    assert basis == so


def test_a_review_adds_its_own_sections_version_beside_a_neighbours(tmp_path):
    # row 1195 (1992 ch. 205): sec. 1 amends 32-723 (read 32-728), sec. 2 amends it "as amended by section 1 of this act";
    # the review adds sec. 1's amendment, and sec. 2's row stays as it was
    con = _db()
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (5, '40th-legislature-2nd-regular-session', 1992, 'act', 205, 'c')")  # fmt: skip
    con.execute("INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, confidence) VALUES"
                " (5, '1', 'amend', '32-728', NULL, 'ars', 'high'),"
                " (5, '2', 'amend', '32-723', 'as amended by section 1 of this act', 'ars', 'medium')")  # fmt: skip
    path = tmp_path / "reviewed.md"
    path.write_text(HEAD + "| 1195 | 1992 | 205 | 1 | amend | 32-728 | high-confidence reading; two readers | x | p |  | you |"
                    " amend 32-723 |\n")  # fmt: skip
    reviewed.apply(con, log=lambda *_: None, path=path)
    got = con.execute("SELECT act_section, confidence, basis FROM act_sections WHERE act_id = 5 AND section = '32-723'"
                      " ORDER BY act_section").fetchall()  # fmt: skip
    assert [g[0] for g in got] == ["1", "2"]
    assert got[1][1:] == ("medium", "as amended by section 1 of this act")


def test_a_row_settled_again_by_a_later_row_stands_aside(tmp_path):
    # review row 105 (a machine's) and row 1621 (the reviewer's) are of one reading: the later row alone applies
    p = tmp_path / "reviewed.md"
    p.write_text(HEAD
        + "| 5 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | read by machines (a and b agree) | see #9 |\n"
        + "| 9 | 1925 | 20 | 13 | repeal | RS1913 Civil 3008 | x |  | p |  | your reading of the page | repeal RS1913 Civil 3008 |\n")  # fmt: skip
    con = _db()
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["not_found"] == []
    got = con.execute("SELECT confidence, basis FROM act_sections WHERE section = 'RS1913 Civil 3008'").fetchall()
    assert len(got) == 1 and got[0][0] == "high" and "human reviewer" in got[0][1]
