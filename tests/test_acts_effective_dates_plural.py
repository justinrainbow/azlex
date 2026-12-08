"""A unit headed "Effective dates" (plural) is the act's effective-date clause (review of v2026.12.06p)."""

from azlex_tools.session_laws import acts


def test_a_section_list_reads_ocr_ones_and_a_long_range():
    # 1986 ch. 368 sec. 155: "II" is 11; 1997 ch. 1 sec. 506: 449 sections in one range
    got = acts._act_section_numbers("Sections 5, 10, II, 12 and 34 through 36 of this act are effective")
    assert got == ["5", "10", "11", "12", "34", "35", "36"]
    assert acts._act_section_numbers("Sections | and 2 of this act are effective retroactively") == ["1", "2"]
    assert len(acts._act_section_numbers("Sections 1 through 449 and 451 through 505 of this act")) == 504


def test_the_plural_heading_is_an_effective_date_clause_but_not_beside_a_delayed_repeal():
    vocab = dict(acts._VOCAB)["effective_date"]
    assert vocab.match("Effective dates") and vocab.match("Delayed effective dates") and vocab.match("Effective date")
    assert vocab.match("Effective dates; retroactivity")
    # 1993 6th s.s. ch. 1 sec. 53 also repeals a section: left as it was read
    assert not vocab.match("Delayed effective dates; delayed repeal")


def test_a_conditional_clause_naming_the_acts_sections_by_number_alone():
    m = acts._BARE_SECTION_LIST.match("Sections 52, 55, 56 and 80 do not become effective unless H.B. 2308 is enacted")
    assert m and m.group(1) == "52, 55, 56 and 80"
    # a statute's number is not an act section's
    assert not acts._BARE_SECTION_LIST.match("Sections 8-241 and 8-250 do not become effective unless")


def test_a_unit_amending_a_session_laws_transfer_section_restates_it():
    # 1998 ch. 276 sec. 6: the renumberings are Laws 1997, chapter 220's, not this act's
    assert acts._AMENDS_SESSION_LAW.match("Laws 1997, chapter 220, section 56 is amended to read: Sec. 56. Transfer and renumber")
    assert acts._AMENDS_SESSION_LAW.match("Laws 1997, second special session, chapter 4, section 44 is amended to read:")
    assert not acts._AMENDS_SESSION_LAW.match(
        "Section 8-241, Arizona Revised Statutes, is transferred and renumbered as section 8-341"
    )


def test_a_restated_transfer_section_that_gives_a_new_day_is_the_acts_own():
    # 1997 2nd s.s. ch. 4 sec. 44: new language is printed in capitals
    unit = acts.Unit(
        number="44",
        kind="",
        text="Sec. 44. Laws 1997, chapter 220, section 59 is amended to read:\n\nSec. 59. Transfer and renumber\n\n"
        "BEGINNING ON JULY 1, 1998, title 8, chapter 2, articles 6 and 7, Arizona Revised Statutes, are transferred and "
        "renumbered for placement in title 8, chapter 3, the first number being replaced by the second number as "
        "follows: 8-271 as 8-351, 8-272 as 8-352, 8-273 as 8-353.",
    )
    assert acts._restated_from(unit).group(1) == "JULY 1, 1998"  # pyright: ignore[reportOptionalMemberAccess]
    plain = acts.Unit(number="6", kind="", text=unit.text.replace("BEGINNING ON JULY 1, 1998, title", "Title"))
    assert acts._restated_from(plain) is None


def test_what_a_provision_applies_to_is_not_when_it_takes_effect():
    # 1978 ch. 19, 1999 ch. 250; a clause with a day of its own is still one
    assert acts._APPLIES_TO.search(
        "The provisions of sections 1, 2 and 3 of this act shall be applicable only to causes of action accruing on or "
        "after the effective date of this act"
    )
    assert acts._APPLIES_TO.search(
        "Sections 12 and 14 of this act apply to any tax liability arising on or after the effective date"
    )
    assert not acts._APPLIES_TO.search("The provisions of section 4 of this act shall become effective January 1, 1979")
    assert acts._BY_LAW.search("Section 30 of this act is effective as otherwise provided by law")
    assert acts._BY_LAW.search("Section 25 of this act is effective on the general effective date")
