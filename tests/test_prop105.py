import sqlite3

from azlex_mcp import store
from azlex_tools.session_laws import prop105


def test_the_voter_protected_table_round_trips_and_flags_a_section(tmp_path):
    rows = [
        {
            "section": "5-601.02",
            "number": "5-601.02",
            "action": "Added",
            "election": "2002",
            "fund": "$ (H)",
            "type": "I",
            "prop": "202",
            "later_action": "L04, Ch. 21, sec. 2 (amended)",
        },
        {
            "section": "13-1204, v.1",
            "number": "13-1204",
            "action": "Amended",
            "election": "2024",
            "fund": "n/a",
            "type": "R",
            "prop": "311",
            "later_action": None,
        },
    ]
    path = tmp_path / prop105.OUT_NAME
    path.write_text(prop105.render(rows, "Legislative Council, Proposition 105 Requirements, December 2024", "u"))
    got = prop105.load(path)
    assert [(r["number"], r["prop"], r["later_action"]) for r in got] == [
        ("5-601.02", "202", "L04, Ch. 21, sec. 2 (amended)"),
        ("13-1204", "311", None),
    ]
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE voter_protected (id INTEGER PRIMARY KEY, number TEXT, section TEXT, action TEXT, election TEXT, fund TEXT, type TEXT, prop TEXT, later_action TEXT)"
    )
    con.executemany(
        "INSERT INTO voter_protected (number, section, action, election, fund, type, prop, later_action) VALUES (?,?,?,?,?,?,?,?)",
        [
            (r["number"], r["section"], r["action"], r["election"], r["fund"], r["type"], r["prop"], r["later_action"])
            for r in got
        ],
    )
    result, caveats = {}, []
    store._voter_protection(con, "5-601.02", result, caveats)
    assert result["voter_protected"][0]["prop"] == "202"
    assert caveats[0]["code"] == "voter_protected" and "2002 Prop. 202 (added)" in caveats[0]["text"]
    store._voter_protection(con, "5-601.01", result := {}, caveats := [])
    assert not result and not caveats


# Council's 2024 table, page 15 (x, top, word) as pymupdf reads it, under the header of its page 4. 41-3012.16's
# section cell is three lines and its other cells sit on the middle one, so its number comes a line above "Added"
_HEADER = [(87.0, "Section"), (166.9, "Action"), (231.1, "Election"), (296.9, "Fund"), (340.4, "Type"), (375.1, "Prop.")]
_PAGE_15 = [
    (78.0, 72.9, "41-2999.14"), (159.0, 72.9, "Repealed"), (242.3, 72.9, "1998"), (303.3, 72.9, "n/a"),
    (344.8, 72.9, "R"), (384.8, 72.9, "304"),
    (78.0, 87.2, "41-3003.11*"), (159.0, 87.2, "Added"), (242.3, 87.2, "1998"), (303.3, 87.2, "n/a"),
    (344.8, 87.2, "R"), (384.8, 87.2, "304"),
    (78.0, 101.0, "(formerly"), (78.0, 114.8, "41-3003.10)"),
    (78.0, 129.1, "41-3003.11"), (159.0, 129.1, "Repealed"), (242.3, 129.1, "2002"), (303.3, 129.1, "n/a"),
    (344.8, 129.1, "R"), (384.8, 129.1, "301"),
    (78.0, 143.5, "41-3012.16*"),
    (424.6, 150.4, "L03,"), (450.7, 150.4, "Ch."), (472.0, 150.4, "176,"), (496.0, 150.4, "sec."),
    (78.0, 157.3, "(formerly"), (159.0, 157.3, "Added"), (242.3, 157.3, "2002"), (303.3, 157.3, "n/a"),
    (344.8, 157.3, "R"), (384.8, 157.3, "301"),
    (424.6, 164.2, "7"), (433.6, 164.2, "(renumbered)"),
    (78.0, 171.1, "41-3012.01)"),
]  # fmt: skip


def test_a_three_line_section_cell_opens_its_own_row(tmp_path):
    """41-3012.16* was read as a second number of 41-3003.11's row, which took its later action."""
    import pymupdf

    doc = pymupdf.open()
    for words in ([(x, 40.0, w) for x, w in _HEADER], [(x, y + 20, w) for x, y, w in _PAGE_15]):
        page = doc.new_page() if not len(doc) else doc[0]
        for x, top, w in words:
            page.insert_text((x, top + 8), w, fontsize=9)
    pdf = tmp_path / "prop105.pdf"
    doc.save(pdf)
    found = prop105.rows(pdf)
    assert len(found) == 4
    got = {r["number"]: r for r in found if r["section"] != "41-3003.11* (formerly 41-3003.10)"}
    assert got["41-3003.11"]["section"] == "41-3003.11" and got["41-3003.11"]["action"] == "Repealed"
    assert not got["41-3003.11"]["later_action"]
    assert got["41-3012.16"]["section"] == "41-3012.16* (formerly 41-3012.01)"
    assert (got["41-3012.16"]["action"], got["41-3012.16"]["election"], got["41-3012.16"]["prop"]) == ("Added", "2002", "301")
    assert got["41-3012.16"]["later_action"] == "L03, Ch. 176, sec. 7 (renumbered)"
    assert got["41-2999.14"]["action"] == "Repealed"
