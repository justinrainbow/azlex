"""The typed forms at the front of Arizona Memory's bill files (collection 73), read from real pages' rows: the
Senate's 1996 history report of S.B. 1271 (node 81754, pp. 1-2), the House's of H.B. 2001 and H.B. 2002 with their
labels lost (80318, 80319), the 1983 printout of S.B. 1298 (264472 p. 2), the Senate's 1982 records of H.B. 2309 and
S.B. 1365 (278994, 279469), the House's 1979 cover memos (295347, 296003) and the House's 1990 form head of H.B. 2615
(275169). The scans are No Copyright - United States."""

import io

from azlex_tools.bill_files import forms as F
from azlex_tools.bill_files import pages as P

Y96 = (1996, 1997)

SB1271 = """SENATE HISTORY REPORT
Forty-second Legislature - Second Regular Session
SB1271
SPONSORS: BURNSB P BREWER C GNANT Cc
PATTERSON C SPRINGER Cc
TITLE: councils; boards; committees; repeal
SENATE FIRST READ: 01/25/96
SECOND READ: 01/30/96
COMMITTEES: ASSIGNED COMMITTEES ACTION
01/30/96 PE  02/07/96 (5-0-2-0)  DPA
01/30/96 RULES  02/12/96  PFCA
MAJORITY CAUCUS: 02/13/96 Y
COWACTION: 02/15/96 ACTION: DPA
AMENDMENTS
Professions and Employment amendment adopted
THIRD READ: DATE AYES NAYS NV EXC EMER AMEND RFE RESULT
02/21/96 27 3 0 0 Y
TRANSMIT TO HOUSE: 02/21/96
HOUSE FIRST READ: 02/27/96
COMMITTEES: ASSIGNED COMMITTEES ACTION
“ 02/27/96  GOVOP  03/06/96 (10-0-0-1-0)  DPA
3 02/27/96  RULES  03/11/96 (8-0-0-3-0)  C&P
COWACTION: 03/21/96 ACTION: DPA
THIRD READ: DATE  AYES NAYS NV EXC EMER AMEND REE RESULT
03/28/96 57 2  1 0  Y  PASSED
TRANSMIT TO SENATE: 03/28/96
SENATE CONCURRENCE: DATE AYES NAYS NV EXC
04/10/96 0 0 0 0
SENATE FINAL READ: DATE AYES NAYS NV EXC EMER RFE RESULT
04/10/96 30 0 0 0
TRANSMITTED TO: GOVERNOR 04/10/96
ACTION: SIGNED 04/16/96
CHAPTER: 190""".splitlines()


def _events(got, kind):
    return [e for e in got["events"] if e["event"] == kind]


def test_a_1996_senate_history_report():
    got = F.history_report(SB1271, Y96)
    assert got["bill"] == "SB1271" and got["report_chamber"] == "senate"
    assert [(s["name"], s["role"]) for s in got["sponsors"]] == [
        ("BURNSB", "prime"), ("BREWER", "cosponsor"), ("GNANT", "cosponsor"), ("PATTERSON", "cosponsor"),
        ("SPRINGER", "cosponsor"),
    ]  # fmt: skip
    assert got["title"] == "councils; boards; committees; repeal"
    assert got["action"]["value"] == "signed" and got["action"]["date"] == "1996-04-16"
    assert got["chapter"]["value"] == 190
    reports = _events(got, "committee report")
    assert [(e["chamber"], e["committee"], e["date"], e["action"], e["counts"]) for e in reports] == [
        ("senate", "PE", "1996-02-07", "DPA", [5, 0, 2, 0]),
        ("senate", "RULES", "1996-02-12", "PFCA", None),
        ("house", "GOVOP", "1996-03-06", "DPA", [10, 0, 0, 1, 0]),
        ("house", "RULES", "1996-03-11", "C&P", [8, 0, 0, 3, 0]),
    ]
    third = _events(got, "third reading")
    assert [(e["chamber"], e["date"], e["counts"]) for e in third] == [
        ("senate", "1996-02-21", [27, 3, 0, 0]),
        ("house", "1996-03-28", [57, 2, 1, 0]),
    ]
    assert third[1]["result"] == "passed"
    final = _events(got, "final reading")
    assert [(e["chamber"], e["counts"]) for e in final] == [("senate", [30, 0, 0, 0])]
    sent = _events(got, "transmitted")
    assert [(e["to"], e["date"]) for e in sent] == [("house", "1996-02-21"), ("senate", "1996-03-28"), ("governor", "1996-04-10")]


# the House's 1996 reports: Tesseract lost the labels' column, so the rows are read by their place
HB2001 = """HOUSE HISTORY REPORT
Forty-second Legislature - Second Regular Session
HB2001
SMITH  P ANDERSON  C MORTENSEN
bail; racketeering proceeds
01/08/96
ASSIGNED COMMITTEES ACTION
01/08/96  JUD  01/17/96  HELD
01/08/96  RULES
01/09/96
Held in Committees""".splitlines()


def test_a_report_without_its_labels():
    got = F.history_report(HB2001, Y96)
    assert got["bill"] == "HB2001"
    assert [s["name"] for s in got["sponsors"]] == ["SMITH", "ANDERSON", "MORTENSEN"]
    assert got["sponsors"][0]["role"] == "prime"
    assert got["title"] == "bail; racketeering proceeds"
    assert [(e["event"], e["date"]) for e in got["events"] if e["event"].endswith("reading")] == [
        ("first reading", "1996-01-08"),
        ("second reading", "1996-01-09"),
    ]
    jud = [e for e in got["events"] if e.get("committee") == "JUD" and e["event"] == "committee report"]
    assert jud and jud[0]["action"] == "HELD" and jud[0]["date"] == "1996-01-17"
    assert got["held"] == "Held in Committees"


HB2002_TAIL = """02/05/96 ACTION: DPA
AMENDMENTS
DATE ~~ AYES NAYS NV EXC EMER AMEND RFE RESULT
02/08/96 54 5  4. <0  Y  PASSED
HOUSE FINAL READ: DATE AYES NAYS NV EXC EMER RFE RESULT
03/19/96 55 3 2 0  PASSED
TRANSMITTED TO: GOVERNOR 03/19/96
ACTION: SIGNED 03/25/96
CHAPTER: 36""".splitlines()


def test_an_unlabelled_cow_action_and_tally():
    got = F.history_report(["HB2002", *HB2002_TAIL], Y96)
    cow = _events(got, "committee of the whole")
    assert [(e["date"], e["action"]) for e in cow] == [("1996-02-05", "DPA")]
    third = _events(got, "third reading")
    assert third[0]["date"] == "1996-02-08" and third[0]["counts"][:2] == [54, 5] and third[0]["chamber"] == "house"
    assert not any(e["event"] == "referred" for e in got["events"])  # "ACTION: DPA" is no committee
    assert got["chapter"]["value"] == 36


SB1298_1983 = """SB1g98IRS  **% SENATE HISTORY REPORT #%#
SPONSORS) [KUNASEK LINDEMAN  1
TITLE  ATION; F  URA  OVERA
NOW
NOTATIONS
SENATE FIRST [0208/83]  [_1 WAIVED
ASSIGNED COMMITTEE  ACTION TAKEN BY COMMITTEE  DATE
[02/09/83] [ED  1 [DPA  1 [93/10/83]
[03/17/83] TRANSMITTED TO HOUSE
SENATE FINAL PASSAGE  RECON AYES NAYS NO VTE EXCD  EMERGENCY
[04/19/83] [FP_CONCUR 3  (1 (281 (9 12 1 C0 J (5005531 (_31  1
[04/20/83] TRANSMITTED TO [GOVERNOR  1
[04/25/83] ACTION [SIGNED  1
CHAPTER [252 J [_J  1""".splitlines()


def test_the_1983_printout_s_boxes():
    got = F.history_report(SB1298_1983, (1983, 1984))
    assert [s["name"] for s in got["sponsors"]] == ["KUNASEK", "LINDEMAN"]
    assert got["action"] == {"value": "signed", "date": "1983-04-25", "printed": "[04/25/83] ACTION [SIGNED  1"}
    assert got["chapter"]["value"] == 252
    first = _events(got, "first reading")
    assert first[0]["date"] == "1983-02-08"  # "[0208/83]": a slash lost
    assert [e["committee"] for e in _events(got, "referred")] == ["ED"]


def test_a_misread_tally_is_dropped():
    from azlex_tools.bill_files import facts

    assert facts.tally_check([3, 1, 281, 9], "senate") == (None, "misread")
    assert facts.tally_check([30, 0, 0, 0], "senate") == ([30, 0, 0, 0], "seats")
    assert facts.tally_check([54, 5, 0], "house") == ([54, 5, 0], "short")
    assert facts.tally_check([55, 0, None], "house") == ([55, 0], "short")


HB2309_1982 = """THIRTY -Flr TH LEGISLATURE
« Second Regular Session 1982
Senate Record of House Bill No.__2309_
25 x | [J
relating to. Santa Cruz river; channelizing
2/22 || Passed by House Ayes 51 Noes 1 Not Voting 8
_2/23 |[ Introduction and first reading _
3/3 Second reading; referred to: Date Reported Recommendation
3/10 Approp withdrawn
3/10 Gov 3/18 do pass
3/23 Rules Report proper for consideration
4/1 || Committee of the Whole
4/1 | Reported by Committee do pass
4/6 fe i Reading Ayes 29 Noes 0 Not Voting 1
4/6 by President; returned to House
House concurred in Senate amendments
4/9 Governor's action: Approved XXX Disapproved""".splitlines()


def test_a_1982_senate_record():
    got = F.senate_record(HB2309_1982, (1982, 1983))
    assert got["number"] == 2309
    assert got["title"] == "Santa Cruz river; channelizing"
    assert got["action"]["value"] == "signed" and got["action"]["date"] == "1982-04-09"
    house = [e for e in got["events"] if e["chamber"] == "house"]
    assert house[0]["event"] == "third reading" and house[0]["counts"] == [51, 1, 8]
    gov = [e for e in got["events"] if e["event"] == "committee report" and e["committee"] == "Gov"]
    assert gov[0]["date"] == "1982-03-18" and gov[0]["action"] == "do pass"
    assert any(e["event"] == "referred" and e["committee"] == "Gov" and e["date"] == "1982-03-10" for e in got["events"])
    senate = [e for e in got["events"] if e["event"] == "third reading" and e["chamber"] == "senate"]
    assert senate[0]["counts"] == [29, 0, 1]


def test_a_senate_record_s_sponsors():
    rows = [
        "Second Regular Session 1382",
        "Senate Record of Senate Bill No._1365 by Senators Hill,",
        "Kolbe, Pritzlaff, Runyan, Steiner",
        "relating to",
        "public officers; vacancy",
        "2/9/82",
        "Introduction and first reading",
    ]
    got = F.senate_record(rows, (1982, 1983))
    assert [s["name"] for s in got["sponsors"]] == ["Hill", "Kolbe", "Pritzlaff", "Runyan", "Steiner"]
    assert got["title"] == "public officers; vacancy"


def test_the_1979_cover_memos():
    held = F.cover_memo(
        [". suse Of Representative.", "From Office of Chief Clerk:", "1979", "HOUSE BILL 2051 - HELD IN COMMITTEES"]
    )
    assert held and (held["number"], held["outcome"], held["phrase"]) == (2051, "held", "HELD IN COMMITTEES")
    signed = F.cover_memo(
        ["House of Representatives", "memo__", "1979", "SENATE BILL 1199 - SIGNED BY GOVERNOR", "CHAPTER 168 - LAWS OF 1979",
         "(INCLUDES HB 2354)", "FINAL VERSION - HOUSE ENGROSSED COPY"]
    )  # fmt: skip
    assert signed and signed["outcome"] == "signed" and signed["chapter"]["value"] == 168
    assert signed["includes"] == "HB 2354" and signed["final_version"] == "HOUSE ENGROSSED COPY"
    assert F.cover_outcome("HELD AWAITING THIRD READING IN HOUSE") == "held"
    assert F.cover_outcome("FAILED IN SENATE ON THIRD READING") == "failed"
    assert F.cover_outcome("VETOED BY GOVERNOR") == "vetoed"


def test_a_house_form_s_typed_head():
    rows = [
        "HOUSE BILL ___ 2415",
        "Introduced by” Representatives Kilian, Steffey: Carson, Hartdegen, Norton, Updike, ‘Senators Higuera, Osborn,",
        "intensive probation reimbursement",
        "Senate Action",
        "First Reading — referred to Rules Jud, C M, Acpcap",
    ]
    got = F.house_form(rows)
    assert got and got["number"] == 2415
    assert [(s["name"], s.get("chamber")) for s in got["sponsors"]] == [
        ("Kilian", "house"), ("Steffey", "house"), ("Carson", "house"), ("Hartdegen", "house"), ("Norton", "house"),
        ("Updike", "house"), ("Higuera", "senate"), ("Osborn", "senate"),
    ]  # fmt: skip
    assert got["title"] == "intensive probation reimbursement"
    # the label unread, the names on a row of their own, the form's labels to their right
    got = F.house_form(
        ["HOUSE BILL 2080  ’", "Representatives English, McConnell: Barr,", "Hermon, Herstam, Hull, Lane, Meredith,  | Rules |",
         "Sossaman, Wright", "d form  P", "Engrossing Report"]
    )  # fmt: skip
    assert got and [s["name"] for s in got["sponsors"]][-3:] == ["Meredith", "Sossaman", "Wright"]
    assert got["title"] is None


TSV = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
5\t1\t3\t1\t1\t1\t647\t1566\t142\t28\t94.1\tSPONSOR:
5\t1\t9\t1\t1\t1\t1100\t1568\t200\t28\t92.0\tDOUGHERTY
5\t1\t9\t1\t1\t2\t1420\t1567\t150\t28\t92.0\tALSTON
5\t1\t4\t1\t1\t1\t685\t1724\t104\t27\t95.0\tTITLE:
5\t1\t10\t1\t1\t1\t1100\t1726\t160\t28\t90.0\tINCREASED
"""


def test_rows_from_word_boxes():
    # Tesseract reads the labels' column apart from the values; the word boxes put them back on one row
    assert P.rows(io.StringIO(TSV)) == ["SPONSOR:  DOUGHERTY  ALSTON", "TITLE:  INCREASED"]


def test_full_dates_with_a_slash_lost():
    assert F.full_date("0117/96", Y96)[0] == "1996-01-17"
    assert F.full_date("01/3096", Y96)[0] == "1996-01-30"
    assert F.full_date("[93/10/83]", (1983,))[0] is None
    assert F.full_date("02/21/96", (1983,))[0] is None  # another session's year
