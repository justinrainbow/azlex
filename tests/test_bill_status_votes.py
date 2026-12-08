from azlex_tools.bill_status import bill_status_votes as b

ROLL = """BILL STATUS VOTES FOR HB2409 - Third Reading
Y = Yes
N = No
Member Name Vote Member Name Vote Member Name Vote
Carolyn S. Allen Y
Carmine Cardamone N
Sylvia Laughter NV
Click here to return to the A.L.I.S. Home Page.
"""
OVERVIEW = """BILL STATUS OVERVIEW
HB2409
THIRD READ:
DATE
AYES
NAYS
NV
EXC
EMER
AMEND
RFE
2/3 VOTE
RESULT
Vote Detail
03/09/99
1
1
1
0
TRANSMIT TO SENATE:
03/10/99
SENATE FIRST READ:
03/10/99
THIRD READ:
DATE
AYES
NAYS
NV
EXC
04/01/99
20
8
2
0
HOUSE FINAL READ:
DATE
AYES
NAYS
NV
EXC
04/20/99
50
6
4
0
"""


def test_a_roll_call_page_s_members_and_votes():
    assert b.roll_call(ROLL) == [("Carolyn S. Allen", "yes"), ("Carmine Cardamone", "no"), ("Sylvia Laughter", "not voting")]


def test_an_overview_s_rows_by_chamber_and_reading():
    rows = b.overview_rows(OVERVIEW, "hb2409")
    assert rows[("house", "third")] == [
        {"date": "1999-03-09", "ayes": 1, "nays": 1, "nv": 1, "exc": 0, "emergency": False, "result": None}
    ]
    assert rows[("senate", "third")][0]["date"] == "1999-04-01"
    assert rows[("house", "final")][0]["ayes"] == 50


def test_a_session_folder_s_roll_calls_dated_where_the_counts_agree(tmp_path):
    bills = tmp_path / "44leg_1R" / "bills"
    bills.mkdir(parents=True)
    (bills / "hb2409.hthird.1.htm").write_text("<pre>" + ROLL + "</pre>")
    (bills / "hb2409o.htm").write_text("<pre>" + OVERVIEW + "</pre>")
    v, *rest = b.read_session(tmp_path / "44leg_1R")
    assert (v["chamber"], v["measure"], v["motion"], v["date"], v["checks"]) == (
        "house",
        "HB2409",
        "third reading",
        "1999-03-09",
        [],
    )
    assert v["outcome"] == "failed"  # one aye of the 31 a majority needs
    # the overview's other rows, with no roll call page saved, give their counts alone
    assert [(r["chamber"], r["motion"], r["date"], r["outcome"]) for r in rest] == [
        ("senate", "third reading", "1999-04-01", "passed"),
        ("house", "final reading", "1999-04-20", "passed"),
    ]
    assert {t["kind"]: t["count"] for t in rest[0]["tallies"]} == {"yes": 20, "no": 8, "not voting": 2}


MOTIONS = """SB1162
COW ACTION 1:
DATE
ACTION
AYES
NAYS
NV
EXC
Vote Detail
04/02/98
DPA
41
7
12
0
AMENDMENTS
MOTION TO AMEND 1:
DATE
AYES
NAYS
NV
EXC
Vote Detail
04/02/98
26
22
12
0
COW MOTION
Jarrett to excl Weason #2 flr amendment to bill passed by RCV
COW ACTION 2:
DATE
ACTION
AYES
NAYS
NV
EXC
02/11/98
DPA
0
0
0
0
"""


def test_an_overview_s_cow_actions_and_motions_to_amend():
    # 1998 SB1162 (House part): a voice vote's 0 0 0 0 is no roll call (the validator, 2026-11-15)
    rows = b.overview_votes(MOTIONS, "hb1162")
    assert [(r["kind"], r["ayes"], r["nays"], r["about"]) for r in rows] == [
        ("cow", 41, 7, None),
        ("motion", 26, 22, "Jarrett to excl Weason #2 flr amendment to bill passed by RCV"),
    ]


MISC = """SB1480
THIRD READ:
DATE
AYES
NAYS
NV
EXC
EMER
AMEND
RFE
RESULT
Vote Detail
04/17/01
22
32
6
0
FAILED
Vote Detail
03/29/01
15
13
2
0
MISCELLANEOUS MOTION
Senator Lopez moved that the Senate request the return of SB 1480 from the House of Representatives for the purpose of reconsideration. Motion carried
Bills |
"""


def test_a_miscellaneous_motion_under_a_reading_is_a_motion_of_its_own():
    # 2001 SB1480's House part: the 15-13-2 row is the Senate's motion, not a House third reading (the validator)
    rows = b.overview_votes(MISC, "hb1480")
    assert [(r["kind"], r["chamber"], r["ayes"], r["nays"]) for r in rows] == [
        ("third", "house", 22, 32),
        ("misc", "senate", 15, 13),
    ]
    assert rows[1]["about"].startswith("Senator Lopez moved")


def test_a_misc_roll_call_is_the_floor_s_not_a_committee_s():
    from azlex_tools.bill_status import bill_status_committee_votes as cv
    from azlex_tools.bill_status import bill_status_votes as bv

    assert bv._ROLL.match("sb1390.hmisc.1.htm") and "misc" in cv._FLOOR  # 2001 SB1390: 21-30 in the House


def test_an_overview_row_keeps_its_action():
    from azlex_tools.bill_status import bill_status_votes as bv

    text = "HOUSE FIRST READ:\n04/08/02\nRET ON CAL\n26\n24\n04/10/02\nTHIRD READ\n50\n6\n"
    rows = bv.any_rows(text, "hcr2002")
    assert rows[0] == {"chamber": "house", "date": "2002-04-08", "ayes": 26, "nays": 24, "action": "RET ON CAL"}


def test_a_page_of_both_chambers_votes_is_not_one_chamber_s(tmp_path):
    from azlex_tools.bill_status import bill_status_votes as bv

    bills = tmp_path / "43leg_1R" / "bills"
    bills.mkdir(parents=True)
    names = "".join(f"Member{i} {'Y' if i % 2 else 'N'}\n" for i in range(90))  # 90 names for the House's 60 seats
    (bills / "hb2207.hfinal.1.htm").write_text(
        f"<html><body><pre>BILL STATUS VOTES FOR HB2207 - Final Reading\n{names}</pre></body></html>"
    )
    assert [v for v in bv.read_session(tmp_path / "43leg_1R", {}) if v["motion"] == "final reading"] == []


def test_more_names_than_seats_is_said():
    from azlex_tools.journals import journal_votes

    v = {"chamber": "senate", "tallies": [{"kind": "yes", "count": 26, "names": [f"S{i}" for i in range(26)]},
                                          {"kind": "no", "count": 5, "names": [f"N{i}" for i in range(5)]}]}  # fmt: skip
    assert "31 names for 30 seats" in journal_votes.check(v)


def test_transmit_to_house_starts_the_house_part_of_an_overview_with_no_house_heading():
    from azlex_tools.bill_status import bill_status_votes as b

    # 1998 4th special SB1007: the House's third reading follows "TRANSMIT TO HOUSE", no "HOUSE FIRST READ" before it
    toks = ["SENATE FIRST READ:", "05/07/98", "THIRD READ:", "DATE", "AYES", "NAYS", "NV", "EXC", "05/08/98", "24", "3", "3",
            "0", "Y", "TRANSMIT TO HOUSE:", "05/08/98", "THIRD READ:", "DATE", "AYES", "NAYS", "NV", "EXC", "05/08/98", "47",
            "7", "6", "0", "TRANSMIT TO SENATE:", "05/08/98"]  # fmt: skip
    text = "\n".join(toks)
    assert [(v["chamber"], v["ayes"]) for v in b.overview_votes(text, "sb1007")] == [("senate", 24), ("house", 47)]
    assert set(b.overview_rows(text, "sb1007")) == {("senate", "third"), ("house", "third")}


def test_the_overviews_emer_column_marks_the_reading():
    from azlex_tools.bill_status import bill_status_votes as b

    text = "\n".join(
        ["HOUSE FIRST READ:", "THIRD READ:", "DATE", "AYES", "NAYS", "NV", "EXC", "EMER", "RESULT", "03/26/02", "58", "0", "2", "0",
         "PASSED", "TRANSMIT TO SENATE:", "SENATE FIRST READ:", "THIRD READ:", "DATE", "AYES", "NAYS", "NV", "EXC", "EMER",
         "RESULT", "04/17/02", "29", "0", "1", "0", "E", "PASSED"]
    )  # fmt: skip
    rows = b.overview_rows(text, "HB2335")
    assert [(k, [r["emergency"] for r in v]) for k, v in sorted(rows.items())] == [
        (("house", "third"), [False]),
        (("senate", "third"), [True]),
    ]


# 2001 SB1390's overview after the House's final reading (the bill-text crawl's sb1390o.htm, as html_text reads it):
# the Senate's motion to override, 15-13, follows "TRANSMIT TO SENATE:"; the House's, 21-30, is a row of its own
SB1390_TAIL = """HOUSE FINAL READ:
DATE
AYES
NAYS
NV
EXC
EMER
RFE
RESULT
Vote Detail
05/03/01
47
5
8
0
TRANSMIT TO SENATE:
05/03/01
Vote Detail
05/10/01
15
13
2
0
MISCELLANEOUS MOTION
Senator Hartley's motion to override veto of Senate Bill 1390.
Vote Detail
05/10/01
21
30
9
0
MISCELLANEOUS MOTION
Foster to override gov. veto on SB1390
TRANSMITTED TO:
GOVERNOR 05/03/01
ACTION:
VETOED 05/08/01
"""


def test_a_motion_to_override_a_veto_needs_two_thirds(tmp_path):
    # the Senate's 15-13 had been filed a miscellaneous motion, passed on more ayes than nays; 20 of 30 were needed
    assert [(r["chamber"], r["ayes"], r["nays"]) for r in b.misc_motions(SB1390_TAIL)] == [("senate", 15, 13), ("house", 21, 30)]
    assert b.override("Senator Hartley's motion to override veto of Senate Bill 1390.")
    assert b.override("Brotherton motion to override Governor's line item veto on HB2632 failed.")
    assert not b.override("Senator Lopez moved that the Senate request the return of SB 1480 from the House")
    bills = tmp_path / "45leg_1R" / "bills"
    bills.mkdir(parents=True)
    (bills / "sb1390o.htm").write_text("<pre>SB1390\n" + SB1390_TAIL + "</pre>")
    senators = [f"Senator {i}" for i in range(30)]
    votes = ["Y"] * 15 + ["N"] * 13 + ["NV"] * 2
    page = "BILL STATUS VOTES FOR SB1390 - Miscellaneous Motion\n" + "".join(f"{n} {v}\n" for n, v in zip(senators, votes))
    (bills / "sb1390.smisc.1.htm").write_text("<pre>" + page + "</pre>")
    (v,) = [x for x in b.read_session(tmp_path / "45leg_1R") if x["chamber"] == "senate"]
    assert (v["motion"], v["outcome"]) == ("veto override", "failed")
    assert v["outcome_basis"] == "counted: 15 ayes against the 20 two-thirds an override needs"
    assert v["context"] == "Senator Hartley's motion to override veto of Senate Bill 1390."


# 2000 SB1506's overview (sb1506o.htm, as html_text reads it): the Senate's third reading, 16-14, printed FAILED (the
# EMER column blank, AMEND "Y"), its final disposition "Failed in Senate on Third Reading"
SB1506 = """SB1506
THIRD READ:
DATE
AYES
NAYS
NV
EXC
EMER
AMEND
RFE
RESULT
Vote Detail
02/23/00
16
14
0
0
Y
FAILED
FINAL DISPOSITION:
Failed in Senate on Third Reading
"""


def test_the_overviews_printed_result_is_the_outcome_not_the_count(tmp_path):
    bills = tmp_path / "44leg_2R" / "bills"
    bills.mkdir(parents=True)
    names = [f"Member{i} Y" for i in range(16)] + [f"Other{i} N" for i in range(14)]
    (bills / "sb1506.sthird.1.htm").write_text(
        "<pre>BILL STATUS VOTES FOR SB1506 - Third Reading\n" + "\n".join(names) + "\n</pre>"
    )
    (bills / "sb1506o.htm").write_text("<pre>" + SB1506 + "</pre>")
    (v,) = b.read_session(tmp_path / "44leg_2R", {})
    assert (v["date"], v["outcome"], v["emergency"]) == ("2000-02-23", "failed", False)  # 16 is a majority of 30
    assert v["outcome_basis"] == "printed: the overview's RESULT, FAILED"
    # the overview's row alone, no roll call page saved: the same
    (bills / "sb1506.sthird.1.htm").unlink()
    (v,) = b.read_session(tmp_path / "44leg_2R", {})
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "printed: the overview's RESULT, FAILED")


def test_a_concurrence_roll_call_page_is_a_concur_motion(tmp_path):
    bills = tmp_path / "44leg_2R" / "bills"
    bills.mkdir(parents=True)
    (bills / "sb1173.sconcur.1.htm").write_text(
        "<pre>BILL STATUS VOTES FOR SB1173 - Concurrence\nCarolyn S. Allen Y\nRuth Solomon N\n</pre>"
    )
    (v,) = b.read_session(tmp_path / "44leg_2R", {})
    assert v["motion"] == "concur"


def test_a_nickname_in_parentheses_stays_in_its_name_when_the_file_is_read_back(tmp_path):
    # 1999 House SB1012 (sb1012.hthird.1.htm): "Franklin L. (Jake) Flake Y", one member, not "Franklin L. (Jake)" and
    # "Flake" (a journal's county after a name, "Simms (Greenlee) Sutherland", is set apart only in the journals' files)
    from azlex_tools.journals import journal_votes

    vote = {
        "chamber": "house", "date": "1999-03-04", "measure": "SB1012", "motion": "third reading", "outcome": "passed",
        "title": None, "context": None, "order": None, "emergency": False, "outcome_basis": "counted",
        "notes": [], "url": None, "checks": [], "page": None,
        "tallies": [{"kind": "yes", "count": 2, "names": ["Franklin L. (Jake) Flake", "Kathi Foster"]}],
    }  # fmt: skip
    path = tmp_path / journal_votes.OUT_NAME
    path.write_text(b.render("44th-legislature-1st-regular-session", 1999, [vote], "44leg_1R"))
    _, (back,) = journal_votes.load_session(path)
    assert back["tallies"][0]["names"] == ["Franklin L. (Jake) Flake", "Kathi Foster"]
