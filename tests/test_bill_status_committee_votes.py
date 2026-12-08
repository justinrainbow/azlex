from azlex_tools.bill_status import bill_status_committee_votes as b

OVERVIEW = """BILL STATUS OVERVIEW
HB2409
COMMITTEES:
ASSIGNED
COMMITTEES
ACTION
Vote Detail
01/18/99
GOV REF
02/03/99
(5-1-0-0-0)
DPA
Vote Detail
01/18/99
RULES
02/11/99
(6-2-0-1-0)
C&P
SECOND READ:
01/19/99
SENATE FIRST READ:
03/01/99
COMMITTEES:
ASSIGNED
COMMITTEES
ACTION
Vote Detail
03/02/99
FS
03/24/99
(4-3-0-0)
DPA
MAJORITY CAUCUS:
"""


def test_an_overview_s_committee_rows_by_chamber_and_code():
    rows = b.overview_committees(OVERVIEW, "hb2409")
    assert rows[("house", "RULES")] == [{"date": "1999-02-11", "ayes": 6, "nays": 2, "counts": "6-2-0-1-0", "action": "C&P"}]
    assert rows[("house", "GOV REF")][0]["action"] == "DPA"
    assert rows[("senate", "FS")][0]["date"] == "1999-03-24"


def test_a_committee_roll_call_dated_where_its_counts_agree(tmp_path):
    bills = tmp_path / "44leg_1R" / "bills"
    bills.mkdir(parents=True)
    (bills / "hb2409o.htm").write_text("<pre>" + OVERVIEW + "</pre>")
    roll = "BILL STATUS VOTES FOR HB2409 - Rules\\nMember Name Vote\\nA One Y\\nB Two Y\\nC Three N\\n".replace("\\\\n", "\\n")
    roll = roll.replace("\\n", "\n")
    (bills / "hb2409.hrules.1.htm").write_text("<pre>" + roll + "</pre>")
    v, *rest = b.read_session(tmp_path / "44leg_1R", {})
    assert (v["committee"], v["ayes"], v["nays"], v["date"]) == ("RULES", 2, 1, None)  # 2-1 is not the overview's 6-2
    # the rows no page took give their counts alone; RULES's row may be that undated page's, so it is not added
    assert [(r["chamber"], r["committee"], r["date"], r["counts"], r["members"]) for r in rest] == [
        ("house", "GOV REF", "1999-02-03", "5-1-0-0-0", []),
        ("senate", "FS", "1999-03-24", "4-3-0-0", []),
    ]


def test_a_roll_call_page_serving_the_other_chamber_s_roster_is_dropped():
    # 2001: HB2270's House Judiciary page holds senators (Cirillo, Guenther, Hellon) and 18 names; the House JUD
    # roll calls the overviews confirm hold 10
    def v(chamber, code, bill, date, names):
        return {"chamber": chamber, "committee": code, "bill": bill, "date": date, "members": [(n, "yes") for n in names]}

    house = [f"Rep {i}" for i in range(10)]
    senate = ["Edward J. Cirillo", "Herb Guenther", "Toni Hellon", "Ruth Solomon"]
    votes = [
        v("house", "JUD", "HB2001", "2001-02-01", house),
        v("senate", "APPROP", "SB1001", "2001-02-02", senate),
        v("house", "JUD", "HB2270", None, senate + house[:8]),  # mixed
        v("house", "JUD", "HB2271", None, house[:9]),  # undated, but the committee's own
        v("house", "JUD", "HB2272", None, [*house, "Rep 10"]),  # more names than the committee's seats
    ]
    assert [b.mixed(x, votes) for x in votes] == [False, False, True, False, True]


def test_a_status_action_is_the_recommendation_and_its_outcome_as_the_minutes_give_them():
    # 1999 HB2073, House ED: "action": "FAILED", "counts": "3-8-1-0-0" is no motion but the bill voted down
    from azlex_tools.index import _status_vote_outcome

    assert _status_vote_outcome("FAILED", 3, 8) == (None, "failed")
    assert _status_vote_outcome("DPA", 6, 1) == ("DPA", "carried")
    assert _status_vote_outcome("C&P", 8, 0) == ("C&P", "carried")
    # no outcome where the counts do not carry it or the action is no recommendation carried
    assert _status_vote_outcome("NOT CONCUR", 3, 4) == ("NOT CONCUR", None)
    assert _status_vote_outcome("NOT CONCUR", 5, 2) == ("NOT CONCUR", "carried")
    assert _status_vote_outcome("W/D", 0, 0) == ("W/D", None)
    assert _status_vote_outcome("DP", None, None) == ("DP", None)
    assert _status_vote_outcome(None, 5, 2) == (None, None)
