"""Whole-act effective dates the parser had missed, from the sentences as the OCR reads them (acts.parse_effective)."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts

GENERAL = dt.date(1999, 8, 1)  # any general effective date: the cases show the act does not take it


def _eff(*texts: str, changes: list[acts.Change] | None = None) -> acts.ActEffective:
    units = [acts.classify_unit(acts.Unit(number=str(i + 1), kind="", text=t)) for i, t in enumerate(texts)]
    return acts.parse_effective(units, GENERAL, None, changes or [])


@pytest.mark.parametrize(
    "unit,expected",
    [
        # Laws 1935, ch. 100, sec. 2: the sentence is the unit's only line
        (
            "Sec. 2. The provisions of this act shall become effective on and after January 1, 1936.",
            dt.date(1936, 1, 1),
        ),
        # Laws 1949, ch. 80, sec. 2
        (
            "Sec. 2. EFFECTIVE DATE. Unless otherwise specifically provided herein, provisions of this Act shall become "
            "effective from and after June 30, 1949.",
            dt.date(1949, 7, 1),
        ),
        # Laws 1952, ch. 122, sec. 15
        (
            "Sec. 15. EFFECTIVE DATE. Unless otherwise provided in this Act, the provisions of this Act shall become "
            "effective on and after July 1, 1952.",
            dt.date(1952, 7, 1),
        ),
        # Laws 1969, ch. 109, sec. 4: "The" read as "es"
        ("Sec. 4. EFFECTIVE DATE\n\nes provisions of this act shall become effective on January 1, 1970.", dt.date(1970, 1, 1)),
        # Laws 1983, ch. 299, sec. 2: a compound heading run into the sentence
        (
            "Sec. 2. Effective date; expiration This act is effective from and after December 31, 1983, and shall expire "
            "from and after May 31, 1984.",
            dt.date(1984, 1, 1),
        ),
        # Laws 1986, ch. 268, sec. 6: "Delayed" read as "Lelayed"; 1994, ch. 289, sec. 7: "Delaved"
        ("Sec. 6. Lelayed effective date This act becomes effective from and after September 30, 1986.", dt.date(1986, 10, 1)),
        ("Sec. 7. Delaved effective date This act is effective from and after December 31, 1995.", dt.date(1996, 1, 1)),
        # Laws 1987, ch. 1, sec. 5
        (
            "Sec. 5. Delayed effective date ; This act is effective from and after December 31, 1987 and applies only to "
            "actions filed from and after that date.",
            dt.date(1988, 1, 1),
        ),
        # Laws 2020, ch. 5, sec. 2: a quote mark before "This"
        ("Sec. 2. Effective date\n\n‘This act is effective from and after December 31, 2020,", dt.date(2021, 1, 1)),
        # Laws 2021, ch. 425, sec. 8
        (
            "Sec. 8. Effective date; retroactivity This act is effective from and after December 31, 2021.",
            dt.date(2022, 1, 1),
        ),
    ],
)
def test_a_whole_act_date_the_parser_had_missed(unit, expected):
    eff = _eff(unit)
    assert (eff.kind, eff.date) == ("stated", expected)


def test_an_except_as_provided_date_is_the_acts_not_the_excepted_sections():
    # Laws 2019, ch. 157: sec. 9 dated section 10 (a conditional enactment) and left the act general
    amend = acts.Change(act_section="1", action="amend", section="28-6991")
    cond = acts.Change(act_section="10", action="mention", section=None)
    eff = _eff(
        "Sec. 1. Section 28-6991, Arizona Revised Statutes, is amended to read:\n\n28-6991. x",
        "Sec. 2. Effective date Except as provided in section 10 of this act, this act is effective from and after "
        "September 30, 2019.",
        changes=[amend, cond],
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(2019, 10, 1))
    assert cond.eff_kind is None


def test_a_section_effective_as_provided_by_law_takes_the_general_date():
    # Laws 1985, ch. 266, sec. 14 (the OCR's "Except”", "subsection 8" for B and "aw")
    c11 = acts.Change(act_section="11", action="amend", section="36-1")
    eff = _eff(
        "Sec. 14. Effective date A. Except” as provided in subsection 8 of this section, this act becomes effective "
        "from and after December 31, 1985. B. Section 11 of this act shall become effective as provided by aw.",
        changes=[c11],
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1986, 1, 1))
    assert (c11.eff_kind, c11.eff_date) == ("general", GENERAL)


@pytest.mark.parametrize(
    "unit",
    [
        # Laws 1967, ch. 70, sec. 3
        "Sec. 3. EFFECTIVE DATE; CONDITIONAL ENACTMENT This act shall become effective from and after December 31, 1967 "
        "and then only if senate bill number 23, twenty-eighth legislature, first regular session, is enacted into law.",
        # Laws 1968, ch. 124, sec. 3
        "Sec. 3. EFFECTIVE DATE; CONDITIONAL ENACTMENT The provisions of this act shall become effective from and after "
        "December 31, 1968, but not until such time as the constitution of Arizona is amended by vote of the people",
        # Laws 2010, 6th special session, ch. 2, sec. 9
        "Sec. 9. Effective date; condition This act is effective from and after June 30, 2012 only if Senate Bill 1003, "
        "forty-ninth legislature, sixth special session, relating to revenue bonds and lease-purchase finance, becomes law.",
        # Laws 1998, 4th special session, ch. 4, sec. 14
        "Sec. 14. Conditional effective date This act is effective from and after September 30, 1997 but only if the "
        "Arizona health care cost containment system administration's application ... is approved",
        # Laws 1968, ch. 177 and ch. 89
        "Sec. 4. EFFECTIVE DATE; CONDITIONAL ENACTMENT This act shall not become effective until January 1, 1969 and "
        "then not until the Constitution of Arizona is amended by vote of the people",
        "Sec. 4. EFFECTIVE DATE; CONDITIONAL ENACTMENT This act shall not become effective until January 2, 1969 and not "
        "until the Constitution of Arizona is amended by vote of the people",
        # Laws 2001, ch. 344, sec. 130
        "Sec. 130. Conditional effective date This act is effective from and after September 30, 2001, if: 1. Each "
        "county, and its successors and assignees, ...",
    ],
)
def test_a_whole_act_date_on_a_condition_is_conditional(unit):
    eff = _eff(unit)
    assert (eff.kind, eff.date, eff.uncertain) == ("conditional", None, True)


def test_the_sections_an_act_date_excepts_on_a_condition():
    # Laws 2019, ch. 252, sec. 70: of 28-4301's two versions, sec. 31's (amending the one Laws 2018, ch. 298, sec. 6
    # made) waits on the condition; sec. 30's takes the act's date
    units = [
        acts.Unit(
            number="30",
            kind="amendment",
            text="Sec. 30. Section 28-4301, Arizona Revised Statutes, as amended by Laws 2014, chapter 81, section 1, is "
            "amended to read:",
        ),
        acts.Unit(
            number="31",
            kind="amendment",
            text="Sec. 31. Section 28-4301, Arizona Revised Statutes, as amended by Laws 2018, chapter 298, section 6, is "
            "amended to read:",
        ),
        acts.classify_unit(
            acts.Unit(
                number="70",
                text="Sec. 70. Effective date; conditional enactment This act is effective from and after June 30, 2020, "
                "except section 28-4301, Arizona Revised Statutes, as amended by Laws 2018, chapter 298, section 6 and this "
                "act, become effective on the date prescribed by Laws 2018, chapter 298, section 12 but only on the "
                "occurrence of the condition prescribed by Laws 2018, chapter 298, section 12.",
            )
        ),
    ]
    c30 = acts.Change(act_section="30", action="amend", section="28-4301")
    c31 = acts.Change(act_section="31", action="amend", section="28-4301")
    eff = acts.parse_effective(units, GENERAL, None, [c30, c31])
    assert (eff.kind, eff.date) == ("stated", dt.date(2020, 7, 1))
    assert (c30.eff_kind, c31.eff_kind) == (None, "conditional")


@pytest.mark.parametrize(
    "last,expected",
    [
        # Laws 2016, ch. 51: sec. 3 run into sec. 2 ("Sec!")
        (
            "Sec. 2. Severability\n\nIf a provision of this act ... the provisions of this act are severable. Sec! 3. "
            "Effective date This act is effective from and after December 31, 2016.\n\nApproved by the Governor March 18, "
            "2016.",
            dt.date(2017, 1, 1),
        ),
        # Laws 1978, ch. 90: "Sec. t{." for 11
        (
            "Sec. 10. Salaries of state chemist, deputies and clerks\n\nSalaries ... shall not be reduced.\n\nSec. t{. "
            "Effective date\n\nThe provisions of this act shall become effective from and after December 31, 1978.",
            dt.date(1979, 1, 1),
        ),
        # Laws 1947, ch. 75, sec. 17: a section added to the 1939 Code dates the act
        (
            "Sec. 17. Article 10, chapter 56, Arizona Code of 1939, is amended by adding section 56-1007j, to read:\n\n"
            "56-1007j. EFFECTIVE DATE. Unless otherwise specifically provided herein, provisions of this Act shall become "
            "effective from and after June 30, 1947.",
            dt.date(1947, 7, 1),
        ),
    ],
)
def test_an_effective_date_run_into_the_last_unit(last, expected):
    eff = _eff("Sec. 1. Section 1-101, Arizona Revised Statutes, is amended to read:\n\n1-101. x", last)
    assert (eff.kind, eff.date) == ("stated", expected)


def test_a_session_laws_own_effective_date_quoted_in_an_amendment_is_not_the_acts():
    eff = _eff(
        "Sec. 1. Laws 2015, chapter 5, section 3 is amended to read:\n\nSec. 3. Effective date\n\nThis act is effective "
        "from and after December 31, 2016."
    )
    assert (eff.kind, eff.date) == ("general", GENERAL)


@pytest.mark.parametrize(
    "unit,applies_from",
    [
        # Laws 1978, ch. 112: the clause's retroactive date is not the act's effective date
        (
            "Sec. 3. Effective date; retroactivity The provisions of this act shall become effective retroactive to the "
            "tax year beginning from and after December 31, 1977.",
            dt.date(1978, 1, 1),
        ),
        # Laws 2008, ch. 43, sec. 3: effective September 1, 2008, retroactively where the general date is later
        (
            "Sec. 3. Effective date; conditional retroactivity This act is effective from and after August 31, 2008, "
            "except that if the general effective date for legislation passed in the forty-eighth Legislature, second "
            "regular session is after September 1, 2008 this act applies retroactively to from and after August 31, 2008.",
            dt.date(2008, 9, 1),
        ),
    ],
)
def test_a_retroactive_clause_under_a_compound_heading_is_the_acts_applies_from(unit, applies_from):
    units = [acts.classify_unit(acts.Unit(number="3", kind="", text=unit))]
    eff = acts.parse_effective(units, dt.date(2008, 9, 26), None, [])
    assert (eff.kind, eff.date, eff.applies_from) == ("general", dt.date(2008, 9, 26), applies_from)


def test_a_condition_on_a_part_of_the_act_is_not_the_acts():
    # Laws 1956, ch. 76, sec. 2: the condition is on teacher exchanges with a foreign teacher, not on the act
    eff = _eff(
        "Sec. 2. CONDITIONAL EFFECTIVE DATE OF FOREIGN TEACHER EXCHANGE. The authorization of teacher exchange agreements "
        "involving exchange with a foreign teacher or professor pursuant hereto, shall be conditioned and effective only "
        "upon amendment of the constitution of the state of Arizona"
    )
    assert (eff.kind, eff.date) == ("general", GENERAL)


def test_a_code_section_making_the_act_operative_on_a_finding_is_a_condition():
    # Laws 1954, ch. 7, sec. 1 adds 57-115f
    eff = _eff(
        "Section 1. Article 1, chapter 57, Arizona Code of 1939, is amended by adding section 57-115f, to read:\n\n"
        "57-115f. EFFECTIVE DATE. The provisions of this Act shall become operative when the Arizona game and fish "
        "commission finds that under the laws of the state of California substantially similar licenses ..."
    )
    assert (eff.kind, eff.date) == ("conditional", None)


def test_a_conditional_enactment_of_a_named_part_stays_a_conditional_unit():
    # 1997 Prop. 203, sec. 5 (the OCR's strike-through marks kept)
    (u,) = [
        acts.classify_unit(
            acts.Unit(
                number="5",
                kind="",
                text="Sec. 5. Conditional enactment of ~~adoption~~ of the federal poverty guidelines level for AHCCCS "
                "eligibility.\n\nSection 4 of this act ~~does~~ not become effective ~~unless~~ the Health Care Financing "
                "Administration of the United States Department of Health and Human Services grants a waiver",
            )
        )
    ]
    assert u.kind == "conditional"


def test_a_plain_heading_over_a_retroactive_sentence_dates_the_act_back():
    # Laws 1974, ch. 72, sec. 4. Until 2026-12 a plain "Effective date" heading left this sentence read as the act's
    # stated date; the heading does not change what the sentence says, so it is the act's retroactivity, as under
    # "Effective date; retroactivity" (1978 ch. 112): the general date, applying from January 2, 1974
    units = [
        acts.classify_unit(
            acts.Unit(
                number="4",
                kind="",
                text="Sec. 4. Effective date\nThis act shall become effective retroactive from and after January 1, 1974.",
            )
        )
    ]
    eff = acts.parse_effective(units, dt.date(1974, 8, 9), None, [])
    assert (eff.kind, eff.date, eff.applies_from) == ("general", dt.date(1974, 8, 9), dt.date(1974, 1, 2))


def test_a_retroactive_sentence_dated_after_the_general_date_is_left_as_read():
    # the guard: a made-up date after the general effective date is the act's stated date, as before
    units = [
        acts.classify_unit(
            acts.Unit(
                number="4",
                kind="",
                text="Sec. 4. Effective date\nThis act shall become effective retroactive from and after December 31, 1974.",
            )
        )
    ]
    eff = acts.parse_effective(units, dt.date(1974, 8, 9), None, [])
    assert (eff.kind, eff.date, eff.applies_from) == ("stated", dt.date(1975, 1, 1), None)


def test_1978_ch_50_applies_from_the_start_of_the_year():
    # Laws 1978, ch. 50, sec. 2
    units = [
        acts.classify_unit(
            acts.Unit(
                number="2",
                kind="",
                text="Sec. 2. Effective date\nThe provisions of this act "
                "shall become effective retroactive to from and after December 31, 1977.",
            )
        )
    ]
    eff = acts.parse_effective(units, dt.date(1978, 9, 3), None, [])
    assert (eff.kind, eff.date, eff.applies_from) == ("general", dt.date(1978, 9, 3), dt.date(1978, 1, 1))


def _conditional(clause: str) -> tuple[acts.ActEffective, dict[str, acts.Change]]:
    changes = {
        n: acts.Change(act_section=n, action="amend", section=s) for n, s in [("1", "41-101"), ("2", "41-102"), ("3", "41-104")]
    }
    units = [acts.classify_unit(acts.Unit(number="9", kind="", text=f"Sec. 9. Conditional enactment\n\n{clause}"))]
    return acts.parse_effective(units, GENERAL, None, list(changes.values())), changes


UNLESS = "shall not become effective unless the voters approve the amendment to article IX, Constitution of Arizona."


def test_a_condition_on_a_statute_as_amended_by_a_section_holds_the_other_sections_it_names():
    eff, c = _conditional(
        f"Section 41-104, Arizona Revised Statutes, as amended by § 3 of this act, and § 1 of this act {UNLESS}"
    )
    assert eff.kind != "conditional"
    assert {n for n, x in c.items() if x.eff_kind == "conditional"} == {"1", "3"}


def test_a_condition_on_the_act_except_a_section_spares_that_section():
    eff, c = _conditional(f"The provisions of this act, except § 3 of this act, {UNLESS}")
    assert eff.kind == "conditional"
    assert (c["3"].eff_kind, c["3"].eff_date) == ("general", GENERAL)
    assert c["1"].eff_kind is None and c["2"].eff_kind is None  # they take the act's condition


def test_a_section_named_after_the_verb_is_the_condition_not_the_subject():
    eff, c = _conditional("This act shall not become effective unless the voters approve § 3 of this act.")
    assert eff.kind == "conditional"
    assert all(x.eff_kind is None for x in c.values())


def test_a_subject_naming_sections_in_both_forms_holds_all_of_them():
    eff, c = _conditional(f"Sections 1 and 2 of this act and § 3 of this act {UNLESS}")
    assert eff.kind != "conditional"
    assert {n for n, x in c.items() if x.eff_kind == "conditional"} == {"1", "2", "3"}


def test_a_section_the_act_excepts_without_of_this_act_is_the_acts_own():
    # Laws 1972, ch. 87, sec. 118
    eff, c = _conditional(
        "The provisions of this act except for the provisions of section 3, shall not become effective until the "
        "constitution of Arizona is amended by vote of the people to abolish the corporation commission. The provisions of "
        "section 3 of this act shall become effective as provided by law."
    )
    assert eff.kind == "conditional"
    assert (c["3"].eff_kind, c["3"].eff_date) == ("general", GENERAL)
