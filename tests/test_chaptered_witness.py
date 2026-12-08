import sqlite3

from azlex_tools import index
from azlex_tools.session_laws import chaptered_witness, legtext
from azlex_tools.session_laws.chaptered_witness import witnessed

# trimmed from www.azleg.state.az.us/legtext/44leg/1r/laws/0024.htm (Laws 1999, ch. 24) and 0176.htm (ch. 176)
PAGE_24 = """<html><body><center><h2>Chapter 24 - 441R - H Ver of HB2016</h2></center>
<p><b><FTITLE>AN ACT<br>REPEALING SECTIONS 28-6503 AND 28-6545, ARIZONA REVISED STATUTES; RELATING TO TRANSPORTATION.
</FTITLE></b>
<p>Be it enacted by the Legislature of the State of Arizona:
<p>Section 1.  Repeal
<p>Sections 28-6503 and 28-6545, Arizona Revised Statutes, are repealed.
<p>Sec. 2.  Section 28-7001, Arizona Revised Statutes, is amended to read:
<p>28-7001.  Definitions
<p>Sec. 3.  Repeal
<p>Section 28-7002, Arizona Revised Statutes, is repealed.
<p>Sec. 4.  Section 36-1947, Arizona Revised Statutes, is repealed only if the fund is not continued.
<p>APPROVED BY THE GOVERNOR APRIL 20, 1999.
</body></html>"""


def test_a_second_witness_shows_the_action_not_just_the_number():
    title = "REPEALING SECTIONS 28-6503 AND 28-6545, ARIZONA REVISED STATUTES; AMENDING SECTION 42-5064"
    assert witnessed("repeal", "28-6503", None, title, "") == "the act's title"
    assert witnessed("amend", "28-6503", None, title, "") is None  # listed, but under another verb
    # Laws 1999, ch. 176: a section the act only names is no repeal
    named = "Sec. 9. Council for the hearing impaired; operating costs\n\nNotwithstanding sections 36-1947 and 42-5252, Arizona Revised Statutes, ..."
    assert witnessed("repeal", "36-1947", None, "AMENDING SECTIONS 36-263, 36-302", named) is None
    # Laws 1999, ch. 203: the OCR printed the heading of an added section with a comma
    heading = "Sec. 35. ...\n\n47-9304, Law governing perfection and priority of security interests in deposit accounts"
    assert witnessed("add", "47-9304", "47", "AMENDING TITLE 47, CHAPTER 9", heading) == "the scanned section's heading"
    added = "AMENDING TITLE 34, ARIZONA REVISED STATUTES, BY ADDING CHAPTER 6; RELATING TO ARCHITECT SERVICES"
    # the title names no section: it witnesses an added one only where a compilation or the scan's run holds it
    assert witnessed("add", "34-601", "34", added, "") is None
    held = witnessed("add", "34-601", "34", added, "", held=True)
    assert held is not None and held.startswith("the act's title, which adds")


def test_the_chaptered_page_corrects_and_adds_but_never_replaces(tmp_path):
    session = tmp_path / "1999" / "44th-legislature-1st-regular-session"
    item = {"html": PAGE_24, "source": "wayback", "url": "http://www.azleg.state.az.us:80/legtext/44leg/1r/laws/0024.htm"}
    legtext.write_act(
        session / legtext.WITNESS_DIR, {**item, "timestamp": "20001209221600", "wayback_url": None, "sha256": "0"}, 1999
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, node_id, title_text) VALUES (1, ?, 1999, 'act', '24', 'p',"
        " '20990', 'REPEALING SECTIONS 28-6503 AND 28-6545, ARIZONA REVISED STATUTES; RELATING TO TRANSPORTATION.')",
        (session.name,),
    )
    rows = [
        ("1", "repeal", "28-6303", "high"),  # the OCR's misread of 28-6503
        ("1", "repeal", "28-6545", "high"),
        ("2", "amend", "28-7001", "low"),
        ("2", "amend", "15-101", "high"),  # the page does not read it: left alone
        (None, "mention", "28-6503", "low"),  # the title's number, which the OCR misread in the act's text
    ]
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (1,?,?,?,'ars',?)", rows
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '3', ?)", (index.z("Sec. 3. Repeal\n\nSection 28-7002 ..."),)
    )
    stats = chaptered_witness.reconcile(con, tmp_path, lambda _: None, index._COUNCIL_BASIS)
    got = {r[0]: r[1:] for r in con.execute("SELECT section, action, confidence, basis FROM act_sections")}
    assert con.execute("SELECT COUNT(*) FROM act_sections WHERE section = '28-6503'").fetchone()[0] == 1
    assert "28-6303" not in got and got["28-6503"][:2] == ("repeal", "high") and "read as 28-6303" in got["28-6503"][2]
    assert "Wayback capture 2000-12-09" in got["28-6503"][2]
    assert got["28-7001"][1] == "high"  # promoted
    assert got["15-101"] == ("amend", "high", None)  # nothing deleted or rewritten
    # §3's repeal has no witness besides the page (title and scan both silent); §4's is conditional
    assert "28-7002" not in got and "36-1947" not in got
    assert (stats["corrected"], stats["promoted"], stats["added"]) == (1, 1, 0)


def test_sessions_with_councils_table_are_left_to_it(tmp_path):
    session = tmp_path / "2010" / "49th-legislature-2nd-regular-session"
    legtext.write_act(
        session / legtext.WITNESS_DIR,
        {"html": PAGE_24, "source": "wayback", "url": "u", "timestamp": None, "wayback_url": None, "sha256": "0"},
        2010,
    )
    (session / chaptered_witness.COUNCIL_FILE).write_text("---\n---\n")
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, node_id) VALUES (1, ?, 2010, 'act', '24', 'p', '1')",
        (session.name,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (1,'1','repeal','28-6303','ars','high')"
    )
    assert chaptered_witness.reconcile(con, tmp_path, lambda _: None, index._COUNCIL_BASIS)["acts"] == 0
    assert con.execute("SELECT section FROM act_sections").fetchall() == [("28-6303",)]


def test_an_added_section_is_held_by_a_compilation_or_the_scans_run():
    """Laws 1997, ch. 205: the scan read 10-3101 and 10-3180 in sec. 5; 10-3140 between them is held, 10-3190 not."""
    from types import SimpleNamespace

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (1,'5','add',?,'ars','high')",
        [("10-3101",), ("10-3180",)],
    )
    con.execute("INSERT INTO section_versions (section, compilation_year, path) VALUES ('43-1011', 1998, 'p')")
    held = lambda sec: chaptered_witness._held(con, 1, SimpleNamespace(section=sec, act_section="5"), index._COUNCIL_BASIS)
    assert held("10-3140") and not held("10-3190") and held("43-1011")


def _heading_case(tmp_path, year, **act):
    session = tmp_path / str(year) / "44th-legislature-1st-regular-session"
    legtext.write_act(
        session / legtext.WITNESS_DIR,
        {"html": PAGE_24, "source": "wayback", "url": "u", "timestamp": "20001209221600", "wayback_url": None, "sha256": "0"},
        year,
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    fields = {"bill": None, "signed_date": None, "without_signature": 0, "title_text": "", **act}
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, node_id, bill, signed_date, without_signature,"
        " title_text) VALUES (1, ?, ?, 'act', '24', 'p', '1', ?, ?, ?, ?)",
        (session.name, year, fields["bill"], fields["signed_date"], fields["without_signature"], fields["title_text"]),
    )
    return session, con


def test_the_chaptered_page_fills_what_the_scanned_heading_lost(tmp_path):
    _, con = _heading_case(tmp_path, 1999)
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '1', ?)", (index.z("Sections 28-6503 and ..."),))
    stats = chaptered_witness.fill_headings(con, tmp_path, lambda _: None)
    bill, signed, title, source = con.execute("SELECT bill, signed_date, title_text, bill_source FROM acts").fetchone()
    assert (bill, signed) == ("HB2016", "1999-04-20")
    assert title.startswith("REPEALING SECTIONS 28-6503 AND 28-6545") and "Wayback capture 2000-12-09" in source
    assert (stats["bill"], stats["signed"], stats["title"]) == (1, 1, 1)


def test_the_chaptered_page_never_overrides_and_is_checked_before_it_fills(tmp_path):
    # a date in another year than the session's (the pages misprint one now and then), and no section of the title
    # in the scanned act: neither is taken; a bill the scan read is only counted against the page's
    _, con = _heading_case(tmp_path, 1998, bill="HB2017")
    stats = chaptered_witness.fill_headings(con, tmp_path, lambda _: None)
    assert con.execute("SELECT bill, signed_date, title_text FROM acts").fetchone() == ("HB2017", None, "")
    assert stats["bill_differ"] == 1
    # the session's chapter-bill table prints another bill for the chapter; an act that became law unsigned
    session, con = _heading_case(tmp_path / "b", 1999, without_signature=1)
    (session / "chapter-bill-table.md").write_text(
        "---\n---\n\n| chapter | bill | basis | printed | both | heading | reread |\n|---:|---|---|---|---|---|---|\n"
        "| 24 |  | none | HB2061 |  |  |  |\n"
    )
    chaptered_witness.fill_headings(con, tmp_path / "b", lambda _: None)
    assert con.execute("SELECT bill, signed_date FROM acts").fetchone() == (None, None)


def test_an_added_section_the_page_heads_in_an_act_adding_its_chapter():
    from azlex_tools.session_laws import chaptered_witness as W

    title = "AMENDING SECTIONS 10-842 AND 10-850, ARIZONA REVISED STATUTES; AMENDING TITLE 10, ARIZONA REVISED STATUTES, BY ADDING CHAPTERS 24 THROUGH 40"
    page = "A. ...\n\n10-31003. Amendment by board of directors and members\n\nA. A CORPORATION'S BOARD ..."
    assert W.headed("10-31003", "10", title, page)
    # a mention is no heading, and a title adding no chapter of that title witnesses nothing
    assert not W.headed("36-1947", "36", title, "Notwithstanding sections 36-1947 and 42-5252, Arizona Revised Statutes")
    assert not W.headed("10-31003", "10", "AMENDING SECTION 10-842", page)
