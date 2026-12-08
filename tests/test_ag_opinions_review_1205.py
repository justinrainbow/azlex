"""Review of 2026-12-05: an opinion's date is one its own number's year allows, the sections it cites are the A.R.S.'s
only where its citation names no other code, and the Attorney General a page names was in office on its date. Each
case is the real opinion's text (Arizona Memory's OCR or azag.gov's), copied as read."""

import pytest

from azlex_tools import ag_opinions as ao

CORBIN = "Arizona Attorney General Opinions > Attorney General Opinions, 1979-1991, Robert K. Corbin"
WOODS = "Arizona Attorney General Opinions > Attorney General Opinions, 1991-1999, Grant Woods"
CONWAY = "Arizona Attorney General Opinions > Attorney General Opinions, 1937-1944, Joe Conway"
MORRISON = "Arizona Attorney General Opinions > Attorney General Opinions, 1955-1959, Robert Morrison"


def _item(monkeypatch, tmp_path, title: str, collection: str, text: str) -> dict:
    """One Arizona Memory item read by ``load_amp`` from a one-page OCR folder."""
    monkeypatch.setattr(ao, "REVIEWED", tmp_path / "reviewed")  # never a human reviewer's real pages
    folder = tmp_path / "ocr" / "1"
    folder.mkdir(parents=True)
    (folder / "p0001.txt").write_text(text)
    (folder / "p0001.json").write_text('{"confidence": 90}')
    row = {"node_id": "1", "title": title, "collection_path": collection, "url": "", "rights_info": ""}
    return next(ao.load_amp([row], tmp_path / "ocr"))


def test_a_date_the_letter_quotes_from_years_before_is_not_its_own(monkeypatch, tmp_path):
    # I90-047 (node 61888) was dated 1978-03-16: the date of the 1978 opinion it reconsiders
    o = _item(monkeypatch, tmp_path, "Arizona Attorney General Opinion 90-047", CORBIN,
              "Finally, you asked us to reconsider prior opinions of this office, Ariz. Att'y Gen. Ops. 78-57 and "
              "179-094, 78-57 Supplemental. We have reconsidered those opinions and reaffirm them, as previously "
              "modified. On March 16, 1978, this office issued Ariz. Att'y Gen. Op. 78-57, which was modified in part "
              "on March 29, 1979 by Ariz. Att'y Gen. Op. 179-094, 178-57 Supplemental.")  # fmt: skip
    assert (o["number"], o["date"], o["year"]) == ("I90-047", None, 1990)
    assert "(1978" not in ao.citation(o)


@pytest.mark.parametrize(
    ("title", "collection", "text", "year"),
    [
        # 41-130A (node 57906), dated 1936-06-16: the date of the federal act it construes
        ("Arizona Attorney General Opinion 41-130A", CONWAY,
         "Duar £1r 2 13 to raply to wvour reuuest for an in wevpretation af Is “ id : 7A an 10 of Sho pendrent te thy "
         "Peoderal alc Highw i weal! act approved June 16, 1936, The suction praviies th aii rasolins", 1941),
        # 37-436 (node 56865), dated 1936-05-24: the date an application was filed
        ("Arizona Attorney General Opinion 37-436", CONWAY,
         "Dear Sir: In answer to your letter of October 3th wherein you state that on May 24, 1936, Mrs. K. Lucretia "
         "Hill filed an application for examination In Physiotherapy with your Board", 1937),
        # I91-015 (node 59909), dated 1990-06-21: the county attorney's opinion it reviews (its own "March 314, 1991"
        # is no date)
        ("Arizona Attorney General Opinion 91-015", WOODS,
         "ATTORNEY GENERAL TELECOPIER: 542-4085 March 314, 1991 Roy A. Mendoza Pinal County Attorney Office of the "
         "Pinal County Attorney P.O. Box 887 Florence, Arizona 85232 RE: 191-015 (R90-091) Dear Mr. Mendoza: We have "
         "received your Opinion of June 21, 1990 to Sherry Ferguson, Pinal County School Superintendent", 1991),
    ],
    ids=["41-130A", "37-436", "I91-015"],
)  # fmt: skip
def test_a_date_years_from_the_number_s_year_is_set_aside(monkeypatch, tmp_path, title, collection, text, year):
    o = _item(monkeypatch, tmp_path, title, collection, text)
    assert (o["date"], o["year"]) == (None, year)


def test_the_first_date_its_number_s_year_allows_and_its_cites_follow_the_year(monkeypatch, tmp_path):
    # 56-134 (node 65952) was dated 1955-07-03 ("after July 3, 1955") and so its A.R.S. § 38-759 filed as the 1939
    # Code's; its page two's head gives its date
    o = _item(monkeypatch, tmp_path, "Arizona Attorney General Opinion 56-134", MORRISON,
              "CONCLUSION : No. A.R.S., 8 38-759 deals specifically with the a ... These exceptions are contained in "
              'paragraph G, 3 § 38-759, and reads as follows: "§ 38-759. Retirement for service * k k %k % G. * * * Any '
              "other employee, except an employee of a political subdivision whose compensation is pro- vided wholly or "
              "in part from state funds who is declar- ed by law after July 3, 1955 to be a state employee for "
              "retirement purposes ... . . RP = 2 . The State Examiner August 6, 1956 Page Two The Supreme Court of "
              "Arizona, on March 27, 1956, reviewed the State Employees’ Retirement Act")  # fmt: skip
    assert (o["date"], o["year"]) == ("1956-08-06", 1956)
    assert ("38-759", "ars", "text") in ao.cites(o)


def test_across_the_turn_of_the_year_a_date_stands(monkeypatch, tmp_path):
    # 65-2-L: a year's numbers began after the November election
    o = _item(monkeypatch, tmp_path, "Arizona Attorney General Opinion 65-2-L",
              "Arizona Attorney General Opinions > Attorney General Opinions, 1961-1965, Robert Pickrell",
              "LAW LIBRARY ARIZONA ATTORNEY GENERAL Opinion No, 65-2-1, R-53 November 23, 1964, REQUESTED BY: NORMAN E. "
              "GREEN")  # fmt: skip
    assert (o["date"], o["year"]) == ("1964-11-23", 1964)


def _codes(o: dict) -> dict[str, str]:
    return {s: code for s, code, _ in ao.cites(o)}


@pytest.mark.parametrize(
    ("number", "year", "text", "section"),
    [
        ("I07-006", 2007, "§ 76-5-109; V.I. Code Ann. Tit. 14, § 505; N.M. Stat. Ann. § 32A-4-2; Idaho Code Ann. § "
         "16-1602(1)(a); Colo. Rev. Stat. § 19-", "16-1602"),
        ("I24-009", 2024, "Planned Parenthood Great Nw., 522 P.3d at 1203 (quoting Idaho Code § 18-622(3)(a)(ii)). To "
         "the contrary,", "18-622"),
        ("I97-011", 1997, "GA. CODE ANN. § 45-17-30 (1996); HAw. REV. STAT. § 456-18 (1996); KAN. STAT. ANN. § 53-506 "
         "(1984); LA. REV. STAT. ANN. §", "53-506"),
        ("I97-011", 1997, "MONT. CODE ANN. §§ 1-5-604, 1-5-607 (1993); NEB. REV. STAT. § 76-227 (1995); NEV. REV. STAT. "
         "§§ 24", "76-227"),
        ("68-2", 1968, "-9-402, supra, may continue to be used after their enactment. Uniform Com- mercial Code § "
         "9-101, comment 2. . . . It is clear", "9-101"),
        ("78-5", 1978, "placement. See, for example, Tenn. Code Ann. § 37-229(b)", "37-229"),
        ("I24-014", 2024, "question at an election.” Md. Code, Election Law § 1-101(aa)(1)", "1-101"),
    ],
    ids=["I07-006 Idaho", "I24-009 Idaho", "I97-011 Kan", "I97-011 Neb", "68-2 UCC", "78-5 Tenn", "I24-014 Md"],
)  # fmt: skip
def test_a_section_of_another_code_is_not_the_a_r_s_s(number, year, text, section):
    assert section not in _codes({"number": number, "year": year, "text": text})
    assert section not in ao.ars_sections(text)  # the spiders' reading too


def test_an_arizona_citation_stays_the_a_r_s_s():
    # I92-007; "Me" of "Meeting" is not Maine
    assert _codes({"number": "I92-007", "year": 1992, "text": "the Open Meeting Law. Ariz. Rev. Stat. Ann. § 38-431(1)"}) == {
        "38-431": "ars"}  # fmt: skip
    # a uniform act enacted as A.R.S. title 47 is the A.R.S.'s
    assert _codes({"year": 1970, "text": "Uniform Commercial Code § 47-2201"}) == {"47-2201": "ars"}


@pytest.mark.parametrize(
    ("number", "year", "text", "section"),
    [
        ("60-29", 1960, 'ued to the notary public in and for another county." Until 1953, the Code (A.C.A. 1939, § '
         "14-101) contained only the first sen", "14-101"),
        ("60-29", 1960, "Pima County Attorney Page 2. A,C.A, 1939 § 14-101 and § 14-101(a) were later combined in the",
         "14-101"),
        ("I15-007", 2015, "See Revised Code of Arizona 1928, § 3068; Arizona Code Annotated 1939, § 73-203; A.R.S. § "
         "42-15001. Today, ou", "73-203"),
        ("59-150", 1959, "which interpreted the provisions of the law in effect which was § 72-111, A.C.A. 1939, as "
         "amended.", "72-111"),
    ],
    ids=["60-29", "60-29 and", "I15-007", "59-150 after"],
)  # fmt: skip
def test_a_1939_code_citation_is_the_1939_code_s_at_any_date(number, year, text, section):
    codes = _codes({"number": number, "year": year, "text": text})
    assert codes[section] == "code1939"
    if number == "I15-007":
        assert codes["42-15001"] == "ars"


@pytest.mark.parametrize(
    ("number", "year", "text"),
    [
        ("56-103", 1956, "a fine not to exceed $300.00, or both. A.R.S. § 13-1645, 56-103 Arizona State Department of H"),
        ("59-115", 1959, "costs of library services as provided in A.R.S. § 11-904, 59-115 » July 1, 1959 Page Three"),
        ("78-228", 1978, "Phoenix, Arizona 85007 Re: §78-228 (R78-241) Dear Representative"),
    ],
    ids=["56-103", "59-115", "78-228"],
)
def test_an_opinion_never_cites_its_own_number(number, year, text):
    assert number not in _codes({"number": number, "year": year, "text": text})


def test_an_a_r_s_cite_of_no_a_r_s_title_is_dropped():
    # 58-10's OCR, and azag.gov's records read with the earlier pattern ("listed_cites")
    codes = _codes({"number": "58-10", "year": 1958, "text": "§ 89-923 and A.R.S. § 11-251", "listed_cites": ["0-241"]})
    assert codes == {"11-251": "ars"}
    # the 1939 Code's titles run past 49
    assert _codes({"year": 1950, "text": "the fee fixed by § 73-203 of the Code"}) == {"73-203": "code1939"}
    # azag.gov's record of a section the text gives another code is dropped too
    idaho = {"number": "I24-009", "year": 2024, "text": "(quoting Idaho Code § 18-622(3)(a)(ii))", "listed_cites": ["18-622"]}
    assert ao.cites(idaho) == []


def test_a_page_s_attorney_general_out_of_office_on_its_date_gives_way_to_the_terms():
    terms = [(2003, 2011, "Terry Goddard"), (2011, 2015, "Tom Horne"), (2015, 2022, "Mark Brnovich"),
             (2023, 2026, "Kris Mayes")]  # fmt: skip
    # azag.gov's page of I13-009 (2013-09-18) names Kris Mayes, in office from 2023
    i13 = {"number": "I13-009", "date": "2013-09-18", "year": 2013, "attorney_general": "Kris Mayes", "title": "x"}
    # a deputy signing for a recused Attorney General, whom no term names, stands; so does the AG's own fuller name
    i13b = {"number": "I13-002", "date": "2013-02-01", "year": 2013, "attorney_general": "Eric J. Bistrow*", "title": "x"}
    i11 = {"number": "I11-001", "date": "2011-03-01", "year": 2011, "attorney_general": "Thomas C. Horne", "title": "x"}
    i15 = {"number": "I15-001", "date": "2015-01-30", "year": 2015, "attorney_general": "Thomas C. Horne", "title": "x"}
    rows, _ = ao.merge([i13, i13b, i11, i15], [], terms)
    # the terms' "Tom Horne" then takes the spelling his other opinions use (ao.one_spelling)
    assert [o["attorney_general"] for o in rows] == [
        "Thomas C. Horne", "Eric J. Bistrow*", "Thomas C. Horne", "Thomas C. Horne"
    ]  # fmt: skip
