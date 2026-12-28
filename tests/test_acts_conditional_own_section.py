"""A conditional enactment naming a statute with the act section that changes it ("Section 49-542, ..., as amended by
section 3 of this act, ... do not become effective unless ...") holds that act section's change alone, not every change
the act makes to the statute; a clause in lettered parts gives each row the part that names it; a retroactivity sentence
"subject to" the conditional unit leaves the row waiting. The clauses are the acts' own words."""

import datetime as dt

from azlex_tools.session_laws import acts

GENERAL = dt.date(2021, 9, 29)


def _parse(clauses: list[tuple[str, str, str]], changes: list[tuple[str, str]]) -> list[acts.Change]:
    units = [
        acts.Unit(
            number=str(n), kind="", text=f"Sec. {n}. Amendment\n\nSection {s}, Arizona Revised Statutes, is amended to read:"
        )
        for n, s in changes
    ]
    units += [acts.Unit(number=n, kind=k, heading=h, text=t) for n, k, h, t in [(c[0], c[1], None, c[2]) for c in clauses]]
    rows = [acts.Change(n, "amend", section=s) for n, s in changes]
    acts.parse_effective([u if u.kind else acts.classify_unit(u) for u in units], GENERAL, None, rows)
    return rows


def test_2021_ch_27_holds_only_the_version_its_clause_names():
    clause = (
        "Sec. 9. Conditional enactment\n\nA. Section 49-542, Arizona Revised Statutes, as amended by section 3 of this act,"
        " and section 49-542.03, Arizona Revised Statutes, as amended by this act, do not become effective unless on or"
        " before July 1, 2023 the United States environmental protection agency approves the proposed modifications.\n\n"
        "B. The director of the department of environmental quality shall notify in writing the director of the Arizona"
        " legislative council on or before September 1, 2023 either: 1. Of the date on which the condition was met."
    )
    two, three, four = _parse([("9", "conditional", clause)], [("2", "49-542"), ("3", "49-542"), ("4", "49-542.03")])
    assert two.eff_kind is None
    assert (three.eff_kind, four.eff_kind) == ("conditional", "conditional")
    assert three.eff_clause and three.eff_clause.startswith("Section 49-542, Arizona Revised Statutes, as amended by section 3")


def test_2007_ch_292_holds_sec_13s_version_under_part_b():
    clause = (
        "Sec. 27. Conditional enactment\n\nA. Section 41-2083, Arizona Revised Statutes, as amended by Laws 2007, chapter"
        " 145, section 2 and this act, is effective as prescribed in Laws 2005, chapter 104, section 7, subsection A, as"
        " amended by Laws 2007, chapter 145, section 4.\n\nB. Section 41-2124.01, Arizona Revised Statutes, as amended by"
        " section 13 of this act, is not effective unless, on or before November 1, 2009, the conditions specified in Laws"
        " 2005, chapter 104, section 7, subsection B, as amended by Laws 2007, chapter 145, section 4, are satisfied."
    )
    twelve, thirteen = _parse([("27", "conditional", clause)], [("12", "41-2124.01"), ("13", "41-2124.01")])
    assert twelve.eff_kind is None
    assert thirteen.eff_kind == "conditional"
    assert thirteen.eff_clause and thirteen.eff_clause.startswith(
        "Section 41-2124.01, Arizona Revised Statutes, as amended by section 13"
    )


def test_2004_ch_293_gives_each_version_its_own_part():
    part = (
        "Section 41-2124, Arizona Revised Statutes, as amended by section {} of this act, is not effective unless on or"
        " before November 1, 2007 the administrator of the United States environmental protection agency approves a"
        " revision to the state implementation plan that incorporates the changes contained in section {} of this act."
    )
    clause = (
        f"Sec. 5. Conditional enactment; notice\n\nA. {part.format('|', 1)}\n\nB. {part.format(2, 2)}\n\nC. The director"
        " of the department of environmental quality shall promptly provide written notice of the approval of sections 1"
        " and 2 of this act."
    )
    one, two = _parse([("5", "conditional", clause)], [("1", "41-2124"), ("2", "41-2124")])
    assert (one.eff_kind, two.eff_kind) == ("conditional", "conditional")
    assert one.eff_clause and "as amended by section | of this act" in one.eff_clause
    assert two.eff_clause and two.eff_clause.startswith("Section 41-2124, Arizona Revised Statutes, as amended by section 2 ")


def test_1993_ch_135_retroactivity_subject_to_the_condition_still_waits():
    clauses = [
        ("9", "conditional", "Sec. 9. Conditional enactment\n\nSection 41-2535, Arizona Revised Statutes, as amended by"
         " section 1 of this act, is not effective until rules have been adopted pursuant to section 5 of this act."),
        ("10", "retroactivity", "Sec. 10. Retroactivity\n\nSection 1 of this act is effective retroactively to July 1, 1993,"
         " subject to the provisions of section 9."),
    ]  # fmt: skip
    (one,) = _parse(clauses, [("1", "41-2535")])
    assert (one.eff_kind, one.eff_date) == ("conditional", None)


def test_1993_ch_135_the_waiting_row_keeps_the_retroactive_day_it_applies_from():
    # sec. 10 dates sec. 1 back to July 1, 1993 "subject to" sec. 9's condition: once the rules are adopted, the amendment
    # applies from that day; the row stays conditional and undated until a condition step dates it
    clauses = [
        ("9", "conditional", "Sec. 9. Conditional enactment\n\nSection 41-2535, Arizona Revised Statutes, as amended by"
         " section 1 of this act, is not effective until rules have been adopted pursuant to section 5 of this act."),
        ("10", "retroactivity", "Sec. 10. Retroactivity\n\nSection 1 of this act is effective retroactively to July 1, 1993,"
         " subject to the provisions of section 9."),
    ]  # fmt: skip
    (one,) = _parse(clauses, [("1", "41-2535")])
    assert (one.eff_kind, one.eff_date, one.applies_from) == ("conditional", None, dt.date(1993, 7, 1))


def test_a_retroactive_day_for_another_section_does_not_reach_a_conditional_row():
    # 1980 2nd S.S. ch. 8: "Upon becoming effective, § 72 of this act shall apply retroactively to from and after December
    # 31, 1978" names sec. 72 alone; the sections its conditional clause holds take no day from it
    clauses = [
        ("101", "conditional", "Sec. 101. Conditional enactment\n\nThe provisions of sections 1 and 2 of this act shall"
         " not become effective unless the constitution of Arizona is amended by vote of the people."),
        ("102", "retroactivity", "Sec. 102. Retroactivity\n\nUpon becoming effective, section 72 of this act shall apply"
         " retroactively to from and after December 31, 1978."),
    ]  # fmt: skip
    one, two, seventy_two = _parse(clauses, [("1", "9-244"), ("2", "9-245"), ("72", "42-1301")])
    assert (one.eff_kind, one.applies_from) == ("conditional", None)
    assert (two.eff_kind, two.applies_from) == ("conditional", None)
    assert seventy_two.eff_kind == "retroactive"


def test_2016_ch_356_holds_the_fallback_version_not_the_one_its_condition_names():
    # sec. 7's 23-407 takes effect only if OSHA rejects sec. 6's changes: the condition names sec. 6, the subject sec. 7
    clause = (
        "Sec. 21. Conditional enactment; notice\n\nA. Section 23-407, Arizona Revised Statutes, as amended by section 7 of"
        " this act, becomes effective only if on or before December 31, 2018 the federal occupational safety and health"
        " administration publishes in the federal register a final decision to reject the changes to this state's"
        " occupational safety and health plan prescribed in section 23-407, Arizona Revised Statutes, as amended by"
        " section 6 of this act.\n\nB. The industrial commission shall notify in writing the director of the Arizona"
        " legislative council on or before January 31, 2019 either: 1. Of the date on which the condition was met."
    )
    six, seven = _parse([("21", "conditional", clause)], [("6", "23-407"), ("7", "23-407")])
    assert six.eff_kind is None
    assert seven.eff_kind == "conditional"
