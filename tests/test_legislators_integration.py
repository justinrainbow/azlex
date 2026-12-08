"""The legislators' integration (2026-11-28): the session matcher in the build's persons (``persons.index_persons``
with the State Library's pages: split, join, ties, names), the reviewed member-change corrections
(``member_changes.apply_reviewed``), and the person keys an earlier release published (``index_key_aliases``,
``get_person``'s redirect). Real roster rows and list rows; the pages are the cut fixtures of real pages."""

import shutil
import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.journals import member_changes as MC
from azlex_tools.people import azlibrary as A
from azlex_tools.people import name_match as N
from azlex_tools.people import persons

LIST = {r["library_id"]: r for r in A.read_export()}
FIX = "tests/fixtures/azlibrary_pages"


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, district, counties, home, surname_key, name_key)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(*r, *index.name_keys(r[3])) for r in rows],
    )
    return con


LUJAN = [
    # the 47th Legislature's roster read "Lujan, Davis" in 2005 (an OCR slip); the rest "Lujan, David M."
    ("47th-legislature-1st-regular-session", 2005, "house", "Lujan, Davis", 15, "Maricopa", "Phoenix"),
    ("48th-legislature-1st-regular-session", 2007, "house", "Lujan, David M.", 15, "Maricopa", "Phoenix"),
    ("49th-legislature-1st-regular-session", 2009, "house", "Lujan, David M.", 15, "Maricopa", "Phoenix"),
]


def test_the_pages_tie_each_entry_and_join_a_person_the_rosters_spelled_two_ways(tmp_path):
    pages = tmp_path / "people"
    pages.mkdir()
    shutil.copy(f"{FIX}/870.html", pages / "870.html")
    plain = _db(LUJAN)
    persons.index_persons(plain, lambda *a: None, library=[], export=[LIST[870]])
    con = _db(LUJAN)
    stats = persons.index_persons(con, lambda *a: None, library=[], export=[LIST[870]], pages_dir=pages)
    assert plain.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 2  # "Davis" apart from "David M."
    assert con.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1 and stats["joined"] == 1
    (p,) = con.execute("SELECT key, name, full_name, library_id FROM persons").fetchall()
    # the name as the rosters print it most, given name first; the library's form beside it
    assert (p["name"], p["full_name"], p["library_id"]) == ("David M. Lujan", "David M. Lujan", 870)
    found = store.find_person(con, "David M. Lujan")["result"]
    assert [x["person_id"] for x in found["persons"]] == [p["key"]]
    person = store.get_person(con, p["key"])["result"]["person"]
    assert person["full_name"] == "David M. Lujan" and "full_name_key" not in person
    levels = {
        r[0]: r[1]
        for r in con.execute("SELECT m.name, pm.match_level FROM person_members pm JOIN members m ON m.id = pm.member_id")
    }
    assert levels == {"Lujan, Davis": "near", "Lujan, David M.": "exact"}


def test_a_person_whose_entries_tie_to_two_legislators_is_split():
    # Maurice "Maury" Francis, Jr. (471, the 8th-10th) and his widow Mary F. Francis (470, the 10th-11th): the rosters'
    # links held them as one person, francis-m-j-8-house
    con = _db(
        [
            ("8th-legislature-1st-regular-session", 1927, "house", "M. J. Francis", None, "Maricopa", None),
            ("10th-legislature-1st-regular-session", 1931, "house", "Mrs. Mary Francis", None, "Maricopa", None),
        ]
    )
    ents = persons.load(con)
    by_name = {next(iter(e["names"])): i for i, e in enumerate(ents)}
    ties: list[N.Match | None] = [None] * len(ents)
    ties[by_name["M. J. Francis"]] = N.Match(471, "normalized", 0.9, 0.3)
    ties[by_name["Mrs. Mary Francis"]] = N.Match(470, "mrs", 0.9, 0.3)
    groups, counts = persons.regroup([list(range(len(ents)))], ties, ents)
    assert counts == {"split": 1} and sorted(len(g) for g in groups) == [1, 1]
    # and two persons tied to one legislator are joined
    ties[by_name["Mrs. Mary Francis"]] = N.Match(471, "near", 0.9, 0.3)
    groups, counts = persons.regroup([[by_name["M. J. Francis"]], [by_name["Mrs. Mary Francis"]]], ties, ents)
    assert counts == {"joined": 1} and len(groups) == 1


def test_a_wife_printed_under_her_husbands_name_takes_her_own(tmp_path):
    # 22nd Legislature, 1955: "Mrs. Weldon Bailey" is Clara Josephine Bailey (66), tied as the woman of the surname
    pages = tmp_path / "people"
    pages.mkdir()
    (pages / "66.html").write_text(
        '<html><body><h1>Clara Josephine Bailey</h1><dl id="generalInfoDetails"><dt><label for="Gender">Gender</label></dt>'
        "<dd>Female</dd></dl><h2>Arizona Legislative Service</h2><table><tr><th>Session</th><th>Chamber</th><th>Party</th>"
        "<th>District</th><th>City</th><th>County</th><th>Office</th><th>Notes</th></tr><tr><td>22nd Legislature, 1st "
        "Regular</td><td>House</td><td>Democrat</td><td>Santa Cruz - (1912-66)</td><td>Nogales</td><td>Santa Cruz</td>"
        "<td></td><td></td></tr></table></body></html>",
        encoding="utf-8",
    )  # a page reduced to what is read: her name, gender and the session
    con = _db([("22nd-legislature-1st-regular-session", 1955, "house", "Mrs. Weldon Bailey", None, "Santa Cruz", "Nogales")])
    persons.index_persons(con, lambda *a: None, library=[], export=[LIST[66]], pages_dir=pages)
    (p,) = con.execute("SELECT name, full_name, library_id FROM persons").fetchall()
    assert tuple(p) == ("Clara Josephine Bailey", "Clara Josephine Bailey", 66)


def test_the_display_name_takes_the_later_of_the_lists_spellings():
    assert persons.library_name(LIST[471]) == "Maurice Jerome Francis, Jr."
    assert persons.library_name(LIST[66]) == "Clara Josephine Bailey"


def test_reviewed_corrections_split_a_joined_change_and_name_the_husband(tmp_path):
    # the journal's rows of 1985-86 (38733 p. 5 and pp. 13, 828), and Richards' and the journal's 1931 Francis rows
    rows = [
        {"source": "journal", "session_slug": "37th-legislature-2nd-regular-session", "chamber": "house", "county": "",
         "where": "District 2", "left": "McElhaney, Frank", "how": "died", "left_date": "1985-12-07",
         "successor": "Verne D. Seidel, Jr.", "appointed_date": "1986-08-01", "seated_date": "", "node_id": "38733", "pages": "5"},
        {"source": "journal", "session_slug": "37th-legislature-2nd-regular-session", "chamber": "house", "county": "",
         "where": "District 5", "left": "", "how": "", "left_date": "", "successor": "Guenther, Herb",
         "appointed_date": "1985-12-20", "seated_date": "1986-01-13", "node_id": "38733", "pages": "13; 828"},
        {"source": "journal", "session_slug": "10th-legislature-1st-regular-session", "chamber": "house",
         "county": "Maricopa", "where": "Maricopa", "left": "Mrs. Mary Francis", "how": "died", "left_date": "",
         "successor": "", "appointed_date": "", "seated_date": "", "node_id": "38723", "pages": "444"},
        {"source": "richards", "session_slug": "10th-legislature-1st-regular-session", "chamber": "house",
         "county": "Maricopa", "left": "M. J. Francis", "how": "died", "left_date": "", "successor": "Mary Francis",
         "seated_date": "", "node_id": "40821", "pages": "29"},
    ]  # fmt: skip
    got = MC.apply_reviewed(MC.combine(rows), MC.REVIEWED)
    by_succ = {c["successor"]: c for c in got}
    seidel, guenther, mary = by_succ["Verne D. Seidel, Jr."], by_succ["Guenther, Herb"], by_succ["Mary Francis"]
    assert (seidel["left"], seidel["left_date"]) == ("Sam McConnell", "1986-07-21")
    assert (guenther["left"], guenther["how"], guenther["left_date"]) == ("Frank McElhaney", "died", "1985-12-07")
    assert mary["left"] == "M. J. Francis" and ("left", "Mrs. Mary Francis", "before review") in mary["disagree"]
    assert seidel["sources"] == ["journal"] and seidel["refs"][-1][0] == "reviewed"  # a correction, not a source


def test_an_old_key_redirects_to_the_person_now_holding_its_entries(tmp_path):
    con = _db(LUJAN[1:])
    persons.index_persons(con, lambda *a: None, library=[])
    (key,) = [k for (k,) in con.execute("SELECT key FROM persons")]
    keys = tmp_path / "person_keys"
    keys.mkdir()
    (keys / "0.1.0.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        f"{key}\t870\tDavid M. Lujan\t2007\t2010\t48th-legislature-1st-regular-session|house|Lujan, David M.\n"
        "lujan-davis-47-house\t\tLujan, Davis\t2005\t2005\t48th-legislature-1st-regular-session|house|Lujan, David M.\n"
        "nobody-1-house\t\tNobody\t1912\t1912\t1st-legislature-regular-session|house|Nobody\n",
        encoding="utf-8",
    )
    got = persons.index_key_aliases(con, keys, log=lambda *a: None)
    assert got == {"redirected": 1, "no entries held": 1}  # a key still in use is not redirected
    assert [tuple(r) for r in con.execute("SELECT * FROM person_key_aliases")] == [("lujan-davis-47-house", key, "0.1.0")]
    res = store.get_person(con, "lujan-davis-47-house")
    assert res["result"]["person"]["person_id"] == key and res["result"]["redirected_from"] == "lujan-davis-47-house"
    assert any(c["code"] == "redirected" for c in res["caveats"])
    assert "redirected_from" not in store.get_person(con, key)["result"]


MOORE = [
    # Senator Thomas Moore of Tucson (District 10), 1975-78, printed three ways
    ("32nd-legislature-1st-regular-session", 1975, "senate", "Thomas Moore", 10, None, "Tucson"),
    ("32nd-legislature-2nd-regular-session", 1976, "senate", "Moore, Tom", 10, None, "Tucson"),
    ("33rd-legislature-1st-regular-session", 1977, "senate", "Moore, Thomas", 10, None, "Tucson"),
    ("33rd-legislature-2nd-regular-session", 1978, "senate", "Moore, Tom", 10, None, "Tucson"),
]


def test_old_keys_from_every_build_redirect_once(tmp_path):
    # the build of 2026-11-25 keyed him moore-tom-32-senate (it lacked the 1975 roster); 11-27 and 0.1.0 gave
    # moore-thomas-32-senate, the key he carries now
    con = _db(MOORE)
    persons.index_persons(con, lambda *a: None, library=[])
    assert [k for (k,) in con.execute("SELECT key FROM persons")] == ["moore-thomas-32-senate"]
    keys = tmp_path / "person_keys"
    keys.mkdir()
    for f in sorted(persons.PERSON_KEYS.glob("*.tsv")):
        lines = f.read_text(encoding="utf-8").splitlines()
        keep = [l for l in lines[1:] if l.startswith(("moore-tom-32-senate\t", "moore-thomas-32-senate\t"))]
        (keys / f.name).write_text("\n".join([lines[0], *keep]) + "\n", encoding="utf-8")
    # an old key in two files, its entries split between them, is one redirect
    (keys / "pre-2026-11-26.tsv").write_text(
        "key\tlibrary_id\tname\tfirst_year\tlast_year\tmembers\n"
        "moore-tom-32-senate\t\tMoore, Tom\t1976\t1976\t32nd-legislature-2nd-regular-session|senate|Moore, Tom\n",
        encoding="utf-8",
    )
    got = persons.index_key_aliases(con, keys, log=lambda *a: None)
    assert got == {"redirected": 1}
    rows = [tuple(r) for r in con.execute("SELECT * FROM person_key_aliases")]
    assert rows == [("moore-tom-32-senate", "moore-thomas-32-senate", "pre-2026-11-26")]  # the latest file giving it
    assert store.get_person(con, "moore-tom-32-senate")["result"]["person"]["person_id"] == "moore-thomas-32-senate"


def test_a_persons_name_is_shown_given_name_first():
    con = _db(MOORE + [("32nd-legislature-1st-regular-session", 1975, "house", 'Moore, Gerald F. "Jerry"', 3, None, None)])
    persons.index_persons(con, lambda *a: None, library=[])
    got = {r["key"]: (r["name"], r["name_printed"]) for r in con.execute("SELECT key, name, name_printed FROM persons")}
    assert got["moore-thomas-32-senate"] == ("Thomas Moore", "Moore, Thomas")
    assert got["moore-gerald-f-32-house"] == ('Gerald F. "Jerry" Moore', 'Moore, Gerald F. "Jerry"')
    person = store.get_person(con, "moore-thomas-32-senate")["result"]["person"]
    assert (person["name"], person["name_printed"]) == ("Thomas Moore", "Moore, Thomas")
