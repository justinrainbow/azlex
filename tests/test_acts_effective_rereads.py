"""An effective date the OCR mangled ("October 1, 976"; "June 30," with the year lost) is taken from the two
vision-model readings of the clause's page, only where both readers give the same date and the OCR's clause agrees
in what it still shows; the readings are the real ones, cut to the clause (tests/fixtures/vlm_effective)."""

import datetime as dt
from pathlib import Path

from azlex_tools.session_laws import acts

ROOT = Path("tests/fixtures/vlm_effective")


def _act(units: list[tuple[str, str, list[int]]], general: dt.date) -> tuple[acts.ParsedAct, list[acts.Unit]]:
    us = [acts.classify_unit(acts.Unit(number=n, kind="", text=t, pages=p)) for n, t, p in units]
    return acts.parse_act("", us, general), us


AMEND = "Sec. {n}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. Text"

# Laws 1985, ch. 313, sec. 18 as the OCR has it (the year after "June 30," lost)
CH313 = (
    "Sec. 18. Delayed effective dates\n\nA. Section 5 of this act is effective from and after December 31,\n1986. "
    "1987.\nB. Section 7 of this act is effective from and after June 30,\nApproved by the Governor, May 10, 1985."
)


def test_a_year_the_ocr_lost_is_the_readers_and_not_the_sessions():
    general = dt.date(1985, 8, 7)
    parsed, units = _act(
        [("5", AMEND.format(n=5, s="36-557"), [1100]), ("7", AMEND.format(n=7, s="36-558"), [1101]), ("18", CH313, [1109, 1110])],
        general,
    )
    sec7 = next(c for c in parsed.changes if c.section == "36-558")
    assert (sec7.eff_kind, sec7.eff_date) == ("stated", None)  # the OCR alone
    got = acts.effective_rereads(parsed, units, "20907", general, root=ROOT)
    sec7 = next(c for c in got.changes if c.section == "36-558")
    assert (sec7.eff_kind, sec7.eff_date, sec7.eff_uncertain) == ("stated", dt.date(1987, 7, 1), False)
    assert sec7.eff_clause == "Section 7 of this act is effective from and after June 30, 1987."
    assert (sec7.basis or "").endswith("effective date read by deepseek-ocr-2+glm-ocr")
    sec5 = next(c for c in got.changes if c.section == "36-557")
    assert sec5.eff_date == dt.date(1987, 1, 1) and "read by" not in (sec5.basis or "")  # dated by the OCR: untouched


def test_a_mangled_year_is_read():
    # Laws 1975, ch. 169, sec. 5: "October 1, 976"
    general = dt.date(1975, 9, 12)
    parsed, units = _act(
        [
            ("2", AMEND.format(n=2, s="43-1022"), [900]),
            (
                "5",
                "Sec. 5. Effective dates; exceptions\nA. Subject to the provisions of subsection B of this section, the "
                "provisions of this act shall become effective as provided by law.\n; B. Section 2 of this act shall become "
                "effective on October 1, 976.\nd by the Governor ~ June 16, 1975",
                [905, 906],
            ),
        ],
        general,
    )
    got = acts.effective_rereads(parsed, units, "20955", general, root=ROOT)
    (c,) = got.changes
    assert (c.eff_kind, c.eff_date) == ("stated", dt.date(1976, 10, 1))


def test_readers_that_disagree_change_nothing():
    general = dt.date(1985, 8, 7)
    parsed, units = _act([("7", AMEND.format(n=7, s="36-558"), [1101]), ("18", CH313, [1109])], general)
    got = acts.effective_rereads(parsed, units, "99999", general, root=ROOT)  # 1987 against 1988
    (c,) = got.changes
    assert (c.eff_kind, c.eff_date) == ("stated", None)


def test_readers_that_contradict_the_legible_ocr_change_nothing():
    assert not acts._legible_agrees("Section 7 of this act is effective from and after June 30,", "Section 8 of this act ...")
    assert not acts._legible_agrees("effective from and after June 30,", "effective from and after July 30, 1987.")
    assert acts._legible_agrees("effective duly 1, 1977.", "effective July 1, 1977.")  # no month legible


# Laws 1977, ch. 174, sec. 10 as the OCR has it: "5" for the 6 the page prints (node 20936 p. 1246), and the date mangled
CH174 = (
    "Sec. 10. Effective date\n\nThe provisTons of sections 2, 3, 5 and 7 of this act shell become effective from and "
    "after Decembes 31, 1578.\n\nApproved by the Governor - June 7, 1977"
)


def test_two_readers_correct_one_misread_section_number_in_the_list():
    general = dt.date(1977, 8, 27)
    parsed, units = _act(
        [(n, AMEND.format(n=n, s=s), [1240]) for n, s in [("2", "28-304"), ("5", "42-613"), ("6", "42-646")]]
        + [("10", CH174, [1246])],
        general,
    )
    before = {c.act_section: (c.eff_kind, c.eff_date) for c in parsed.changes}
    assert before == {"2": ("stated", None), "5": ("stated", None), "6": (None, None)}
    got = acts.effective_rereads(parsed, units, "20936", general, root=ROOT)
    by = {c.act_section: c for c in got.changes}
    assert (by["2"].eff_kind, by["2"].eff_date) == ("stated", dt.date(1979, 1, 1))
    assert (by["6"].eff_kind, by["6"].eff_date) == ("stated", dt.date(1979, 1, 1))  # the readers' 6
    assert (by["5"].eff_kind, by["5"].eff_date) == (None, None)  # back to the act's date
    assert "section 6 over the OCR's 5" in (by["6"].basis or "") and "section 6 over the OCR's 5" in (by["5"].basis or "")


OCR174 = "The provisTons of sections 2, 3, 5 and 7 of this act shell become effective from and after Decembes 31, 1578."
READ = "The provisions of sections 2, 3, 6 and 7 of this act shall become effective from and after December 31, 1978."


def test_the_overrule_needs_one_listed_digit_and_two_readers_alike():
    assert acts._digit_overrule(OCR174, [READ, READ.replace(", ", ",") + " 5 6 7 8 9"]) == ("5", "6")
    two = READ.replace("2, 3, 6", "2, 4, 6")  # two positions differ from the OCR's
    assert acts._digit_overrule(OCR174, [two, two]) is None
    unlisted = READ.replace("3, 6", "3, 9")  # 5 for 9: not a listed confusion
    assert acts._digit_overrule(OCR174, [unlisted, unlisted]) is None
    assert acts._digit_overrule(OCR174, [READ, READ.replace("1978", "1979")]) is None  # the readers differ


def test_a_retroactive_date_the_ocr_mangled_is_read():
    # Laws 1988, ch. 6, sec. 7: "LAly 1, 1988"; DeepSeek's reading of the page runs into one paragraph
    general = dt.date(1988, 9, 30)
    parsed, units = _act(
        [(n, AMEND.format(n=n, s=s), [70]) for n, s in [("2", "41-2365"), ("3", "41-2373")]]
        + [
            (
                "7",
                "Sec. 7. Retroactivity\n\nSections 2, 3 and 4 of this act are retroactively effective to LAly 1, 1988.\n\n"
                "Approved by the Governor, February 26, 1988.",
                [71, 72],
            )
        ],
        general,
    )
    assert {(c.eff_kind, c.eff_date) for c in parsed.changes} == {("retroactive", None)}
    got = acts.effective_rereads(parsed, units, "20911", general, root=ROOT)
    assert {(c.eff_kind, c.eff_date, c.eff_uncertain) for c in got.changes} == {("retroactive", dt.date(1988, 7, 1), False)}
    assert all((c.basis or "").endswith("effective date read by deepseek-ocr-2+glm-ocr") for c in got.changes)


def test_an_act_retroactive_except_for_a_section_applies_from_its_date():
    # Laws 2021, ch. 413, sec. 30: A dates the act back, B the one section
    units = [
        acts.classify_unit(acts.Unit(number="4", kind="", text=AMEND.format(n=4, s="28-2007"))),
        acts.classify_unit(
            acts.Unit(
                number="30",
                kind="",
                text="Sec. 30. Retroactivity\n\nA. Except as provided in subsection B of this section, this act applies "
                "retroactively to from and after June 30, 2021.\n\nB. Section 28-2007, Arizona Revised Statutes, as amended "
                "by this act, applies retroactively to from and after June 29, 2021.",
            )
        ),
    ]
    change = acts.Change("4", "amend", section="28-2007")
    eff = acts.parse_effective(units, dt.date(2021, 9, 29), None, [change])
    assert (eff.kind, eff.applies_from) == ("general", dt.date(2021, 7, 1))
    assert (change.eff_kind, change.eff_date) == ("retroactive", dt.date(2021, 6, 30))


def test_a_date_subject_to_the_acts_condition_is_uncertain():
    # Laws 1985, ch. 304, secs. 16-17 as both readers give sec. 17: the act waits on a constitutional amendment
    units = [
        acts.classify_unit(acts.Unit(number="3", kind="", text=AMEND.format(n=3, s="40-202"))),
        acts.classify_unit(
            acts.Unit(
                number="16",
                kind="",
                text="Sec. 16. Conditional enactment\n\nThis act shall not become effective unless the Constitution of "
                "Arizona is amended by vote of the people at the next regular general election.",
            )
        ),
        acts.classify_unit(
            acts.Unit(
                number="17",
                kind="",
                text="Sec. 17. Effective date\n\nSubject to the provision of section 16 of this act, the provisions of "
                "sections 1 through 15 of this act are effective from and after January 1, 1987.",
            )
        ),
    ]
    change = acts.Change("3", "amend", section="40-202")
    eff = acts.parse_effective(units, dt.date(1985, 8, 7), None, [change])
    assert eff.kind == "conditional"
    assert (change.eff_kind, change.eff_date, change.eff_uncertain) == ("stated", dt.date(1987, 1, 2), True)


def _retro(clause_sec: str, clause: str, amended: list[tuple[str, str]], general: dt.date) -> dict[str | None, tuple]:
    units = [acts.classify_unit(acts.Unit(number=n, kind="", text=AMEND.format(n=n, s=s))) for n, s in amended]
    units.append(acts.classify_unit(acts.Unit(number=clause_sec, kind="", text=clause)))
    changes = [acts.Change(n, "amend", section=s) for n, s in amended]
    acts.parse_effective(units, general, None, changes)
    return {c.act_section: (c.eff_kind, c.eff_date, c.eff_uncertain) for c in changes}


def test_a_retroactive_date_years_after_the_act_is_not_taken():
    # Laws 1993, ch. 18, sec. 4 as the OCR has it ("1998"; the page prints 1993): no date, for the readings to give
    got = _retro(
        "4",
        "Sec. 4. Retroactivity\n\nSections 1 and 2 of this act are effective retroactively to July 1, 1998.",
        [("1", "41-2993.01"), ("2", "41-3003.01")],
        dt.date(1993, 7, 17),
    )
    assert set(got.values()) == {("retroactive", None, True)}
    # a date a little after the general date is kept as printed (1993 ch. 77 sec. 31 C: September 1, 1993)
    got = _retro(
        "31",
        "Sec. 31. Retroactivity\n\nC. Section 24 of this act is effective retroactively to September 1, 1993.",
        [("24", "49-455")],
        dt.date(1993, 7, 17),
    )
    assert got["24"] == ("retroactive", dt.date(1993, 9, 1), False)


def test_a_delayed_date_under_a_retroactivity_heading_is_stated():
    # Laws 1987, ch. 352, sec. 5
    got = _retro(
        "5",
        "Sec. 5. Retroactivity :\n\nA. Section 1 of this act is effective retroactively to midnight June 30, 1982.\n\nB. "
        "Section 2 of this act is effective retroactively to midnight June 30, 1987.\n\nC. Section 3 of this act is "
        "effective from and after September 30,\n1987.",
        [("1", "42-1307"), ("2", "42-1315"), ("3", "42-1315")],
        dt.date(1987, 8, 18),
    )
    assert got["1"] == ("retroactive", dt.date(1982, 6, 30), False)
    assert got["3"] == ("stated", dt.date(1987, 10, 1), False)


def test_a_date_before_the_general_date_under_the_heading_stays_retroactive():
    # Laws 2016, ch. 13, sec. 4 as the OCR reads it ("rewoactively"): July 1 is before the general date
    got = _retro(
        "4",
        "Sec. 4. Retroactivity\n\nSections 1 and 2 of this act are effective rewoactively to July 1, 2016.",
        [("1", "41-3016.10"), ("2", "41-3024.09")],
        dt.date(2016, 8, 6),
    )
    assert set(got.values()) == {("retroactive", dt.date(2016, 7, 1), False)}


# Laws 2017, ch. 76, secs. 19 and 22 (abridged): a delayed repeal on one of two dated conditions, named in the act's
# retroactivity clause
CH76_19 = (
    "Sec. 19. Delayed repeal\n\nSection 35-319, Arizona Revised Statutes, is repealed:\n\n1. From and after August 6, "
    "2016, if the amendments to article X, section 7, Constitution of Arizona, and article XI, Constitution of Arizona, "
    "are not approved by a vote of the people at the special election conducted on May 17, 2016.\n\n2. From and after "
    "June 30, 2025, if the amendments to article X, section 7, Constitution of Arizona, and article XI, Constitution of "
    "Arizona, are approved by a vote of the people at the special election conducted on May 17, 2016."
)


def test_a_delayed_repeal_on_two_dated_conditions_is_conditional_and_not_retroactive():
    general = dt.date(2017, 8, 9)
    parsed, _ = _act(
        [
            ("4", "Sec. 4. Repeal\n\nSection 28-2055, Arizona Revised Statutes, is repealed.", [1]),
            ("19", CH76_19, [2]),
            (
                "22",
                "Sec. 22. Retroactivity\n\nSections 4 and 19 of this act apply retroactively to from and after August 5, 2016.",
                [3],
            ),
        ],
        general,
    )
    sec4 = next(c for c in parsed.changes if c.section == "28-2055")
    assert (sec4.eff_kind, sec4.eff_date) == ("retroactive", dt.date(2016, 8, 6))
    sec19 = next(c for c in parsed.changes if c.section == "35-319")
    assert (sec19.eff_kind, sec19.eff_date, sec19.eff_uncertain) == ("conditional", None, True)
    assert (sec19.eff_clause or "").startswith("repealed: 1. From and after August 6, 2016, if the amendments")
