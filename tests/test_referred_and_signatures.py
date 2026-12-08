"""Governor's signatures (1912-1970), measure titles, and the compilation year of a Wayback capture."""

from azlex_tools import index, render
from azlex_tools.session_laws import governor_signatures

GIVEN = {"sidney", "dan"}


def test_the_governors_signature_in_its_printed_forms():
    page = "\n".join(
        [
            "B. B. MOEUR, Governor.",
            "",
            "(Signed) R. T. Jones",
            "GOVERNOR",
            "SIDNEY P. OSBORN (Signed)",
            "GOVERNOR",
            "NOW, THEREFORE, I, R. T. JONES, Governor of the State of Arizona, do proclaim",
        ]
    )
    assert governor_signatures.signatures(page, GIVEN) == ["B. B. MOEUR", "R. T. Jones", "SIDNEY P. OSBORN", "R. T. JONES"]


def test_table_rows_and_other_officers_are_no_signature():
    page = "\n".join(
        ["GAME AND FISH COMMISSION", "Governor", "DAN E. GARVEY (Signed)", "SECRETARY OF STATE", "BILLS VETOED", "Governor"]
    )
    assert governor_signatures.signatures(page, GIVEN) == []


def test_a_measure_title_and_the_canvass_that_is_none():
    title = index.measure_title(
        "PROPOSITION 207\nOFFICIAL TITLE\nAN INITIATIVE MEASURE AMENDING TITLE 36, ARIZONA REVISED "
        "STATUTES, RELATING TO MARIJUANA.\nTEXT OF THE PROPOSED AMENDMENT\nBe it enacted"
    )
    assert title is not None and title.startswith("AN INITIATIVE MEASURE AMENDING TITLE 36")
    assert index.measure_title("PROPOSITION 122\nWHEREAS, the returns for the General Election held November 3, 2015") is None


def test_a_creation_date_far_from_the_capture_is_no_compilation_year():
    old = {"kind": "section", "compilation_year": 1986, "year_heuristic": "creation_date", "wayback_timestamp": "20021013013138"}
    september = {
        "kind": "section",
        "compilation_year": 2003,
        "year_heuristic": "creation_date",
        "wayback_timestamp": "20021013013138",
    }
    year = render.settled_year(old)
    assert year is not None and year != 1986 and abs(year - 2002) <= 1
    assert render.settled_year(september) == 2003


def test_addressees_and_other_states_governors_are_no_signature():
    page = "\n".join(
        [
            "Hon. Ernest R. Hall, Governor.",
            "JESUS GUTIERREZ CAZARES, GOVERNOR",
            "OF SONORA",
            "NOW, THEREFORE, I, John C. Phillips, Governor of the State of Arizona, do proclaim",
        ]
    )
    assert governor_signatures.signatures(page, GIVEN, how=True) == [("John C. Phillips", "proclaims")]


def test_a_signature_takes_its_documents_year(tmp_path):
    """Phillips' proclamation closes "this 1st day of December, A. D. 1930" on the next page; a 1951 letter's date
    line comes before its signature."""
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "p0569.md").write_text(
        "---\npage: 569\n---\nNOW, THEREFORE, I, John C. Phillips, Governor of the State of Arizona,\n"
    )
    (pages / "p0570.md").write_text("---\npage: 570\n---\nDone at Phoenix this 1st day of December, A. D. 1930.\n")
    (pages / "p0067.md").write_text(
        "---\npage: 67\n---\nFebruary 17, 1951\nDear Mr. Secretary:\nI have signed House Bill 5.\n/s/ Howard Pyle\nGOVERNOR\n"
    )
    got = governor_signatures.scan_volume(tmp_path, GIVEN)
    assert [(n, how, y) for n, _, how, y in got] == [("Howard Pyle", "signed", 1951), ("John C. Phillips", "proclaims", 1930)]
