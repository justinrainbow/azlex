"""Where a heading that prints a floor vote failed does not decide it: the journal's own record says the measure passed
(a count past any requirement, the Governor's action on the bill after its last vote), a section's failing, a heading
of another day; and where it still does (a printed failing for want of two-thirds), with the majority noted. The
journals' own lines (a human reviewer checked these votes against the bill status pages)."""

from azlex_tools.journals import journal_votes as J

# 2022 House roll calls, as printed (pp. 203 and 275)
_HB2134_0223_AYES = (
    "AYES 24: Barton, Biasiucci, Blackman, Bolick, Carroll, Chaplik, Cobb, Cook, Diaz, Dunn, Griffin, John, Kaiser, "
    "Kavanagh, Nguyen, Osborne, Parker, Payne, Pingerelli, Toma, Udall, Weninger, Wilmeth, Speaker Bowers"
)
_HB2134_0223_NAYS = (
    "NAYS 35: Abraham, Andrade, Blackwater-Nygren * , Bolding, Burges, Butler, Cano, Carter, Chávez, Dalessandro * , "
    "DeGrazia, Epstein, Espinoza, Fernandez B, Fillmore, Finchem, Grantham, Hernandez A, Hernandez D, Hernandez M, "
    "Hoffman, Jermaine * , Liguori, Longdon, Martinez, Mathis, Meza, Pawlik, Powers Hannley, Quiñonez, Schwiebert, "
    "Shah, Sierra, Solorio, Tsosie *"
)
_HB2134_0310_AYES = (
    "AYES 53: Abraham, Andrade, Barton, Biasiucci, Blackman, Blackwater-Nygren * , Bolick, Burges, Butler, Cano, "
    "Carroll, Carter, Chaplik, Chávez, Cobb, Cook, Diaz, Dunn, Epstein, Espinoza, Fernandez B, Finchem, Grantham, "
    "Griffin, Hernandez A, Hernandez D, Hernandez M, Jermaine, John, Kaiser, Kavanagh, Liguori, Longdon, Martinez, "
    "Mathis, Meza, Nguyen, Osborne, Parker, Pawlik, Payne, Pingerelli, Quiñonez, Schwiebert, Shah, Sierra, Solorio, "
    "Toma, Tsosie * , Udall, Weninger, Wilmeth, Speaker Bowers"
)


def _names(n: int, tag: str) -> str:
    return ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))


def _rows(day: str, lines: list[str], page: int = 1) -> list[tuple]:
    return [(page, day, None, s) for s in lines]


def test_a_failed_heading_over_ayes_past_any_requirement_does_not_decide_the_vote():
    # 2022 House HB2134: failed 24-35 on February 23 (p. 203), reconsidered, then 53-4 on March 10 under the same
    # "failed on roll call vote" (p. 275); the bill went on to the Senate (the bill status page: H THIRD #2 53-4-3
    # PASSED). No vote a measure needs is above three-fourths, 45 of 60.
    rows = _rows(
        "2022-02-23",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, failed on roll call vote and the Clerk",
            "was instructed to record the action of the House:",
            "",
            "House Bill 2134: An Act appropriating monies; relating to the department of education.",
            "",
            _HB2134_0223_AYES,
            "",
            _HB2134_0223_NAYS,
            "",
            "NOT VOTING 1: Salman",
            "",
            "* - Member Remote",
            "",
        ],
        203,
    ) + _rows(
        "2022-03-10",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, failed on roll call vote and the",
            "Clerk was instructed to record the action of the House:",
            "",
            "House Bill 2134 (on Reconsideration): An Act appropriating monies; relating to the department of",
            "education.",
            "",
            _HB2134_0310_AYES,
            "",
            "NAYS 4: Dalessandro * , DeGrazia, Fillmore, Powers Hannley",
            "",
            "NOT VOTING 3: Bolding, Hoffman, Salman",
            "",
            "* - Member Remote",
        ],
        275,
    )
    feb, mar = J.parse(rows, "house", 2022)
    assert (feb["date"], feb["outcome"], feb["outcome_basis"]) == ("2022-02-23", "failed", "journal")
    assert (mar["date"], mar["measure"], mar["outcome"], mar["outcome_basis"]) == ("2022-03-10", "HB2134", "passed", "count")
    assert any("the journal prints it failed; its 53 ayes are 45 of the 60 members" in n for n in mar["notes"])
    # the note names no requirement for the measure's other votes
    assert J.own_requirement(mar) is None


def test_a_failed_heading_over_a_bills_last_vote_the_governor_then_vetoed_does_not_decide_it():
    # 2010 Senate SB1179: final reading 22-8 under "failed to pass" (p. 378), then the Governor's veto letter (p. 403);
    # the bill status page: S FINAL 04/28 22-8 PASSED, vetoed May 6
    final = _rows(
        "2010-04-28",
        [
            "FINAL READING OF BILLS",
            "",
            "The following bill was read on Final Reading by number and title and failed to pass:",
            "",
            "Senate Bill 1179: An Act amending section 8-245, ARS; amending title 31, chapter 1, article 4,",
            "ARS, by adding section 31-165; amending section 36-717, ARS; amending Laws 2010, seventh",
            "special session, chapter 10, section 22; relating to county revenues and expenditures.",
            "",
            "AYES 22: Aguirre, Allen C, Allen S, Alvarez, Antenori, Braswell, Bunch, Cheuvront,",
            "Gould, Gray C, Gray L, Harper, Huppenthal, Leff, Lopez, Melvin, Nelson, Pearce R,",
            "Pierce S, Tibshraeny, Verschoor, President Burns",
            "",
            "NOES 8: Aboud, Burton Cahill, Garcia, Hale, Landrum Taylor, McCune Davis,",
            "Miranda, Rios",
            "",
        ],
        378,
    )
    veto = _rows(
        "2010-04-29",
        [
            "On May 6, 2010 the Governor vetoed Senate Bill 1179 with the following message:",
            "",
            "Re: Senate Bill 1179 (NOW: counties; payments; reimbursements; grant revenues)",
        ],
        403,
    )
    (v,) = J.parse(final + veto, "senate", 2010)
    assert (v["outcome"], v["outcome_basis"]) == ("passed", "count")
    assert any("records the Governor's veto of the bill after it" in n for n in v["notes"])
    # without the veto's record the printed failing stands
    (v,) = J.parse(final, "senate", 2010)
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "journal")
    assert J.governor_acted(veto) == {"SB1179": "veto"}


def test_a_governors_action_does_not_overrule_a_failing_a_later_vote_of_the_bill_follows():
    # the failing stands where the bill was voted on again (it is not the bill's last vote)
    rows = _rows(
        "2010-04-28",
        [
            "FINAL READING OF BILLS",
            "",
            "The following bill was read on Final Reading by number and title and failed to pass:",
            "",
            "Senate Bill 1179: An Act relating to county revenues.",
            "",
            "AYES 22: " + _names(22, "A"),
            "NOES 8: " + _names(8, "N"),
            "",
            "FINAL READING OF BILLS",
            "",
            "The following bill, on reconsideration, was read on Final Reading by number and title, passed on roll call",
            "and signed in open session:",
            "",
            "Senate Bill 1179: An Act relating to county revenues.",
            "",
            "AYES 24: " + _names(24, "A"),
            "NOES 6: " + _names(6, "N"),
            "",
            "On May 6, 2010 the Governor vetoed Senate Bill 1179 with the following message:",
        ],
    )
    first, second = J.parse(rows, "senate", 2010)
    assert (first["outcome"], first["outcome_basis"]) == ("failed", "journal")
    assert second["outcome"] == "passed"


def test_a_printed_failing_for_want_of_two_thirds_stands_with_the_majority_noted():
    # 2003 House SB1103, May 1 (p. 378, the library's scan): 38-17 under "failed to receive the required two-thirds
    # vote", then "Motion by Mr. Huppenthal that the House reconsider its action ... whereby on Third Reading of Bills it
    # failed to pass Senate Bill 1103", and 41-16 on reconsideration. The bill status page prints both PASSED (RFE:
    # Yes); the journal and the House's own motion print the first failed, 38 being short of the 40 that two-thirds of
    # the members is (art. IX, sec. 22), so the journal's outcome stands and the majority is noted.
    rows = _rows(
        "2003-05-01",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill failed to receive the required two-thirds vote and the Clerk was",
            "instructed to record the action of the House:",
            "",
            "Senate Bill 1103: An Act amending sections 32-1505, 32-3201 and 41-1092, ARS;",
            "amending title 32, ARS, by adding chapter 42; amending title 41, chapter 27, article 2,",
            "ARS, by adding section 41-3013.01; making an appropriation; relating to the board of",
            "massage therapy.",
            "",
            "AYES 38: " + _names(38, "A"),
            "",
            "NAYS 17: " + _names(17, "N"),
            "",
            "NOT VOTING 5: Aguirre A, Gray L, Konopnicki, Lopez L, McCune Davis",
            "",
            "RECONSIDERATION",
            "",
            "Motion by Mr. Huppenthal that the House reconsider its action of Thursday, May 1,",
            "2003, whereby on Third Reading of Bills it failed to pass Senate Bill 1103 and that the",
            "bill again be placed under the order of business Third Reading of Bills immediately.",
            "Carried.",
            "",
            "THIRD READING OF BILLS",
            "",
            "RECONSIDERATION",
            "",
            "The following bills were read the third time by number and title, passed on roll call",
            "vote and signed in open session by Speaker Flake:",
            "",
            "Senate Bill 1103: An Act amending sections 32-1505, 32-3201 and 41-1092, ARS;",
            "relating to the board of massage therapy.",
            "",
            "AYES 41: " + _names(41, "A"),
            "",
            "NAYS 16: " + _names(16, "N"),
            "",
            "NOT VOTING 3: Aguirre A, Lopez L, McCune Davis",
        ],
        378,
    )
    first, second = J.parse(rows, "house", 2003)
    assert (first["outcome"], first["outcome_basis"]) == ("failed", "journal")
    assert "the journal prints it failed; its 38 ayes are a majority of the 60 members" in first["notes"]
    assert (second["outcome"], second["outcome_basis"]) == ("passed", "count")


def test_a_failing_the_footnote_gives_the_reason_of_stands_with_the_majority_noted():
    # 2004 House HB2044, February 25 (pp. 174-175): 37-21 under "failed on roll call vote ...:*", the footnote "*This
    # bill failed to obtain the necessary two-thirds vote for passage required by Article IX, section 22", then
    # reconsidered and passed 40-20; the bill status page prints both PASSED (RFE: Yes)
    rows = _rows(
        "2004-02-25",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, failed on roll call vote",
            "and the Clerk was instructed to record the action of the House:*",
            "",
            "House Bill 2044: An Act amending sections 32-3604 and 32-3652, ARS; relating to",
            "the state board of appraisal.",
            "",
            "AYES 37: " + _names(37, "A"),
            "",
            "NAYS 21: " + _names(21, "N"),
            "",
            "NOT VOTING 2: Bustamante, Robson",
            "",
            "*This bill failed to obtain the necessary two-thirds vote for passage required by",
            "Article IX, section 22, Constitution of Arizona.",
        ],
        174,
    )
    (v,) = J.parse(rows, "house", 2004)
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "journal")
    assert "the journal prints it failed; its 37 ayes are a majority of the 60 members" in v["notes"]


def test_a_sections_failing_in_a_heading_that_prints_the_bill_signed_and_sent_on():
    # 2005 Senate SB1118 at 17-12 (p. 177, the library's scan, "oill" as read); the bill went to the House and was vetoed
    head = (
        "The following bill was read on Third Reading by number and title, signed in open session and transmitted to "
        "the House (Section 3 of the oill failed to obtain the affirmative three-fourths vote pursuant to article IV, "
        "part 1, section l, subsection 6, Arizona Constitution):"
    )
    assert J.heading_result(head) == "passed"
    rows = _rows(
        "2005-03-03",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read on Third Reading by number and title, signed in open session and",
            "transmitted to the House (Section 3 of the oill failed to obtain the affirmative three-fourths",
            "vote pursuant to article IV, part 1, section l, subsection 6, Arizona Constitution):",
            "",
            "Senate Bill 1118: An Act amending sections 16-168 and 16-246, ARS; relating to elections.",
            "",
            "AYES 17: " + _names(17, "A"),
            "NOES 12: " + _names(12, "N"),
            "NOT VOTING 1: Blendu",
        ],
        177,
    )
    (v,) = J.parse(rows, "senate", 2005)
    assert v["outcome"] == "passed"
    # a failing on roll call is still a failing, signed or not (2018 House HB2241 at 27-32)
    assert (
        J.heading_result(
            "The following bill was read the third time by number and title, failed on roll call vote and signed in open session by Speaker Mesnard:"
        )
        == "failed"
    )


def test_a_heading_of_another_day_decides_nothing():
    # a failed heading is the vote's it is printed with, on its own day
    rows = _rows(
        "2022-03-09",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bill was read the third time by number and title, failed on roll call vote and the Clerk",
            "was instructed to record the action of the House:",
            "",
        ],
    ) + _rows(
        "2022-03-10",
        [
            "House Bill 2134: An Act appropriating monies; relating to the department of education.",
            "",
            "AYES 40: " + _names(40, "A"),
            "",
            "NAYS 17: " + _names(17, "N"),
        ],
        2,
    )
    (v,) = J.parse(rows, "house", 2022)
    assert (v["outcome"], v["outcome_basis"]) == ("passed", "count")
