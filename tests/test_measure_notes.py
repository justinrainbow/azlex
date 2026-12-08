"""The Secretary of State's note after a measure the voters approved (azlex_tools.session_laws.measure_notes), and what
the index does with it: the measure's election, votes and proclamation date, ballot_measures rows where the election is
missing, the reprint's tie to the act it reprints, and the approval year a reprint prints (Laws 1927, 2nd s.s.)."""

import datetime as dt
import json
import sqlite3
from pathlib import Path

from azlex_tools import index
from azlex_tools.session_laws import measure_notes as mn

# Laws 1927, 2nd special session (node 252877), p. 37: the note after 1925's HB 226 (act id 1328), as the OCR reads it
NOTE_1925 = """NOTE:—The foregoing amendment was referred to
the people by the Legislature, filed in the office of the
Secretary of State, March 24, 1925, and approved by a
majority of the votes cast thereon at a Special Election,
held on September 29th, 1925. There were 11,879 votes
cast for said amendment and 9,078 against, and, under
the provisions of law, by a proclamation of the Governor,
dated November 2nd, 1925, took effect on that date.

SECRETARY OF STATE.
PROPOSED AMENDMENT
TO THE CONSTITUTION"""

# p. 69: the note after the regular session's ch. 110 (Substitute HB 177; act id 1329), OCR noise ("poo |") and all
NOTE_1927 = """Approved April, 1927.

NOTE—The foregoing Amendments were referred to
the people by the Legislature, filed in the office of the Sec-
retary of State April 23rd, 1927, and approved by a ma-
jority of the votes cast at the Special Election, held May
31st, 1927. The vote on the Amendments were as follows:

Amending Fifth Paragraph, Article 22, Constitution of

Arizona: : poo |

100—Yes—9377.
101—No—3191.

Repealing Tenth Paragraph, Article 22, Constitution of
Arizona:

102—Yes—9202.
103—No—3279.

Under the provisions of law, by proclamation of the
Governor, dated June 27th, 1927, these amendments were
effective on that date.

JAMES H. KERBY,
Secretary of State."""


def test_a_note_of_one_question_gives_the_special_election_its_votes_and_the_proclamation():
    (note,) = mn.parse_notes(NOTE_1925, 1927, mn.ballot_number("BALLOT-100-101"))
    assert note.election == "1925 Special" and note.election_date == dt.date(1925, 9, 29)
    assert note.approved is True and note.filed == dt.date(1925, 3, 24)
    assert note.proclaimed == dt.date(1925, 11, 2) and note.proclaimed_year_printed
    assert [(q.number, q.yes, q.no) for q in note.questions] == [(100, 11879, 9078)]
    assert "PROPOSED AMENDMENT" not in note.text  # it ends at the signature, not in the next heading
    assert not mn.totals_agree(note.questions)  # one question: nothing to check its figures against


def test_a_note_of_two_questions_reads_each_ones_numbers_and_label():
    (note,) = mn.parse_notes(NOTE_1927, 1927, mn.ballot_number("BALLOT-100-101-102-103"))
    assert note.election == "1927 Special" and note.election_date == dt.date(1927, 5, 31)
    assert note.proclaimed == dt.date(1927, 6, 27) and note.filed == dt.date(1927, 4, 23)
    got = [(q.number, q.yes, q.no, q.label) for q in note.questions]
    assert got == [
        (100, 9377, 3191, "Amending Fifth Paragraph, Article 22, Constitution of Arizona"),
        (102, 9202, 3279, "Repealing Tenth Paragraph, Article 22, Constitution of Arizona"),
    ]
    assert mn.totals_agree(note.questions)  # 12,568 and 12,481 voters: the figures hang together


def test_the_ocr_variants_of_a_note():
    # Laws 1919, p. 533: a day lost ("fth"); a general election's day is the law's
    n = mn.parse_note(
        "NOTE—The foregoing measure was submitted to the People by Initiative Petition, ... and approved by a "
        "majority of the votes cast thereon at the general election, held on the fth day of November, 1918. There "
        "were 16,372 votes cast for said amendment and 10,867 against, and under the provisions of law by a "
        "proclamation of the Governor dated December 5th, 1918, took effect on said date.",
        1919,
        104,
    )
    assert n and n.election_date == dt.date(1918, 11, 5) and n.questions[0].yes == 16372
    # Laws 1931, p. 572-573: a year with a digit too many ("19380"), quotes and a colon in the sentence
    n = mn.parse_note(
        "Note:—The foregoing amendment was referred to the people by the Legislature, ... approved by a “majority of "
        "votes cast thereon at the general election held on November 4, 19380. There were 35,387 votes cast for "
        "‘said’ ‘amendment: and 18,560 votes cast against it under the provisions of law by a proclamation of the "
        "Governor dated December 1,.1930, took effect on that date.",
        1931,
        106,
    )
    assert n and n.election_date == dt.date(1930, 11, 4) and n.proclaimed == dt.date(1930, 12, 1)
    assert [(q.number, q.yes, q.no) for q in n.questions] == [(106, 35387, 18560)]
    # Laws 1915, 2nd s.s., p. 155: the proclamation's year not printed
    n = mn.parse_note(
        "NOTE :—The foregoing amendment was submitted ... at the general election held on the 3rd day of November, "
        "1914. There were 25,887 votes cast for said amendment and 22,743 against, and under the provisions of law "
        "by a proclamation of the Governor dated December 14th, became a law on said date.",
        1915,
    )
    assert n and n.proclaimed == dt.date(1914, 12, 14) and not n.proclaimed_year_printed
    # Laws 1919, p. 545: a stray dash before the year
    n = mn.parse_note(
        "NOTE—The foregoing measure was submitted ... at the general election, held on the 5th day of November, 1918."
        " There were 20,443 votes cast for said amendment and 10,602 against, and under the provisions of law by a"
        " proclamation of the Governor dated December 5th, -1918, took effect on said date.",
        1919,
        306,
    )
    assert n and n.proclaimed == dt.date(1918, 12, 5) and n.proclaimed_year_printed
    # running text that only mentions a note is none
    assert mn.parse_notes("See the note: this act takes effect on passage.", 1927) == []


# Laws 1935, pp. 597-598: the note after 1933's HB 46 (Ballot Nos. 304-305, act id 1917), printed with no "NOTE"
NOTE_1933 = """The foregoing Referendum ordered by petition of the people, was filed in the office of the Secretary of State, June 12th, 1983 and approved by a majority of votes cast thereon at the General EIection held on October 3rd, 1933. There were 13988 votes cast for said measure and 13104 votes cast against it and under the provisions of law by

a. proclamation of the Governor dated October 28th, 1933, took effect on that date.

JAMES H. KERBY, Secretary of State.

REFERENDUM ORDERED BY PETITION OF THE PEOPLE"""


def test_a_note_with_no_note_before_it_is_read_from_the_foregoing():
    (note,) = mn.parse_notes("Sec. 20. UNCONSTITUTIONALITY. ... shall not be affected thereby.\n\n" + NOTE_1933, 1935, 304)
    assert note.election == "1933 General" and note.election_date == dt.date(1933, 10, 3)
    assert note.approved is True and note.proclaimed == dt.date(1933, 10, 28)
    assert [(q.number, q.yes, q.no) for q in note.questions] == [(304, 13988, 13104)]
    # a "NOTE" note's own "The foregoing ..." is the same note, not a second one
    assert len(mn.parse_notes(NOTE_1925, 1927, 100)) == 1
    # p. 600, the note after 1933's HB 115 (Ballot Nos. 306-307): "votes. cast against it"
    (note,) = mn.parse_notes(
        "The foregoing Referendum ordered by petition of the people, was filed in the office of the Secretary of State,"
        " June 12th, 19838 and approved by a majority of votes cast thereon at the General Election held on October 3rd,"
        " 1933. There were 14131 votes cast for said measure and 10362 votes. cast against it and under the provisions"
        " of law by a proclamation of the Governor dated October 28th, 1933, took effect on that date.\n\nJAMES H."
        " KERBY, Secretary of State.\n",
        1935,
        306,
    )
    assert [(q.number, q.yes, q.no) for q in note.questions] == [(306, 14131, 10362)]
    # nor is "the foregoing" of an act's text with no signature after it
    assert mn.parse_notes("The foregoing amendment was referred to the people at the next general election.", 1935) == []


def test_a_reprinted_measures_earlier_approval_year_is_its_own():
    # "Approved by the Governor March 24, 1925" reprinted in the 1927 volume: not a misread of 1927
    assert index._reprinted_year(1925, 1927)
    assert not index._reprinted_year(1938, 1933)  # a year after the volume's is still a misread
    assert not index._reprinted_year(1927, 1927)


def _page(vol: Path, n: int, text: str) -> None:
    (vol / "pages").mkdir(parents=True, exist_ok=True)
    (vol / "pages" / f"p{n:04d}.md").write_text(f"---\npage: {n}\n---\n\n{text}\n", encoding="utf-8")


def _unit(adir: Path, name: str, section: str | None, pages: list[int], text: str) -> None:
    adir.mkdir(parents=True, exist_ok=True)
    sec = f'"{section}"' if section else "null"
    (adir / name).write_text(f"---\nsection: {sec}\npages: {pages}\n---\n\n{text}\n", encoding="utf-8")


def _tree(tmp_path: Path) -> tuple[sqlite3.Connection, Path]:
    """Laws 1927, 2nd s.s. (two measures with their notes), and the acts they reprint: 1925 ch. 82, 1927 ch. 110."""
    root = tmp_path / "ars"
    slug = "8th-legislature-2nd-special-session"
    vol = root / "1927" / slug / "session-laws"
    a = vol / "sections" / "ballot-100-101"
    _unit(a, "chapter.md", None, [35], "(On Official Ballot Nos. 100 and 101.)\nChapter No. 82.\n(HOUSE BILL No. 226.)\nAN ACT")
    _unit(
        a,
        "section-3.md",
        "3",
        [36, 37],
        "Section 3. ... approval by the Governor.\n\nApproved by the Governor March 24, 1925.\n\n" + NOTE_1925,
    )
    _page(vol, 37, NOTE_1925)
    b = vol / "sections" / "ballot-100-101-102-103"
    _unit(
        b,
        "chapter.md",
        None,
        [65],
        "(On Official Ballot Nos. 100-101 and 102-103.)\nSUBSTITUTE HOUSE BILL NO. 177.\n(Chapter No. 110.)\nAN ACT",
    )
    _unit(b, "section-9.md", "9", [69], "Section 9. ... the State Constitution.\n\n" + NOTE_1927)
    _page(vol, 69, NOTE_1927)
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    title_82 = "PROPOSING TO AMEND SECTION 8 OF ARTICLE XVIII OF THE CONSTITUTION OF THE STATE OF ARIZONA SO AS TO EXTEND WORKMEN'S COMPENSATION"
    title_110 = "APPROVING AND PROPOSING TO THE PEOPLE OF THE STATE OF ARIZONA AN AMENDMENT OF ARTICLE XX OF THE CONSTITUTION"
    rows = [
        (1167, "7th-legislature-regular-session", 1925, "act", "82", "HB226", title_82, "p/1167", None, None, "1925-03-24"),
        (1206, "8th-legislature-1st-regular-session", 1927, "act", "110", "HB177", title_110, "p/1206", None, None, "1927-04-23"),
        (1328, slug, 1927, "measure", "BALLOT-100-101", "HB226", title_82, str(a.relative_to(root)), 35, 39, "1925-03-24"),
        (1329, slug, 1927, "measure", "BALLOT-100-101-102-103", "HB177", title_110, str(b.relative_to(root)), 65, 69, None),
    ]
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, title_text, path, page_first, page_last,"
        " signed_date) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    # the 1926 general election's initiative, printed in the same session's year as Prop 100: a different contest
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source) VALUES"
        " ('8th-legislature-1st-regular-session', 1927, 100, '1926', 23401, 28299, 0, 'Legislative Council''s memo')"
    )
    return con, root


def test_the_index_takes_the_notes_votes_and_proclamation_and_ties_the_reprints(tmp_path):
    con, root = _tree(tmp_path)
    log = lambda *a: None  # noqa: E731
    assert index.link_measure_reprints(con, root, log)["measure_reprints"] == 2
    stats = index.index_measure_notes(con, root, log)
    assert stats["notes"] == 2 and stats["ballot_measures_added"] == 3
    index.fix_measure_effective(con, log)
    got = {
        r[0]: r[1:]
        for r in con.execute(
            "SELECT id, reprint_of, signed_date, signed_source, effective_kind, effective_date, effective_uncertain,"
            " effective_note, note_election, note_proclaimed, note_page FROM acts WHERE kind = 'measure'"
        )
    }
    # 1925's amendment: in effect on the proclamation the note prints, not the 1926 general election's day
    assert got[1328][0] == 1167 and got[1328][1] == "1925-03-24"
    assert got[1328][3:6] == ("proclamation", "1925-11-02", 0)
    assert got[1328][7:] == ("1925 Special", "1925-11-02", "session-laws/p0037")
    assert "November 2, 1925" in got[1328][6] and "`" not in got[1328][6]
    # 1927's: tied to ch. 110, whose approval date fills the reprint's "Approved April, 1927."
    assert got[1329][:3] == (1206, "1927-04-23", "the approval date of the act it reprints (Laws 1927, chapter 110)")
    assert got[1329][3:6] == ("proclamation", "1927-06-27", 0)
    assert json.loads(con.execute("SELECT note_votes FROM acts WHERE id = 1329").fetchone()[0])[1] == {
        "number": 102, "yes": 9202, "no": 3279, "label": "Repealing Tenth Paragraph, Article 22, Constitution of Arizona"
    }  # fmt: skip
    rows = con.execute(
        "SELECT session_slug, year, number, election, yes, no, passed, pages, votes_source FROM ballot_measures"
        " WHERE election LIKE '%Special' ORDER BY election, number"
    ).fetchall()
    assert [r[2:7] for r in rows] == [
        (100, "1925 Special", 11879, 9078, 1),
        (100, "1927 Special", 9377, 3191, 1),
        (102, "1927 Special", 9202, 3279, 1),
    ]
    assert rows[0][0] == "8th-legislature-2nd-special-session" and json.loads(rows[0][7]) == ["session-laws/p0037"]
    assert "no second total" in rows[0][8] and "totals agree" in rows[1][8]
    # the 1926 initiative keeps its row and its result
    assert con.execute("SELECT yes, passed FROM ballot_measures WHERE election = '1926'").fetchall() == [(23401, 0)]
    # run again (the refresh step): the same rows, not twice
    index.index_measure_notes(con, root, log)
    assert con.execute("SELECT COUNT(*) FROM ballot_measures").fetchone()[0] == 4


def test_a_note_the_election_results_contradict_sets_no_date(tmp_path):
    # Laws 1928, 6th s.s., p. 23: the note says approved; Council's memo gives 1928's Prop 306 16,082 to 27,488
    con, root = _tree(tmp_path)
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source) VALUES"
        " ('x', 1927, 100, '1925', 9078, 11879, 0, 'Legislative Council''s memo')"
    )
    log = lambda *a: None  # noqa: E731
    index.index_measure_notes(con, root, log)
    index.fix_measure_effective(con, log)
    kind, date, uncertain = con.execute(
        "SELECT effective_kind, effective_date, effective_uncertain FROM acts WHERE id = 1328"
    ).fetchone()
    # nor any: with the note contradicted and no result of its own election held, the result is not known
    assert (kind, date, uncertain) == (None, None, 1)
    # and its votes are not added beside the memo's row for that contest
    assert con.execute("SELECT COUNT(*) FROM ballot_measures WHERE election = '1925 Special'").fetchone()[0] == 0
