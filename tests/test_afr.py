from azlex_tools.finance import afr

LEFT = """                                                   STATE OF ARIZONA
                                                     GENERAL FUND
                                  STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
AGY   BFY   APCAT   APPROPRIATION NAME                                                                $                  $

GENERAL GOVERNMENT

HOUSE OF REPRESENTATIVES
HOA 2023 HO10000 OPERATING LUMP SUM APPROPRIATION                                                       -          25,385,800
TOTAL AGENCY                                                                                            -          25,385,800

DEPARTMENT OF TRANSPORTATION
DTA 2021 1000 DT55820 IMPROVE SR 90 NEAR FORT HUACHUCA - 19                                    10,532,022                -
TOTAL AGENCY                                                                                   10,532,022                -
"""
RIGHT = """ ADJUSTMENTS        APPROPRIATIONS             EXPENDITURES                  AUTHORITY           AUTHORITY
       $                  $                         $                            $                   $

       1,634,500          27,020,300                 11,831,637                        -          15,188,663
       1,634,500          27,020,300                 11,831,637                        -          15,188,663
              -          10,532,022                    251,993                        -          10,280,029
              -          10,532,022                    251,993                        -          10,280,029
"""


def test_a_statement_page_pair_reads_into_checked_lines(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [LEFT, "EXPENDITURES\n" + RIGHT, ""])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    house, _, dot, _ = rows
    assert (house["agency"], house["code"], house["general"], house["supplemental"], house["net"]) == (
        "HOUSE OF REPRESENTATIVES", "HO10000", 25385800, 1634500, 27020300)  # fmt: skip
    assert house["checks"] is None and house["function"] == "GENERAL GOVERNMENT"
    assert (dot["fund"], dot["code"], dot["name"], dot["carry_in"]) == (
        "1000",
        "DT55820",
        "IMPROVE SR 90 NEAR FORT HUACHUCA - 19",
        10532022,
    )
    assert dot["checks"] is None


OLD_LEFT = """                                           STATE OF ARIZONA
                                            CAPITAL OUTLAY
                          STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
                                                                   APPROPRIATION                   GENERAL            CAPITAL OUTLAY
                                                                     AUTHORITY                  APPROPRIATIONS        APPROPRIATIONS

HEALTH AND WELFARE

DEPARTMENT OF ECONOMIC SECURITY
DEA 1000 DACS-Navajo Nation Multipurpose Fac FY06 - 07                       450,000                         0                      0
    TOTAL GENERAL FUND                                                       450,000                         0                      0

DEPARTMENT OF COMMERCE
Operating Lump Sum Appropriation                                                   0                 2,826,000                      0
    2030 Total State Highway Fund                                                  0                 2,826,000                      0
"""
OLD_RIGHT = """     ADJUSTMENTS            APPROPRIATIONS            EXPENDITURES                   AUTHORITY            AUTHORITY

                    0                 450,000                      59,367                       0                390,633
                    0                 450,000                      59,367                       0                390,633
               53,700               2,879,700               2,727,148                 152,552                    0
               53,700               2,879,700               2,727,148                 152,552                    0
"""


def test_the_older_reports_without_apcat_columns(monkeypatch):
    """FY2002-FY2017: no BFY or APCAT; a fund number after the agency code, or (before FY2009) no codes at all and
    the name in mixed case; the capital outlay statements' capital column on the left page."""
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [OLD_LEFT, "EXPENDITURES\n" + OLD_RIGHT, ""])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    lines = [r for r in rows if r["kind"] == "line"]
    assert [(r["agency_code"], r["fund"], r["code"], r["name"]) for r in lines] == [
        ("DEA", "1000", None, "DACS-Navajo Nation Multipurpose Fac FY06 - 07"),
        (None, None, None, "Operating Lump Sum Appropriation"),
    ]
    assert lines[0]["carry_in"] == 450000 and lines[0]["carry_out"] == 390633 and lines[0]["checks"] is None
    assert lines[1]["agency"] == "DEPARTMENT OF COMMERCE" and lines[1]["checks"] is None


DIV_LEFT = """                                                    STATE OF ARIZONA
                                                     GENERAL FUND
                                   STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
                                                                  AUTHORITY                 APPROPRIATIONS
HEALTH AND WELFARE
ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM
ADMINISTRATION
Operating Lump Sum Appropriation                                                 0                   35,929,900
ACUTE CARE
Fee-for-Service FY99 - 00                                                  166,019                            0
 TOTAL AGENCY                                                              166,019                   35,929,900
ARIZONA STATE SCHOOLS FOR THE DEAF
AND THE BLIND
Operating Lump Sum Appropriation                                                 0                    1,000,000
 TOTAL AGENCY                                                                    0                    1,000,000
"""
DIV_RIGHT = """
                   0      35,929,900      35,000,000         929,900               0
                   0         166,019               0               0         166,019
                   0      36,095,919      35,000,000         929,900         166,019
                   0       1,000,000       1,000,000               0               0
                   0       1,000,000       1,000,000               0               0
"""


def test_the_older_reports_carry_an_agency_down_over_its_divisions(monkeypatch):
    """Before FY2009 an agency's heading stands above its divisions' headings until its TOTAL AGENCY; a name wrapped
    onto a second line ("AND THE BLIND") is one heading."""
    from pathlib import Path

    filler = "\n".join(["Some Mixed Case Line    1"] * 201)  # the uncoded era: many mixed-case rows in the file
    monkeypatch.setattr(afr, "pages", lambda pdf: [DIV_LEFT, "EXPENDITURES\n" + DIV_RIGHT, filler])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    lines = [(r["agency"], r["division"], r["name"]) for r in rows if r["kind"] == "line"]
    assert lines == [
        ("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "ADMINISTRATION", "Operating Lump Sum Appropriation"),
        ("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "ACUTE CARE", "Fee-for-Service FY99 - 00"),
        ("ARIZONA STATE SCHOOLS FOR THE DEAF AND THE BLIND", None, "Operating Lump Sum Appropriation"),
    ]


def test_fy2010_s_general_fund_lines_in_capitals_without_codes(monkeypatch):
    """No agency codes and no mixed case: a row in capitals is a line, unless it is a fund's subtotal ("... FUND")."""
    from pathlib import Path

    left = DIV_LEFT.replace("Operating Lump Sum Appropriation", "OPERATING LUMP SUM APPROPRIATION").replace(
        "Fee-for-Service FY99 - 00", "FEE-FOR-SERVICE FY99 - 00"
    )
    monkeypatch.setattr(afr, "pages", lambda pdf: [left, "EXPENDITURES\n" + DIV_RIGHT, ""])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    assert [r["name"] for r in rows if r["kind"] == "line"] == [
        "OPERATING LUMP SUM APPROPRIATION", "FEE-FOR-SERVICE FY99 - 00", "OPERATING LUMP SUM APPROPRIATION"]  # fmt: skip


def test_two_pages_a_row_apart_are_paired_where_every_other_row_s_sums_hold():
    left = [{"name": n, "figs": f} for n, f in (("A", ["0", "100"]), ("WRAPPED NAME", ["0", "0"]), ("B", ["0", "50"]))]
    right = [["0", "100", "90", "10", "0"], ["5", "55", "55", "0", "0"]]
    got = afr._realign(left, right, ["carry_in", "general"], afr.RIGHT)
    assert got is not None
    lefts, rights, gone = got
    assert [x["name"] for x in lefts] == ["A", "B"] and gone == ("left", "WRAPPED NAME")
    bad = [["0", "700", "0", "0", "0"], ["0", "900", "0", "0", "0"]]  # no pairing makes the sums hold: not guessed
    assert afr._realign(left + left, bad, ["carry_in", "general"], afr.RIGHT) is None
    assert afr._realign(left * 3, right, ["carry_in", "general"], afr.RIGHT) is None  # seven rows apart


def test_fund_names_from_subtotals():
    from azlex_tools.finance import afr

    rows = [
        {"kind": "line", "fund": "1107", "name": "OPERATING LUMP SUM APPROPRIATION"},
        {"kind": "line", "fund": "1107", "name": "SWEEPS"},
        {"kind": "fund", "name": "PERSONNEL DIVISION FUND TOTAL"},
        {"kind": "line", "fund": "2088", "name": "OPERATING LUMP SUM APPROPRIATION"},
        {"kind": "line", "fund": None, "name": "CASH TRANSFER"},
        {"kind": "fund", "name": "CORRECTIONS FUND TOTAL"},
        {"kind": "line", "fund": None, "name": "SOMETHING"},
        {"kind": "fund", "name": "CASH TRANSFER TO GENERAL FUND"},
    ]
    afr._fund_names(rows)
    assert [r.get("fund_name") for r in rows if r["kind"] == "line"] == [
        "1107 PERSONNEL DIVISION FUND", "1107 PERSONNEL DIVISION FUND", "2088", None, None]  # fmt: skip


def _line(**kw):
    base = dict.fromkeys(("carry_in", "general", "capital", *afr.RIGHT), 0)
    return {
        "kind": "line",
        "checks": None,
        "statement": "GENERAL FUND",
        "page": 1,
        "agency": "X",
        "function": None,
        "division": None,
        "agency_code": None,
        "bfy": None,
        "code": None,
        "name": "A LINE",
        **base,
        **kw,
    }


def test_an_agency_total_a_dollar_a_line_off_is_rounding_and_more_is_a_miss():
    rows = [_line(general=100), _line(general=200),
            {**_line(general=301), "kind": "total", "name": "TOTAL AGENCY"},
            _line(general=100),
            {**_line(general=400), "kind": "total", "name": "TOTAL AGENCY"}]  # fmt: skip
    afr._agency_checks(rows)
    assert rows[2]["checks"].startswith("rounding: lines differ from the total in general by +1")
    assert rows[4]["checks"] == "lines do not add to the total in general by +300"
    meta = afr.render(rows, [], 2020, {})
    assert '\\"checks\\": \\"lines do not add to the total in general by +300\\"' in meta
    assert "general by +1" not in meta.split("---")[1]


def test_an_agency_whose_total_was_left_out_is_not_summed_into_the_next():
    # FY2008 p. 45: the realignment dropped Corrections' total; its lines had counted against Juvenile Corrections'
    rows = [{**_line(general=879617000), "agency": "STATE DEPARTMENT OF CORRECTIONS"},
            {**_line(general=100), "agency": "DEPARTMENT OF JUVENILE CORRECTIONS"},
            {**_line(general=100), "kind": "total", "name": "TOTAL AGENCY", "agency": "DEPARTMENT OF JUVENILE CORRECTIONS"}]  # fmt: skip
    afr._agency_checks(rows)
    assert rows[2]["checks"] is None


def test_a_failing_total_on_a_page_the_reader_left_out_is_its_own_limit():
    from azlex_tools.finance import afr

    rows = [{"agency": "A", "statement": "GENERAL FUND", "page": 11, "kind": "line", "name": "x", "checks": None},
            {"agency": "A", "statement": "GENERAL FUND", "page": 12, "kind": "total", "name": "TOTAL AGENCY",
             "checks": "lines do not add to the total in net by +5"},
            {"agency": "B", "statement": "GENERAL FUND", "page": 20, "kind": "total", "name": "TOTAL AGENCY",
             "checks": "lines do not add to the total in net by +7"}]  # fmt: skip
    got = afr._failing(rows, [{"page": 11, "realigned": True}])
    assert [(f["agency"], f["reader_limit"]) for f in got] == [("A", True), ("B", False)]


def test_both_statement_headings_open_a_left_page():
    from azlex_tools.finance import afr

    assert afr._LEFT_HEAD.search("SPECIAL REVENUE FUNDS\nSTATEMENT OF EXPENDITURES - APPROPRIATIONS\nBUDGETARY ( LEGAL) BASIS")
    assert afr._LEFT_HEAD.search("STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL")
    assert not afr._LEFT_HEAD.search("NET\nAPPROPRIATIONS         EXPENDITURES")  # a facing page


def test_a_row_in_capitals_is_a_line_where_the_agency_total_needs_it():
    from azlex_tools.finance import afr

    def row(kind, name, general, **kw):
        figs = {c: 0 for c in ("carry_in", "capital", "supplemental", "lapsed", "carry_out")}
        r = {"kind": kind, "name": name, "agency": "DEPARTMENT OF PUBLIC SAFETY", "statement": "GENERAL FUND"}
        return r | figs | {"general": general, "net": general, "expended": general, "checks": None, "page": 41} | kw

    lines = [row("line", "Operating Lump Sum Appropriation", 25_309_700, agency_code=None),
             row("fund", "G.I.T.E.M.", 4_271_700),  # FY2004: capitals, so read as a fund's subtotal
             row("fund", "FAMILIES BLOCK GRANT", 999),  # a wrapped fund name: the total does not need it
             row("line", "Board of Fingerprinting", 72_600, agency_code=None),
             row("total", "TOTAL AGENCY", 29_654_000)]  # fmt: skip
    afr._agency_checks(lines)
    assert [r["kind"] for r in lines] == ["line", "line", "fund", "line", "total"]
    assert lines[1]["checks"].startswith(afr.PASSING) and lines[4]["checks"] is None


def test_a_blank_cell_places_the_figures_by_their_columns():
    from azlex_tools.finance import afr

    head = "AGY  NAME" + " " * 60
    full = "DFA 2047 OPERATING LUMP SUM APPROPRIATION" + " " * 25 + "1,000" + " " * 20 + "2,000" + " " * 15 + "-"
    short = "DFA 2047 INTERPRETER-CERT AND LICENSURE FY04-05" + " " * 19 + "305,935" + " " * 18 + "-"
    page = "\n".join([head, full, full, short])
    ends = afr._column_ends(page, 3)
    assert ends is not None
    placed = afr._placed(short, ends)
    assert placed is not None
    figs, first = placed
    assert figs == ["305,935", "-", "-"] and short[:first].rstrip().endswith("FY04-05")


def test_a_right_page_row_with_a_blank_cell_keeps_its_figures_under_their_columns():
    """FY2002 p. 98: the University of Arizona's Digital Television row prints no supplemental figure."""
    page = "\n".join(
        [
            "           1,500,000              1,500,000                 1,500,000                      0                    0",
            "                                  2,500,000                 2,500,000                      0                    0",
            "           1,500,000              4,000,000                 4,000,000                      0                    0",
        ]
    )
    assert afr._right_rows(page, 5) == [
        ["1,500,000", "1,500,000", "1,500,000", "0", "0"],
        ["-", "2,500,000", "2,500,000", "0", "0"],
        ["1,500,000", "4,000,000", "4,000,000", "0", "0"],
    ]


def test_lines_a_fund_subtotal_holds_with_are_as_printed():
    """FY2009 Game and Fish: a net of 5 with nothing spent, lapsed or carried out, the fund's subtotal printing the
    same gap; the subtotal's own dollar of rounding allowed."""
    cols = ("carry_in", "general", "capital", "supplemental", "net", "expended", "lapsed", "carry_out")
    base = {"agency": "ARIZONA GAME AND FISH DEPARTMENT", "statement": "SPECIAL REVENUE FUNDS"}
    a = {**base, "kind": "line", "name": "Facility Improvements 02/03", **dict.fromkeys(cols, 0), "carry_in": 5, "net": 5}
    b = {
        **base,
        "kind": "line",
        "name": "Pittman-Robertson",
        **dict.fromkeys(cols, 0),
        "general": 100,
        "net": 100,
        "expended": 100,
    }
    for r in (a, b):
        r["checks"] = afr._checks(r)
    total = {**base, "kind": "fund", "name": "2027 Total Game And Fish Fund", "checks": None,
             **{c: a[c] + b[c] for c in cols}, "carry_in": 6, "net": 106}  # fmt: skip
    afr._fund_checks([a, b, total])
    assert a["checks"].startswith("note: as printed, the fund's subtotal holding with it")
    assert b["checks"] is None


FUND_LEFT = """                                                   STATE OF ARIZONA
                                                      OTHER FUNDS
                                  STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
AGY   BFY FUND APCAT        APPROPRIATION NAME                                                        $                  $
PROTECTION AND SAFETY
   DEPARTMENT OF CORRECTIONS
 DCA 2025 2088 DC92088 CASH TRANSFER TO BUILDING RENEWAL FUND                                         -          2,500,000
      STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION
DCA 2025 2379 DC71200 COMMUNITY CORRECTIONS                                                           -          2,400,300
   DEPARTMENT OF JUVENILE CORRECTIONS
DJA 2025 2001 DJ10000 OPERATING LUMP SUM APPROPRIATION                                                -            100,000
      HEALTHCARE GROUP FUND
HGA 2025 2002 HG10000 OPERATING LUMP SUM APPROPRIATION                                                -            200,000
"""
FUND_RIGHT = """ ADJUSTMENTS        APPROPRIATIONS             EXPENDITURES                  AUTHORITY           AUTHORITY
       $                  $                         $                            $                   $
              -           2,500,000                  2,500,000                        -                   -
              -           2,400,300                  2,400,300                        -                   -
              -             100,000                    100,000                        -                   -
              -             200,000                    200,000                        -                   -
"""


def test_a_fund_s_heading_under_an_agency_is_not_an_agency(monkeypatch):
    # FY2025 p. 91: Corrections' lines under the heading of fund 2107 kept the fund's name as their agency; a heading
    # whose next line carries another agency's code still starts that agency
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [FUND_LEFT, "EXPENDITURES\n" + FUND_RIGHT, ""])
    rows, _ = afr.read(Path("x.pdf"))
    assert [r["agency"] for r in rows] == [
        "DEPARTMENT OF CORRECTIONS",
        "DEPARTMENT OF CORRECTIONS",
        "DEPARTMENT OF JUVENILE CORRECTIONS",
        "HEALTHCARE GROUP FUND",
    ]


# FY2006 p. 61 (AFR_FY_06_0.pdf) and its facing page, as pdftotext lays them out: the other funds' statements print each
# group's agency over its fund and close it with a total naming both, wrapped here
SRF_HEAD = """                                                           STATE OF ARIZONA
                                                        SPECIAL REVENUE FUNDS
                                       STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
                                                                 APPROPRIATION             GENERAL             CAPITAL OUTLAY
                                                                   AUTHORITY            APPROPRIATIONS         APPROPRIATIONS
"""
SRF_LEFT = (
    SRF_HEAD
    + """       DEPARTMENT OF ECONOMIC SECURITY
       UTILITY ASSISTANCE FUND
       DACS Community and Emergency Services                                   0                 500,000                      0
       Administrative Adjustments                                              0                       0                      0
         TOTAL DEPARTMENT OF ECONOMIC SECURITY
         UTILITY ASSISTANCE FUND                                               0                 500,000                      0
       COMMISSION FOR THE DEAF AND THE HARD OF HEARING
       TELECOMMUNICATION FUND FOR THE DEAF
       Operating Lump Sum Appropriation                                        0               5,304,100                      0
       Interpreters for Certification and Licensure                      624,247                       0                      0
       Administrative Adjustments                                              0                       0                      0
         TOTAL COMMISSION FOR THE DEAF AND THE HARD
         OF HEARING
         TELECOMMUNICATION FUND FOR THE DEAF                             624,247               5,304,100                      0
       DEPARTMENT OF ENVIRONMENTAL QUALITY
       EMISSIONS INSPECTION FUND
       Emissions Control Contractor Payment                                    0              31,739,600                      0
       Emissions Control Program - Administration                              0               4,001,300                      0
         TOTAL DEPARTMENT OF ENVIRONMENTAL QUALITY
         EMISSIONS INSPECTION FUND                                             0              35,740,900                      0
                                                  See accompanying notes to financial statements
                                                                     68
"""
)
SRF_RIGHT = """                ADJUSTMENTS           APPROPRIATIONS           EXPENDITURES             AUTHORITY             AUTHORITY
                              0                500,000                 266,413                233,587                      0
                        158,582                158,582                 158,582                      0                      0
                        158,582                658,582                 424,995                233,587                      0
                         11,300              5,315,400               4,202,830              1,112,570                      0
                              0                624,247                 135,746                      0                488,501
                          8,929                  8,929                   8,929                      0                      0
                         20,229              5,948,576               4,347,505              1,112,570                488,501
                              0             31,739,600              29,487,812              2,251,788                      0
                         41,400              4,042,700               2,346,078              1,696,622                      0
                         41,400             35,782,300              31,833,890              3,948,410                      0
"""
FILLER = "\n".join(["Some Mixed Case Line    1"] * 201)  # the uncoded era: many mixed-case rows in the file


def test_a_fund_statement_s_agency_is_the_heading_over_its_fund_and_the_total_closes_it(monkeypatch):
    """FY2006 p. 61: the Department of Environmental Quality's Emissions Inspection Fund lines were filed under the
    Commission for the Deaf (its wrapped total, "TOTAL COMMISSION FOR THE DEAF AND THE HARD" / "OF HEARING", never
    closed it, and "OF HEARING" became a division). Each group's agency is the heading over its fund, the fund is
    the line's fund, and the figures are as before."""
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [SRF_LEFT, "EXPENDITURES\n" + SRF_RIGHT, FILLER])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    lines = [(r["agency"], r["division"], r["fund_name"], r["name"], r["general"]) for r in rows if r["kind"] == "line"]
    deaf, deq = "COMMISSION FOR THE DEAF AND THE HARD OF HEARING", "DEPARTMENT OF ENVIRONMENTAL QUALITY"
    assert lines == [
        ("DEPARTMENT OF ECONOMIC SECURITY", None, "UTILITY ASSISTANCE FUND", "DACS Community and Emergency Services", 500000),
        ("DEPARTMENT OF ECONOMIC SECURITY", None, "UTILITY ASSISTANCE FUND", "Administrative Adjustments", 0),
        (deaf, None, "TELECOMMUNICATION FUND FOR THE DEAF", "Operating Lump Sum Appropriation", 5304100),
        (deaf, None, "TELECOMMUNICATION FUND FOR THE DEAF", "Interpreters for Certification and Licensure", 0),
        (deaf, None, "TELECOMMUNICATION FUND FOR THE DEAF", "Administrative Adjustments", 0),
        (deq, None, "EMISSIONS INSPECTION FUND", "Emissions Control Contractor Payment", 31739600),
        (deq, None, "EMISSIONS INSPECTION FUND", "Emissions Control Program - Administration", 4001300),
    ]
    assert all(r["checks"] is None for r in rows if r["kind"] == "line")


def test_a_fund_statement_group_s_labels_are_checked_against_its_total():
    """The total settles what the headings leave open: a fund wrapped onto two lines and a division under it (FY2005
    p. 149, FY2008 p. 145); a total naming the fund only, its apostrophes not the headings' (FY2006 p. 85); a heading
    whose agency the total contradicts leaves the lines with no agency rather than a guess."""
    g = afr._FundGroups(set())
    for h in ("DEPARTMENT OF HEALTH SERVICES", "FEDERAL CHILD CARE AND DEVELOPMENT BLOCK", "GRANT"):
        g.heading(h, was_head=h != "DEPARTMENT OF HEALTH SERVICES")
    a = {"name": "Assurance and Licensure"}
    g.line(a)
    g.heading("TOTAL DEPARTMENT OF HEALTH SERVICES", was_head=False)
    g.heading("FEDERAL CHILD CARE AND DEVELOPMENT BLOCK", was_head=True)
    g.figures({}, "GRANT", was_head=True)
    assert (a["agency"], a["fund_name"], a["division"]) == (
        "DEPARTMENT OF HEALTH SERVICES", "FEDERAL CHILD CARE AND DEVELOPMENT BLOCK GRANT", None)  # fmt: skip

    for i, h in enumerate(("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "TOBACCO TAX AND HEALTH CARE FUND", "ACUTE CARE")):
        g.heading(h, was_head=i > 0)
    b = {"name": "Capitation"}
    g.line(b)
    g.heading("TOTAL ARIZONA HEALTH CARE COST CONTAINMENT", was_head=False)
    g.heading("SYSTEM", was_head=True)
    g.figures({}, "TOBACCO TAX AND HEALTH CARE FUND", was_head=True)
    assert (b["agency"], b["fund_name"], b["division"]) == (
        "ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "TOBACCO TAX AND HEALTH CARE FUND", "ACUTE CARE")  # fmt: skip

    heads = ("BOARD OF EXAMINERS OF NURSING CARE INSTITUTION", "ADMINISTRATORS' AND ASSISTED", "LIVING FACILITY MANAGERS'",
             "NURSING CARE INSTITUTION ADMINISTRATORS", "LICENSING AND ASSISTED LIVING FACILITY",
             "MANAGERS CERTIFICATION FUND")  # fmt: skip
    for i, h in enumerate(heads):
        g.heading(h, was_head=i > 0)
    c = {"name": "Operating Lump Sum Appropriation"}
    g.line(c)
    g.heading("TOTAL NURSING CARE INSTITUTION", was_head=False)
    g.heading("ADMINISTRATORS' LICENSING AND ASSISTED", was_head=True)
    g.figures({}, "LIVING FACILITY MANAGERS' CERTIFICATION FUND", was_head=True)
    assert c["agency"] == "BOARD OF EXAMINERS OF NURSING CARE INSTITUTION ADMINISTRATORS' AND ASSISTED LIVING FACILITY MANAGERS'"
    assert (
        c["fund_name"]
        == "NURSING CARE INSTITUTION ADMINISTRATORS' LICENSING AND ASSISTED LIVING FACILITY MANAGERS' CERTIFICATION FUND"
    )

    g.heading("STATE BOARD OF NURSING", was_head=False)
    g.heading("BOARD OF NURSING FUND", was_head=True)
    d = {"name": "Operating Lump Sum Appropriation"}
    g.line(d)
    g.heading("TOTAL BOARD OF OCCUPATIONAL", was_head=False)
    g.figures({}, "THERAPY FUND", was_head=True)
    assert (d["agency"], d["fund_name"], d["division"]) == (None, None, None)
    assert d["label_basis"].startswith("no agency")


ENT_LEFT = (
    SRF_HEAD.replace("SPECIAL REVENUE FUNDS", "ENTERPRISE FUNDS")
    + """        HEALTHCARE GROUP FUND
        ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM
        Healthcare Group Administration FY05 - 06                         136,635                       0                      0
        Healthcare Group Administration FY04 - 05                          80,874                       0                      0
           TOTAL ARIZONA HEALTH CARE COST CONTAINMENT
           SYSTEM                                                         217,509                       0                      0
        OFFICE OF ADMINISTRATIVE HEARINGS
        Operating Lump Sum Appropriation                                        0                  14,500                      0
           TOTAL OFFICE OF ADMINISTRATIVE HEARINGS                              0                  14,500                      0
           TOTAL HEALTHCARE GROUP FUND                                    217,509                  14,500                      0
"""
)
ENT_RIGHT = """                ADJUSTMENTS           APPROPRIATIONS           EXPENDITURES             AUTHORITY             AUTHORITY
                          0                 136,635                        0                       0                 136,635
                          0                  80,874                        0                       0                  80,874
                          0                 217,509                        0                       0                 217,509
                          0                  14,500                   14,500                       0                       0
                          0                  14,500                   14,500                       0                       0
                          0                 232,009                   14,500                       0                 217,509
"""


def test_the_enterprise_funds_print_the_fund_over_its_agencies(monkeypatch):
    """FY2008 p. 217: "HEALTHCARE GROUP FUND" over AHCCCS and then the Office of Administrative Hearings, each closed by
    its own total and the fund by the fund's (the fund had been read as the agency)."""
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [ENT_LEFT, "EXPENDITURES\n" + ENT_RIGHT, FILLER])
    rows, skipped = afr.read(Path("x.pdf"))
    assert skipped == []
    assert [(r["agency"], r["fund_name"]) for r in rows if r["kind"] == "line"] == [
        ("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "HEALTHCARE GROUP FUND"),
        ("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM", "HEALTHCARE GROUP FUND"),
        ("OFFICE OF ADMINISTRATIVE HEARINGS", "HEALTHCARE GROUP FUND"),
    ]


LOTTERY_LEFT = """                                                   STATE OF ARIZONA
                                                   ENTERPRISE FUNDS
                                 STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL
                                                          APPROPRIATION         GENERAL         CAPITAL OUTLAY
                                                            AUTHORITY        APPROPRIATION      APPROPRIATIONS
       GENERAL GOVERNMENT
       HEALTHCARE GROUP FUND
       HGA 2506 OPERATING LUMP SUM APPROPRIATION                       -             14,500                  -
           TOTAL HEALTHCARE GROUP FUND                                 -             14,500                  -
       STATE LOTTERY FUND
       ADA 2122 LOTTERY FIRE ALARM REPLACEMENT                         -                  -            156,300
       LOA 2122 ADVERTISING                                            -         15,500,000                  -
           TOTAL STATE LOTTERY FUND                                    -         15,500,000            156,300
"""
LOTTERY_RIGHT = """ ADJUSTMENTS        APPROPRIATIONS             EXPENDITURES                  AUTHORITY           AUTHORITY
                   (1,200)              13,300                13,300                    -                   -
                   (1,200)              13,300                13,300                    -                   -
                        -              156,300                     -                    -             156,300
                        -           15,500,000            14,110,254            1,389,746                   -
                        -           15,656,300            14,110,254            1,389,746             156,300
"""


def test_a_coded_line_under_its_own_fund_s_name_has_no_agency(monkeypatch):
    """FY2013 p. 85: the enterprise funds print only the funds' names over the lines ("STATE LOTTERY FUND" over LOA and
    ADA lines); the fund is not the agency, and the agency code still says which it is."""
    from pathlib import Path

    monkeypatch.setattr(afr, "pages", lambda pdf: [LOTTERY_LEFT, "EXPENDITURES\n" + LOTTERY_RIGHT, ""])
    rows, _ = afr.read(Path("x.pdf"))
    assert [(r["agency"], r["agency_code"], r["fund_name"]) for r in rows if r["kind"] == "line"] == [
        (None, "HGA", "2506 HEALTHCARE GROUP FUND"),
        (None, "ADA", "2122 STATE LOTTERY FUND"),
        (None, "LOA", "2122 STATE LOTTERY FUND"),
    ]
