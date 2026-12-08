"""The voter-protected table from real rows of Legislative Council's Proposition 105 table (tests/fixtures/
voter-protected.md, copied from ars/voter-protected.md): a row carried over a page joined back (42-5029's later actions
broke at "L16,"), the later actions read one by one and linked to the acts held, and get_voter_protected's filters."""

import sqlite3
from pathlib import Path

import pymupdf
import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import prop105

FIXTURE = Path(__file__).parent / "fixtures" / "voter-protected.md"


def test_a_row_carried_over_a_page_is_joined_to_the_one_before():
    rows = prop105.join_continued(prop105.load(FIXTURE))
    by = {}
    for r in rows:
        by.setdefault(r["number"] or r["section"], []).append(r)
    (r5029,) = by["42-5029"]
    assert "L16, Ch. 35, sec. 2 (amended); L17, Ch. 312" in r5029["later_action"]
    assert r5029["later_action"].endswith("L23, Ch. 204, sec. 6 (amended)")
    assert by["15-910"][0]["section"] == "15-910" and by["16-579"][0]["section"] == "16-579"
    assert len(rows) == 8


def test_later_actions_are_read_one_by_one():
    got = prop105.later_actions(
        "L00, 7SS, Ch. 1, sec. 9 (amended); L12, Ch.170, sec. 2 (amended); L22, Ch. 171, sec. 1, as amended by L22, "
        "Ch. 317, sec. 19 (amended); 2024 Prop. 311, sec. 6 (repealed 1/1/33); L99, Ch. 270, sec. 7 (amended)"
    )
    assert got[0]["citation"] == {"kind": "session_law", "year": 2000, "special": 7, "chapter": 1, "section": "9"}
    assert got[1]["citation"]["chapter"] == 170  # "Ch.170", no space
    assert got[2]["as_amended_by"]["chapter"] == 317 and got[2]["year"] == 2022
    assert got[3]["citation"] == {"kind": "measure", "year": 2024, "prop": 311, "section": "6"}
    assert (got[3]["action"], got[3]["action_date"]) == ("repealed", "1/1/33")
    assert got[4]["citation"]["year"] == 1999
    assert prop105.later_actions("(amended)")[0]["citation"] is None


def test_a_two_line_cell_centred_on_its_row_is_that_row_s(tmp_path):
    # Council's table centres a two-line later-action cell on its row, its first line half a line above the row's
    # own: the 2024 book's 15-1655 ("L21, Ch. 43, sec. 1" / "(amended)") under 15-1285, which has none
    doc = pymupdf.open()
    page = doc.new_page()
    put = lambda x, y, t: page.insert_text((x, y), t, fontsize=8)  # noqa: E731
    for x, t in ((78, "Section"), (150, "Action"), (210, "Election"), (260, "Fund"), (300, "Type"), (340, "Prop.")):
        put(x, 100, t)
    for y, sec, act, el, prop in ((130, "15-1285", "Added", "2020", "208"), (144, "15-1655", "Amended", "2020", "208"),
                                  (165, "16-152", "Amended", "2004", "200")):  # fmt: skip
        for x, t in ((78, sec), (150, act), (210, el), (260, "n/a"), (300, "I"), (340, prop)):
            put(x, y, t)
    put(425, 137, "L21, Ch. 43, sec. 1")
    put(425, 151, "(amended)")
    put(425, 165, "L05, Ch. 98, sec. 3")  # a longer cell starts on its row's line
    put(425, 179, "(amended); L11, Ch. 339,")
    put(425, 193, "sec. 1 (amended)")
    pdf = tmp_path / "prop105.pdf"
    doc.save(pdf)
    got = {r["number"]: r["later_action"] for r in prop105.rows(pdf)}
    assert got == {
        "15-1285": "",
        "15-1655": "L21, Ch. 43, sec. 1 (amended)",
        "16-152": "L05, Ch. 98, sec. 3 (amended); L11, Ch. 339, sec. 1 (amended)",
    }


@pytest.fixture
def con(tmp_path):
    root = tmp_path / "ars"
    root.mkdir()
    (root / prop105.OUT_NAME).write_text(FIXTURE.read_text())
    c = sqlite3.connect(":memory:")
    c.executescript(index.SCHEMA)
    # two of the acts the table cites: Laws 2016, ch. 35 and Laws 2000, 7th special session, ch. 1
    for i, (slug, year, chapter) in enumerate(
        (("52nd-legislature-2nd-regular-session", 2016, "35"), ("44th-legislature-7th-special-session", 2000, "1")), 1
    ):
        c.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (?,?,?,'act',?,?)",
                  (i, slug, year, chapter, f"{year}/{chapter}"))  # fmt: skip
    counts = index.index_voter_protected(c, root, lambda *a: None)
    assert counts["rows"] == 8 and counts["linked"] == 2
    c.row_factory = sqlite3.Row
    return c


def test_get_voter_protected_lists_a_measure_s_sections_with_their_later_actions(con):
    got = store.get_voter_protected(con, measure_year=2000, measure_number=301)
    secs = {r["section"]: r for r in got["result"]["sections"]}
    assert set(secs) == {"15-910", "41-1276", "42-5029"}
    m = secs["42-5029"]["measure"]
    assert (m["election"], m["proposition"], m["kind"], m["fund"]) == (2000, 301, "referendum", "$ (E)")
    acts = secs["42-5029"]["later_action"]
    l16 = next(a for a in acts if a["text"].startswith("L16"))
    assert l16["session_law"]["chapter"] == 35 and l16["act_id"] == 1 and l16["action"] == "amended"
    assert acts[0]["act_id"] == 2 and acts[0]["session_law"]["special_session"] == 7
    assert got["caveats"][0]["code"] == "voter_protected" and "December 2024" in got["caveats"][0]["text"]
    assert "three-fourths" in got["caveats"][0]["text"]


def test_amended_since_keeps_the_later_actions_from_that_year(con):
    got = store.get_voter_protected(con, amended_since=2023)["result"]["sections"]
    assert {r["section"] for r in got} >= {"42-5029", "41-1276"}
    assert all(a["year"] >= 2023 for r in got for a in r["later_action"])
    assert "5-601.02" not in {r["section"] for r in got}  # its last change was 2012


def test_one_section_a_chapter_row_and_a_later_measure(con):
    (r,) = store.get_voter_protected(con, section="A.R.S. 5-601.02")["result"]["sections"]
    assert [a["session_law"]["year"] for a in r["later_action"]] == [2004, 2012]
    (t8,) = store.get_voter_protected(con, section="T8, C13")["result"]["sections"]
    assert t8["section"] == "T8, C13" and t8["later_action"] == []
    rows = store.get_voter_protected(con, section="15-1803")["result"]["sections"]
    assert rows[0]["later_action"][0]["measure"] == {"election": 2022, "proposition": 308, "section": "2"}
    none = store.get_voter_protected(con, section="13-1105")
    assert none["result"] is None and none["caveats"][0]["code"] == "not_found"
