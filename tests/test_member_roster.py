import datetime as dt
import importlib.util
from pathlib import Path

from scrapy.http import HtmlResponse

from azlex_mcp import citations
from azlex_tools import frontmatter
from azlex_tools.people import member_roster, rosters

_SPIDER = Path(__file__).resolve().parents[1] / "scripts" / "spiders" / "member_roster_wayback.py"


def _spider():
    spec = importlib.util.spec_from_file_location("member_roster_wayback", _SPIDER)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _row(chamber, lid, name, district, party="R", note=None, role=None, session_id="130"):
    return {
        "chamber": chamber,
        "legislator_id": lid,
        "name": name,
        "district": str(district),
        "party": party,
        "note": note,
        "role": role,
        "session_id": session_id,
    }


def _capture(ts, members):
    url = "https://www.azleg.gov/MemberRoster/"
    return {"timestamp": ts, "original": url, "wayback_url": f"https://web.archive.org/web/{ts}/{url}", "members": members}


def test_a_date_without_its_year_is_the_latest_not_after_the_capture():
    assert member_roster.left_on("Resigned on 3/2 to run for Congress", dt.date(2026, 10, 15)) == dt.date(2026, 3, 2)
    assert member_roster.left_on("Resigned on 12/20", dt.date(2026, 2, 1)) == dt.date(2025, 12, 20)
    assert member_roster.left_on("Resigned 03/14/2025", dt.date(2026, 10, 15)) == dt.date(2025, 3, 14)
    assert member_roster.left_on(None, dt.date(2026, 1, 1)) is None


def test_the_latest_capture_showing_the_session_gives_the_members():
    early = _capture(
        "20260203053458",
        [
            _row("house", "1", "Joseph Chaplik", 3),
            _row("house", "2", "Julie Willoughby", 13, role="Majority Whip"),
            _row("senate", "9", "Eva Burch", 9, "D", note="Resigned 03/14/2025"),
        ],
    )
    late = _capture(
        "20261015193904",
        [
            _row("house", "1", "Joseph Chaplik", 3, note="Resigned on 3/2 to run for Congress"),
            _row("house", "3", "Cody Reim", 3),
            _row("house", "2", "Julie Willoughby", 13, role="Majority Whip"),
            _row("senate", "9", "Eva Burch", 9, "D", note="Resigned 03/14/2025"),
        ],
    )
    stale = _capture("20261015193721", [_row("house", "7", "Someone Else", 1, session_id="122")])  # shows 2020
    members, used = member_roster.session_members([late, early, stale], "130", dt.date(2026, 1, 12))
    got = {m["name"]: m for m in members}
    assert "Eva Burch" not in got and "Someone Else" not in got  # left before the session; another session's page
    assert got["Joseph Chaplik"]["note"] == "Resigned on 3/2 to run for Congress (2026-03-02)"
    assert got["Cody Reim"]["note"].startswith("took the seat between 2026-02-03 and 2026-10-15")
    assert got["Julie Willoughby"]["role"] == "Majority Whip" and got["Julie Willoughby"]["note"] is None
    assert {(u["chamber"], u["timestamp"]) for u in used} == {("house", "20261015193904"), ("senate", "20261015193904")}


def test_the_roster_is_read_back_without_pages(tmp_path):
    sdir = tmp_path / "57th-legislature-2nd-regular-session"
    sdir.mkdir()
    members = [{"chamber": "house", "name": "Cody Reim", "party": "R", "district": 3, "role": None, "note": "took the seat"}]
    used = [{"chamber": "house", "timestamp": "20261015193904", "wayback_url": "https://web.archive.org/web/1/x"}]
    (sdir / rosters.OUT_NAME).write_text(member_roster.render(sdir, 2026, members, used, "130"))
    [m] = rosters.load_session(sdir / rosters.OUT_NAME)
    assert (m["name"], m["district"], m["page"], m["note"]) == ("Cody Reim", 3, None, "took the seat")
    fm = frontmatter.read(sdir / rosters.OUT_NAME)[0]
    assert fm["source"] == member_roster.SOURCE
    assert member_roster.load_captures(fm) == [
        {"chamber": "house", "timestamp": "20261015193904", "wayback_url": "https://web.archive.org/web/1/x"}
    ]


def test_the_spider_reads_a_roster_row():
    page = """<html><body><select id="SessionControl"><option value="130" selected>2026 - Fifty-seventh Legislature -
    Second Regular Session</option></select><table>
    <tr><th>Legislator</th><th>District</th></tr>
    <tr><td><a href="https://www.azleg.gov/House/House-member/?legislature=57&amp;session=130&amp;legislator=2201">Julie
    Willoughby<strong> -- Majority Whip</strong><span><img src="x.jpg"></span></a></td><td><a href="d.pdf">13<span></span></a>
    </td><td><span title="Republican">R</span></td><td><a href="e">Email: JWILLOUGHBY</a></td><td>Room 207</td>
    <td>(602) 926-4153</td></tr>
    <tr><td><a href="https://www.azleg.gov/House/House-member/?legislature=57&amp;session=130&amp;legislator=2180">Joseph
    Chaplik<strong></strong></a></td><td>3</td><td><span>R</span></td><td>Resigned on 3/2 to run for Congress</td></tr>
    </table></body></html>"""
    got = _spider().parse_roster(HtmlResponse(url="https://www.azleg.gov/MemberRoster/?body=H", body=page, encoding="utf-8"))
    assert got["session_id"] == "130"
    w, c = got["members"]
    assert (w["chamber"], w["name"], w["role"], w["district"], w["party"], w["note"], w["session_id"]) == (
        "house",
        "Julie Willoughby",
        "Majority Whip",
        "13",
        "R",
        None,
        "130",
    )
    assert (c["name"], c["role"], c["note"]) == ("Joseph Chaplik", None, "Resigned on 3/2 to run for Congress")


def test_a_capture_is_cited_with_the_page_and_the_date():
    c = citations.member_roster("https://web.archive.org/web/20261015193904/https://www.azleg.gov/MemberRoster/", "2026-10-15")
    assert c.startswith("Arizona State Legislature, Member Roster, https://www.azleg.gov/MemberRoster/ (as captured 2026-10-15")
    assert "veto" not in c and "PDF p." not in c


def test_committees_name_the_members_no_seat_is_held_for():
    import sqlite3

    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE members (session_slug, chamber, name, district, surname_key);"
        "CREATE TABLE committees (id INTEGER PRIMARY KEY, session_slug, year, chamber, committee, role, name,"
        " surname_key, name_key, source, as_of);"
    )
    slug = "57th-legislature-2nd-regular-session"
    con.executemany(
        "INSERT INTO members VALUES (?,?,?,?,?)",
        [
            (slug, "senate", "Thomas Shope", 16, "shope"),
            (slug, "senate", "John Kavanagh", 3, "kavanagh"),
            (slug, "house", "Matt Gress", 4, "gress"),
        ],
    )
    con.executemany(
        "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key) VALUES (?,?,?,?,?,?,?,?)",
        [
            (slug, 2026, "senate", "Appropriations", "chair", "John Kavanagh", "kavanagh", "john kavanagh"),
            (slug, 2026, "joint", "Joint Legislative Budget Committee", "member", "Matt Gress", "gress", "matt gress"),
        ],
    )
    r = store.get_committees(con, "2026")
    assert [m["name"] for m in r["result"]["members_without_seats"][slug]] == ["Thomas Shope"]
    assert "Thomas Shope" in r["caveats"][-1]["text"]


def test_a_carried_seat_says_where_it_came_from():
    import sqlite3

    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE members (session_slug, chamber, name, district, surname_key);"
        "CREATE TABLE committees (id INTEGER PRIMARY KEY, session_slug, year, chamber, committee, role, name,"
        " surname_key, name_key, source, as_of, carried_from);"
    )
    slug, first = "57th-legislature-2nd-regular-session", "57th-legislature-1st-regular-session"
    con.execute("INSERT INTO members VALUES (?,?,?,?,?)", (slug, "senate", "Thomas Shope", 16, "shope"))
    con.execute(
        "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key, carried_from)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (slug, 2026, "senate", "Natural Resources", "chair", "Thomas Shope", "shope", "thomas shope", first),
    )
    r = store.get_committees(con, "2026")
    [c] = r["result"]["committees"]
    assert c["members"] == [{"name": "Thomas Shope", "role": "chair", "carried_from": first}]
    assert r["result"]["members_without_seats"][slug] == []
    assert any("the session they come from" in x["text"] and "Thomas Shope" in x["text"] for x in r["caveats"])


def test_a_two_word_surname_keys_alike_in_either_order():
    from azlex_tools import index

    assert index.name_keys("POWERS HANNLEY, Pamela") == ("hannley", "pamela powers hannley")
    assert index.name_keys("Pamela Powers Hannley") == ("hannley", "pamela powers hannley")
    assert index.name_keys("Stephanie Stahl-Hamilton")[0] == index.name_keys("STAHL HAMILTON, Stephanie")[0] == "hamilton"
    assert index.name_keys("DE LOS SANTOS, Oscar")[0] == index.name_keys("Oscar De Los Santos")[0] == "santos"
    assert index.name_keys("Ableser, Eddie") == ("ableser", "eddie ableser")
    assert index.name_keys("Jackson Jr., Jack")[0] == index.name_keys("Jack Jackson Jr.")[0] == "jackson"
    assert index.name_keys("Saldate IV, Macario")[0] == "saldate"


def test_a_roster_misspelling_does_not_leave_a_member_without_seats():
    import sqlite3

    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE members (session_slug, chamber, name, district, surname_key);"
        "CREATE TABLE committees (id INTEGER PRIMARY KEY, session_slug, year, chamber, committee, role, name,"
        " surname_key, name_key, source, as_of);"
    )
    slug = "56th-legislature-2nd-regular-session"
    con.executemany(
        "INSERT INTO members VALUES (?,?,?,?,?)",
        [(slug, "house", "LIGOURI, Sarah", 5, "ligouri"), (slug, "house", "MEYER, Eric", 4, "meyer")],
    )
    con.execute(
        "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key) VALUES (?,?,?,?,?,?,?,?)",
        (slug, 2024, "house", "Regulatory Affairs", "member", "Sarah Liguori", "liguori", "sarah liguori"),
    )
    r = store.get_committees(con, "2024")
    assert [m["name"] for m in r["result"]["members_without_seats"][slug]] == ["MEYER, Eric"]
