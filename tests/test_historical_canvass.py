"""The 1911-1990 returns' reader (``azlex_tools.elections.historical_canvass``), from real lines of the scans as
Tesseract and the scans' own text layer read them."""

from azlex_tools import index
from azlex_tools.elections import historical_canvass as h


def _line(*cells: tuple[str, float], y: float = 100.0) -> list[h.Word]:
    """A line of words, each (text, middle across the page)."""
    return [(x - 10 * len(t), y, x + 10 * len(t), y + 30, t) for t, x in cells]


# the 1946 general's column heading (node 282073, page 1), its words where Tesseract places them at 300 dpi
HEAD_1946 = _line(
    ("OFFICES", 150), ("APACHE", 980), ("COCHISE", 1230), ("COCONINO", 1500), ("GILA", 1760), ("GRAHAM", 1990),
    ("GREENLEE", 2290), ("MARICOPA", 2590), ("MOHAVE", 2850), ("NAVAJO", 3080), ("PIMA", 3310), ("PINAL", 3530),
    ("SANTA", 3750), ("CRUZ", 3750), ("YAVAPAI", 3970), ("YUMA", 4200), ("TOTAL", 4420), y=50,
)  # fmt: skip
CENTRES = [980, 1230, 1500, 1760, 1990, 2290, 2590, 2850, 3080, 3310, 3530, 3750, 3970, 4200, 4420]


def _row(label: str, figures: list[str], y: float) -> list[h.Word]:
    return _line((label, 300), *zip(figures, CENTRES), y=y)


def test_a_heading_word_names_its_column_however_ocr_spells_it():
    assert h.head_of("MOn.VE") == "Mohave"  # the 1936 general's
    assert h.head_of("M:.RICOPA") == "Maricopa"
    assert h.head_of("Zotal") == h.TOTAL and h.head_of("Lotal") == h.TOTAL
    assert h.head_of("CRUZ") == "Santa Cruz"
    assert h.head_of("Senators:") is None


def test_a_heading_line_misread_in_part_has_each_county_put_in_its_place():
    # 1936 general, page 1: "OFFICES PLONE OCINTSE COCONINO GILA ... TOTAL", Apache's and Cochise's headings lost
    line = _line(("OFFICES", 150), ("PLONE", 900), ("OCINTSE", 1197), ("COCONINO", 1478), ("GILA", 1739),
                 ("GRAHAM", 1973), ("GREDNLEE", 2238), ("RICOPs", 2569), ("MOHAVE", 2798), ("NAVJO", 3029),
                 ("PIR.", 3260), ("Pinot", 3470), ("CRUZ", 3683), ("YViV..Psi", 3900), ("YU.", 4130), ("TOTAL", 4366))  # fmt: skip
    _, cols = h.header_of(line) or (0, None)
    assert cols is not None
    assert cols.names == [*[c for c in h.COUNTIES if c != "La Paz"], h.TOTAL]
    assert cols.centres[0] < cols.centres[1] < 1478


def test_letters_ocr_reads_for_typed_digits_are_tried_as_each_digit():
    assert h.figure_options("1,712") == [1712]
    assert h.figure_options("B062") == [8062]  # 1936 general, State Treasurer, Moore's Cochise
    assert set(h.figure_options("S607")) == {3607, 5607}
    assert h.figure_options("Harry") == []


def test_a_row_takes_the_reading_whose_counties_sum():
    # 1990 primary, District 1 State Senator: Tesseract read Carol Springer's 2,697 and 10,370 as 2,497 and 16,370;
    # the text layer read them as printed (checked against the page image)
    ocr = {"Mohave": [2497], "Yavapai": [7673], h.TOTAL: [16370]}
    layer = {"Mohave": [2697], "Yavapai": [7673], h.TOTAL: [10370]}
    assert h.reconcile({"ocr": ocr, "layer": layer}) == ({"Mohave": 2697, "Yavapai": 7673, h.TOTAL: 10370}, "azmemory-ocr", None)


def test_figures_misread_differently_by_two_readings_are_combined_where_one_set_sums():
    # 1936 general, Harry Lane (State Treasurer): Tesseract's "L454" and the text layer's "20626" for 80626 misread
    ocr = {"Apache": [516], "Cochise": [1454], "Coconino": [790], h.TOTAL: [8626]}
    layer = {"Apache": [516], "Cochise": [1404], "Coconino": [790], h.TOTAL: [2760]}
    assert h.reconcile({"ocr": ocr, "layer": layer}) == ({"Apache": 516, "Cochise": 1454, "Coconino": 790, h.TOTAL: 2760}, "ocr+azmemory-ocr-sum", None)  # fmt: skip


def test_a_row_no_reading_sums_is_kept_unchecked():
    got, read, checks = h.reconcile({"ocr": {"Apache": [5], h.TOTAL: [7]}, "layer": {"Apache": [5], h.TOTAL: [7]}})
    assert read == "ocr" and checks == "counties sum to 5, total 7"


def test_the_1946_governors_rows_as_read():
    lines = [
        HEAD_1946,
        _line(("GOVERNOR", 200), y=200),
        _row("Sidney P. Osborn (D)", ["1,183", "5,945", "1,637", "3,651", "1,866", "1,594", "30,164", "1,572.", "1,988",
                                      "13,061", "2,797", "1,230", "3,916", "2,991", "73,595"], 250),
        _row("Bruce D. Brockett (R)", ["721", "2,575", "1,343", "2,101", "1,82)", "427", "23,205", "614", "1,367",
                                       "8,102", "1,717", "566", "3,191", "1,617", "48,867"], 300),
    ]  # fmt: skip
    layer = [[], [], [], _row("Bruce D. Brockett (R)", ["721", "2,575", "1,343", "2,101", "1,321", "427", "23,205",
                                                        "614", "1,367", "8,102", "1,717", "566", "3,191", "1,617", "48,867"], 300)]  # fmt: skip
    rows, _ = h.read_table(lines, {"layer": layer}, 1)
    recs = h.records(rows, "1946 General", "https://azmemory.azlibrary.gov/nodes/view/282073")
    assert [(r["office"], r["candidate"], r["party"], r["votes"], r["checked"]) for r in recs] == [
        ("Governor", "Sidney P. Osborn", "D", 73595, True),
        ("Governor", "Bruce D. Brockett", "R", 48867, True),
    ]
    # Tesseract's "1,82)" for Graham's 1,321: the text layer's row sums, and is taken whole
    assert recs[1]["counties"]["Graham"] == 1321 and recs[1]["read"] == "azmemory-ocr"
    assert recs[0]["read"] == "ocr"
    assert recs[0]["source_url"].endswith("282073#page=1")


def test_a_party_line_over_its_candidates_and_a_name_surname_first():
    lines = [
        HEAD_1946,
        _line(("REPRESENTATIVE TN SONGRESS", 300), y=200),  # 1936 general, page 2, as Tesseract reads it
        _line(("(Democratic)", 200), y=230),
        _row("Murdock, John R.", ["1394", "7731", "2217", "4949", "3336", "1530", "32825", "1680", "2778", "11729",
                                  "3474", "1621", "5873", "3206", "84343"], 260),
    ]  # fmt: skip
    rows, _ = h.read_table(lines, {}, 2)
    (r,) = h.records(rows, "1936 General", "u")
    assert (r["office"], r["party"], r["candidate"], r["votes"], r["checked"]) == (
        "U.S. Representative in Congress", "Democratic", "John R. Murdock", 84343, True)  # fmt: skip


def test_names_and_parties_as_the_volumes_print_them():
    assert h.split_party("Hayden, Carl (D)") == ("Hayden, Carl", "D")
    assert h.split_party("(D) John Taylor") == ("John Taylor", "D")
    assert h.split_party("William T. (Bill) Brooks (D)") == ("William T. (Bill) Brooks", "D")
    assert h.split_party("D) Harold C. Giss") == ("Harold C. Giss", "D")  # 1972 general, its bracket lost
    assert h.split_party("{R} Carol Springer") == ("Carol Springer", "R")  # 1990 primary
    assert h.split_party("Mit Simms D") == ("Mit Simms", "D")
    assert h.person_name("Hunt, Geo. W. P.") == "Geo. W. P. Hunt"
    assert h.person_name("Douglas, Lewis We") == "Lewis W. Douglas"  # Tesseract's "We" for a typed "W."
    assert h.person_name("Vipperman, J. H., Jr.") == "J. H. Vipperman, Jr."
    assert h.person_name("Campbell, Thomas E.") == "Thomas E. Campbell"


def test_race_headings_as_ocr_reads_them():
    assert h.office_heading("STATE SENATOR, DIST. NO. 1") == ("State Senator", 1)
    assert h.office_heading("STATE REPRESENTATIVE, Dist, 2") == ("State Representative", 2)
    assert h.office_heading("STATE REPRESENTATIVE, #7") == ("State Representative", 7)  # 1974 primary
    assert h.office_heading("SUPT .OF PUBLIC INSTRUCTION") == ("Superintendent of Public Instruction", None)
    assert h.office_heading("WN. ATES SENATOR:") == ("U.S. Senator", None)  # 1970 general: not a State Senator
    assert h.office_heading("JUDGE OF COURT OF APPEALS, Div. 1") == (None, None)
    assert h.office_heading("(Democratic)") is None
    assert h.party_line("(Democratic - Roosevelt)") == ("Democratic", "Roosevelt")


def test_a_district_lost_from_a_heading_is_taken_from_the_races_order():
    st: dict = {}
    assert h._sequenced(("State Senator", 3), st) == ("State Senator", 3)
    assert h._sequenced(("State Representative", None), st) == ("State Representative", 3)  # "STATE REPRESENTATIVE, Di"
    assert h._sequenced(("State Senator", None), st) == ("State Senator", 4)  # "STATE SENATOR, D"
    st = {"district_line": 6}  # "DISTRICT NO. 6" over the 1972 primary's races
    assert h._sequenced(("State Senator", None), st) == ("State Senator", 6)
    assert h._sequenced(("State Representative", None), st) == ("State Representative", 6)


def test_a_county_s_legislature_listed_county_by_county():
    # 1956 general (node 102652, page 1), its first column
    lines = [
        _line(("APACHE", 150), ("COUNTY:", 350), y=100),
        _line(("Senators:", 150), y=140),
        _line(("Dyon", 140), ("Lockhart", 300), ("(D)", 700), ("1,564", 950), y=180),
        _line(("P.", 120), ("I.", 160), ("Ashcroft", 300), ("(R}", 700), ("1,100", 950), y=220),
        _line(("Representatives:", 200), y=260),
        _line(("Javes", 150), ("5.", 240), ("Shreeve", 330), ("(D)", 700), ("1,478", 950), y=300),
        _line(("COCHISE", 150), ("COURTY", 350), y=340),
        _line(("Representatives:", 200), y=380),
        _line(("Dist.", 120), ("io.", 220), ("1", 300), y=420),
        _line(("Clyde", 150), ("IT", 240), ("Dalton", 330), ("(D)", 700), ("2,498", 950), y=460),
    ]
    rows = h.read_list(lines, {}, 1)
    got = [(r.county, r.office, r.sub, r.party, h.person_name(r.name), r.readings["ocr"]) for r in rows]
    assert got == [
        ("Apache", "State Senator", None, "D", "Dyon Lockhart", {"Apache": [1564]}),
        ("Apache", "State Senator", None, "R", "P. I. Ashcroft", {"Apache": [1100]}),
        ("Apache", "State Representative", None, "D", "Javes 5. Shreeve", {"Apache": [1478]}),
        ("Cochise", "State Representative", 1, "D", "Clyde IT Dalton", {"Cochise": [2498]}),
    ]
    (rec, *_) = h.records(rows, "1956 General", "u")
    assert rec["counties"] == {"Apache": 1564} and not rec["checked"] and rec["checks"].startswith("a county's own race")


def test_each_election_is_beside_the_session_it_chose():
    sessions = {"1st-legislature-regular-session": 1912, "1st-legislature-2nd-special-session": 1913,
                "2nd-legislature-1st-regular-session": 1915, "13th-legislature-1st-regular-session": 1937,
                "11th-legislature-1st-regular-session": 1933}  # fmt: skip
    assert h.session_of("1911 General", sessions) == (1912, "1st-legislature-regular-session")
    assert h.session_of("1912 General", sessions) == (1912, "1st-legislature-regular-session")  # none in 1913
    assert h.session_of("1914 Primary", sessions) == (1915, "2nd-legislature-1st-regular-session")
    assert h.session_of("1936 General", sessions) == (1937, "13th-legislature-1st-regular-session")
    assert h.session_of("1933 Special", sessions) == (1933, "11th-legislature-1st-regular-session")


def test_a_county_s_own_legislative_race_before_1967():
    assert index._county_race({"election": "1956 General", "counties": {"Apache": 1564}}) == "Apache"
    assert index._county_race({"election": "1966 General", "counties": {"Yuma": 11783}}) is None
    assert index._county_race({"election": "1956 General", "counties": {"Pima": 1, "Pinal": 2}}) is None
    assert index._older_return("https://azmemory.azlibrary.gov/nodes/view/102429#page=2")
    assert not index._older_return("http://apps.azsos.gov/election/files/hist/canvass1974ge.pdf#page=3")
