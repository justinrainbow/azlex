"""A retroactive clause that names only part of a section keeps its day on the row, with a note served as a caveat."""

import inspect
import sqlite3
import zlib
from pathlib import Path

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import retro_part

CLAUSE_1995 = (
    "Section 42-1310.01, subsection A, paragraph 42, Arizona Revised Statutes, as amended by this act, applies "
    "retroactively to July 17, 1994."
)


def test_the_part_a_clause_names_is_read_after_the_number():
    assert retro_part.part_named("42-1310.01", CLAUSE_1995) == "subsection A, paragraph 42"
    assert (
        retro_part.part_named(
            "42-1409", "Section 42-1409, subsection A, paragraph 18, subdivision (b), Arizona Revised Statutes, as amended"
        )
        == "subsection A, paragraph 18, subdivision (b)"
    )
    # Laws 2001, ch. 27: the statutes' name before the part
    assert (
        retro_part.part_named("15-1724", "Section 15-1724, Arizona Revised Statutes, subsections E and G, as amended by")
        == "subsections E and G"
    )
    # a list: the part ends where the next section begins
    assert (
        retro_part.part_named("42-1310.13", "section 42-1310.13, subsection A, paragraph 3 and section 42-1310.14, subsection B")
        == "subsection A, paragraph 3"
    )
    # the whole section: no part
    assert retro_part.part_named("42-5061", "Section 42-5061, Arizona Revised Statutes, as amended by this act, applies") is None


def test_a_long_clause_is_cut_at_a_word_with_an_ellipsis():
    long = "Section 42-1310.01, subsection A, paragraph 30, " + "section 42-1310.09, subsection C, paragraph 7, " * 6
    q = retro_part.quote(long[:300])
    assert len(q) <= 204 and q.endswith(" ...")
    assert long.startswith(q[: -len(" ...")])
    assert q[: -len(" ...")].split()[-1] in long.split()  # the last word is whole
    assert retro_part.quote(CLAUSE_1995) == CLAUSE_1995


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, body_z BLOB);"
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,"
        " basis TEXT, target_kind TEXT, eff_kind TEXT, eff_date TEXT, eff_clause TEXT, applies_from TEXT);"
        "INSERT INTO acts VALUES (1, 1995, '200');"
    )
    rows = [
        (1, "2", "amend", "42-1310.01", None, "ars", "retroactive", None, CLAUSE_1995, "1994-07-17"),
        # the whole section: no note
        (1, "3", "amend", "42-5061", None, "ars", "retroactive", None, "Section 42-5061, as amended by this act, applies "
         "retroactively to July 17, 1994.", "1994-07-17"),
        # no day kept: no note
        (1, "4", "amend", "42-1409", None, "ars", "retroactive", None, "Section 42-1409, subsection A, paragraph 41, as "
         "amended by this act, applies retroactively.", None),
        # a repeal no longer dated by the clause (ruling 1): not retroactive, no note
        (1, "5", "repeal", "42-1310.01", None, "ars", "general", None, CLAUSE_1995, None),
    ]  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, eff_kind, eff_date, eff_clause,"
        " applies_from) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return con


def test_the_build_notes_only_rows_that_keep_a_day_and_name_a_part():
    con = _db()
    done = retro_part.apply(con, lambda *_: None)
    assert done == ["Laws 1995, ch. 200, sec. 2 42-1310.01: subsection A, paragraph 42"]
    basis = dict(con.execute("SELECT act_section, basis FROM act_sections"))
    assert basis["2"] == (
        "the retroactive day reaches only the part of 42-1310.01 the clause names (subsection A, paragraph 42), not the "
        f'whole amendment: "{CLAUSE_1995}"'
    )
    assert basis["3"] is None and basis["4"] is None and basis["5"] is None
    # the day stays
    assert con.execute("SELECT applies_from, eff_kind FROM act_sections WHERE act_section = '2'").fetchone() == (
        "1994-07-17",
        "retroactive",
    )
    assert retro_part.apply(con, lambda *_: None) == []  # once only


def test_the_history_serves_the_note_as_a_caveat_in_its_words():
    con = _db()
    retro_part.apply(con, lambda *_: None)
    basis = con.execute("SELECT basis FROM act_sections WHERE act_section = '2'").fetchone()[0]
    events = [
        {"year": 1995, "chapter": "200", "act_section": "2", "action": "amend", "basis": f"as amended; {basis}"},
        {"year": 1995, "chapter": "200", "act_section": "3", "action": "amend", "basis": None},
    ]
    cav = store._retroactive_in_part(events)
    assert [c["code"] for c in cav] == ["retroactive_in_part"]
    assert cav[0]["text"] == (
        "The retroactive day reaches only the part of 42-1310.01 the clause names (subsection A, paragraph 42), not the "
        f'whole amendment: "{CLAUSE_1995}"'
    )
    assert cav[0]["act"] == {"year": 1995, "chapter": "200", "session_slug": None, "act_section": "2"}
    # the session names a special session's act (Laws 1990, 3rd S.S., ch. 9, sec. 20)
    slug = "39th-legislature-3rd-special-session"
    special = store._retroactive_in_part([{**events[0], "year": 1990, "chapter": "9", "session_slug": slug}])
    assert special[0]["act"]["session_slug"] == slug
    assert "retroactive_in_part" in store.CAVEAT_CODES


def test_the_build_notes_a_row_whose_day_is_still_in_eff_date():
    # where the build runs the step, a retroactive row holds its day in eff_date: separate_retroactive moves it to
    # applies_from later in the build
    con = _db()
    con.execute("UPDATE act_sections SET eff_date = applies_from, applies_from = NULL")
    done = retro_part.apply(con, lambda *_: None)
    assert done == ["Laws 1995, ch. 200, sec. 2 42-1310.01: subsection A, paragraph 42"]
    # and the build runs this step before separate_retroactive, so the day is read from eff_date there
    src = inspect.getsource(index.build) if hasattr(index, "build") else Path(index.__file__).read_text()
    assert src.index("retro_part.apply(con, log") < src.index("separate_retroactive(con, log)")


# Laws 1998, ch. 286: two clauses for 42-1310.16, each naming its own paragraph with its own day (secs. 14 and 15)
SEC_14_1998 = (
    "Sec. 14. Retroactivity\n\nSection 42-1310.16, subsection B, paragraph 10, Arizona Revised Statutes, as amended by "
    "this act, applies retroactively to taxable periods beginning from and after December 31, 1989."
)
SEC_15_1998 = (
    "Sec. 15. Retroactivity\n\nA. Sections 42-1310.01, subsection B, paragraph 18, 42-1310.16, subsection B, paragraph "
    "9 and 42-1409, subsection B, paragraph 18, Arizona Revised Statutes, as amended by this act, apply retroactively "
    "from and after December 31, 1997.\nB. Section 42-1310.01, subsection B, paragraph 19 and section 42-1409, "
    "subsection B, paragraph 19, Arizona Revised Statutes, as amended by this act, apply retroactively to taxable "
    "periods beginning after May 19, 1977.\nC. Any claim for refund of transaction privilege or use tax based on the "
    "retroactive application of section 42-1310.01, subsection B, paragraph 19, or section 42-1409, subsection B, "
    "paragraph 19, Arizona Revised Statutes, as amended by this act, shall be made within one year."
)
# the act's amendment of 42-1310.16 itself: statute text, not a clause
SEC_4_1998 = (
    "Sec. 4. Section 42-1310.16, Arizona Revised Statutes, is amended to read:\n\n42-1310.16. Retail classification\n\n"
    "B. The retail classification does not include: ... 10. Sales described in subsection B, paragraph 10, "
    "retroactively ..."
)
# Laws 1990, ch. 239, sec. 7: two subsections, each naming paragraphs of three sections, each with its own day
SEC_7_1990 = (
    "Sec. 7. Retroactivity\n\nA. The provisions of section 42-1310.01, subsection A, paragraph 30, section 42-1310.09, "
    "subsection C, paragraph 8, section 42-1310.13, subsection A, paragraph 8 and section 42-1310.14, subsection B, "
    "paragraph 4, Arizona Revised Statutes, as amended by this act, apply retroactively to taxable periods beginning "
    "from and after December 31, 1985.\nB. The provisions of section 42-1310.01, subsection A, paragraph 31, section "
    "42-1310.09, subsection C, paragraph 9, section 42-1310.14, subsection B, paragraph 5, Arizona Revised Statutes, "
    "as amended by this act, apply retroactively to taxable periods beginning from and after July 1, 1984."
)
CLAUSE_15_1998 = (
    "Sections 42-1310.01, subsection B, paragraph 18, 42-1310.16, subsection B, paragraph 9 and 42-1409, subsection B, "
    "paragraph 18, Arizona Revised Statutes, as amended by this act, apply retroactively from and after December 31, 1997."
)


def test_each_part_an_act_names_is_read_with_its_own_day():
    import datetime as dt

    parts = retro_part.part_clauses("42-1310.16", [SEC_4_1998, SEC_14_1998, SEC_15_1998])
    assert {p: d for p, (d, _) in parts.items()} == {
        "subsection B, paragraph 10": dt.date(1990, 1, 1),
        "subsection B, paragraph 9": dt.date(1998, 1, 1),
    }
    # 42-1310.01: the claim-for-refund subsection dates nothing
    parts = retro_part.part_clauses("42-1310.01", [SEC_15_1998])
    assert {p: d for p, (d, _) in parts.items()} == {
        "subsection B, paragraph 18": dt.date(1998, 1, 1),
        "subsection B, paragraph 19": dt.date(1977, 5, 20),
    }
    parts = retro_part.part_clauses("42-1310.09", [SEC_7_1990])
    assert {p: d for p, (d, _) in parts.items()} == {
        "subsection C, paragraph 8": dt.date(1986, 1, 1),
        "subsection C, paragraph 9": dt.date(1984, 7, 2),
    }


def _db_many(sec_15: str = SEC_15_1998) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, body_z BLOB);"
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,"
        " basis TEXT, target_kind TEXT, eff_kind TEXT, eff_date TEXT, eff_clause TEXT, applies_from TEXT);"
        "INSERT INTO acts VALUES (2, 1998, '286');"
    )
    con.executemany(
        "INSERT INTO act_units (act_id, body_z) VALUES (2, ?)",
        [(zlib.compress(t.encode()),) for t in (SEC_4_1998, SEC_14_1998, sec_15)],
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, eff_kind, eff_date, eff_clause)"
        " VALUES (2, '4', 'amend', '42-1310.16', 'ars', 'retroactive', '1998-01-01', ?)",
        (CLAUSE_15_1998,),
    )
    return con


def test_a_row_whose_act_names_two_parts_lists_both_with_their_days_and_keeps_its_own():
    con = _db_many()
    done = retro_part.apply(con, lambda *_: None)
    assert done == ["Laws 1998, ch. 286, sec. 4 42-1310.16: 2 parts, the row's day that of subsection B, paragraph 9"]
    basis, day = con.execute("SELECT basis, eff_date FROM act_sections").fetchone()
    assert day == "1998-01-01"  # the row keeps its day (ruled 2026-12-12)
    assert basis.startswith(
        "the retroactive days reach only the parts of 42-1310.16 the clauses name, each from its own day: subsection B, "
        "paragraph 10 from January 1, 1990; subsection B, paragraph 9 from January 1, 1998. The day shown is that of "
        'subsection B, paragraph 9. The clauses: "Section 42-1310.16, subsection B, paragraph 10, Arizona Revised '
    )
    quotes = basis.split("The clauses: ", 1)[1].split(" / ")
    assert len(quotes) == 2 and all(len(q) <= 150 + len(' ..."') + 1 for q in quotes)
    assert retro_part.apply(con, lambda *_: None) == []  # once only
    # the history serves it as the caveat, in its words
    cav = store._retroactive_in_part([{"year": 1998, "chapter": "286", "act_section": "4", "basis": f"x; {basis}"}])
    assert [c["code"] for c in cav] == ["retroactive_in_part"]
    assert cav[0]["text"] == basis[0].upper() + basis[1:]


def test_a_row_one_of_whose_parts_has_no_day_read_gets_no_note_and_is_listed():
    con = _db_many(SEC_15_1998.replace("from and after December 31, 1997", "as provided by law"))
    con.execute("UPDATE act_units SET body_z = ? WHERE id = 2", (zlib.compress(SEC_14_1998.replace(
        "from and after December 31, 1989", "as the department determines").encode()),))  # fmt: skip
    done = retro_part.apply(con, lambda *_: None)
    assert done == [
        "held: Laws 1998, ch. 286, sec. 4 42-1310.16: a part's day not read: subsection B, paragraph 10, subsection B, paragraph 9"
    ]
    assert con.execute("SELECT basis FROM act_sections").fetchone()[0] is None


# Laws 1995, ch. 200, sec. 21: one sentence dates the paragraph another law added, one this act's own change
SEC_21_1995 = (
    "Sec. 21. Retroactivity\n\nA. Section 42-1310.01, subsection A, paragraph 41, Arizona Revised Statutes, as added by "
    "Laws 1994, chapter 240, section 1, applies retroactively to taxable periods beginning from and after June 30, "
    "1990.\nB. Section 42-1310.01, subsection A, paragraph 42, Arizona Revised Statutes, as amended by this act, applies "
    "retroactively to July 17, 1994."
)


def test_a_clause_on_the_paragraph_another_law_made_is_not_listed():
    import datetime as dt

    parts = retro_part.part_clauses("42-1310.01", [SEC_21_1995])
    assert {p: d for p, (d, _) in parts.items()} == {"subsection A, paragraph 42": dt.date(1994, 7, 17)}
    # "as amended by Laws ... and this act" is this act's change
    both = SEC_21_1995.replace(
        "as added by Laws 1994, chapter 240, section 1,", "as amended by Laws 1994, chapter 240, section 1 and this act,"
    )
    assert set(retro_part.part_clauses("42-1310.01", [both])) == {"subsection A, paragraph 41", "subsection A, paragraph 42"}


def test_a_long_clause_is_quoted_from_the_section_it_names_for_this_row():
    clause = SEC_7_1990.split("\n\n", 1)[1].split("\nB. ", 1)[0][3:]
    q = retro_part.quote_around(clause, "42-1310.14")
    assert q.startswith("... and section 42-1310.14, subsection B, paragraph 4, Arizona Revised Statutes")
    assert q.endswith(" ...") and len(q) <= len("... ") + 150 + len(" ...")
    # the section within reach of the start: quoted from the start
    q = retro_part.quote_around(clause, "42-1310.01")
    assert q.startswith("The provisions of section 42-1310.01, subsection A, paragraph 30,")
    # a bare "and" before the number leads the quote
    assert retro_part.quote_around(CLAUSE_15_1998, "42-1409").startswith("... and 42-1409, subsection B, paragraph 18")


def test_a_part_clause_naming_a_statute_no_source_knows_keeps_the_section_it_leaves_out_out_of_the_note():
    # Laws 1990, ch. 239, sec. 7: B lists A's four sections, with "42-1810.18" where A has 42-1310.13 (sec. 4)
    misread = SEC_7_1990.replace("section 42-1310.14, subsection B, paragraph 5", "section 42-1810.18, subsection A, "
                                 "paragraph 4, section 42-1310.14, subsection B, paragraph 5")  # fmt: skip
    assert "42-1810.18" in misread and "42-1310.13" not in misread.split("B. ", 1)[1]
    changed = {"42-1310.01", "42-1310.09", "42-1310.13", "42-1310.14"}
    assert retro_part.misread_neighbours([misread], changed, changed) == {"42-1310.13": "42-1810.18"}
    # a statute some source knows is not a misread: nothing is held
    assert retro_part.misread_neighbours([misread], changed, changed | {"42-1810.18"}) == {}
    # in the build: the row of 42-1310.13 gets no note and is listed; its neighbours keep theirs
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, body_z BLOB);"
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,"
        " basis TEXT, target_kind TEXT, eff_kind TEXT, eff_date TEXT, eff_clause TEXT, applies_from TEXT);"
        "INSERT INTO acts VALUES (3, 1990, '239');"
    )
    con.execute("INSERT INTO act_units (act_id, body_z) VALUES (3, ?)", (zlib.compress(misread.encode()),))
    clause_a = misread.split("A. ", 1)[1].split("\nB. ", 1)[0]
    for n, sec in (("2", "42-1310.01"), ("4", "42-1310.13")):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, eff_kind, eff_date, eff_clause)"
            " VALUES (3, ?, 'amend', ?, 'ars', 'retroactive', '1986-01-01', ?)",
            (n, sec, clause_a),
        )
    # the act's other two sections, no day of their own here
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES (3, ?, 'amend', ?, 'ars')",
        [("3", "42-1310.09"), ("5", "42-1310.14")],
    )
    done = retro_part.apply(con, lambda *_: None)
    assert done == [
        "Laws 1990, ch. 239, sec. 2 42-1310.01: 2 parts, the row's day that of subsection A, paragraph 30",
        "held: Laws 1990, ch. 239, sec. 4 42-1310.13: a part clause of the act names 42-1810.18, which no source knows, "
        "where its other clauses name 42-1310.13",
    ]
    assert con.execute("SELECT basis FROM act_sections WHERE act_section = '4'").fetchone()[0] is None


def test_a_clause_the_ocr_misreads_is_read_as_both_vision_readers_print_it_and_the_note_says_so():
    # Laws 1990, ch. 239, sec. 7 (p. 949): our OCR reads A's "paragraph 3" of 42-1310.13 as "paragraph 8" and B's
    # 42-1310.13 as "42-1810.18"; both readers print the page's numbers (data/review/clause_readings.tsv)
    from azlex_tools.session_laws.clause_readings import Reading

    ocr = SEC_7_1990.replace("taxable periods", "tax reporting periods").replace(
        "section 42-1310.14, subsection B, paragraph 5", "section 42-1810.18, subsection A, paragraph 4, section "
        "42-1310.14, subsection B, paragraph 5"
    )  # fmt: skip
    a_ocr = ocr.split("A. ", 1)[1].split("\nB. ", 1)[0]
    b_ocr = ocr.split("\nB. ", 1)[1]
    readings = [
        Reading(3, "7", " ".join(a_ocr.split()), a_ocr.replace("paragraph 8 and", "paragraph 3 and"), "clause read: A"),
        Reading(3, "7", " ".join(b_ocr.split()), b_ocr.replace("42-1810.18", "42-1310.13"), "clause read: B"),
    ]
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, body_z BLOB);"
        "CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,"
        " basis TEXT, target_kind TEXT, eff_kind TEXT, eff_date TEXT, eff_clause TEXT, applies_from TEXT);"
        "INSERT INTO acts VALUES (3, 1990, '239');"
    )
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (3, '7', ?)", (zlib.compress(ocr.encode()),))
    for n, sec in (("2", "42-1310.01"), ("3", "42-1310.09"), ("4", "42-1310.13"), ("5", "42-1310.14")):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, eff_kind, eff_date, eff_clause)"
            " VALUES (3, ?, 'amend', ?, 'ars', 'retroactive', '1986-01-01', ?)",
            (n, sec, a_ocr[:300]),  # the row's clause, cut as the build cuts it, still reads "paragraph 8"
        )
    # without the readings, sec. 4 is held (B names a statute no source knows)
    assert any(d.startswith("held: Laws 1990, ch. 239, sec. 4") for d in retro_part.apply(con, lambda *_: None))
    con.execute("UPDATE act_sections SET basis = NULL")
    done = retro_part.apply(con, lambda *_: None, readings)
    assert "Laws 1990, ch. 239, sec. 4 42-1310.13: 2 parts, the row's day that of subsection A, paragraph 3" in done
    assert not [d for d in done if d.startswith("held")]
    (basis,) = con.execute("SELECT basis FROM act_sections WHERE act_section = '4'").fetchone()
    assert "subsection A, paragraph 4 from July 2, 1984; subsection A, paragraph 3 from January 1, 1986" in basis
    assert "paragraph 8" not in basis and "42-1810.18" not in basis
    assert basis.endswith("; clause read: A; clause read: B")
    # the caveat served carries the readings, since it quotes their words, not the OCR's; a basis note after them is not
    tail = "clause read by machines, not checked by a person: both vision readers print '{}' (p. 949) where our OCR reads '{}'"
    real = basis.replace("clause read: A", tail.format("paragraph 3", "paragraph 8")).replace(
        "clause read: B", tail.format("42-1310.13", "42-1810.18")
    )
    cav = store._retroactive_in_part([{"year": 1990, "chapter": "239", "basis": f"{real}; another note"}])
    assert cav[0]["text"].endswith(tail.format("paragraph 3", "paragraph 8") + "; " + tail.format("42-1310.13", "42-1810.18"))
    # the act's text is not touched
    (body,) = con.execute("SELECT body_z FROM act_units").fetchone()
    assert "42-1810.18" in zlib.decompress(body).decode()
