"""A list of the act's own sections that names "sections" again inside it, read whole; a session law's section beside
it is not one of the act's."""

import pytest

from azlex_tools.session_laws import acts


@pytest.mark.parametrize(
    "clause, want",
    [
        # 1997 ch. 183 sec. 27
        (
            "Because certain sections of this act amend sections of the Arizona Revised Statutes as amended by Senate Bill"
            " 1009 (title 28 rewrite; conforming legislation), sections 3 through 17 and sections 23 and 24 of this act are"
            " effective from and after September 30, 1997 only if Senate Bill 1009 ... is enacted into law.",
            [str(n) for n in range(3, 18)] + ["23", "24"],
        ),
        # 1990 ch. 233 sec. 17
        ("Sections 1 through 11 and section 15 of this act are effective from and after June 30, 1991.",
         [str(n) for n in range(1, 12)] + ["15"]),
        # 1951 ch. 18 sec. 4
        ("Section 3 and section 9 of this Act shall not apply to any of the following classes", ["3", "9"]),
        # 2001 ch. 292 sec. 4: section 7 is of Laws 2000, chapter 194
        ("Section 49-511, Arizona Revised Statutes, as amended by Laws 2000, chapter 194, section 7 and section 3 of this"
         " act, does not become effective unless", ["3"]),
        # 1927 4th s.s. ch. 2 sec. 4: an act in chapters names its own section so
        ("until demand is made as provided in Chapter 1, Section 12 of this act, and", ["12"]),
    ],
)  # fmt: skip
def test_act_section_lists(clause, want):
    assert acts._act_section_numbers(clause) == want
