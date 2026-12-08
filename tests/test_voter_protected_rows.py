"""Real rows of Legislative Council's Proposition 105 table (December 2024, as ars/voter-protected.md holds them)
that the tools misread: 8-1192's fund mark beside its year ("2006 $"), 13-1204's two versions under 2024 Prop. 311,
and the rows that protect a whole article or chapter ("T38, C38, A4")."""

import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import prop105

HEAD = "| number | section | action | election | fund | type | prop | later_action |\n|---|---|---|---|---|---|---|---|\n"
ROWS = """\
| 8-1192 | 8-1192 | Added | 2006 $ | (A, B) | I | 203 |  |
| 13-1204 | 13-1204, v.1 | Amended | 2024 | n/a | R | 311 |  |
| 13-1204 | 13-1204. v.2 | Amended | 2024 | n/a | R | 311 |  |
| 13-1204 | 13-1204, v.2 | Amended | 2024 | n/a | R | 311 |  |
|  | T15 C7 A3.1 | Repealed | 2000 | n/a | I | 203 |  |
|  | T15 C7 A3.1 | Added | 2000 | n/a | I | 203 |  |
|  | T23, C2, A8 Article heading of T23, C2, A8 | Added | 2006 | n/a | I | 202 |  |
|  | T36, C11.1 | Added | 2014 | n/a | R | 303 |  |
|  | T38, C38, A4 | Added | 2024 | n/a | R | 311 | 2024 Prop. 311, sec. 6 (repealed 1/1/33) |
|  | T42, C17, A9 | Added | 2024 | n/a | R | 312 | 2024 Prop. 312, sec. 2 (repealed 1/1/36) |
| 41-1276 | 41-1276 | Amended | 2000 | $(H) | R | 301 |  |
"""  # the third 13-1204 row is the second printed again, to test the dedupe; the rest are as printed


def test_the_fund_mark_beside_the_year_is_the_fund_s():
    r = prop105.normalize({"election": "2006 $", "fund": "(A, B)"})
    assert (r["election"], r["fund"]) == ("2006", "$ (A, B)")
    assert prop105.normalize({"election": "2006 $", "fund": "n/a"})["fund"] == "$"
    assert prop105.normalize({"election": "2000", "fund": "$(H)"})["fund"] == "$ (H)"
    assert prop105.normalize({"election": "2002", "fund": "$ (D)(2)"})["fund"] == "$ (D)(2)"
    assert prop105.normalize({"election": "2024", "fund": "n/a"})["fund"] == "n/a"


def test_units_and_versions_as_council_prints_them():
    u = prop105.unit("T38, C38, A4")  # Council's misprint, corrected (UNIT_ERRATA)
    assert {k: u[k] for k in ("kind", "title", "chapter", "article", "label")} == {
        "kind": "article", "title": 38, "chapter": "8", "article": "4", "label": "Title 38, chapter 8, article 4"
    }  # fmt: skip
    assert prop105.unit("T42, C17, A9")["label"] == "Title 42, chapter 17, article 9"
    assert prop105.unit("T15 C7 A3.1")["article"] == "3.1"
    assert prop105.unit("T36, C11.1") == {"kind": "chapter", "title": 36, "chapter": "11.1", "label": "Title 36, chapter 11.1"}
    assert prop105.unit("T23, C2, A8 Article heading of T23, C2, A8")["label"] == "Title 23, chapter 2, article 8"
    assert prop105.unit("T8")["kind"] == "title"
    assert prop105.unit("8-1192") == {"kind": "section"}
    assert [prop105.version(s) for s in ("13-1204, v.1", "13-1204. v.2", "8-1192", "T8, C13")] == [1, 2, None, None]


@pytest.fixture
def con(tmp_path):
    root = tmp_path / "ars"
    root.mkdir()
    (root / prop105.OUT_NAME).write_text(
        "---\nkind: voter-protected\nsource: Legislative Council, Proposition 105 Requirements, December 2024\n---\n\n"
        + HEAD
        + ROWS
    )
    c = sqlite3.connect(":memory:")
    c.executescript(index.SCHEMA)
    counts = index.index_voter_protected(c, root, lambda *a: None)
    assert (counts["rows"], counts["duplicates_dropped"]) == (10, 1)
    c.row_factory = sqlite3.Row
    return c


def test_the_index_splits_the_fund_mark_and_drops_a_row_printed_twice(con):
    assert con.execute("SELECT election, fund FROM voter_protected WHERE number = '8-1192'").fetchone()[:] == (
        "2006",
        "$ (A, B)",
    )
    assert [r[0] for r in con.execute("SELECT section FROM voter_protected WHERE number = '13-1204' ORDER BY id")] == [
        "13-1204, v.1",
        "13-1204. v.2",
    ]


def test_get_voter_protected_gives_the_fund_the_version_and_the_unit(con):
    (r,) = store.get_voter_protected(con, measure_year=2006, measure_number=203)["result"]["sections"]
    assert r["section"] == "8-1192" and r["unit"] == "section"
    assert (r["measure"]["election"], r["measure"]["fund"]) == (2006, "$ (A, B)")
    v = store.get_voter_protected(con, section="13-1204")["result"]["sections"]
    assert [(x["section"], x["version"], x["printed"]) for x in v] == [
        ("13-1204", 1, "13-1204, v.1"),
        ("13-1204", 2, "13-1204. v.2"),
    ]
    by = {x["section"]: x for x in store.get_voter_protected(con)["result"]["sections"]}
    t38 = by["T38, C38, A4"]
    assert (t38["unit"], t38["title"], t38["chapter"], t38["article"]) == ("article", 38, "8", "4")
    assert t38["label"] == "Title 38, chapter 8, article 4" and "printed" not in t38
    assert by["T36, C11.1"]["unit"] == "chapter" and "article" not in by["T36, C11.1"]
    assert "unit" in by["41-1276"] and "title" not in by["41-1276"] and "version" not in by["41-1276"]


def test_get_section_s_voter_protection_tells_the_two_versions_apart(con):
    result, caveats = {}, []
    store._voter_protection(con, "13-1204", result, caveats)
    assert [r["version"] for r in result["voter_protected"]] == [1, 2]
    text = caveats[0]["text"]
    assert text.count("2024 Prop. 311 (amended)") == 1 and "versions 1 and 2 of the section" in text
    assert "`" not in text


def test_an_index_built_before_the_split_still_reads_2006(con):
    con.execute("UPDATE voter_protected SET election = '2006 $', fund = '(A, B)' WHERE number = '8-1192'")
    (r,) = store.get_voter_protected(con, measure_year=2006, measure_number=203)["result"]["sections"]
    assert (r["measure"]["election"], r["measure"]["fund"]) == (2006, "$ (A, B)")


def test_council_misprinted_unit_is_corrected_and_says_so():
    from azlex_tools.session_laws.prop105 import unit

    u = unit("T38, C38, A4")  # 2024 Prop. 311 adds 38-1171 to 38-1173: chapter 8, article 4
    assert (u["chapter"], u["label"]) == ("8", "Title 38, chapter 8, article 4")
    assert "chapter 38" in u["corrected"]
    assert "corrected" not in unit("T42, C17, A9")


def test_pamphlet_title_fraction_slip():
    from azlex_tools.elections.pamphlets import one_para

    assert one_para('PROHIBITS LEGISLATIVE REPEAL; REQUIRES 34" VOTE TO AMEND MEASURE, TO SUPERSEDE IT') == (
        "PROHIBITS LEGISLATIVE REPEAL; REQUIRES 3/4 VOTE TO AMEND MEASURE, TO SUPERSEDE IT"
    )
