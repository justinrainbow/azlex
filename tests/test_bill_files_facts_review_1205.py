"""Two wrong facts in the bill files' session files (review, 2026-12-05).

* A session whose files sit in two years' manifests kept only the last year's: the 34th Legislature's 2nd Special
  Session (convened 11/12/79) has S.B. 1001's Senate file (node 296756) in 1979's manifest and its other 113 files in
  1980's, and S.B. 1001 listed only the House's file.
* "failed" was given wherever a form's last floor vote failed, though later events in the bill's forms show it went on,
  and though the bill became law (1996 SB1195, HB2314, HB2295).
"""

from azlex_tools import index, sessions_data
from azlex_tools.bill_files import facts, pages
from azlex_tools.bill_files import forms as F

SLUG_1996 = "42nd-legislature-2nd-regular-session"
SLUG_SS = "34th-legislature-2nd-special-session"

# --- the 34th Legislature's 2nd Special Session: one session, two manifests -------------------------------------------

# node 296756 p. 1 (1979's manifest), the Tesseract rows
SB1001_SENATE = [
    "J —",
    "I=",
    "THIRTY  J  c",
    "Second Special Session 7/979  )%",
    "Chapter No.",
    "Senate Record of Senate Bill No. 1001 _ by Maj i Fin",
    "(identical to HB 2017)",
    "relating to State and local taxation and expenditure limits",
    "—  —",
    "11/12/79 In Introduction and first reading  -.",
    ")",
    "11/12/79 Second reading; referred to: Fin  Date Reported  Recommendation",
    "NANCE  12/20  AMEND, MAJ DO PASS",
    "!",
    "12/20 || Rules Report Maj, proper for consideration",
    "_  -  —",
    "12/20  Committee of the Whole",
    "N",
    "12/20  Reported by Committee amend, do pass  —-",
    "C  -——————————  -_—",
    "12/20  | ‘Third reading passed amended  Aves 16  Noes 13  Not Voting |  :",
    "—  —  m—  -  a—  a ——  —-  1]",
    "12720  by President; transmitted to House",
    "De Passed by the House  oo  Ayes a4  Noes  9 Not Voting 7",
    "ME  Lo 1  IF SS",
    "Failed to pass the House  Ayes  Noes  Not Voting  {",
    "— |” Senate concurred in House amendments  .",
    "- 179  ||__Senate refused to concur in House amendments—Appointed _ FREE . c.c.: Runyan, n, Camping, ’ Gabaldon,"
    " Getzwiller  '",
    "~",
    "A, Gutierrez, Hardt, Hill, Lindeman, Osborn, Pritzlaff, Rottas, Taylor, Tenney, Usdane",
    "C  1/9  | _House—Appointed FREE  CC. Barr, Cajero, Cooper, C. Dunn, P. Dunn, Goodwin, Hamilton, HulT,",
    "Lane, Morales, Rosenbaum, Skelly, Sossaman, Wettaw",
    "3/25 | Reported by ‘Conference ‘Committee __ Pi CL Lt Ruwended",
    "3/25 | House action on Conference Report adopted  SA",
    "SEE",
    "3/25  Senate action on Conference Report adopted",
    "3/25 Passed by Senate “on final reading  Ayes 26  Noes 2  Not Voting",
    "|_Signed ||  by President; transmitted to House  bh",
    "£42 | Passed by House on final reading  Ayes D3  Noes 4  Not Voting J",
    "3/26 | Transmitted to Governor",
    "Hy  Governor's action:  Approved X ¥ X  Disapproved",
    "Effective date:",
]
# node 282309 p. 1 (1980's manifest)
SB1001_HOUSE = [
    ":",
    "House of Representatives",
    "———",
    "1980",
    "SECOND SPECIAL SESSION",
    "SENATE BILL 1001 - SIGNED BY GOVERNOR",
    "CHAPTER 8 - LAWS OF 1980",
    "——",
    "mp",
]
ROWS = {
    1979: [("296756", "1979 34th Legislature, 2nd Special Session-Senate, Senate Bill 1001", SB1001_SENATE)],
    1980: [("282309", "1979-1980 34th Legislature, 2nd Special Session-House, Senate Bill 1001", SB1001_HOUSE)],
}


def _manifests(tmp_path, monkeypatch, rows):
    man, ocr = tmp_path / "manifests", tmp_path / "ocr"
    man.mkdir()
    for year, items in rows.items():
        lines = ["node_id\ttitle\tstatus"]
        for node, title, page in items:
            lines.append(f"{node}\t{title}\tok")
            (ocr / node).mkdir(parents=True, exist_ok=True)
            (ocr / node / "p0001.txt").write_text("\n".join(page) + "\n", encoding="utf-8")
        (man / f"manifest_node73_{year}.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setenv(pages.MANIFESTS_ENV, str(man))
    monkeypatch.setenv(pages.READER_ENV, str(tmp_path / "reader"))
    return ocr


def _sb1001(out):
    _, bills = facts.load_session(out / "1980" / SLUG_SS / facts.OUT_NAME)
    return next(b for b in bills if b["bill"] == "SB1001")


def test_a_session_keeps_both_manifests_files(tmp_path, monkeypatch):
    ocr = _manifests(tmp_path, monkeypatch, ROWS)
    sessions = sessions_data.load()
    out = tmp_path / "out"
    for year in (1979, 1980):  # the run in the order main makes it: 1980's is the last word
        facts.build_year(year, out, ocr, sessions, workers=1, log=lambda *a: None)
        sb = _sb1001(out)
        assert [f["node_id"] for f in sb["files"]] == ["296756", "282309"]
        assert sb["sponsors"] and sb["events"]  # the Senate record's, lost before
        assert sb["facts"]["outcome"]["value"] == "signed" and sb["facts"]["chapter"]["value"] == "8"


def test_a_file_both_manifests_list_is_read_once(tmp_path, monkeypatch):
    # the 31st Legislature's 1st Special Session: all its 113 files in 1973's manifest and 1974's
    both = ROWS[1979] + ROWS[1980]
    ocr = _manifests(tmp_path, monkeypatch, {1979: both, 1980: both})
    out = tmp_path / "out"
    stats = facts.build_year(1980, out, ocr, sessions_data.load(), workers=1, log=lambda *a: None)
    assert stats["sessions"][SLUG_SS]["files"] == 2
    assert [f["node_id"] for f in _sb1001(out)["files"]] == ["296756", "282309"]


# --- 1996: "failed" where the bill went on, or became law -------------------------------------------------------------

# SB1195: the Senate's third reading failed 14-15 on 2/28, was reconsidered and passed 19-11 on 3/05, and the House's
# committees had it from 3/07; chapter 160. Senate file 81678 p. 1 and House file 81059 p. 2
SB1195_SENATE = [
    "SENATE HISTORY REPORT",
    "Forty-second Legislature - Second Regular Session",
    "SB1195",
    "SPONSORS: SPITZER  P",
    "dilapidated building abatement",
    "01/24/96",
    "01/25/96",
    "ASSIGNED COMMITTEES ACTION",
    "01/25/96  Gov  02/15/96 (8-0-0-0)",
    "01/25/96  RULES  02/19/96",
    "02/22/96 Y",
    "02/20/96 Y",
    "02/23/96 ACTION: DPA",
    "AMENDMENTS",
    "Government amendment adopted",
    "Rules amendment adopted",
    "DATE AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "02/28/96 14  15  1:0  Y  FAILED",
    '03/05/96 19  1"  0 0  Y',
    "02/28/96 0  0  0",
    "MOTION",
    "Senator Huppenthal moved to reconsider SB 1195, motion carried by",
    "standing division (15 Ayes, 11 Noes)",
    "03/05/96",
    "03/07/96",
    "ASSIGNED COMMITTEES ACTION",
    "03/07/96  GOVOP  03/20/96 (10-0-0-1-0)  DPA",
    "03/07/96  RNAA  03/15/96  WI/D",
    "03/07/96  RULES  03/25/96 (11-0-0-0-0)  C&P",
    "03/11/96",
    "03/25/96 Y",
    "03/25/96 Y",
]
SB1195_HOUSE = [
    "HOUSE HISTORY REPORT",
    "Forty-second Legislature - Second Regular Session",
    "SB1195",
    "DPA",
    "PFCA",
    "COWACTION: 022386 ACTION: DPA",
    "AMENDMENTS",
    "Government amendment adopted",
    "Rules amendment adopted",
    "THIRDREAD: DATE AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "02/2806 14 15 10550  ¥  FAILED",
    '03/0506 19 1" [I }  Y',
    "02/2806 0 0 0 0",
    "MOTION",
    "Senator Huppenthal moved to reconsider SB 1195, motion carried by",
    "standing division (15 Ayes, 11 Noes)",
    "TRANSMIT TO HOUSE: 03/05/96",
    "HOUSE FIRST READ; 03/07/96",
    "COMMITTEES: ASSIGNED COMMITTEES ACTION",
    "03/07/96 GOVOP  03/20/06 (10-0-0-1-0) DPA",
    "03/07/96 RNAA  03/15/96  }'/v]",
    "03/07/96 RULES  03/25/06 (11-0-0-0-0) [e312]",
    "SECONDREAD: 03/1196  K",
    ")  a5 x IM  20x IN",
]
# HB2314: the House's third reading 30-23 on 2/23 read as failed; reconsidered and passed 32-26 on 2/28 (the journal),
# then the Senate's committees; no act. Senate file 81358 p. 1 and House file 80631 p. 2
HB2314_SENATE = [
    "SENATE HISTORY REPORT",
    "Forty-second Legislature - Second Regular Session",
    "HB2314",
    "SPONSORS: KNAPEREK  P ARMSTEAD  C HERSHBERGER",
    "TITLE CPS; court appointed attorneys",
    "(NOW: transaction privilege tax; infill property development)",
    "01/15/96",
    "ASSIGNED COMMITTEES ACTION",
    "01/15/96  HS  02/08/96 (6-1-5-1-0)",
    "01/15/96  RULES  02/15/96 (6-0-0-5-0)",
    "01/16/96",
    "02/15/96 Y",
    "02/15/96 Y",
    "02/19/96 ACTION: RET ON CAL",
    "AMENDMENTS",
    "02/21/96 ACTION: DPA",
    "AMENDMENTS",
    "DATE AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "02/23/96 30 23 7250  Y  FAILED",
    "02/28/96 32 26 20  Y  PASSED",
    "02/29/96",
    "02/29/96",
    "03/05/96",
    "ASSIGNED COMMITTEES ACTION",
    "03/05/96  Jub  03/21/96",
    "03/14/96  FIN  03/21/96 (5-4-0-0)",
    "03/05/96  RULES  03/25/96",
    "04/01/96 Y",
    "04/01/96 Y",
    "04/18/96 ACTION: DPA",
    "AMENDMENTS",
]
HB2314_HOUSE = [
    "HOUSE HISTORY REPORT",
    "Forty-second Legisiature - Second Regular Session",
    "HB2314",
    "SPONSORS: KNAPEREK  P ARMSTEAD",
    "JIE: CPS; cout appointed sliomeys",
    "(NOW: transaction privilege tax; infill property development)",
    "011588 HS  020888 (8-15-10)",
    "011588 RULES  02/1588 (8-0-0-5-0)",
    "AMENDMENTS",
    "022186 ACTION: DPA",
    "AMENDMENTS",
    "THRDREAD: DATE AYES NAYS NV EXC",
    "0228 0 2 7 0",
    "022m 2 28 2 0",
    "022% 0 0 0 0",
    "MOTION",
    "N  Preble motion to reconsider Third reading on Wednesday 2/28 passed by",
    "Ww",
    "TRANSMIT TO SENATE: 0272088",
    "SENATE FIRST READ: 0272086",
    "SECOND READ: 030556",
    "(",
    "COMMTTEES, ASSONED COMMITTEES",
    "030886 JUD  03/1498",
    ")  04me PN  032198",
    "030808 RULES  03/2598",
]
# HB2295: the House's final reading failed 28-30 on 4/12, was reconsidered and passed 31-26 on 4/15, signed 4/20:
# chapter 235. Senate file 81350 pp. 1-2 (the forms read the failed vote and not what follows)
HB2295_SENATE = [
    "SENATE HISTORY REPORT",
    "Forty-second Legislature - Second Regular Session",
    "HB2295",
    "SPONSORS: GROSCOST  P MCGRATH  P BUNDGAARD  Cc",
    "SCHOTTEL  Cc",
    "TITLE: constitutional defense council; members",
    "HOUSE FIRST READ: 01/15/96",
    "COMMITTEES: ASSIGNED COMMITTEES ACTION",
    "01/15/96  SRM  02/06/96 (5-3-0-3-0)  DP",
    "01/15/96  RULES  02/08/96 (6-4-0-1-0)  C&P",
    "SECOND READ: 01/16/96",
    "MAJORITY CAUCUS: 02/08/96 Y",
    "MINORITY CAUCUS: 02/08/96 Y",
    "CONSENT CALENDAR: 02/08/96 2:00 PM Object",
    "COWACTION: 02/12/96 ACTION: RET ON CAL",
    "AMENDMENTS",
    "02/14/96 ACTION: DP",
    "AMENDMENTS",
    "Hamilton fir am to bill failed",
    "MOTION TO AMEND",
    "Cheuvront to include Hamilton fir am to bill failed",
    "AYES =22 NAYS =37 NOTVOTING=1 EXCUSED=0",
    '"N\\  THIRD READ: DATE  AYES NAYS NV EXC EMER AMEND RFE RESULT',
    "022006 28 31  1 0  FAILED",
    "02/21/96 32 27  1 0  PASSED",
    "e",
    "02/21/96 0  0  0  0",
    "MOTION",
    "Groscost motion to reconsider bill on Third Reading immediately",
    "passed by voice vote.",
    "J",
    "SENATE FIRST READ: 02/22/96",
    "SECOND READ: 02/28/96",
    # p. 2
    "COMMITTEES: ASSIGNED COMMITTEES ACTION",
    "02/28/96  GOVREF  03/12/96 (4-3-0-0)  DP",
    "02/28/96  RULES  03/18/96  PFCA",
    "03/19/96 Y",
    "03/19/96 Y",
    "03/21/96 ACTION: DPA",
    "AMENDMENTS",
    "Rules amendment adopted",
    "Goudinoff floor amendment withdrawn",
    "(Bill failed on standing division-- Passed on roll call 16-14-0)",
    "DATE AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "03/27/96 16  14  0 0  Y",
    "03/27/96",
    "04/03/96 Y",
    "03/29/96 Y",
    "Concurrence recommended",
    "DATE AYES NAYS NV EXC  bl",
    "04/12/96 0  0  0  0",
    "DATE  AYES NAYS NV EXC EMER RFE RESULT",
    "04/12/96 28  30 2.0  FAILED",
    "04/15/96 31  26  3 0  PASSED",
    "04/12/96 0  0  0  0",
    "MOTION",
    "Groscost motion to reconsider bill on Final Passage on Monday, April",
    "15, 1996 passed by s/v 36-20.",
    "GOVERNOR 04/16/96",
    "SIGNED 04/20/96",
    "235",
]


# HB2131 (1995): the Senate's third reading failed 12-18 on 4/05, the reconsideration failed, and the row after it is the
# form's blank concurrence line ("04/06/95 0 0 0 0"): failed. Senate file 79644 pp. 1-2
HB2131_SENATE = [
    "SENATE HISTORY REPORT",
    "Forty-second Legislature - First Regular Session",
    "HB2131",
    "SPONSORS: CONNER  P MCGIBBON  P HERSHBERGER  P",
    "CUNNINGHAM  P ARMSTEAD  P DAY  P",
    "DANIELS  C KING  C BUSTER  C",
    "TITLE: technology development; appropriation",
    "H  T READ: 01/11/95",
    "COMMITTEES: ASSIGNED  MMITTE  ACTION",
    "01/11/95  EDITT  02/01/95 (11-1-0-1-0)  DPA",
    "01/11/95  COM  02/14/95 (10-0-0-1-0)  DP",
    "01/11/95  APPROP  02/24/95 (16-0-0-1-0)  DP",
    "01/11/95  RULES  02/28/95 (11-0-0-0-0)  AMEND C&P",
    "E  EAD: 01/12/95",
    "MA.  A  . 03/01/95 Y",
    "MINORITY CA  . 02/28/95 Y",
    "COWACTION: 03/03/95 ACTION: DPA",
    "AMENDM",
    "EDITT passed",
    "Rules passed",
    "Anderson fir am to bill failed",
    "Wong fir am to bill failed",
    "Grace flr am #1 to bill failed s/v 13-33",
    "Weiers fir am to bill failed s/v 19-33",
    "See Motion",
    "MOT Ti",
    "Updike to incl Weiers fir am to bill failed",
    "AYES =18 NAYS =36 NOT VOTING=6 EXCUSED =0",
    "THIR  . DATE  AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "03/06/95 43  13  4 0  Y",
    "TRANSMIT TO SENATE: 03/07/95",
    "SENATE FIRST READ: 03/07/95",
    "SECOND READ: 03/09/95",
    "COMMITTEES: ASSIGNED COMMITTEES ACTION",
    "03/09/95  CED  03/23/95 (5-3-0-0)  DPA",
    # p. 2
    "03/09/95  APPROP  03/29/95 (10-3-2-0)",
    "03/09/95  RULES  04/03/95",
    "MAJORITY CAUCUS: 04/03/95",
    "MI RITY  04/03/95",
    "COW ACTION: 04/04/95 ACTION: DPA",
    "AMENDMENTS",
    "commerce and economic development amendment adopted",
    "appropriations amendment adopted",
    "rules amendment adopted",
    "springer floor amendment adopted",
    "DATE  AYES NAYS NV EXC EMER AMEND RFE RESULT",
    "04/05/95 12  18 0 0  Y  FAILED",
    "DATE  AYES NAYS NV EXC",
    "04/06/95 0  0  0  0",
    "MOTION",
    "Senator Kaites moved that the senate reconsider HB 2131. Motion",
    "failed by",
    "standing division. (11-12)",
]


def _file(node, collection, bill, rows):
    form = F.history_report(rows, (1996, 1997))
    form["pages"] = [1]
    return {"node_id": node, "collection": collection, "bill": bill, "pages": 3, "forms": [form]}


def _settle(bill, files):
    session = sessions_data.load()[SLUG_1996]
    return facts.settle_bill(SLUG_1996, 1996, bill, files, session, None)


def test_a_failed_vote_the_bill_went_on_from():
    # the Senate's form, alone, reads its last floor vote failed: the House's committees after it say the bill went on
    senate = _file("81678", "senate", "SB1195", SB1195_SENATE)
    assert facts._form_outcome(senate["forms"][0]) is None
    b = _settle("SB1195", [senate, _file("81059", "house", "SB1195", SB1195_HOUSE)])
    assert b["outcome"]["value"] != "failed"


def test_a_failed_vote_another_chamber_took_up():
    # HB2314: the House's 2/23 vote read as failed; the Senate referred it 3/05 and reported it 3/21-3/25
    b = _settle("HB2314", [_file("81358", "senate", "HB2314", HB2314_SENATE), _file("80631", "house", "HB2314", HB2314_HOUSE)])
    assert b["outcome"]["value"] != "failed"


def test_a_later_event_in_another_form_clears_failed():
    # the Senate's report of SB1195 cut after its failed vote: the House's report, another file, shows the bill
    # transmitted to the House 3/05 and the House's committees from 3/07
    senate = _file("81678", "senate", "SB1195", SB1195_SENATE[:18])
    assert facts._form_outcome(senate["forms"][0]) == "failed"
    assert _settle("SB1195", [senate])["outcome"]["value"] == "failed"
    b = _settle("SB1195", [senate, _file("81059", "house", "SB1195", SB1195_HOUSE)])
    assert b["outcome"]["value"] != "failed"
    assert any("reads failed; a later event" in n for n in b["notes"])


def test_a_bill_with_an_act_never_failed():
    # HB2295, chapter 235: the forms read the final reading failed 4/12 and nothing after it. bill-files.md keeps the
    # forms' own reading; the index sets it aside for the act
    b = _settle("HB2295", [_file("81350", "senate", "HB2295", HB2295_SENATE)])
    assert b["outcome"]["value"] == "failed"
    b = {"bill": "HB2295", "facts": {"outcome": b["outcome"]}, "notes": []}  # as the index loads it
    assert index._bill_file_failed_set_aside(b, (1, "235", None, "act"), 1996)
    assert b["facts"]["outcome"] is None
    assert b["notes"][-1] == "the file's reading 'failed' is set aside: the bill has an act (Laws 1996, ch. 235)"
    code, _ = index._bill_file_act_check(b, (1, "235", None, "act"), None, False)
    assert code == "not read"
    # no act, or an act without a chapter: the reading stands
    b = {"bill": "HB2314", "facts": {"outcome": {"value": "failed"}}, "notes": []}
    assert not index._bill_file_failed_set_aside(b, None, 1996)
    assert not index._bill_file_failed_set_aside(b, (1, None, None, "act"), 1996)
    assert b["facts"]["outcome"]["value"] == "failed"


def test_a_blank_row_after_a_failed_vote_is_no_event():
    form = F.history_report(HB2131_SENATE, (1995, 1996))
    form["pages"] = [1, 2]
    b = facts.settle_bill(
        "42nd-legislature-1st-regular-session",
        1995,
        "HB2131",
        [{"node_id": "79644", "collection": "senate", "bill": "HB2131", "pages": 3, "forms": [form]}],
        sessions_data.load()["42nd-legislature-1st-regular-session"],
        None,
    )
    assert b["outcome"]["value"] == "failed"


def test_an_action_tesseract_cannot_read_stands_where_both_vision_readers_agree():
    # 1984 HB2182: Tesseract's "ACTION" word is unreadable; GLM-OCR and DeepSeek-OCR-2 both read SIGNED 04/16/84
    form = F.history_report(["HOUSE BILL 2182", "(04/16/84) ACTION CBTONED.."], (1984, 1985))
    assert facts._form_outcome(form) is None
    form["pages"] = [2]
    signed = {"value": "signed", "date": "1984-04-16", "printed": "ACTION SIGNED 04/16/84"}
    file = {"node_id": "72768", "collection": "house", "bill": "HB2182", "pages": 3, "forms": [form]}
    slug = "36th-legislature-2nd-regular-session"
    session = sessions_data.load()[slug]
    form["vision"] = {
        "glm": {"form": "history report", "action": signed},
        "deepseek": {"form": "history report", "action": signed},
    }
    b = facts.settle_bill(slug, 1984, "HB2182", [file], session, None)
    assert (b["outcome"]["value"], b["outcome"]["confidence"]) == ("signed", "high")
    assert "(glm+deepseek)" in b["outcome"]["source"]
    assert b["signed"]["value"] == "1984-04-16"
    # the readers disagree: no action
    form["vision"]["deepseek"] = {"form": "history report", "action": {"value": "vetoed", "date": "1984-04-16"}}
    assert facts.settle_bill(slug, 1984, "HB2182", [file], session, None)["outcome"]["value"] != "signed"
