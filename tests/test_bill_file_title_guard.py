"""A bill file's sponsor list read as its title is no title (review of v2026.12.06p: 1971 HB10)."""

from azlex_tools import index


def test_a_sponsor_list_is_not_a_title():
    p = index._SPONSORS_AS_TITLE
    assert p.search("cdrlson, Stone of 14; Buehl, King of 15; Lewis,") and p.search("son of 23")
    assert p.search("tives Goodwif of 29, Kay, McCune, Peck")
    assert not p.search("search or rescue; division of emergency services established")
    assert not p.search("sale of 12 acres of state land")
