"""A senator the Senate journal's index of senators stars beside a House measure is a sponsor of it, never its prime
sponsor (index.index_sponsors), and get_bills never gives a member of the other chamber as a bill's prime sponsor."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.journals import journal_sponsors

SLUG = "50th-legislature-2nd-regular-session"


def test_a_starred_house_measure_is_no_prime_sponsorship(tmp_path):
    # 2012: the index stars HB 2400 under KLEIN, LORI; LegiScan and the bill give Rep. Stevens first
    session = tmp_path / "2012" / SLUG
    session.mkdir(parents=True)
    senators = [
        {
            "name": "KLEIN, LORI",
            "party": "R",
            "district": 6,
            "page": 700,
            "prime_printed": 2,
            "total_printed": 3,
            "checks": [],
            "items": [
                {"measure": "HB2400", "prime": True, "chapter": None, "vetoed": False, "title": "firearms; schools"},
                {"measure": "SB1001", "prime": True, "chapter": None, "vetoed": False, "title": "taxes"},
                {"measure": "HB2401", "prime": False, "chapter": None, "vetoed": False, "title": "water"},
            ],
        }
    ]
    (session / journal_sponsors.OUT_NAME).write_text(journal_sponsors.render(SLUG, 2012, senators, {"url": "u"}))
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_sponsors(con, tmp_path, log=lambda *a: None)
    got = {(r["measure"], r["role"], r["chamber"]) for r in con.execute("SELECT measure, role, chamber FROM sponsors")}
    assert got == {("HB2400", "sponsor", "senate"), ("SB1001", "prime", "senate"), ("HB2401", "cosponsor", "senate")}
    bills = {b["bill"]: b["prime_sponsor"] for b in store.get_bills(con, SLUG)["result"]["bills"]}
    assert bills["HB2400"] is None and bills["SB1001"]["name"] == "KLEIN, LORI"


def test_the_prime_sponsor_is_of_the_bills_own_chamber():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for name, role, chamber in [("KLEIN, LORI", "prime", "senate"), ("Stevens", "prime", "house")]:
        con.execute(
            "INSERT INTO sponsors (session_slug, year, measure, name, role, chamber) VALUES (?, 2012, 'HB2400', ?, ?, ?)",
            (SLUG, name, role, chamber),
        )
    (b,) = store.get_bills(con, SLUG)["result"]["bills"]
    assert b["prime_sponsor"]["name"] == "Stevens"
