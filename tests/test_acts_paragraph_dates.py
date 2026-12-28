"""A date the OCR put in the paragraph after its verb ("is repealed on\n\nJanuary 1, 1994.") dates the change."""

import datetime as dt

from azlex_tools.session_laws import acts


def _changes(number: str, text: str) -> list[acts.Change]:
    return acts.parse_unit_changes(acts.classify_unit(acts.Unit(number=number, text=text)))


def test_a_delayed_repeal_whose_date_is_in_the_next_paragraph_takes_it():
    """1988 ch. 237 sec. 21, as its act unit holds it."""
    (c,) = _changes(
        "21",
        "Sec. 21. Delayed repeal Title 15, chapter 11, Arizona Revised Statutes, is repealed on\n\nJanuary 1, 1994.\n\n"
        "Approved by the Governor, June 21, 1988.\n\nFiled in the Office of the Secretary of State, June 22, 1988.",
    )
    assert (c.action, c.scope_title, c.scope_chapter) == ("repeal", "15", "11")
    assert (c.eff_kind, c.eff_date) == ("stated", dt.date(1994, 1, 1))


def test_a_repeal_whose_date_is_broken_after_its_day_takes_the_year_from_the_next_paragraph():
    """2001 ch. 267 sec. 3: "is repealed from and after December 31,\n\n2007."."""
    (c,) = _changes(
        "3",
        "Sec. 3. Delayed repeal\n\nSection 41-1292, Arizona Revised Statutes, is repealed from and after December 31,\n\n2007.",
    )
    assert (c.action, c.section, c.eff_kind, c.eff_date) == ("repeal", "41-1292", "stated", dt.date(2008, 1, 1))


def test_an_amendment_from_and_after_a_date_the_ocr_led_with_a_dash():
    """1997 ch. 79 sec. 11: "is amended effective from and after\n\n- December 31, 1997 to read:"."""
    (c,) = _changes(
        "11",
        "Sec. 11. Section 12-120.31, Arizona Revised Statutes, is amended effective from and after\n\n- December 31, 1997"
        " to read:\n\n12-120.31. Fees and costs; distribution\n\nA. Fees and costs in the court of appeals",
    )
    assert (c.action, c.section, c.eff_kind, c.eff_date) == ("amend", "12-120.31", "stated", dt.date(1998, 1, 1))


def test_a_renumbering_sentence_broken_after_a_comma_keeps_the_renumbering_readers_rows():
    """2011 ch. 1 sec. 56: the paragraph break after a comma is not joined, so the four renumbers stay the renumbering
    sentence reader's, basis and placement as before."""
    unit = acts.Unit(
        number="56",
        text="Sec. 56. Transfer and renumber\n\nSections 41-1561, 41-1562, 41-1563 and 41-1564, Arizona Revised Statutes,"
        " are transferred and renumbered for placement in title 41, chapter 10, article 6,\n\nArizona Revised Statutes,"
        " as added by this act, as sections 41-1552, 41-1552.01, 41-1552.02 and 41-1552.03, respectively.",
    )
    got = [(c.section, c.new_number, c.basis, c.scope_chapter, c.scope_article) for c in acts.parse_act("", [unit]).changes]
    assert got == [
        ("41-1561", "41-1552", "renumbering sentence", "10", "6"),
        ("41-1562", "41-1552.01", "renumbering sentence", "10", "6"),
        ("41-1563", "41-1552.02", "renumbering sentence", "10", "6"),
        ("41-1564", "41-1552.03", "renumbering sentence", "10", "6"),
    ]


def test_the_acts_closing_lines_are_not_read_into_its_last_sentence():
    """A first paragraph ending on a date's lead-in is not joined to the signature line after it."""
    unit = acts.classify_unit(
        acts.Unit(
            number="6",
            text="Sec. 6. Section 1-101, Arizona Revised Statutes, is repealed on\n\nApproved March 21st, 1919,",
        )
    )
    assert "Approved" not in acts._operative(unit)
