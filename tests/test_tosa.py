import pymupdf

from azlex_tools.session_laws import tosa


def _pdf(tmp_path, lines: list[str]):
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 72 + 14 * i), line, fontsize=10)
    path = tmp_path / "memo.pdf"
    doc.save(path)
    return path


def test_a_renumbering_memo_gives_each_section_its_act_and_its_new_number(tmp_path):
    """2010's memo: a section and the act that added it, and a renumbered chapter's sections after it."""
    memo = _pdf(
        tmp_path,
        [
            "Enacted As",
            "Added By",
            "Renumbered As",
            "4-261.01",
            "L10, Ch. 85, sec. 3",
            "4-262",
            "T. 6, Ch. 16",
            "L10, Ch. 127, sec. 1",
            "T. 6, Ch. 17",
            "6-1601",
            "6-1701",
            "6-1602",
            "6-1702",
            "43-1605",
            "L10, Ch. 312, sec. 6",
            "T. 48, Ch. 1, Art. 12",
        ],
    )
    got = [(r["enacted"], r["chapter"], r["act_section"], r["final"]) for r in tosa.memo_rows(memo)]
    assert got == [("4-261.01", "85", "3", "4-262"), ("6-1601", "127", "1", "6-1701"), ("6-1602", "127", "1", "6-1702")]


def test_a_memo_notes_the_tables_row_or_adds_one():
    rows = [{"section": "4-261.01", "action": "add", "chapter": "85", "act_section": "3", "note": None}]
    memo = [
        {"enacted": "4-261.01", "chapter": "85", "act_section": "3", "final": "4-262"},
        {"enacted": "6-1601", "chapter": "127", "act_section": "1", "final": "6-1701"},
    ]
    assert tosa.apply_memo(rows, memo) == 2
    assert [(r["section"], r["note"]) for r in rows] == [("4-261.01", "Renumbered as 4-262"), ("6-1601", "Renumbered as 6-1701")]


def test_an_arizona_memory_title_names_a_special_session_s_own_table():
    assert (
        tosa.title_slug("Table of Sections Affected 49th Legislature, First Special Session 2009", 2009)
        == "49th-legislature-1st-special-session"
    )
    assert (
        tosa.title_slug("Table of Sections Affected 49th Legislature, Eighth Special Session 2010", 2010)
        == "49th-legislature-8th-special-session"
    )
    # a combined table is the regular session's; its special rows are marked in bold
    assert (
        tosa.title_slug("Table of Sections Affected 51st Legislature, First Regular and First Special Session 2013", 2013)
        == "51st-legislature-1st-regular-session"
    )
