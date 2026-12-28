"""A dating clause the OCR misreads, read as both vision readers print it: 1979 ch. 195 sec. 28 prints "Sections 12, 13
and 14 of this act shall become effective from and after December 31, 1979"; the OCR reads "12, 18 and 14", which gave
sec. 18's repeal of 32-1982 the clause's date and left sec. 13's repeal of 28-304 on the act's."""

import sqlite3
import zlib
from pathlib import Path

from azlex_tools import index
from azlex_tools.session_laws import clause_readings
from azlex_tools.session_laws.reviewed import BASIS as REVIEWED

SLUG = "34th-legislature-1st-regular-session"
PRINTED = "Sections 12, 13 and 14 of this act shall become effective from and after December 31, 1979."
OCR = "Sec. 28. Effective date\n\nSections 12, 18 and 14 of this act shall become effective from and after December 31, 1979."


def _root(tmp: Path, reading: str = PRINTED, second: str | None = None) -> Path:
    (tmp / "data/review").mkdir(parents=True)
    (tmp / "data/review/clause_readings.tsv").write_text(
        f"# test\nyear\tsession_slug\tchapter\tunit\ttext\tnode\tpage\n1979\t{SLUG}\t195\t28\t{reading}\t20937\t793\n"
    )
    page = tmp / "data/azmemory/vlm/20937"
    page.mkdir(parents=True)
    for reader, text in (("glm-ocr", reading), ("deepseek-ocr-2", second or reading)):
        (page / f"p0793.{reader}.md").write_text(f"Sec. 27. Repeal\n\n{text}\n\nApproved by the Governor, May 1, 1979.\n")
    return tmp


def _db(reviewed: bool = False, dated_by_review: bool = False) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1979, '1979-07-21')", (SLUG,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (1, ?, 1979, 'act', 'a1', '195', '1979-05-01', 'general', '1979-07-21')",
        (SLUG,),
    )
    units = [
        ("12", "amendment", "Sec. 12. Section 28-304, Arizona Revised Statutes, is amended to read:\n\n28-304. Text"),
        ("13", "repeal", "Sec. 13. Repeal\n\nSection 28-304, Arizona Revised Statutes, is repealed."),
        ("17", "repeal", "Sec. 17. Repeal\n\nSection 32-1188, Arizona Revised Statutes, is repealed."),
        ("28", "effective_date", OCR),
    ]
    for n, k, t in units:
        con.execute("INSERT INTO act_units (act_id, number, kind, body_z) VALUES (1, ?, ?, ?)", (n, k, zlib.compress(t.encode())))
    # row 1488 adds sec. 13's repeal of 28-304 with the clause's date; row 765 settled only sec. 18's number
    by_review = ("stated", "1980-01-01", f"{PRINTED} (review row 1488)", "read by machines; review row 1488")
    rows = [
        (10, "12", "amend", "28-304", "stated", "1980-01-01", None, None),
        (11, "13", "repeal", "28-304", *(by_review if dated_by_review else (None, None, None, None))),
        (12, "18", "repeal", "32-1982", "stated", "1980-01-01", None, f"read; {REVIEWED}" if reviewed else "review row 765"),
    ]
    for rid, unit, action, sec, kind, date, clause, basis in rows:
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_date,"
            " eff_clause, basis) VALUES (?, 1, ?, ?, ?, 'ars', ?, ?, ?, ?)",
            (rid, unit, action, sec, kind, date, clause, basis),
        )
    return con


def _rows(con: sqlite3.Connection) -> list[tuple]:
    return con.execute("SELECT id, eff_kind, eff_date, basis FROM act_sections ORDER BY id").fetchall()


NOTE = (
    "clause read by machines, not checked by a person: both vision readers print 'Sections 12, 13 and 14' (p. 793) where"
    " our OCR reads '12, 18 and 14'"
)


def test_the_reading_dates_the_sections_it_names_and_frees_the_one_it_does_not(tmp_path: Path):
    con = _db()
    stats = clause_readings.apply(con, _root(tmp_path), lambda *_: None)
    assert (len(stats["applied"]), stats["rows"], stats["refused"]) == (1, 2, [])
    assert _rows(con) == [
        (10, "stated", "1980-01-01", None),  # the date it had: untouched
        (11, "stated", "1980-01-01", NOTE),
        (12, None, None, f"review row 765; {NOTE}"),  # the act's own date
    ]
    assert index._DATE_NOTE.fullmatch(NOTE)


def test_a_reading_one_reader_lacks_or_one_changing_a_year_is_refused(tmp_path: Path):
    for root, why in (
        (_root(tmp_path / "a", second=PRINTED.replace("13", "18")), "not in the reading of deepseek-ocr-2"),
        (_root(tmp_path / "b", reading=PRINTED.replace("1979.", "1980.")), "changes more than section numbers"),
    ):
        con = _db()
        stats = clause_readings.apply(con, root, lambda *_: None)
        assert stats["applied"] == [] and why in stats["refused"][0]
        assert _rows(con)[2][1:3] == ("stated", "1980-01-01")


def test_a_reviewers_row_is_not_moved(tmp_path: Path):
    con = _db(reviewed=True)
    stats = clause_readings.apply(con, _root(tmp_path), lambda *_: None)
    assert _rows(con)[2][1:3] == ("stated", "1980-01-01")
    assert any("reviewed against the page" in x for x in stats["refused"])


def test_a_row_a_review_dated_keeps_the_reviews_date_and_basis_and_a_number_only_review_does_not_stop_the_reading(
    tmp_path: Path,
):
    con = _db(dated_by_review=True)
    stats = clause_readings.apply(con, _root(tmp_path), lambda *_: None)
    rows = {r[0]: r for r in con.execute("SELECT id, eff_kind, eff_date, eff_clause, basis FROM act_sections")}
    assert rows[11] == (11, "stated", "1980-01-01", f"{PRINTED} (review row 1488)", "read by machines; review row 1488")
    assert rows[12][1:3] == (None, None) and rows[12][4] == f"review row 765; {NOTE}"
    assert stats["rows"] == 1 and any("row 11 dated by a review row" in x for x in stats["refused"])


def test_a_readers_en_dash_between_digits_is_the_hyphen_and_a_paragraph_number_is_quoted_with_its_word():
    # Laws 1990, ch. 239, sec. 7 A (p. 949): deepseek-ocr-2 prints "42–1310.13"; our OCR reads "paragraph 8"
    reading = "section 42-1310.13, subsection A, paragraph 3 and section 42-1310.14, subsection B, paragraph 4, apply."
    ocr = "Sec. 7. A. The provisions of " + reading.replace("paragraph 3", "paragraph 8")
    pages = {"glm-ocr": "A. The provisions of " + reading, "deepseek-ocr-2": "A. The provisions of " + reading.replace("-", "–")}
    refused, _, quoted = clause_readings.check(reading, ocr, pages)
    assert refused is None
    assert quoted == "'paragraph 3' (p. {page}) where our OCR reads 'paragraph 8'"
    # an en dash anywhere else is not a hyphen: the reader's sentence must still hold the reading
    pages["deepseek-ocr-2"] = pages["deepseek-ocr-2"].replace("subsection A", "subsection–A")
    assert clause_readings.check(reading, ocr, pages)[0] == "not in the reading of deepseek-ocr-2"
