"""_applies_sentences finds what _APPLIES_SENTENCE.finditer finds (every act unit of v2026.12.10 gave the same 7,209
sentences), without retrying the pattern from every position of a long unit."""

import time

import pytest

from azlex_mcp import store

CASES = [
    "This act applies retroactively to taxable years beginning from and after December 31, 2005.",
    "Sec. 3. Retroactivity. This act applies retroactively to from and after June 30, 2019. Sec. 4. Other.",
    "A; b; the provisions of this act apply to taxable years beginning from and after December 31, 2020; and c.",
    "Definitions; applies to the department. Then: this act applies from and after July 1, 2021. Then more.",
    "Retroactive application. The tax applies to tax periods beginning after 2015",  # no closing period
    "applies to everyone. applies from today. retroactively applied. nothing here.",  # the words first, three times
    "no words here at all. none here either.",
    "x" * 3000 + " this act applies from and after May 1, 2020. " + "y" * 3000,
    "first; second. third applies to; fourth. fifth applies from now; sixth; seventh.",
    "Mapplies to is not a word start. Reapplies from there. supply to them. it applies to taxable years.",
    "",
]


@pytest.mark.parametrize("text", CASES)
def test_the_sentences_are_the_patterns(text):
    assert list(store._applies_sentences(text)) == [m[0] for m in store._APPLIES_SENTENCE.finditer(text)]


def test_a_long_unit_with_few_stops_is_quick():
    text = ", ".join(["the department shall adopt rules relating to the fund"] * 4000) + ". This act applies from 2020."
    t = time.perf_counter()
    got = list(store._applies_sentences(text))
    assert time.perf_counter() - t < 0.5
    assert got == [" This act applies from 2020."]
