"""A State Library legislator page as saved in a browser (``azlex_tools.people.azlibrary_page``) and the notes and
citations ``scripts/review/azlibrary_pages.py`` reads from it. The fixtures are two real pages (Paton, 1083;
William George Rosenbaum, 1214), cut to the parts read."""

import sys
from pathlib import Path

from azlex_tools.people import azlibrary_page as Z

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "review"))

from azlibrary_pages import citation, norm_date, page_changes  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "azlibrary_pages"


def page(lid: int) -> Z.Page:
    return Z.parse((FIX / f"{lid}.html").read_text(encoding="utf-8"))


def test_the_heading_other_names_and_the_service_table():
    p = page(1083)
    assert p.name == "Jonathon L. Paton"
    assert p.other_names == ["Jonathon Paton"]
    assert p.info["BirthPlace"] == "Tucson, Pima Co., AZ, USA"
    assert [(s.legislature, s.session, s.number, s.get("chamber")) for s in p.service] == [
        (47, "regular", 1, "House"),
        (47, "regular", 2, "House"),
        (48, "regular", 1, "House"),
        (48, "regular", 2, "House"),
        (49, "regular", 1, "Senate"),
        (49, "regular", 2, "Senate"),
    ]
    last = p.service[-1]
    assert (last.district, last.get("city"), last.get("county"), last.party_code) == (30, "Tucson", "Pima", "R")
    assert last.get("notes") == "resigned 2/22/2010 and was replaced by Frank Antenori."


def test_script_and_style_are_not_read():
    p = page(1083)
    assert "not read" not in " ".join(p.sections.values())
    assert "color" not in " ".join(p.sections.values())


def test_a_bare_regular_is_the_first_and_a_county_district():
    p = page(1214)
    assert p.info["DeathDate"] == "January 12, 1949"
    regular = next(s for s in p.service if s.label == "8th Legislature, Regular")
    assert (regular.legislature, regular.session, regular.number) == (8, "regular", 1)
    assert (regular.district, regular.district_county) == (None, "Gila")
    last = p.service[-1]
    assert (last.legislature, last.district_county, last.county_district) == (19, "Gila", 3)
    specials = [s for s in p.service if s.legislature == 11 and s.session == "special"]
    assert [s.number for s in specials] == [1, 2, 3]
    assert Z.parse_session("8th Legislature, 5th Special") == (8, "special", 5)
    assert Z.parse_district("Maricopa - (1912-30) (1931-1966 Senate)") == (None, "Maricopa", None)


def test_a_note_is_a_seat_change():
    left = page(1214).service[-1].get("notes")
    assert page_changes(left) == [
        {"role": "left", "how": "died", "date": "1949-01-12", "date_kind": "left", "other": 'W. G. (E. C. "Polly") Rosenbaum'}
    ]
    assert page_changes(page(1083).service[-1].get("notes"))[0]["other"] == "Frank Antenori"
    joined = page_changes("took the oath of office 4/8/1942 replacing Rep. Jonathan H. Michael who resigned")
    assert joined == [
        {
            "role": "successor",
            "how": "resigned",
            "date": "1942-04-08",
            "date_kind": "seated",
            "other": "Jonathan H. Michael",
            "other_date": "",
        }
    ]
    # a leadership change is not a seat change
    assert page_changes("elected Speaker on 11/26/1934 replacing Rep. Stephen A. Spear") == []
    assert page_changes("Chairman, Finance and Revenue Committee") == []
    assert page_changes("elected Assistant Minority Leader to replace Sister Clare Dunn who died") == []  # Pacheco, 1073


def test_the_biography_cites_the_journal():
    p = page(1214)
    cite = citation(p.paragraphs, ["Rosenbaum"], "1949-01-12")
    assert cite.startswith("Journal of the House of Representatives, 19th Legislature, 1949, pp. 36")
    assert norm_date("Sept. 1937") == "1937-09"
    assert norm_date("June 2, 2000") == "2000-06-02"


def test_the_later_pages_ways_of_saying_it():
    # the State Library's pages from the 1990s on (Antenori 41, Ableser 4, Sherwood 1602, Plumlee 1640, Stringer 1668,
    # Seidel 1256, Milton Lines 854)
    got = page_changes("replaced Sen. Jonathon Paton who resigned")[0]
    assert (got["role"], got["other"], got["how"]) == ("successor", "Jonathon Paton", "resigned")
    got = page_changes("resigned House seat 3/4/2010 to move to the Senate and was replaced by Ted Vogt")[0]
    assert (got["role"], got["date"], got["other"]) == ("left", "2010-03-04", "Ted Vogt")
    got = page_changes(
        "Appointed by the Maricopa County Board of Supervisors to fill the Senate seat vacated by Ed Ableser who resigned "
        "September 30, 2015."
    )[0]
    assert (got["role"], got["other"], got["other_date"]) == ("successor", "Ed Ableser", "2015-09-30")
    got = page_changes("Appointed ... to fill the seat vacated by Representative Andrew Sherwood, who was appointed")[0]
    assert got["other"] == "Andrew Sherwood"
    assert page_changes("Resigned Senate seat effective September 30, 2015 to accept a position")[0]["date"] == "2015-09-30"
    assert page_changes("Resigned 3/27/19")[0]["date"] == "2019-03-27"
    got = page_changes("appointed 8/1/1986 to replace Rep. Sam McConnell who died 7/21/1986")[0]
    assert (got["other"], got["date"], got["other_date"]) == ("Sam McConnell", "1986-08-01", "1986-07-21")
    got = page_changes("took oath of office 9/11/1945 replacing son, Rep. Kal Lines, who resigned")[0]
    assert (got["role"], got["date_kind"], got["other"]) == ("successor", "seated", "Kal Lines")
