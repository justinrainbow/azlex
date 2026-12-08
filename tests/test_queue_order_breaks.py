"""The order check behind ``scripts/review/queue_order_breaks.py``: an act takes up its sections in the order of their
numbers, so a number off the act's rising run is a likely misreading. Cases are real acts' rows."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "review"))

from queue_order_breaks import breaks, title_pairs  # noqa: E402


def test_a_misread_title_between_two_sections_of_one_title():
    # Laws 1978 ch. 201 secs. 120-123: "Section 18-911" is 13-911
    seq = [(120, "13-908"), (121, "18-911"), (122, "13-1002"), (123, "13-1003")]
    assert breaks(seq) == [(121, "18-911", (120, "13-908"), (122, "13-1002"))]


def test_two_misreadings_in_a_row_do_not_hide_each_other():
    # Laws 1978 ch. 201 secs. 233-236: 18-3619 and 18-3620 are 13-3619 and 13-3620
    seq = [(232, "13-3617"), (233, "13-3618"), (234, "18-3619"), (235, "18-3620"), (236, "13-3621"), (237, "13-3622")]
    assert [(n, s, b, a) for n, s, b, a in breaks(seq)] == [
        (234, "18-3619", (233, "13-3618"), (236, "13-3621")),
        (235, "18-3620", (233, "13-3618"), (236, "13-3621")),
    ]


def test_a_number_given_twice_returns_both_since_either_may_be_the_misread_one():
    # Laws 1987 ch. 184 secs. 4-6: the second "35-322" is 35-323
    seq = [(3, "35-313"), (4, "35-322"), (5, "35-322"), (6, "35-325"), (7, "35-326")]
    assert {n for n, *_ in breaks(seq)} == {4, 5}


def test_the_first_section_has_one_neighbour():
    # Laws 1988 ch. 323 sec. 1: "48-1801" is 48-1401
    seq = [(1, "48-1801"), (3, "48-1402"), (4, "48-1403"), (5, "48-1404")]
    assert breaks(seq) == [(1, "48-1801", None, (3, "48-1402"))]


def test_an_act_in_order_has_none():
    assert breaks([(1, "3-101"), (2, "3-102"), (3, "13-105"), (4, "41-1304.01"), (5, "41-1304.02")]) == []


def test_title_pairs_one_section_read_two_ways():
    # 1962 ch. 98: the title amends 36-135, and sec. 25 was read as 86-185, which the title does not cite
    body = [(24, "amend", "36-132"), (25, "amend", "86-185"), (26, "amend", "36-136")]
    assert title_pairs(["36-135"], {"36-132", "36-135", "36-136"}, body) == [(25, "amend", "86-185", "36-135")]


def test_title_pairs_leaves_what_the_title_cannot_settle():
    # 1995 ch. 188: 13-813, 13-815 and 13-817 in the title over one misread 18-818: which of the three is not said
    assert title_pairs(["13-813", "13-815", "13-817"], {"13-813", "13-815", "13-817"}, [(6, "add", "18-818")]) == []
    # 1980 ch. 231: the title cites 3-372 and sec. 4 adds 3-372.03, two sections
    assert title_pairs(["3-372"], {"3-372"}, [(4, "add", "3-372.03")]) == []
    # a change the title cites itself is no one's misreading
    assert title_pairs(["36-135"], {"36-135", "36-136"}, [(26, "amend", "36-136")]) == []
