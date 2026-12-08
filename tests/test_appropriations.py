import re
import sqlite3
import zlib

from azlex_tools.finance import afr, appropriations


def _db(units):
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER); CREATE TABLE act_units (act_id INTEGER, number TEXT, body_z BLOB);"
    )
    for aid, year, number, text in units:
        con.execute("INSERT OR IGNORE INTO acts VALUES (?, ?)", (aid, year))
        con.execute("INSERT INTO act_units VALUES (?, ?, ?)", (aid, number, zlib.compress(text.encode())))
    return con


LINE = {"agency": "HOUSE OF REPRESENTATIVES", "name": "OPERATING LUMP SUM APPROPRIATION", "bfy": 2023,
        "general": 25385800, "capital": 0}  # fmt: skip


def test_a_line_links_to_the_section_printing_its_amount_and_agency():
    con = _db([(1, 2022, "49", "Sec. 49. House of representatives 2022-23 Lump sum appropriation $25,385,800"),
               (2, 2022, "3", "Sec. 3. Senate 2022-23 ... $25,385,800")])  # fmt: skip
    (link,) = appropriations.Linker(con).link(LINE, 2023)
    assert (link["act_id"], link["unit"], link["column"], link["confidence"]) == (1, "49", "general", "high")


def test_the_budget_year_wins_over_the_next_years_reprint_and_a_carried_in_line_is_not_linked():
    con = _db([(1, 2022, "49", "house of representatives 2022-23 $25,385,800"),
               (2, 2023, "12", "house of representatives 2022-23 $25,385,800")])  # fmt: skip
    linker = appropriations.Linker(con)
    assert [k["act_id"] for k in linker.link(LINE, 2023)] == [1]
    assert linker.link(LINE | {"bfy": 2020}, 2023) == []


def test_two_sections_that_cannot_be_told_apart_leave_the_line_unlinked():
    con = _db([(1, 2022, "49", "house of representatives 2022-23 $25,385,800"),
               (1, 2022, "50", "house of representatives 2022-23 $25,385,800")])  # fmt: skip
    assert appropriations.Linker(con).link(LINE, 2023) == []


def test_the_reader_s_file_loads_back(tmp_path):
    row = {"kind": "line", "statement": "GENERAL FUND", "function": None, "agency": "HOUSE OF REPRESENTATIVES",
           "agency_code": "HOA", "bfy": None, "code": None, "name": "X", "carry_in": 0, "general": 5, "capital": 0,
           "supplemental": 0, "net": 5, "expended": 5, "lapsed": 0, "carry_out": 0, "page": 3, "checks": None}  # fmt: skip
    path = tmp_path / "afr-fy2005.md"
    path.write_text(afr.render([row], [], 2005, {}))
    meta, (back,) = appropriations.load(path)
    assert meta["fiscal_year"] == 2005
    assert (back["agency_code"], back["bfy"], back["code"], back["general"], back["checks"]) == ("HOA", None, None, 5, None)


def test_an_acts_appropriations_count_a_lines_spending_once():
    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if "appropriation" in stmt and "CREATE TABLE" in stmt:
            con.execute(stmt)
    con.execute("INSERT INTO appropriations (id, fiscal_year, statement, agency, name, net, expended, lapsed, carry_out)"
                " VALUES (1, 2023, 'CAPITAL OUTLAY', 'DEPARTMENT OF TRANSPORTATION', 'I-10', 30, 20, 0, 10)")  # fmt: skip
    for col, amt in (("general", 10), ("capital", 20)):
        con.execute("INSERT INTO appropriation_acts VALUES (1, ?, 7, '2', ?, 'b', 'high')", (col, amt))
    money = store._act_appropriations(con, 7)
    assert money is not None
    assert money["lines"] == 2 and money["fiscal_years"] == [2023]
    t = money["totals"]
    assert (t["appropriated_as_enacted"], t["net_after_changes"], t["expended"], t["lapsed"], t["carry_out"]) == (
        30, 30, 20, 0, 10)  # fmt: skip
    assert store._act_appropriations(con, 8) is None


def test_one_agency_key_across_the_years_and_the_books():
    codes = {"DEPARTMENT OF CORRECTIONS": "DCA"}
    assert appropriations.name_key("STATE DEPARTMENT OF CORRECTIONS") == "DEPARTMENT OF CORRECTIONS"
    assert appropriations.agency_key("STATE DEPARTMENT OF CORRECTIONS", None, codes) == "DCA"  # an uncoded year
    assert appropriations.agency_key("Department of Corrections", None, codes) == "DCA"  # the book's name
    assert appropriations.agency_key("Department of Corrections, Rehabilitation, and Reentry", None, codes) == "DCA"
    assert appropriations.agency_key("Attorney General - Department of Law", None, codes) == "AGA"  # reviewed alias
    assert appropriations.agency_key("DEPARTMENT OF CORRECTIONS", "DCA", {}) == "DCA"  # the printed code
    assert appropriations.agency_key("Board of Education", None, {"DEPARTMENT OF EDUCATION": "EDA"}) == "name:BOARD OF EDUCATION"


def test_agency_codes_need_three_lines_and_three_in_five():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE appropriations (agency TEXT, agency_code TEXT)")
    rows = [("DEPARTMENT OF CORRECTIONS", "DCA")] * 4 + [("STATE LOTTERY FUND", "ADA")] + [("X", "XA")] * 2
    con.executemany("INSERT INTO appropriations VALUES (?, ?)", rows)
    assert appropriations.agency_codes(con) == {"DEPARTMENT OF CORRECTIONS": "DCA"}


def test_agency_words_are_whole_words_and_amounts_whole_figures():
    from azlex_tools.finance.appropriations import _figure, _has, _prefix

    assert not _has("the island fund", "land") and _has("state land department", "land")
    assert not _has("performance measures: per cent", "asu") and not _has("career offenders", "care")
    assert _has("arizona rangers' pensions", "pension") and _has("department of veterans’ services", "veteran")
    assert _has("arizona exposition and state fair board", "expo")
    assert not _figure("250,000").search("the sum of $1,250,000") and not _figure("250,000").search("250,000,000")
    assert _figure("250,000").search("the sum of $250,000.")
    assert _prefix("stu").search("student financial") and not _prefix("land").search("island")


def test_a_section_headed_for_another_fiscal_year_does_not_link_the_line():
    # Laws 2025, ch. 233 (the FY2026 budget) heads its sections "2025-26"; an FY2025 line with the same amount is the
    # FY2025 budget's, and a supplemental quoting the amended section keeps that section's "2024-25"
    line = LINE | {"agency": "DEPARTMENT OF CHILD SAFETY", "name": "DCS TRAINING RESOURCES", "bfy": 2025,
                   "general": 9000000}  # fmt: skip
    budget = "Sec. 17. DEPARTMENT OF CHILD SAFETY 2025-26 FTE positions 3,000.1 Training resources 9,000,000"
    assert appropriations.Linker(_db([(1, 2025, "17", budget)])).link(line, 2025) == []
    amended = (
        "Sec. 1. Laws 2024, chapter 209, section 25 is amended to read: Sec. 25. DEPARTMENT OF CHILD SAFETY 2024-25 "
        "Training resources 9,000,000"
    )
    (link,) = appropriations.Linker(_db([(1, 2025, "17", budget), (1, 2025, "1", amended)])).link(line, 2025)
    assert link["unit"] == "1"
    assert appropriations.section_years("Sec. 20. ARIZONA COMMUNITY COLLEGES 2025-26 2026-27 $1,000") == {2026, 2027}
    assert appropriations.section_years("Sec. 133. Fund balance transfers; fiscal year 2023-2024 ...") == {2024}
    assert appropriations.section_years("Sec. 4. Subject to applicable laws, the sums ... $2,258,100") == set()


# Laws 2003, ch. 262 (HB2531), s. 52, the FY2004 budget: the OCR reads the table's line names first and its "2003-04"
# columns after them, past the first 250 characters; the AFR's FY2003 State Aid line prints the same 418,500
JUDICIARY_2004 = (
    "Sec. 52. ARIZONA JUDICIARY Supreme court FTE positions Operating lump sum appropriation State aid Rural state aid "
    "to courts County reimbursements Automation Foster care review board Court appointed special advocate Model court "
    "Domestic relations Judicial nominations and performance review Commission on judicial conduct Total appropriation "
    "— supreme court Additions are indicated by UPPER CASE; deletions by strikeout 2003-04 282.0 $ 16,094,500 "
    "$ 16,094,500 125 99 1,878 9.0 9.1 7.0 2003-04 114.9 $ 5,688,800 517,000 $ 6,205,800 64 100 88 80 16 15.0 4.9 "
    "2003-04 233.1 $ 13,476,100 4,949,400 418,500 246,000 14,490,000"
)
STATE_AID = LINE | {"agency": "SUPREME COURT", "name": "State Aid to the Courts Fund", "bfy": None, "general": 418500}
# Laws 2002, ch. 329 (HB2709), s. 18: amends the biennial FY2000-FY2001 budget's section, its columns "1999-00 2000-01"
DES_1999 = (
    "Sec. 18. Laws 1999, first special session, chapter 1, section 29, as amended by Laws 2000, chapter 3, section 8, "
    "Laws 2000, chapter 281, section 1 and Laws 2001, chapter 232, section 9, is amended to read: Sec. 29. DEPARTMENT "
    "OF ECONOMIC SECURITY 1999-00 2000-01 Administration FTE positions 313.0 313.2 ... Aging and community services "
    "Coordinated hunger program 1,286,600 1,286,600 Information and referral 115,400 115,400"
)
HUNGER = LINE | {"agency": "DEPARTMENT OF ECONOMIC SECURITY", "name": "DACS Coordinated Hunger Program", "bfy": None,
                 "general": 1286600}  # fmt: skip


def test_a_sections_year_columns_count_wherever_the_ocr_puts_them():
    assert appropriations.section_years(JUDICIARY_2004.lower()) == {2004}
    assert appropriations.Linker(_db([(1, 2003, "52", JUDICIARY_2004)])).link(STATE_AID, 2003) == []
    assert appropriations.Linker(_db([(1, 2003, "52", JUDICIARY_2004)])).link(STATE_AID, 2004)[0]["unit"] == "52"
    assert appropriations.section_years(DES_1999.lower()) == {2000, 2001}
    assert appropriations.Linker(_db([(1, 2002, "18", DES_1999)])).link(HUNGER, 2002) == []
    # columns win over the prose's years: the budget's "2003-04" section is not for FY2003 for naming it past its heading
    prose = " monies appropriated in fiscal year 2002-2003 are exempt from lapsing"
    assert appropriations.section_years(JUDICIARY_2004.lower() + prose) == {2004}
    # a struck column head is no longer the section's
    assert appropriations.section_years("sec. 5. agency ~~2002-03~~ 2003-04 lump sum 10,000") == {2004}
    # Laws 2011, ch. 24, s. 108: the heading names both years; the OCR read the head of one column of two
    assert appropriations.section_years(
        "sec. 108. fund balance transfers; fiscal years 2010-2011 and 2011-2012 a. notwithstanding ... 2010-11 1. ..."
    ) == {2011, 2012}
    # only prose years (a supplemental): those
    assert appropriations.section_years("sec. 2. the following sums are appropriated in fiscal year 2003-2004") == {2004}


def test_a_section_whose_year_cannot_be_read_never_links_but_still_rivals():
    # Laws 2009, ch. 11, s. 54 (no year read) would have been the only section printing the amount
    line = LINE | {"agency": "SUPREME COURT", "name": "SPECIAL WATER MASTER", "bfy": None, "general": 20000}
    no_year = "Sec. 54. ARIZONA JUDICIARY Supreme court Special water master 20,000"
    assert appropriations.Linker(_db([(1, 2009, "54", no_year)])).link(line, 2010) == []
    # beside a section for the line's year, it is still a rival: the two cannot be told apart, so no link
    other = "Sec. 9. Supreme court 2009-10 ... 20,000"
    assert appropriations.Linker(_db([(1, 2009, "54", no_year), (2, 2009, "9", other)])).link(line, 2010) == []
    # and an amount the OCR ran into a letter ("$—625,H13,900") is no amount
    hearings = LINE | {"agency": "OFFICE OF ADMINISTRATIVE HEARINGS", "name": "Operating Lump Sum", "bfy": None,
                       "general": 13900}  # fmt: skip
    text = "Sec. 2. Office of administrative hearings 2002-03 Fund sources: State general fund $—625,H13,900"
    assert appropriations.Linker(_db([(1, 2002, "2", text)])).link(hearings, 2003) == []


DOT_LINE = LINE | {"agency": "DEPARTMENT OF TRANSPORTATION", "name": "ENGIN AND DESIGN COSTS ASSOC W IMPROV ST RTE 87 COOLIDGE",
                   "bfy": 2023, "general": 700000}  # fmt: skip
# Laws 2022, ch. 313, s. 44 (the FY2023 budget): the amount among the department's figures, "transportation" in a footnote
DHS_2023 = (
    "Sec. 44. DEPARTMENT OF HEALTH SERVICES 2022-23 FTE positions 1,141.5 ... 12,565,100 238,200 700,000 3,641,600 "
    "Public health/family health ... shelter, food, clothing, transportation for health services and support"
)
# Laws 2022, ch. 33, s. 1: amends the 2021 highway section, headed for that fiscal year; its $700,000 is another
# project's, so neither section made the line: the link left is the weaker for the rival's absence
HIGHWAYS_2021 = (
    "Section 1. Laws 2021, chapter 406, section 33 is amended to read: Sec. 33. Appropriations; department of "
    "transportation; highway construction; fiscal year 2020-2021; exemption; lapsing A. The following amounts are "
    "appropriated ... to the department of transportation ... 11. Study and design concept report for the repair of "
    "State Route 88 $ 700,000"
)


def test_a_link_left_only_because_the_guard_set_a_rival_aside_is_medium():
    # the guard sets the 2020-21 section aside; the health services section is left, by the rival's absence alone
    (link,) = appropriations.Linker(_db([(1, 2022, "44", DHS_2023), (2, 2022, "1", HIGHWAYS_2021)])).link(DOT_LINE, 2023)
    assert (link["act_id"], link["unit"], link["confidence"]) == (1, "44", "medium")
    assert "1 section(s) headed for another fiscal year set aside" in link["basis"]
    # a section headed with the line's own agency and fiscal year stays high beside a set-aside rival
    dot_2023 = "Sec. 50. DEPARTMENT OF TRANSPORTATION 2022-23 Highway maintenance ... 700,000"
    (link,) = appropriations.Linker(_db([(1, 2022, "50", dot_2023), (2, 2022, "1", HIGHWAYS_2021)])).link(DOT_LINE, 2023)
    assert (link["unit"], link["confidence"]) == ("50", "high")
    # and with no rival set aside, nothing changes
    (link,) = appropriations.Linker(_db([(1, 2022, "44", DHS_2023)])).link(DOT_LINE, 2023)
    assert link["confidence"] == "high" and "set aside" not in link["basis"]


# Laws 2015, ch. 8, s. 133: fund balances moved to the general fund, a list of round amounts under agency names
TRANSFERS_2016 = (
    "Sec. 133. Fund balance transfers; fiscal year 2015-2016 Notwithstanding any other law, on or before June 30, "
    "2016, the following amounts from the following sources are transferred to the state general fund ... 5. State "
    "department of corrections: Special services fund - $2,000,000 Inmate store proceeds fund - $2,500,000 ... "
    "6. Department of economic security: Special administration fund - $4,000,000"
)
DES_LINE = LINE | {"agency": "DEPARTMENT OF ECONOMIC SECURITY", "name": "DOMESTIC VIOLENCE PREVENTION", "bfy": 2016,
                   "general": 2500000}  # fmt: skip


def test_a_fund_transfer_section_yields_to_any_other_and_alone_links_nothing():
    # alone, a transfer list's round amounts beside agency names match a line by chance (Laws 2011, ch. 24, s. 108
    # prints 2,000,000 among dozens of fund balances; three DES lines of FY2011-FY2012 had linked to it)
    assert appropriations.Linker(_db([(1, 2015, "133", TRANSFERS_2016)])).link(DES_LINE, 2016) == []
    budget = "Sec. 23. DEPARTMENT OF ECONOMIC SECURITY 2015-16 Domestic violence prevention 2,500,000"  # made up
    (link,) = appropriations.Linker(_db([(1, 2015, "133", TRANSFERS_2016), (1, 2015, "23", budget)])).link(DES_LINE, 2016)
    assert (link["unit"], link["confidence"]) == ("23", "high") and "1 fund-transfer section(s) passed over" in link["basis"]
    # a line that is itself a transfer is made by the transfer section (Laws 2013, ch. 1, s. 127; FY2014)
    s127 = (
        "Sec. 127. Fund balance transfers; fiscal year 2013-2014; automation projects fund; review; report A. "
        "Notwithstanding any other law, on or before June 30, 2014, the following amounts from the following sources "
        "are transferred into the automation projects fund ... Industrial commission: Administrative fund ... 1,000"
    )
    cash = LINE | {"agency": "INDUSTRIAL COMMISSION OF ARIZONA", "name": "CASH TRANS TO AUTOMATION PROJECT FUND", "bfy": 2014,
                   "general": 1000}  # fmt: skip
    (link,) = appropriations.Linker(_db([(1, 2013, "127", s127)])).link(cash, 2014)
    assert link["confidence"] == "high"


def test_which_sections_are_fund_transfers():
    assert appropriations.transfer_section(TRANSFERS_2016.lower())
    assert appropriations.transfer_section("sec. 108. fund balance transfers; fiscal years 2010-2011 and 2011-2012 a. ...")
    # an amended transfer section, its heading quoted after the amending words
    assert appropriations.transfer_section(
        "section 1. laws 2008, chapter 285, section 24, as amended by laws 2009, chapter 1, section 2, is amended to "
        "read: sec. 24. transfer of fund monies to the state general fund; fiscal year 2008-2009 ..."
    )
    # a transfer that is also an appropriation, and a budget section, are not
    assert not appropriations.transfer_section(
        "sec. 6. transfer; appropriation; purpose the sum of $197,400 is transferred from the fingerprint clearance card fund"
    )
    assert not appropriations.transfer_section(DHS_2023.lower())


def test_a_fund_balance_transfer_heading_is_a_transfer_though_it_names_appropriations():
    """Laws 2018, ch. 276 sec. 139 ("appropriations; fund balance transfers; fiscal year 2017-2018; state general fund")
    lists the fund balances moved into the general fund, the Department of Environmental Quality's "underground storage
    tank revolving fund - $10,000,000" among them: the Department of Corrections' FY2018 "INMATE HEALTH CARE
    CONTRACTED SERVICES" line of 10,000,000 had linked to it. Its sweep lines, and the "XFR" lines of Laws 2014, ch. 18
    sec. 138, stay linked."""
    s139 = ("sec. 139. appropriations; fund balance transfers; fiscal year 2017-2018; state general fund notwithstanding any"
            " other law, on or before june 30, 2018, the following amounts from the following funds are transferred to the"
            " state general fund ... state department of corrections: inmate store proceeds fund - $1,000,000 ..."
            " department of environmental quality: hazardous waste management fund - $1,500,000 air quality fund -"
            " $1,500,000 underground storage tank revolving fund - $10,000,000 recycling fund - $2,000,000")  # fmt: skip
    assert appropriations.sweep_section(s139) and not appropriations.transfer_section(s139)
    assert appropriations.sweep_section("sec. 2. appropriations; transfers of fund monies; fiscal year 2019-2020 ...")
    assert not appropriations.sweep_section("sec. 6. transfer; appropriation; purpose the sum of $197,400 is transferred")
    doc = LINE | {"agency": "DEPARTMENT OF CORRECTIONS", "name": "INMATE HEALTH CARE CONTRACTED SERVICES", "bfy": None,
                  "general": 10000000}  # fmt: skip
    assert appropriations.Linker(_db([(1, 2018, "139", s139)])).link(doc, 2018) == []
    sweep = doc | {"name": "SWEEPS", "general": 1000000}
    assert appropriations.Linker(_db([(1, 2018, "139", s139)])).link(sweep, 2018)[0]["unit"] == "139"
    s138 = ("sec. 138. appropriation; fund balance transfers; fiscal year 2014-2015; automation projects fund a. the amount"
            " of $17,100,000 is appropriated from the state general fund in fiscal year 2014-2015 for deposit in the"
            " automation projects fund ... department of administration")  # fmt: skip
    xfr = LINE | {"agency": "DEPARTMENT OF ADMINISTRATION", "name": "HB2703 XFR TO AUTO PROJECTS FUND", "bfy": None,
                  "general": 17100000}  # fmt: skip
    assert appropriations.Linker(_db([(1, 2014, "138", s138)])).link(xfr, 2015)[0]["unit"] == "138"


def test_a_section_that_reduces_an_amount_does_not_appropriate_it():
    """Laws 2015, ch. 8 sec. 117 reduces the Department of Economic Security's general fund appropriation "by
    $4,000,000 ... for the child care subsidy line item" and appropriates $4,000,000 from the federal block grant in its
    place; Laws 2005, ch. 3 sec. 4 reduces Juvenile Corrections' "by $500,000". Neither made the FY2015 general fund
    Child Care Subsidy line of 4,000,000, nor the FY2005 line of 500,000, that had linked to them."""
    s117 = ("sec.117. department of economic security; reductions; supplemental appropriation; fiscal year 2014-2015 ... c. in"
            " addition to any other appropriation reductions made in fiscal year 2014-2015, the appropriation to the"
            " department of economic security is reduced by $4,000,000 from the state general fund in fiscal year 2014-2015"
            " for the child care subsidy line item. d. in addition to any other appropriation made in fiscal year"
            " 2014-2015, the sum of $4,000,000 is appropriated from the federal child care and development fund block"
            " grant in fiscal year 2014-2015 to the department of economic security for the child care subsidy line item.")  # fmt: skip
    assert not appropriations.appropriated(s117, "4,000,000", "CHILD CARE SUBSIDY")
    child_care = LINE | {"agency": "DEPARTMENT OF ECONOMIC SECURITY", "name": "CHILD CARE SUBSIDY", "bfy": None,
                         "general": 4000000}  # fmt: skip
    assert appropriations.Linker(_db([(1, 2015, "117", s117)])).link(child_care, 2015) == []
    s4 = ("sec. 4. department of juvenile corrections; reduction; juvenile population; health facility upgrades a. the"
          " appropriation made to the department of juvenile corrections from the state general fund in fiscal year"
          " 2004-2005 is reduced by $500,000 due to a reduction in the juvenile population.")  # fmt: skip
    assert not appropriations.appropriated(s4, "500,000", "General Fund Transfer 2nd Regular Session Chapter 275")
    assert appropriations.appropriated(s4, "500,000", "LUMP SUM REDUCTION")  # a line that is itself a reduction


def test_a_claims_section_links_only_a_claims_line():
    """Laws 2017, ch. 17 sec. 1 pays named claimants ("amberly's place dcarb1701 fy14 $ 4,400.00") from funds of the
    Department of Corrections and others; the Department of Health Services' FY2017 "SWEEPS" line of 4,400 had linked
    to it."""
    claims = ("section 1. appropriations for relief of named claimants; basis of claims; coordination a. the payment of the"
              " sums appropriated by this section is in full satisfaction of the claims described in this section ... the"
              " department of health services ... in fiscal year 2016-2017 to the state department of corrections for"
              " payment of claims made by the following claimants and in the following amounts: name claim no. dated"
              " amount amberly's place dcarb1701 fy14 $ 4,400.00 electronic security concepts dcarb1702 fy15 946.00")  # fmt: skip
    assert appropriations.claims_section(claims)
    sweeps = LINE | {"agency": "DEPARTMENT OF HEALTH SERVICES", "name": "SWEEPS", "bfy": None, "general": 4400}
    assert appropriations.Linker(_db([(1, 2017, "1", claims)])).link(sweeps, 2017) == []
    paid = sweeps | {"name": "CLAIMS - LAWS 2017, CH. 17"}  # made up: a line for the claims
    assert appropriations.Linker(_db([(1, 2017, "1", claims)])).link(paid, 2017)[0]["unit"] == "1"


def test_a_later_act_that_reprints_a_budget_section_says_so():
    """Laws 2024, ch. 209 sec. 9 amends Laws 2023, ch. 133 sec. 77 (the Department of Public Safety's FY2024 budget)
    and prints it again, the ACTIC line's 1,450,000 among the rest; the line links to it (the year's own acts are
    searched where the year before's do not print the figure), and the basis now says the act reprints the figure."""
    s9 = ("sec. 9. laws 2023, chapter 133, section 77 is amended to read: sec. 77. department of public safety 2023-24 fte"
          " positions 2,105.7 operating lump sum appropriation ... actic 1,450,000 ...")  # fmt: skip
    actic = LINE | {"agency": "DEPARTMENT OF PUBLIC SAFETY", "name": "ACTIC", "bfy": 2024, "general": 1450000}
    (link,) = appropriations.Linker(_db([(1, 2024, "9", s9)])).link(actic, 2024)
    assert link["unit"] == "9"
    assert link["basis"].endswith(
        "; as reprinted by this section, which amends laws 2023, chapter 133, section 77: the original act made the figure"
    )


def test_an_amount_only_in_struck_words_makes_no_link():
    # Laws 2013, 1st S.S., ch. 1, s. 2 strikes the FY2014 deferred payment's $952,627,700 for $930,727,700
    amended = (
        "Sec. 2. Laws 2012, chapter 294, section 130 is amended to read: Sec. 130. Reduction in school district state "
        "aid apportionment in fiscal year 2012-2013; appropriation ... B. In addition to any other appropriations made "
        "in fiscal year 2013-2014, the sum of ~~$952,627,700~~ $930,727,700 is appropriated ... to the department of "
        "education for basic state aid"
    )
    line = LINE | {"agency": "DEPARTMENT OF EDUCATION", "name": "BASIC STATE AID DEFERRED PAYMENT FY13", "bfy": None,
                   "general": 952627700}  # fmt: skip
    assert appropriations.Linker(_db([(1, 2013, "2", amended)])).link(line, 2014) == []
    assert appropriations.Linker(_db([(1, 2013, "2", amended)])).link(line | {"general": 930727700}, 2014)
    # an odd count of strike marks is an OCR slip: nothing is taken out
    assert appropriations.unstruck("a ~~b~~ c ~~d") == "a ~~b~~ c ~~d"
    assert appropriations.unstruck("a ~~b~~ c") == "a   c"


def test_a_floor_or_a_reduction_in_parentheses_is_not_an_appropriation():
    # Laws 2023, ch. 135, s. 10: the State Route 83 project's $1,100,000 (FY2024) is not the $1,100,000 floor of a
    # town's matching monies in the same act's other project
    floor = "the town has a commitment for at least $1,100,000 in matching monies of gifts, grants"
    assert not appropriations.appropriated(floor, "1,100,000", "IMPROVE STATE RTE 83 WITHIN SANTA CRUZ COUNTY")
    # Laws 2001, 2nd S.S., ch. 5, s. 21: a lump sum reduction is not the Advocate for Private Property Rights' line
    des = "Attorney general legal services 5,108,900 Lump sum reduction (98,000) Less federal funds (33,453,600)".lower()
    assert not appropriations.appropriated(des, "98,000", "Operating Lump Sum Appropriation")
    # Laws 2011, ch. 24 (FY2012): an adjustment line is printed in parentheses, and is its own
    risk = "risk management adjustments $ (4,770,100) fund sources: state general fund $ (3,918,100)"
    assert appropriations.appropriated(risk, "3,918,100", "RISK MANAGEMENT ADJUSTMENTS")
    # "up to" often is the line's own sum (Laws 2016, ch. 117: "may use up to $137,700" for GIITEM): kept
    assert appropriations.appropriated("the department of public safety may use up to $137,700 of", "137,700", "GIITEM")
    line = LINE | {"agency": "ADVOCATE FOR PRIVATE PROPERTY RIGHTS", "name": "Operating Lump Sum Appropriation",
                   "bfy": None, "general": 98000}  # fmt: skip
    text = "Sec. 21. DEPARTMENT OF ECONOMIC SECURITY 2001-02 ... private property rights ... " + des
    assert appropriations.Linker(_db([(1, 2001, "21", text)])).link(line, 2002) == []


def _budget_act(aid: int, year: int, section: str, text: str, n: int = 10) -> list[tuple]:
    """A budget act of ``year``: ``n`` agency sections that head the act's budget year legibly, and one more."""
    head = f"{year}-{(year + 1) % 100:02d}"
    return [(aid, year, str(100 + i), f"Sec. {100 + i}. Agency {i} {head} Lump sum appropriation $ 1,{i:03d},100")
            for i in range(n)] + [(aid, year, section, text)]  # fmt: skip


def test_a_budget_sections_column_head_misread_by_one_character_is_the_acts_budget_year():
    """Laws 2020, ch. 58 sec. 90 ("ARIZONA BOARD OF REGENTS 2020-2]"), sec. 51 ("2920-21"); Laws 2023, ch. 133 sec. 94
    ("2()23-24"). Their lines had been left unlinked as sections of no year."""
    regents = LINE | {"agency": "BOARD OF REGENTS", "name": "ARIZONA TEACHER ACADEMY", "bfy": None, "general": 15000000}
    text = ("Sec. 90. ARIZONA BOARD OF REGENTS 2020-2] FTE positions 2589, Operating lump sum appropriation $ 2,403,000"
            " Arizona teachers academy 15,000,000")  # fmt: skip
    (link,) = appropriations.Linker(_db(_budget_act(1, 2020, "90", text))).link(regents, 2021)
    assert (link["unit"], link["confidence"]) == ("90", "high")
    assert appropriations.Linker(_db(_budget_act(1, 2020, "90", text))).link(regents, 2020) == []  # not another year's
    juvenile = LINE | {"agency": "DEPARTMENT OF JUVENILE CORRECTIONS", "bfy": None, "general": 4012400}
    text = "Sec. 51. DEPARTMENT OF JUVENILE CORRECTIONS 2920-21 FTE positions 738.5 ... fund 4,012,400"
    assert appropriations.Linker(_db(_budget_act(1, 2020, "51", text))).link(juvenile, 2021)[0]["unit"] == "51"
    veterans = LINE | {"agency": "DEPARTMENT OF VETERANS' SERVICES", "name": "TRIBAL CONNECTIVITY PROJECT", "bfy": None,
                       "general": 1500000}  # fmt: skip
    text = "Sec. 94. DEPARTMENT OF VETERANS' SERVICES ~~whi~~ 2()23-24 FTE positions 792.3 Tribal connectivity project 1,500,000"
    assert appropriations.Linker(_db(_budget_act(1, 2023, "94", text))).link(veterans, 2024)[0]["unit"] == "94"
    # outside a budget act (fewer than ten sections heading its year) the head stays unread, and the line unlinked
    assert appropriations.Linker(_db(_budget_act(1, 2023, "94", text, n=3))).link(veterans, 2024) == []


def test_a_budget_table_whose_year_column_is_unread_is_the_acts_budget_year():
    """Laws 2020, ch. 58 sec. 29 ("superintendent of public instruction 2020- 195.9 $ 13,296,900 ... 602,511,600") and
    Laws 2024, ch. 209 sec. 37 ("department of economic security fte positions ...  22,736,400") lost their year
    columns to the OCR; their prose names the year before as well as the budget year, and the FY2020 Classroom Site
    Fund line and the FY2024 TANF Cash Benefits line had linked to them. A budget act's table is its budget year's."""
    ade = LINE | {"agency": "DEPARTMENT OF EDUCATION", "name": "CLASSROOM SITE FUND", "bfy": None, "general": 602511600}
    text = ("Sec. 29. SUPERINTENDENT OF PUBLIC INSTRUCTION 2020- 195.9 $ 13,296,900 4,037,459,800 68,600,000 602,511,600 48,765,400"
            " 444,211,400 16,422,500 4,634,400 500,000 4,960,400 1,000,000 ... fund sources: state general fund ... the"
            " department of education shall ... in fiscal year 2019-2020 ... in fiscal year 2020-2021")  # fmt: skip
    assert appropriations.Linker(_db(_budget_act(1, 2020, "29", text))).link(ade, 2020) == []
    assert appropriations.Linker(_db(_budget_act(1, 2020, "29", text))).link(ade, 2021)[0]["unit"] == "29"
    des = LINE | {"agency": "DEPARTMENT OF ECONOMIC SECURITY", "name": "TANF CASH BENEFITS", "bfy": None, "general": 22736400}
    text = ("Sec. 37. DEPARTMENT OF ECONOMIC SECURITY FTE positions Operating lump sum appropriation Administration"
            " Attorney General legal services Aging and adult services ... 4,611.8 $333,957,100 12,755,600 10,731,900"
            " 3,724,000 2,522,600 2,254,600 14,004,000 1,000,000 22,736,400 4,680,300 ... in fiscal year 2023-2024 ... in fiscal year 2024-2025")  # fmt: skip
    assert appropriations.Linker(_db(_budget_act(1, 2024, "37", text))).link(des, 2024) == []
    assert appropriations.Linker(_db(_budget_act(1, 2024, "37", text))).link(des, 2025)[0]["unit"] == "37"
    # outside a budget act the prose's years stand
    assert appropriations.Linker(_db(_budget_act(1, 2024, "37", text, n=3))).link(des, 2024) != []


def test_a_head_that_is_no_misread_budget_year_stays_unread():
    g = appropriations.garbled_budget_year
    assert g("sec. 7. acupuncture board of examiners ro fte positions 1.0", 2019) is None
    assert g("sec. 5. department of education 2018-19 fte", 2020) is None  # another year, legible
    assert g("sec. 2. section 41-1304, arizona revised statutes, is amended", 2004) is None
    assert g("sec. 91. board of technical registration 5013-14 fte positions", 2013) == 2014
    assert g("sec. 24. cosmetology board 2010-1] fte positions", 2010) == 2011


def test_one_printed_figure_is_not_two_lines_of_one_agency():
    """Laws 2008, ch. 285 sec. 6 prints 2,000,000 twice, beside neither DES line that had taken it ("DERS Jobs",
    "DCYF Substance Abuse Treatment (TANF)"); Laws 2004, ch. 275 sec. 26 prints 150,000 once, after "Scorpion
    antivenom", which keeps it from "Loan Repayment Services". Laws 2023, ch. 133 sec. 116 prints "$750,000 to
    distribute to" each of three places: each line keeps its own."""
    des = "sec. 6. department of economic security 2008-09 ... $ 5,224,500 2,000,000 $ 8,935,300 ... workforce investment act grant 2,000,000 special administration fund"
    dhs = "sec. 26. department of health services 2004-05 ... poison control center funding 800,000 scorpion antivenom 150,000 ems operations"
    tre = ("sec. 116. state treasurer ... 6. $750,000 to distribute to the copper canyon fire and medical district. 12. $750,000"
           " to distribute to the town of snowflake for a sewer main. 15. $750,000 to distribute to the police department of"
           " pepper county.")  # fmt: skip
    con = _db([(1, 2008, "6", des), (2, 2004, "26", dhs), (3, 2023, "116", tre)])
    links = [(1, 2009, "DES", "DERS Jobs", "general", 1, "6", 2000000, "amount and agency in the section"),
             (2, 2009, "DES", "DCYF Substance Abuse Treatment (TANF)", "general", 1, "6", 2000000, "amount and agency"),
             (3, 2005, "DHS", "Loan Repayment Services", "general", 2, "26", 150000, "amount and agency"),
             (4, 2005, "DHS", "Scorpion Antivenom", "general", 2, "26", 150000, "amount and agency"),
             (5, 2024, "TRE", "LOCAL GOVERNMENT - COPPER CANYON FIRE AN", "general", 3, "116", 750000, "amount and agency"),
             (6, 2024, "TRE", "LOCAL GOVERNMENT - SNOWFLAKE SEWER MAIN", "general", 3, "116", 750000, "amount and agency"),
             (7, 2024, "TRE", "LOCAL GOVERNMENT - POLICE DEPARTMENT PEP", "general", 3, "116", 750000, "amount and agency")]  # fmt: skip
    assert sorted(appropriations.Linker(con).contested(links)) == [1, 2, 3]


def test_one_printed_figure_is_one_line_across_agencies():
    """Laws 2003, ch. 262 sec. 29 prints 30,000 once, in the Department of Economic Security's table: the DES line
    keeps it, the Department of Health Services' "Attorney General Legal Services" line of 30,000 loses it. Laws
    2023, ch. 133 sec. 113's head names neither agency; its clause appropriates $19,369,400 "to the department of
    revenue". Laws 2021, ch. 406 sec. 20 heads "department of juvenile corrections", not "department of
    corrections". Laws 2017, ch. 306 sec. 2 names neither line's agency first: both go. The double load (Laws 2011,
    ch. 24 sec. 83, 1,518,800 for the Department of Public Safety and the Department of Transportation's "SEF TO DPS
    TRANSFER - DOUBLE LOAD") keeps both lines, the transfer line noted."""
    des = ("sec. 29. department of economic security 2003-04 administration fte positions 277.0 operating lump sum"
           " appropriation $ 32,056,600 ... 413.3 $ 19,909,700 22,610,100 302,200 30,000 118,256,500")  # fmt: skip
    dor = ("sec. 113. automation projects fund; appropriations; quarterly reports; exemption; fiscal year 2023-2024 a. the"
           " sum of $20,647,800 is appropriated from the human resources information system subaccount ... f. the sum of"
           " $19,369,400 is appropriated from the department of revenue subaccount in the automation projects fund"
           " established pursuant to section 41-714, arizona revised statutes, in fiscal year 2023-2024 to the department"
           " of revenue to implement the integrated tax system modernization project.")  # fmt: skip
    djc = ("sec. 20. appropriation; department of juvenile corrections; door replacement; review; reversion a. the sum of"
           " $2,500,000 is appropriated from the state charitable, penal and reformatory institutions land fund")  # fmt: skip
    sweep = "sec. 2. fund transfers; fiscal year 2017-2018 ... capital outlay stabilization fund 4,500,000"
    dps = ("sec. 83. department of public safety 2011-12 fte positions 2,139.8 ... highway user revenue fund 120,736,900"
           " safety enforcement and transportation infrastructure fund 1,518,800 crime laboratory assessment fund 872,500")  # fmt: skip
    con = _db([(1, 2003, "29", des), (2, 2023, "113", dor), (3, 2021, "20", djc), (4, 2017, "2", sweep), (5, 2011, "83", dps)])
    links = [(1, 2004, "DEPARTMENT OF ECONOMIC SECURITY", "DERS Job Search Stipends", "general", 1, "29", 30000, "b"),
             (2, 2004, "DEPARTMENT OF HEALTH SERVICES", "Attorney General Legal Services", "general", 1, "29", 30000, "b"),
             (3, 2024, "DEPARTMENT OF ADMINISTRATION", "INTEGRATED TAX SYSTEM MODERNIZATION", "general", 2, "113", 19369400, "b"),
             (4, 2024, "DEPARTMENT OF REVENUE", "INTEGRATED TAX SYSTEM MODERNIZATION", "general", 2, "113", 19369400, "b"),
             (5, 2022, "DEPARTMENT OF CORRECTIONS", "OPERATING LUMP SUM APPROPRIATION", "general", 3, "20", 2500000, "b"),
             (6, 2022, "DEPARTMENT OF JUVENILE CORRECTIONS", "ADOBE MOUNTAIN SCHOOL FACILITY DOOR REPLACEMENT", "capital", 3,
              "20", 2500000, "b"),
             (7, 2018, "DEPARTMENT OF PUBLIC SAFETY", "SWEEPS", "general", 4, "2", 4500000, "b"),
             (8, 2018, "DEPARTMENT OF TRANSPORTATION", "BUILDING RENEWAL", "capital", 4, "2", 4500000, "b"),
             (9, 2012, "DEPARTMENT OF PUBLIC SAFETY", "OPERATING LUMP SUM APPROPRIATION", "general", 5, "83", 1518800, "b"),
             (10, 2012, "DEPARTMENT OF TRANSPORTATION", "SEF TO DPS TRANSFER - DOUBLE LOAD", "general", 5, "83", 1518800, "b")]  # fmt: skip
    linker = appropriations.Linker(con)
    assert sorted(linker.contested(links)) == [2, 3, 5, 7, 8]
    assert linker.double_loads == [10]


def test_a_double_load_counts_once_in_an_acts_appropriations():
    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if "appropriation" in stmt and "CREATE TABLE" in stmt:
            con.execute(stmt)
    con.execute("INSERT INTO appropriations (id, fiscal_year, statement, agency, name, net, expended) VALUES"
                " (1, 2012, 'OTHER', 'DEPARTMENT OF PUBLIC SAFETY', 'OPERATING LUMP SUM APPROPRIATION', 1518800, 1518800),"
                " (2, 2012, 'OTHER', 'DEPARTMENT OF TRANSPORTATION', 'SEF TO DPS TRANSFER - DOUBLE LOAD', 1518800, 1518800)")  # fmt: skip
    con.execute("INSERT INTO appropriation_acts VALUES (1, 'general', 5, '83', 1518800, 'b', 'high')")
    con.execute("INSERT INTO appropriation_acts VALUES (2, 'general', 5, '83', 1518800, ?, 'high')",
                ("b; " + appropriations.Linker.DOUBLE_LOAD_NOTE,))  # fmt: skip
    money = store._act_appropriations(con, 5)
    assert money is not None
    assert (money["totals"]["appropriated_as_enacted"], money["totals"]["expended"]) == (1518800, 1518800)
    (noted,) = [r for r in money["listed"] if "note" in r]
    assert noted["line_id"] == 2 and "shows twice" in noted["note"]


def test_a_line_with_no_agency_printed_says_so():
    # FY2013 p. 85: the enterprise funds' lines sit under their funds' names only ("STATE LOTTERY FUND"), and the reader
    # leaves their agency blank rather than file the fund, or the agency before it, as theirs
    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE (?:appropriation|acts\b)", stmt):
            con.execute(stmt)
    con.execute("INSERT INTO appropriations (id, fiscal_year, statement, agency, agency_code, agency_key, name, fund, net,"
                " expended, lapsed, carry_out, checked, page) VALUES (1, 2013, 'ENTERPRISE FUNDS', NULL, 'LOA', 'LOA',"
                " 'ADVERTISING', '2122 STATE LOTTERY FUND', 15500000, 14110254, 1389746, 0, 1, 85)")  # fmt: skip
    out = store.get_appropriations(con, fiscal_year=2013)
    assert out["result"][0]["agency"] is None and out["result"][0]["agency_key"] == "LOA"
    (said,) = [c for c in out["caveats"] if c["code"] == "agency_not_printed"]
    assert said["text"].startswith("1 lines have no agency")


def test_a_line_linked_to_an_act_whose_items_the_governor_vetoed_says_so():
    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE (?:appropriation|acts\b|vetoes\b)", stmt):
            con.execute(stmt)
    con.execute("INSERT INTO acts (id, year, session_slug, chapter, bill, path, kind) VALUES"
                " (7, 2005, '47th-legislature-1st-regular-session', '286', 'SB1513', 'p7', 'act'),"
                " (8, 2005, '47th-legislature-1st-regular-session', '300', 'HB2001', 'p8', 'act')")  # fmt: skip
    con.execute("INSERT INTO appropriations (id, fiscal_year, statement, agency, name, net) VALUES"
                " (1, 2006, 'GENERAL FUND', 'DEPARTMENT OF HEALTH SERVICES', 'OPERATING LUMP SUM', 100),"
                " (2, 2006, 'GENERAL FUND', 'DEPARTMENT OF REVENUE', 'OPERATING LUMP SUM', 50)")  # fmt: skip
    con.execute("INSERT INTO appropriation_acts VALUES (1, 'general', 7, '12', 100, 'b', 'high')")
    con.execute("INSERT INTO appropriation_acts VALUES (2, 'general', 8, '3', 50, 'b', 'high')")
    con.execute("INSERT INTO vetoes (session_slug, year, kind, bill, date, line_item) VALUES"
                " ('47th-legislature-1st-regular-session', 2005, 'letter', 'SB1513', 'May 20 2005', 1),"
                " ('47th-legislature-1st-regular-session', 2005, 'letter', 'HB2001', 'May 21 2005', 0)")  # fmt: skip
    (said,) = [c for c in store.get_appropriations(con, fiscal_year=2006)["caveats"] if c.get("item_vetoed")]
    assert said["item_vetoed"] == [{"act_id": 7, "year": 2005, "chapter": "286", "bill": "SB1513", "letter": "May 20 2005"}]
    assert said["text"].startswith("The Governor vetoed items of Laws 2005, ch. 286 (SB1513, letter May 20 2005)")
    assert not [c for c in store.get_appropriations(con, agency="REVENUE")["caveats"] if c.get("item_vetoed")]
