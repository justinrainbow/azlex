"""Units the splitter cut inside the text an act section adds, at a "Section N." of that text, are put back into that
act section (``acts.fold_added_text``), and only where every condition holds."""

from azlex_tools.session_laws import acts

_HOST_1981 = (
    "Sec. 2. The Arizona Revised Statutes are amended by adding a new title 15, to read:\n"
    "TITLE 15 EDUCATION\nCHAPTER 1.—GENERAL PROVISIONS\n15-101. Definitions\nIn this title ..."
)
_INNER_1981 = (
    "++SECTION 1. The commission shall adopt bylaws for the conduct of its business.++\n"
    "15-1626. General powers and duties of the board\nA. The board shall ..."
)


def _u(number: str, text: str, page: int = 1) -> acts.Unit:
    return acts.Unit(number=number, text=text, pages=[page])


def _nums(units: list[acts.Unit]) -> list[str]:
    return [u.number for u in units]


def test_a_unit_cut_at_a_section_of_the_added_title_goes_back_into_the_act_section():
    """Laws 1981, ch. 1: sec. 2 adds title 15; the splitter cut it at "SECTION 1. The commission shall adopt bylaws"."""
    units = [
        _u("1", "Section 1. Repeal\nTitle 15, Arizona Revised Statutes, is repealed."),
        _u("2", _HOST_1981, 39),
        _u("1", _INNER_1981, 42),
        _u("3", "Sec. 3. Section 11-532, Arizona Revised Statutes, is amended to read:\n11-532. Powers", 219),
    ]
    folded = acts.fold_added_text(units)
    assert _nums(folded) == ["1", "2", "3"]
    assert "15-1626. General powers" in folded[1].text
    assert folded[1].pages == [39, 42]
    adds = {c.section for c in acts.parse_act("", folded).changes if c.action == "add"}
    assert {"15-101", "15-1626"} <= adds


def test_an_agreement_s_sections_before_the_act_s_own_of_those_numbers_are_folded_and_the_act_s_kept():
    """Laws 1995, ch. 132: sec. 3's new title 28 holds an agreement whose "Section 4." to "Section 8." come before the
    act's own secs. 4 to 8; the repeated numbers are the act's own, so the openings decide."""
    units = [
        _u("1", "Section 1. Repeal\nTitles 2, 18 and 28, Arizona Revised Statutes, are repealed."),
        _u("3", "Sec. 3. Arizona Revised Statutes is amended by adding a new title 28, to read:\n28-101. Definitions"),
        _u("1", "Section 1. As used in this agreement: (a) ..."),
        _u("4", "Section 4. Vehicle laws and regulations. This agreement does not authorize ..."),
        _u("1", "++Section 1. If appropriations are made available ...\n28-7701. Definitions\nIn this article ...++"),
        _u("4", "Sec. 4. Title 38, chapter 3, Arizona Revised Statutes, is amended by adding article 10, to read:"),
        _u("5", "Sec. 5. Title 41, chapter 12, article 3, Arizona Revised Statutes, is amended by adding section 41-1722"),
    ]
    folded = acts.fold_added_text(units)
    assert _nums(folded) == ["1", "3", "4", "5"]
    assert "28-7701. Definitions" in folded[1].text
    assert folded[2].text.startswith("Sec. 4. Title 38")


def test_a_run_not_ending_at_the_act_s_next_section_is_left_as_split():
    units = [_u("1", "Section 1. Repeal"), _u("2", _HOST_1981), _u("1", _INNER_1981), _u("5", "Sec. 5. Section 23-235")]
    assert _nums(acts.fold_added_text(units)) == ["1", "2", "1", "5"]


def test_a_run_repeating_no_number_is_left_as_split():
    units = [_u("2", _HOST_1981), _u("7", "Section 7. Restrictions. Any jurisdiction ..."), _u("3", "Sec. 3. Section 11-532")]
    assert _nums(acts.fold_added_text(units)) == ["2", "7", "3"]


def test_a_unit_after_an_act_section_adding_no_title_chapter_or_article_is_left_as_split():
    host = "Sec. 2. Section 15-101, Arizona Revised Statutes, is amended to read:\n15-101. Definitions"
    units = [_u("1", "Section 1. Repeal"), _u("2", host), _u("1", _INNER_1981), _u("3", "Sec. 3. Section 11-532")]
    assert _nums(acts.fold_added_text(units)) == ["1", "2", "1", "3"]


def test_an_act_section_s_own_opening_ends_the_run():
    """A "Sec. N." opening is the act's own section, whatever its number: the run stops there, and a run stopping
    anywhere but the act's next section is not folded."""
    units = [
        _u("2", _HOST_1981),
        _u("1", _INNER_1981),
        _u("2", "Sec. 2. Section 15-101, Arizona Revised Statutes, is amended to read:"),
        _u("3", "Sec. 3. Section 11-532"),
    ]
    assert _nums(acts.fold_added_text(units)) == ["2", "1", "2", "3"]
