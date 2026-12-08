"""A second review's wrong facts: 2026's introduced bills read as Windows-1252 (accented sponsors and the Senate group
after a no-break space were dropped), a late-convened session's dates without a year, and a resolution the file calls
signed said to have no act."""

import datetime as dt

from azlex_tools import index
from azlex_tools.bill_files import forms
from azlex_tools.bill_status import bill_status_sponsors as S


def test_an_introduced_bill_in_windows_1252_keeps_its_accented_and_senate_sponsors(tmp_path):
    bills = tmp_path / "bills"
    bills.mkdir()
    html = (
        "<html><body><p>Introduced by Representatives M\xe1rquez, Luna-N\xe1jera: Gillette, Volk;\xa0 Senator Ortiz</p>"
        "<p>AN ACT amending section 1-101</p></body></html>"
    )
    (bills / "HB2348P.htm").write_bytes(html.encode("cp1252"))
    got = [(r["name"], r["role"], r["chamber"]) for r in S.read_session(tmp_path, {})]
    assert got == [
        ("Márquez", "prime", "house"),
        ("Luna-Nájera", "prime", "house"),
        ("Gillette", "cosponsor", "house"),
        ("Volk", "cosponsor", "house"),
        ("Ortiz", "cosponsor", "senate"),
    ]


def test_a_date_without_its_year_in_a_session_convened_in_november_is_the_next_january():
    years = forms.Years(range(1979, 1982), dt.date(1979, 11, 12))
    assert forms.short_date("1/09", years)[0] == "1980-01-09"
    assert forms.short_date("11/14", years)[0] == "1979-11-14"
    assert forms.short_date("1/09/80", years)[0] == "1980-01-09"
    assert forms.short_date("3/10", (1983, 1984))[0] == "1983-03-10"  # a plain tuple: the first year, as before


def test_a_resolution_the_file_calls_signed_agrees_with_the_resolution_held():
    b = {"bill": "SCR19", "facts": {"outcome": {"value": "signed"}}}
    code, note = index._bill_file_act_check(b, (7123, None, None, "resolution"), None, False)
    assert code == "agrees" and note is not None and "resolution" in note
    # a resolution held beats another act's chapter the file prints (1974 HCR2017)
    b = {"bill": "HCR2017", "facts": {"outcome": {"value": "signed"}, "chapter": {"value": 5}}}
    assert index._bill_file_act_check(b, (1, None, None, "resolution"), (2, "HB2001"), False)[0] == "agrees"


def test_a_renumber_whose_new_number_was_not_read_is_not_said_to_go_to_none():
    import sqlite3

    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO acts (id, path, session_slug, year, kind, chapter) VALUES (1, 'p', 's', 2019, 'act', '145')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, confidence)"
        " VALUES (1, '3', 'renumber', '32-1129', NULL, 'high')"
    )
    (c,) = store._renumbered_between(con, "32-1129", 2008, 2024)
    assert "to None" not in c["text"] and "Laws 2019, ch. 145 renumbered 32-1129 (its new number not read)" in c["text"]
