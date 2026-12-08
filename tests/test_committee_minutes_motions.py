"""The motion a Senate committee's roll call decided, where an amendment was moved after the bill's do-pass motion and
then withdrawn, failed on a division, failed by its mover's name, or had its own roll call first: the bill's motion
and recommendation, not the amendment's. The passages are the minutes' own words (v2026.12.08's sample of 60 votes
filed under an amendment's motion: 17 were the bill's vote)."""

from azlex_tools.journals import committee_minutes as C


def _one(text: str, counts: list[int]) -> dict:
    (v,) = [v for v in C.votes(text) if v["counts"] == counts]
    return v


def test_an_amendment_withdrawn_leaves_the_bills_motion_open():
    # 2005 Senate Appropriations, March 1
    text = (
        "SB 1186 – tax credits; technology skills training – DO PASS Jon Evans, Senate Finance Committee Assistant "
        "Analyst, explained the proposed 4-page Martin strike-everything amendment to SB 1186 dated 2/24/05 at 2:35 p.m. "
        "(Attachment C). Senator Martin moved SB 1186 be returned with a DO PASS recommendation. Senator Martin moved "
        "his 4-page strike-everything amendment to SB 1186 dated 2/24/05 at 2:35 p.m. be ADOPTED. Senator Martin, bill "
        "sponsor, provided additional information about his proposed strike-everything amendment and answered questions "
        "from the Committee members. Without objection, Senator Martin withdrew his proposed 4-page strike-everything "
        "amendment to SB 1186. Senator Martin explained SB 1186. Chairman Burns announced the individuals who registered "
        "their position on the bill (Attachment B). The motion CARRIED with a roll call vote of 11-0-0 (Attachment 6)."
    )
    v = _one(text, [11, 0, 0])
    assert (v["bill"], v["recommendation"], v["mover"]) == ("SB1186", "DP", "Martin")
    assert v["motion"] == "Senator Martin moved SB 1186 be returned with a DO PASS recommendation."


def test_the_amendment_was_withdrawn_in_the_passive():
    # 2001 Senate Health, March 27
    text = (
        "HB 2459 – health centers; telemedicine – DO PASS Senator Nichols moved HB 2459 be returned with a DO PASS "
        "recommendation. Senator Nichols moved the five-line Gerard amendment dated 03/26/01, 3:06 p.m. be ADOPTED. The "
        "amendment was WITHDRAWN. (Attachment E) The motion CARRIED with a roll call vote of 7-0-1 (Attachment 5)."
    )
    v = _one(text, [7, 0, 1])
    assert (v["bill"], v["recommendation"], v["mover"]) == ("HB2459", "DP", "Nichols")


def test_a_withdrawal_with_no_amendment_moved_closes_nothing():
    # 2004 Senate Judiciary, February 18: the amendment was never moved, so the bill's own motion stays open, not the
    # bill heard before it
    text = (
        "SB 1308 – domestic violence; protective orders – DO PASS AMENDED Senator Bee moved SB 1308 be returned with a DO "
        "PASS recommendation. Senator Bee moved his 24-line amendment dated 02/17/04 at 4:32 p.m. be ADOPTED (Attachment "
        "G). The motion CARRIED with a voice vote. Senator Weiers moved SB 1308 be returned with an AS AMENDED, DO PASS "
        "recommendation. The motion CARRIED with a roll call vote of 9-0-0 (Attachment 5). SB 1319 – appropriation; DPS; "
        "state microwave network – DO PASS Nicholas Klingerman, Senate Appropriations Committee Intern, explained SB "
        "1319. Senator Weiers moved SB 1319 be returned with a DO PASS recommendation. Senator Brotherton withdrew his "
        "amendment (Attachment H). The motion CARRIED with a roll call vote of 8-0-1 (Attachment 7)."
    )
    v = _one(text, [8, 0, 1])
    assert (v["bill"], v["recommendation"], v["mover"]) == ("SB1319", "DP", "Weiers")
    assert v["motion"] == "Senator Weiers moved SB 1319 be returned with a DO PASS recommendation."


def test_a_division_votes_the_amendment_again_and_the_roll_call_is_the_bills():
    # 2005 Senate Judiciary, February 21
    text = (
        "SCR 1038 – justices and judges; senate confirmation – DO PASS Jennifer Eugster explained SCR 1038. Senator "
        "Martin moved SCR 1038 be returned with a DO PASS recommendation. Senator Brotherton moved his nine-line "
        "amendment dated 2/08/05 at 12:35 p.m. be ADOPTED (Attachment C). The motion FAILED by a voice vote. DIVISION "
        "was called. The motion FAILED by a division of 4-4. The motion CARRIED with a roll call vote of 5-3-0 "
        "(Attachment 3)."
    )
    v = _one(text, [5, 3, 0])
    assert (v["bill"], v["recommendation"], v["mover"]) == ("SCR1038", "DP", "Martin")


def test_the_amendments_own_roll_call_stays_the_amendments():
    # 2019 Senate Water and Agriculture, March 7: the amendment's roll call, then the bill's
    text = (
        "HB 2013 – appropriation; Arizona water protection fund – DO PASS Senator Pratt moved HB 2013 with a DO PASS "
        "recommendation. Senator Mendez moved the 15-page Mendez amendment to HB 2013 dated 03/04/2019 at 04:52 p.m. "
        "(Attachment B) be ADOPTED. The motion FAILED by voice vote. Senator Mendez requested a roll call vote on the "
        "Mendez amendment. Senator Kerr provided comments regarding the Mendez amendment before voting. The motion "
        "FAILED with a roll call vote of 3-4-0 (Attachment 2). Senator Kerr called for the vote. The motion CARRIED with "
        "a roll call vote of 7-0-0 (Attachment 3)."
    )
    amendment, bill = C.votes(text)
    assert (amendment["recommendation"], amendment["mover"], amendment["outcome"]) == (None, "Mendez", "failed")
    assert "Mendez amendment" in amendment["motion"]
    assert (bill["bill"], bill["recommendation"], bill["mover"], bill["counts"]) == ("HB2013", "DP", "Pratt", [7, 0, 0])


def test_the_original_motion_named_after_the_amendments_roll_call():
    # 2006 Senate Judiciary, March 20
    text = (
        "HB 2376 – indecent exposure; breast-feeding – DO PASS Leah Birk explained HB 2376. Senator Gould moved HB 2376 "
        "be returned with a DO PASS recommendation. Senator Harper moved the 7 page Harper amendment dated 03/17/06 at "
        "3:50 p.m. be ADOPTED and requested a roll call vote. The motion FAILED with a roll call vote of 1-6-1 "
        "(Attachment 1). In explanation of his vote, Senator Brotherton stated he agreed with both the bill and the "
        "amendment, but was totally against combining the two subjects and he voted “no”. Senator Huppenthal stated "
        "that the motion in front of the Committee is the underlying bill. The original Gould motion CARRIED with a "
        "roll call vote of 7-0-1 (Attachment 2)."
    )
    amendment, bill = C.votes(text)
    assert amendment["recommendation"] is None and amendment["mover"] == "Harper"
    assert (bill["bill"], bill["recommendation"], bill["mover"]) == ("HB2376", "DP", "Gould")


def test_the_mover_named_by_the_roll_call_past_a_long_debate():
    # 2006 Senate Appropriations, May 16: the debate on the amendments runs past the window the reader looks back over
    debate = "Senator Ableser further explained the 10 page Ableser amendment dated 05/16/06 at 3:18 p.m. " * 20
    text = (
        "SB 1572 – health and welfare; budget reconciliation – DO PASS Beth Kohler Lazare explained SB 1572. Senator "
        "Huppenthal moved SB 1572 be returned with a DO PASS recommendation. Senator Ableser moved the 10 page Ableser "
        f"amendment dated 05/16/06 at 3:18 p.m. be ADOPTED. {debate}Senator Ableser’s motion FAILED by voice vote. "
        "DIVISION was called. The motion FAILED by a division of 4-6. Senator Aboud moved the 2 line Aboud amendment "
        "dated 05/17/06 at 11:40 a.m. be ADOPTED. Senator Aboud’s motion FAILED by voice vote. Senator Huppenthal’s "
        "motion CARRIED with a roll call vote of 6-4-1 (Attachment 10)."
    )
    v = _one(text, [6, 4, 1])
    assert (v["bill"], v["recommendation"], v["mover"]) == ("SB1572", "DP", "Huppenthal")


def test_a_mover_named_by_the_roll_call_on_their_own_amendment_keeps_it():
    # 2025 Senate Finance, March 24: "Senator Fernandez's motion" is the amendment, the motion read
    text = (
        "HB 2704 – technical correction; taxation – DO PASS Senator Leach moved that HB 2704 receive a DO PASS "
        "recommendation. Senator Fernandez moved the 88-page Fernandez amendment to HB 2704 dated 03/21/2025 at 3:53 "
        "p.m. (Attachment E) be ADOPTED. Senator Fernandez offered comments. Senator Fernandez's motion FAILED with a "
        "roll call vote of 2-5-0 (Attachment 3)."
    )
    v = _one(text, [2, 5, 0])
    assert (v["recommendation"], v["mover"]) == (None, "Fernandez") and "88-page Fernandez amendment" in v["motion"]


def test_recommended_moves_a_bill_as_moved_does():
    # 2019 Senate Finance, January 30
    text = (
        "SB 1109 – short-term limited duration insurance; notice. – DO PASS AMENDED Alanna Bendel explained SB 1109. "
        "Senator Livingston recommended SB 1109 receive a DO PASS recommendation. Senator Livingston recommended the "
        "amendment in his name which is 3-lines dated 01/28/2019 (Attachment C) be ADOPTED. The motion CARRIED by voice "
        "vote. Senator Livingston recommended to the body of the Committee that SB 1109 receive a DO PASS "
        "recommendation, AS AMENDED. The motion CARRIED with a roll call vote of 6-4-0 (Attachment 1)."
    )
    v = _one(text, [6, 4, 0])
    assert (v["bill"], v["recommendation"], v["mover"], v["notes"]) == ("SB1109", "DPA", "Livingston", [])


def test_a_headings_recommended_in_capitals_is_not_a_motion():
    # 2014 Senate Transportation, February 4
    text = (
        "Senator Burges moved that the Senate Transportation Committee recommend to the full Senate the CONFIRMATION of "
        "Jack W. Sellers as a member of the State Transportation Board. The motion CARRIED by a voice vote. Jack W. "
        "Sellers, Member, State Transportation Board - CONFIRMATION RECOMMENDED Senator Burges stated the Committee "
        "would return to the confirmation of Jack W. Sellers (as a member of the State Transportation Board) in order to "
        "take a roll call vote. The motion to recommend to the full Senate the CONFIRMATION of Jack W. Sellers as a "
        "member of the State Transportation Board CARRIED by a roll call vote of 7-0-0 (Attachment 1)."
    )
    v = _one(text, [7, 0, 0])
    assert v["recommendation"] == "confirm" and v["nominee"] == "Jack W. Sellers"


def test_one_roll_call_on_a_list_of_bills_takes_each_bills_do_pass_from_the_table():
    # 2000 Senate Appropriations, March 10
    text = (
        "ARIZONA STATE SENATE 44TH LEGISLATURE SECOND REGULAR SESSION MINUTES OF COMMITTEE ON APPROPRIATIONS DATE: March "
        "10, 2000 TIME: 9:00 a.m. ATTENDANCE BILLS Committee Members Pr Ab Ex Bill Number Disposition Senator Arzberger X "
        "HB 2050 DP Senator Bennett X HB 2068 DP Senator Grace X HB 2073 DP Senator Guenther X HB 2161 HELD "
        "GOVERNOR’S APPOINTMENTS Name Position Recommendation Chairman Gnant called the meeting to order. "
        "HB 2050 – air quality; Indian lands – DO PASS HB 2068 – appropriation; national law center – DO PASS HB 2073 – "
        "state land; emergency management – DO PASS The Chair read the short titles and appropriation amounts of "
        "Senator Lopez’s previous motion to the block of bills moved. Without objection, the Chair stated Senator Lopez "
        "has moved all the bills indicated: HB 2050, HB 2068, and HB 2073. The motion CARRIED by a roll call vote of "
        "12-0-2 (Attachment #2)."
    )
    got = C.from_text(text)["votes"]
    assert [(v["bill"], v["recommendation"]) for v in got] == [("HB2050", "DP"), ("HB2068", "DP"), ("HB2073", "DP")]
    assert "the motion prints no recommendation; the disposition table prints DP" in got[0]["notes"]
