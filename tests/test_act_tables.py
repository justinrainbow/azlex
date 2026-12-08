import datetime as dt

from azlex_tools import frontmatter
from azlex_tools.session_laws import act_tables

# the 1975 volume's table of acts (node 20955, PDF p. 16), as Tesseract --psm 6 reads it
PAGE = """Bill No. Chapter Short Title Page
SB 1362 1 Extension of 1975 auto registrations 1
(Emergency)
Approved — February 27, 1975
Filed — February 27, 1975
Effective — February 27, 1975
SB 1370 . 89 Moving expense deduction 383
Approved — May 22, 1975
Filed — May 23, 1975 a
Retroactive from and after Dec. 31,
$B 1013 151 occupational safety and health 953
inspections
Approved June 6, 1977
Filed June 7, 1977
Eftective August 27, 1977
"""


def test_entries_keep_their_dates_and_a_missed_bill_line_is_dropped():
    rows = act_tables.parse([(16, line) for line in PAGE.splitlines()])
    got = {r["chapter"]: r for r in rows}
    assert got[1]["bill"] == "SB1362" and got[1]["approved"] == dt.date(1975, 2, 27)
    assert got[89]["bill"] == "SB1370" and got[89]["filed"] == dt.date(1975, 5, 23)  # "SB 1370 . 89"
    assert got[151]["bill"] == "SB1013" and got[151]["effective"] == dt.date(1977, 8, 27)  # "$B", "Eftective"
    assert [r["chapter"] for r in act_tables.whole(rows)] == [1, 89, 151]
    # the bill line of ch. 89 not read: its dates fall into ch. 1's entry, which then has two approvals
    merged = act_tables.parse([(16, line) for line in PAGE.splitlines() if not line.startswith("SB 1370")])
    assert [r["chapter"] for r in act_tables.whole(merged)] == [151]


def test_an_entry_filed_before_it_was_approved_is_not_used():
    rows = act_tables.parse(
        [(1, "HB 2325 73 Community college board appropriation 342"), (1, "Approved — May 28, 1975"), (1, "Filed — May 23, 1975")]
    )
    assert rows[0]["approved"] == dt.date(1975, 5, 28) and act_tables.whole(rows) == []


def test_a_session_file_is_written_and_read_back(tmp_path):
    ocr = tmp_path / "ocr" / "20955"
    ocr.mkdir(parents=True)
    (ocr / "p0016.txt").write_text("Bill No.\nChapter\nShort Title\nApproved — May 22, 1975\nApproved — May 23, 1975\n")
    (ocr / "p0016.psm6.txt").write_text(PAGE)
    sdir = tmp_path / "1975" / "32nd-legislature-1st-regular-session"
    (sdir / "session-laws").mkdir(parents=True)
    (sdir / "session-laws" / "README.md").write_text(frontmatter.dump({"node_id": "20955"}))
    assert act_tables.write_session(sdir, ocr_root=tmp_path / "ocr", pdf_root=tmp_path) == 3
    got = act_tables.load_session(sdir / act_tables.OUT_NAME)
    assert got[89] == ("SB1370", dt.date(1975, 5, 22), dt.date(1975, 5, 23))


def test_only_a_bill_no_bill_could_have_is_replaced_by_the_tables():
    from azlex_tools.index import _numbered

    # Senate bills are numbered from 1001, House bills from 2001: "SB 1807" is a possible misreading, "SB 3139" not
    assert _numbered("SB1307") and _numbered("SB1807") and _numbered("HB2146")
    assert not _numbered("SB3139") and not _numbered("HB292") and not _numbered("SB2146")
