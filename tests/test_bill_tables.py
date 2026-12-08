import shutil
from pathlib import Path

import pytest

from azlex_tools.session_laws import bill_tables as bt

FIXTURE = Path(__file__).parent / "fixtures" / "bill_tables" / "chapter_bill_1986.png"


@pytest.fixture
def table_page():
    """Laws 1986 p. XXVII, the top rows of the Chapter-Bill table's first two pairs of columns, at 300 dpi:
    a pure black-and-white scan (Otsu's threshold is 0) with dotted leaders and a rule between the pairs."""
    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    rect = pymupdf.Rect(0, 0, 1040 * 72 / bt.DPI, 503 * 72 / bt.DPI)
    doc.new_page(width=rect.width, height=rect.height).insert_image(rect, filename=str(FIXTURE))
    yield doc[0]


@pytest.mark.slow
def test_the_columns_of_a_table_page_are_found_from_the_digits_strokes(table_page):
    cols = [c for c in bt.read_page(table_page, None, None, body=(0, 503)) if c["pad"] == bt.PADS[0]]
    assert [c["kind"] for c in cols] == ["chapter", "bill", "chapter", "bill"]
    pairs = bt.pair_columns([("chapter", bt.read_page(table_page, None, None, body=(0, 503)))], bt.PADS[0])
    got = {ch: r[2] for _, _, rows in pairs for r, ch in zip(rows, bt.count_down(rows))}
    assert got[1] == "1004" and got[9] == "1153" and got[13] == "2022"
    assert got[55] == "2487" and got[67] == "1077"


def test_unreadable_chapters_are_counted_down_from_their_neighbours():
    rows: list[tuple[float, str | None, str | None]] = [
        (100 + 40 * i, t, "1000") for i, t in enumerate(["48", "49", None, "5", "52", "53", None, "55"])
    ]
    assert bt.count_down(rows) == [48, 49, 50, 51, 52, 53, 54, 55]


def test_a_column_of_one_value_is_the_bill_prefix_not_chapters():
    assert bt.kind(["58"] * 40) is None
    assert bt.kind(["1004", "1003", "1014", "107"]) == "bill"
    assert bt.kind(["1", "2", "3", "4", "5", "6"]) == "chapter"


@pytest.mark.parametrize(
    "heading, printed, both, reread, want",
    [
        ("SB1803", 1303, True, "1303", ("SB1303", "table+reread")),  # Laws 1981, ch. 62: the heading's 3 read as 8
        ("SB1803", 1303, True, None, ("SB1303", "tables")),  # both tables, the heading not found again
        ("SB1803", 1303, False, None, ("SB1803", "heading")),  # one table alone never overrules the heading
        ("HB2418", 1022, True, "2418", ("HB2418", "heading")),  # the heading read again agrees with itself
        (None, 1128, True, None, ("SB1128", "tables")),  # a heading with no number is filled
        (None, 1128, False, None, (None, "none")),
        (None, 1128, False, "1128", ("SB1128", "table+reread")),
        ("HB2005", 2005, False, None, ("HB2005", "heading")),
        ("SB2146", 2146, False, "2146", ("HB2146", "table+reread")),  # Laws 1972, ch. 52: the number agrees, not "SB"
        ("SB2146", 2146, False, None, ("SB2146", "heading")),
        ("HB2759", 2159, False, "2159", ("HB2159", "table+reread")),  # Laws 1977, ch. 164: the table of acts and the re-read
        ("SB1323", 1186, False, "1323", ("SB1323", "heading")),  # Laws 1978, ch. 98: the table of acts misread
    ],
)
def test_a_heading_is_overruled_only_by_two_readings(heading, printed, both, reread, want):
    assert bt.resolve(heading, printed, both, reread) == want


def test_the_session_file_round_trips(tmp_path):
    session = tmp_path / "1981" / "35th-legislature-1st-regular-session"
    session.mkdir(parents=True)
    rows = {
        62: {
            "heading": "SB1803",
            "printed": 1303,
            "both": True,
            "reread": "1303",
            "bill": "SB1303",
            "basis": "table+reread",
            "indexed": True,
            "votes": {},
        },
        2: {
            "heading": "SB1024",
            "printed": 1024,
            "both": True,
            "reread": None,
            "bill": "SB1024",
            "basis": "heading",
            "indexed": True,
            "votes": {},
        },
        400: {
            "heading": None,
            "printed": 2001,
            "both": False,
            "reread": None,
            "bill": None,
            "basis": "none",
            "indexed": False,
            "votes": {},
        },
    }
    path = session / bt.OUT_NAME
    path.write_text(bt.render_session(session, {"pages": [("20925", 29)], "rows": rows}))
    assert bt.load_session(path) == {
        2: ("SB1024", "heading", "SB1024"),
        62: ("SB1303", "table+reread", "SB1303"),
        400: (None, "none", "HB2001"),
    }
    assert "headings_corrected: 1" in path.read_text() and "printed_not_split: [400]" in path.read_text()


def test_a_resolution_with_a_chapter_is_read_from_the_order_of_acts(tmp_path):
    """Laws 2021: the front matter lists "HJR 2001 203 private property; ..."; the digits-only tables give 2001."""
    from azlex_tools.session_laws import bill_tables

    pages = tmp_path / "2021" / "55th-legislature-1st-regular-session" / "session-laws" / "pages"
    pages.mkdir(parents=True)
    (pages / "p0020.md").write_text("---\npage: 20\n---\n\nHJR 2001 203 private property; sale; veterans administration 1051\n")
    assert bill_tables.resolution_rows(pages.parent.parent) == {203: "HJR2001"}


def test_the_table_of_acts_is_one_printed_reading(tmp_path):
    """Before 1981 the volume prints a table of acts (``table-of-acts.md``), not the chapter and bill tables: one
    reading, never "both"; a row whose chamber its number contradicts ("SB2041") is no reading."""
    listing = tmp_path / "table-of-acts.md"
    listing.write_text(
        "---\nrows: 3\n---\n| chapter | bill | approved | filed | effective | volume page |\n|---|---|---|---|---|---|\n"
        "| 164 | HB2159 | 1977-06-02 | 1977-06-02 |  | 20936 p34 |\n"
        "| 165 | SB2041 | 1977-06-02 | 1977-06-02 |  | 20936 p34 |\n"
        "| 166 | SB1105 | 1977-06-02 | 1977-06-02 | 1977-08-27 | 20936 p21 |\n"
    )
    reads, pages = bt.listing_readings(listing)
    assert sorted(reads) == [164, 166]
    assert bt.printed_bill(reads[164]) == (2159, False)
    assert pages == ["20936 p21", "20936 p34"]
