"""Review fixes to the history report reader (``forms``), each from a real page's Tesseract rows: the House's 1996
reports of S.B. 1128 and S.B. 1245 (nodes 81018 p. 2, 81090 p. 2), where a committee's row followed the tally heads,
the Senate's 1984 printout of S.B. 1215 (263328 p. 1) with its Governor's action unreadable, and the House's 1992 report
of H.B. 2001, Seventh Special Session (72768 p. 2). The scans are No Copyright - United States."""

from azlex_tools.bill_files import forms as F

Y96 = F.Years(range(1996, 1998))

# 81018 p. 2: the third reading's own row lost its date ("02206"); the next row is the House's committee
SB1128 = """HOUSE HISTORY REPORT
Forty-second Legislature - Second Regular Session
SB1128
PATTERSON  P
nonprofit corporations; technical correction
01/18/96
01/22/96
0122/96 RULES  02/12/96 (7-2-0-0)  DPPFC
02/1386 Y
02/13/86 Y
02/12/96 1:38 PM
DATE AYES NAYS Nv EXC EMER AMEND RFE RESULT
02206 16 13 1 0
03/25/96 APPROP  03/28/96 (0-14-1-2-0)  FAILED""".splitlines()

# 81090 p. 2: the Senate's third reading passed 22-7 on 2/28 (its date read "022806"); then the House's JUD row
SB1245 = """HOUSE HISTORY REPORT
Forty-second Legislature - Second Regular Session
P NOLAND  Cc
TITLE: drug; gang; prevention resource center
SENATE FIRST READ: 01/25/86
SECOND READ: 01/20/96
COMMITTEES: ASSIGNED COMMITTEES ACTION
01/20/06 JUD  02/1586 (5-3-0-0)  DPA
01/20/06 RULES  02/19/96  PFC
MAJORITY CAUCUS; 02/22/96 Y
MINORITY CAUCUS; 02/2096 Y
COWACTION; 0226/96 ACTION: DPA
AMENDMENTS  |
Judiciary amendment adopted  |
THIRDREAD: DATE AYES NAYS NV EXC EMER AMEND RFE RESULT
022806 22 7 £0  Y
03/06/96 Jub  0372006 (5-6-0-3-0) FAILED
)  25x [7]  axl""".splitlines()


def _floor(got: dict) -> list[dict]:
    return [e for e in got["events"] if e["event"] in ("third reading", "final reading", "concurrence")]


def test_a_committee_row_under_the_tally_heads_is_no_floor_vote():
    sb1128 = F.history_report(SB1128, Y96)
    assert _floor(sb1128) == []  # not "1996-03-25 senate third reading failed 0-14-1-2"
    sb1245 = F.history_report(SB1245, Y96)
    assert _floor(sb1245) == []  # not "1996-03-06 senate third reading failed 5-6-0-3"


def test_a_committee_row_after_a_labelled_tally_head_is_no_floor_vote():
    out: dict = {"events": []}
    assert not F._tally_row("03/25/96 APPROP  03/28/96 (0-14-1-2-0)  FAILED", Y96, out, "third reading", "senate")
    assert not F._tally_row("01/20/96 RULES  02/19/96  PFC", Y96, out, "third reading", "senate")
    assert out["events"] == []
    assert F._tally_row("03/28/96 57 2 1 0 Y PASSED", Y96, out, "third reading", "house")
    assert out["events"][0]["counts"] == [57, 2, 1, 0] and out["events"][0]["result"] == "passed"


# 263328 p. 1, its last rows: the action "CBTONED" is no word (the act, chapter 242, was signed 1984-04-24)
SB1215 = """SENATE HISTORY REPORT %¥x
SE yo/iA,  TO HOUSE
a  1 TRANSMITTED
ND VTE EXCD AUDIT 4 EMERGENLY
FINAL PASSAGE  RECON AYES NAYS  TI I 1  yor  gf bend
HOUSE  }  (1 t9..0 18.3 th.)  Ce
AARNE §) EC
TRANSMITTED TO (GOVERNOR ove]  rn
(04/16/84) ACTION CBTONED..  moms mon mmm mm os msm pom i se ==
14/24/8411  3 (3 mp 1 ____.1
CHAPTER (242""".splitlines()


def test_an_unreadable_action_word_gives_no_action():
    got = F.history_report(SB1215, F.Years(range(1984, 1986)))
    assert "action" not in got  # not vetoed
    assert not any(e["event"] == "governor" for e in got["events"])


def test_action_words_match_whole():
    assert F.action_word("ASSIGNED") is None
    assert F.action_word("FINAL") is None
    assert F.action_word("CBTONED") is None
    assert F.action_word("SHOULD") is None and F.action_word("LINE") is None
    assert F.action_word("SIGNED") == "signed" and F.action_word("Vetoed") == "vetoed"
    assert F.action_word("BGIONED") == "signed" and F.action_word("SIgmep") == "signed"  # 1984's listed misreads
    assert F.action_word("SIGHED") == "signed" and F.action_word("YETOED") == "vetoed"
    assert F.action_word("WITHOUT SIGNATURE") == "law without signature"


def test_a_line_item_veto_is_signed():
    rows = [
        "HOUSE HISTORY RLPORT",
        "HB2001",
        "TRANSMITTED TO: GOVERNOR 03/24/92",
        "ACTION: LINE ITEM VETO - SIGNED 03/28/92",
        "CHAPTER: 3 W/0",
    ]  # 72768 p. 2
    got = F.history_report(rows, F.Years(range(1992, 1994)))
    assert got["action"]["value"] == "signed" and got["action"]["date"] == "1992-03-28"
    assert got["chapter"]["value"] == 3
