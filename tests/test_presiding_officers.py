"""Garbled officers and officials rows, and the House Speakers of 1947-1980 from the journals, from the real page lines
(the known-facts follow-up of 2026-12-02)."""

from azlex_tools import index
from azlex_tools.journals import journal_rosters as jr
from azlex_tools.people import officials
from azlex_tools.people import rosters as ro


def _lines(*rows: list[tuple[float, float, str]]) -> list[list[tuple[float, float, str, float]]]:
    """Page lines as ``journal_rosters.page_lines`` gives them: each cell one word, at its left and right."""
    return [[(x0, x1, t, 10.0 * i) for x0, x1, t in row] for i, row in enumerate(rows)]


# --- the volumes' roster pages: no officer named by a title, an office's words or a sentence


def test_a_staff_title_an_office_or_prose_is_no_leader():
    # Laws 1929, 20965 p. 19: a stenographer's line, her name read as "Majority Whip"
    assert ro.leadership_line("MARJORIE HEINLE ..._................._Stenographer") is None
    # Laws 1955 (1st special session), 252941 p. 16: the governor's message signed by the Secretary of State
    assert ro.leadership_line("Secretary of State") is None
    # Laws 1929, 20965 p. 23: the state's officers, not the House's Secretary
    assert ro.leadership_line("J. C. CALLAGHAN (Deceased)................Secretary of State") is None
    # Laws 1965 (4th special session), 20929 p. 18: the governor's message
    assert ro.leadership_line("fortunate that our sister states of California and Nevada have") is None
    # the leaders' lines stand
    assert ro.leadership_line("Majority Leader oo eeeeeeeeeeeeeneo....J ames B. Ratliff") == ("Majority Leader", "Ratliff")
    assert ro.leadership_line("Minority Leader ......... oi iii ieieeaeeaee.... ARTHAMILTON") == (
        "Minority Leader",
        "ARTHAMILTON",
    )


# --- the volumes' officials pages


def test_officials_names_whole():
    lines = [
        "SUPREME COURT",
        # Laws 1951 (1st special session), 252933 p. 4, the vision model's reading: two initials run together
        "Judge—R.C. Stanford(D) | 209 Capitol Bldg., Phoenix | ",
        "CORPORATION COMMISSION",
        # Laws 1958, 252943 p. 5: a footnote's marks after the surname
        "Member-—George (Duke) Senner*** (D). ......._... New State Bldg. :",
    ]
    got = [(o["body"], o["office"], o["name"]) for o in officials.parse_lines(lines)]
    assert got == [
        ("Supreme Court", "Judge", "R. C. Stanford"),
        ("Corporation Commission", "Member", "George (Duke) Senner"),
    ]


def test_a_footnotes_chairmanship_is_no_chairman():
    # Laws 1985, 20907 p. 5: the footnote under the members of Congress
    lines = [
        "Representative (District 5)... JIM KOLBE",
        "* appointed by Governor on September 5, 1985 to fill unexpired term of Richard Kimball,",
        "whose resignation became effective October 10, 1985. Commissioner Jennings assumed",
        "Chairmanship September 3, 1985.",
    ]
    got = [(o["office"], o["name"]) for o in officials.parse_lines(lines)]
    assert got == [("Representative", "JIM KOLBE")]


# --- the journals' leadership and officers pages


def test_name_comma_office_in_two_columns():
    # 1978 House journal, 38699 p. 13 (the text layer's cells, at their left and right)
    lines = _lines(
        [(118.8, 274.4, "HOUSE AND SENATE LEADERSHIP")],
        [(46.8, 145.9, "HOUSE REPUBLICANS"), (214.8, 306.9, "HOUSE DEMOCRATS")],
        [(47.0, 135.8, "Frank Kelley, Speaker"), (214.6, 332.5, "Larry Bahill, Minority Leader")],
        [(46.8, 174.6, "Burton S. Barr, Majority Leader"), (215.0, 333.4, "Edward G. (Bunch) Guerrero")],
        [(46.7, 183.7, "James J. Sossaman, Majority Whip"), (230.1, 320.0, "Minority Floor Leader")],
        [(215.0, 346.1, "Benjamin Hanley, Minority Whip")],
        [(47.1, 228.4, "Sam A. McConnell, Jr., Speaker Pro Tempore")],
        [(47.1, 145.1, "SENATE DEMOCRATS"), (215.4, 318.8, "SENATE REPUBLICANS")],
        [(47.0, 143.2, "Ed C. Sawyer, President"), (215.2, 330.1, "Leo Corbet, Minority Leader")],
        [(46.8, 187.8, "Alfredo Gutierrez, Majority Leader"), (215.4, 297.4, 'S. H. "Hal" Runyan')],
        [(46.9, 142.8, "Sue Dye, Majority Whip"), (230.6, 333.5, "Assistant Minority Leader")],
        [(215.2, 332.2, "John Pritzlaff, Minority Whip")],
    )
    got = [(o["chamber"], o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 13)]
    assert got == [
        ("house", "Speaker", "Frank Kelley"),
        ("house", "Minority Leader", "Larry Bahill"),
        ("house", "Majority Leader", "Burton S. Barr"),
        ("house", "Majority Whip", "James J. Sossaman"),
        ("house", "Minority Floor Leader", "Edward G. (Bunch) Guerrero"),
        ("house", "Minority Whip", "Benjamin Hanley"),
        ("house", "Speaker Pro Tempore", "Sam A. McConnell, Jr."),
        ("senate", "President", "Ed C. Sawyer"),
        ("senate", "Minority Leader", "Leo Corbet"),
        ("senate", "Majority Leader", "Alfredo Gutierrez"),
        ("senate", "Majority Whip", "Sue Dye"),  # not "Sue Dye, Majority Whip" as the Assistant Minority Leader
        ("senate", "Assistant Minority Leader", 'S. H. "Hal" Runyan'),
        ("senate", "Minority Whip", "John Pritzlaff"),
    ]


def test_a_name_over_its_office_and_a_county_after_the_name():
    # 1953 House journal, 38724 p. 4: the officers over the roster, each name over its office
    lines = _lines(
        [(150.0, 260.0, "OFFICERS")],
        [(60.0, 160.0, "JOHN C. SMITH, JR."), (230.0, 320.0, "M. V. DECKER")],
        [(85.0, 125.0, "Speaker"), (235.0, 315.0, "Sergeant at Arms")],
    )
    got = [(o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 4)]
    assert got == [("Speaker", "John C. Smith, Jr."), ("Sergeant At Arms", "M. V. Decker")]
    # 1947 House journal, 38772 p. 3
    lines = _lines([(50.0, 200.0, "E. L. JAMESON (Mohave County)"), (300.0, 340.0, "Speaker")])
    assert [(o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 3)] == [("Speaker", "E. L. Jameson")]


def test_speaker_pro_tempore_misread_is_not_the_speaker():
    # 1986 House journal, 38733 p. 4: "Speaker Piro Tempore"
    lines = _lines([(40.0, 150.0, "Speaker Piro Tempore"), (200.0, 320.0, "SAM Ao McCONNELL, JR.¢")])
    assert [o["office"] for o in jr.officer_rows(lines, "house", 4)] == ["Speaker Pro Tempore"]


class _Page:
    def __init__(self, text: str):
        self.text = text

    def get_text(self, kind: str = "text"):
        return self.text if kind == "text" else []


def test_the_journal_names_its_presiding_officer():
    # 1971 House journal, 38768 p. 7 (the election), and the days after it
    doc = [
        _Page(
            "Motion by Mr. Barr ... On roll call, Mr. Timothy A. Barrow of District 19, Maricopa County, was elected "
            "Speaker of the House of Representatives, Thirtieth Legislature, by the following vote:"
        ),
        _Page("At 2:10 P.M., Speaker Barrow called the House to order. Speaker Pro Tempore Akers presiding."),
        _Page("The House met at 10:00 A.M., pursuant to adjournment, Speaker Barrow presiding."),
        _Page("At 1:30 P.M., Speaker Barrow called the House to order."),
    ]
    got = [(o["office"], o["name"], o["page"]) for o in jr.journal_presiding(doc, "house journal")]
    assert got == [("Speaker", "Timothy A. Barrow", 1), ("Speaker", "Barrow", 2)]
    # 1976 Senate special session (251916): Stump 24 times, Corbet 13: neither is taken
    doc = [_Page("President Stump " * 24 + "President Corbet " * 13)]
    assert jr.journal_presiding(doc, "senate journal") == []
    assert jr.journal_presiding([_Page("President Arizona President Arizona President Arizona")], "senate journal") == []


def test_presiding_officer_named_with_a_county_or_as_mr():
    def presiding(lines: list[str], kind: str = "house journal") -> list[tuple[str, int]]:
        return [(o["name"], o["page"]) for o in jr.journal_presiding([_Page(t) for t in lines], kind)]

    # 1958 (38770 p. 3) and 1962 (38719 p. 3), where two Cooks sat in the House
    assert presiding(['The Speaker, W. L. "Tay" Cook, of Cochise County, called the House'])[0] == ('W. L. "Tay" Cook', 1)
    assert presiding(['The Speaker, W. L. "Tay" Cook O\'f Cochise County, called the House'])[0] == ('W. L. "Tay" Cook', 1)
    # 1952 Senate (45272 p. 7); 1953 Senate special session (251885 p. 5)
    assert presiding(["The President, Mr. Warner B. Mattice of Graham county, called the"], "senate journal") == [
        ("Warner B. Mattice", 1)
    ]
    got = presiding(["The President, Hon. Hubert O. Merryweather, of Maricopa County, called"], "senate journal")
    assert got == [("Hubert O. Merryweather", 1)]
    # 1957 (38721 p. 10): elected by surname and county, then taking the chair by full name
    got = presiding(
        [
            'nomination the name of W. L. "Tay" Cook (Cochise county) for speaker. none, Mr. Cook (Cochise) was elected '
            'speaker by unanimous vote. At 1: 21 P.M., Mr. W. L. "Tay" Cook took the chair, and expressed'
        ]
    )
    assert got[0] == ('W. L. "Tay" Cook', 1)
    # 1952 (38718 p. 7) and 1955's special session (251887 p. 1): "Mr. <Surname>, Speaker", one surname so printed
    assert presiding(["", "", "order by Mr. Langham, Speaker of the House."]) == [("Langham", 3)]
    assert presiding(["at 10:00 a.m., Mr. Ruppelius, Speaker of the House, presiding."]) == [("Ruppelius", 1)]
    assert presiding(["Mr. Langham, Speaker of the House. Mr. Smith, Speaker pro tem. Mr. Cook, Speaker"]) == []
    # 1956's third special session (38762 p. 3): the name broken over two lines
    assert presiding(["at 10:00 a.m., Mr. Rup-\npelius, Speaker of the House, presiding."]) == [("Ruppelius", 1)]
    # 1938 (251846 p. 8): an address, not a name
    assert presiding(["I think, Mr. President, Speaker of the House, "]) == []


# --- the index: a journal's officer as a member's role


def test_officer_hit_reads_slips_and_surnames():
    members = [
        {"chamber": "house", "name": "Hamilton, Art", "role": None},
        {"chamber": "house", "name": "Akers, Stanley W", "role": None},
        {"chamber": "senate", "name": "Lindeman, Anne", "role": None},
        {"chamber": "house", "name": "Cook, W. L.", "role": None},
        {"chamber": "house", "name": "Cook, Robert", "role": None},
    ]
    # the 1986 journal's text layer (38733 p. 4, 45341 p. 7)
    assert index.officer_hit(members, "house", "Minority Leader", "ART HAMil.TON") == 0
    assert index.officer_hit(members, "senate", "Majority Whip", "ANNE lJNDEMAN") == 2
    assert index.officer_hit(members, "senate", "Majority Whip", "Anne Undeman") == 2
    # "Speaker Akers called the House to order" (1974, 38695)
    assert index.officer_hit(members, "house", "Speaker", "Akers") == 1
    assert index.officer_hit(members, "house", "Speaker", "Cook") is None  # two members are Cook
    assert index.officer_hit(members, "house", "Speaker", "Barrow") is None


def test_the_state_officials_page_among_the_roster_names_no_chamber_officer():
    # Laws 1929, 20965 p. 19 (the House's officers) and p. 23 (the state's officials, its boards' secretaries)
    p19 = "\n".join(["OFFICERS OF THE HOUSE", "M. J. HANNON......................Speaker"])
    p23 = "\n".join(
        [
            "OFFICIALS",
            "STATE OF ARIZONA",
            "J. C. CALLAGHAN (Deceased)................Secretary of State",
            "F. J. K. MecBRIDE......ocooeeieieeieeeeeeeeee Secretary",
            "CLARENCE L. STANDAGE.......................Secretary",
        ]
    )
    leaders: list[dict] = []
    ro.parse_pages([(19, p19), (23, p23)], leaders)
    assert [(x["chamber"], x["role"], x["name"]) for x in leaders] == [("house", "Speaker", "M. J. HANNON")]


def test_a_surname_alone_needs_one_person_of_that_name_in_the_legislature():
    # 1961's special session (251892): "Speaker Cook" throughout; its roster lists Harold L. Cook only, while the
    # regular session's lists him and the Speaker, W. L. "Tay" Cook
    members = [{"chamber": "house", "name": "Harold L. Cook", "role": None}]
    assert index.officer_hit(members, "house", "Speaker", "Cook") == 0
    legislature = ["Harold L. Cook", 'W. L. "Tay" Cook']
    assert index.officer_hit(members, "house", "Speaker", "Cook", legislature) is None


def test_offices_in_their_own_indented_column():
    # 1955 House journal, 38727 p. 4
    lines = _lines(
        [(80.0, 183.0, "HARRY S. RUPPELIUS"), (245.0, 309.0, "0. S. FRENCH")],
        [(155.0, 187.0, "Speaker"), (280.0, 351.0, "Sergeant-at-arms")],
        [(80.0, 151.0, "LALLAH RUTH"), (245.0, 334.0, "RUBY H. SANDERS")],
        [(155.0, 203.0, "Chief Clerk"), (280.0, 370.0, "Assistant Chief Clerk")],
    )
    got = [(o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 4)]
    assert ("Speaker", "Harry S. Ruppelius") in got
    assert ("Sergeant At Arms", "O. S. French") in got
    assert ("Chief Clerk", "Lallah Ruth") in got
    assert ("Assistant Chief Clerk", "Ruby H. Sanders") in got


def test_a_j_read_as_a_letter_or_bracket():
    # the 1994-1996 House journals' officers over their rosters
    assert jr._person("Donnaj. Gagnon") == "Donna J. Gagnon"
    assert jr._person("Donna]. Gagnon") == "Donna J. Gagnon"


def test_an_office_split_over_two_lines_and_an_office_misread_over_one():
    # 1975 House journal, 38701 p. 15
    lines = _lines(
        [(56.0, 160.0, "HOUSE REPUBLICANS"), (224.0, 320.0, "HOUSE DEMOCRATS")],
        [(57.0, 170.0, "Burton S. Barr, Majority Leader"), (225.0, 330.0, "Edward G. Guerrero, Minority")],
        [(57.0, 175.0, "Frank Kelley, Majority Whip"), (240.0, 300.0, "Floor Leader")],
    )
    got = [(o["office"], o["name"]) for o in jr.officer_rows(lines, "house", 15)]
    assert got == [
        ("Majority Leader", "Burton S. Barr"),
        ("Majority Whip", "Frank Kelley"),
        ("Minority Floor Leader", "Edward G. Guerrero"),
    ]
    # 1968 Senate journal (45637 p. 3): a misread office over an office is no name
    lines = _lines([(100.0, 160.0, "Secretray")], [(100.0, 200.0, "Assistant Secretary")])
    assert jr.officer_rows(lines, "senate", 3) == []
