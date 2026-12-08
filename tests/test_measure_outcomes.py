"""A ballot measure's outcome (index.fix_measure_effective): its result found by its election year and number in any
session, never approved by default, and the volume's own words where it prints that a measure failed or never
reached the ballot. Rows and page text from the 2026-12-05 review of the release candidate."""

import sqlite3
from pathlib import Path

from azlex_tools import index

LOG = lambda *a: None  # noqa: E731


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    return con


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nx: 1\n---\n\n{text}\n", encoding="utf-8")


def _measure(con, root, aid, slug, year, chapter, vol, first, last, text, note_election=None):
    path = f"{year}/{slug}/{vol}/sections/{chapter.lower()}"
    _write(root / path / "chapter.md", text)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, page_first, page_last, effective_kind,"
        " effective_date, note_election) VALUES (?, ?, ?, 'measure', ?, ?, ?, ?, 'general', ?, ?)",
        (aid, slug, year, chapter, path, first, last, f"{year}-06-01", note_election),
    )


def _ballot(con, rows):
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, pages, not_on_ballot)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?)",
        rows,
    )


def _got(con):
    return {
        r[0]: r[1:]
        for r in con.execute("SELECT id, effective_kind, effective_date, effective_uncertain, effective_note FROM acts")
    }


def test_a_measures_result_is_found_by_its_election_year_in_any_session(tmp_path):
    con = _con()
    s20, s27, s52 = (
        "4th-legislature-special-session",
        "8th-legislature-2nd-special-session",
        "20th-legislature-2nd-special-session",
    )
    # Laws 1920, 4th s.s., prints the measures for that November (Council's rows are in the 1921 session); 302 has none
    _measure(con, tmp_path, 704, s20, 1920, "BALLOT-102-103", "session-laws", 10, 11, "AN ACT")
    _measure(con, tmp_path, 707, s20, 1920, "BALLOT-302-303", "session-laws", 12, 13, "AN ACT")
    # Laws 1927, 2nd s.s., reprints the 1926 general election's (rows in the 1927 regular session)
    _measure(con, tmp_path, 1328, s27, 1927, "BALLOT-300-3801", "session-laws", 20, 21, "AN ACT")
    # Laws 1952, 2nd s.s.: "1952" is the general election (the memo names a general by its year); Ballot Nos. 308-309
    # is "Not on ballot – See Adams v. Bolin, 74 Ariz. 2"
    _measure(con, tmp_path, 3765, s52, 1952, "BALLOT-100-101", "session-laws", 30, 31, "AN ACT")
    _measure(con, tmp_path, 3769, s52, 1952, "BALLOT-308-309", "session-laws", 32, 33, "AN ACT")
    _ballot(
        con,
        [
            ("5th-legislature-regular-session", 1921, 102, "1920", 9592, 25234, 0, None),
            ("8th-legislature-1st-regular-session", 1927, 300, "1926", 9184, 35642, 0, None),
            ("21st-legislature-1st-regular-session", 1953, 100, "1952", 140000, 60000, 1, None),
            ("21st-legislature-1st-regular-session", 1953, 308, "1952", None, None, None, "Not on ballot – See Adams v. Bolin, 74 Ariz. 2"),
        ],
    )  # fmt: skip
    index.fix_measure_effective(con, LOG, tmp_path)
    got = _got(con)
    # had been "proclamation" dated 1919-11-04 and 1926-11-02, an odd year's November or an election it lost
    assert got[704][:2] == ("rejected", None) and "1920 election (9,592 yes, 25,234 no)" in got[704][3]
    assert got[1328][:2] == ("rejected", None) and "1926 election" in got[1328][3]
    # no result found: not approved by default, no date
    assert got[707][:3] == (None, None, 1) and "(Proposition 302)" in got[707][3] and "not known" in got[707][3]
    # the 1952 general election's day, not 1951's
    assert got[3765][:3] == ("proclamation", "1952-11-04", 1)
    assert got[3769][:2] == ("not_on_ballot", None) and "Adams v. Bolin" in got[3769][3]


# Laws 1935, p. 600 (and the measure before it, whose text ends on the page), and pp. 674-675
P660 = """600 LAWS OF ARIZONA

majority of votes cast thereon at the General Elec-
tion held on October 3rd, 1933. There were 14131
votes cast for said measure and 10362 votes. cast
against it and under the provisions of law by a
proclamation of the Governor dated October 28th,
1933, took effect on that date.

JAMES H. KERBY,
Secretary of State.

INITIATIVE AND REFERENDUM MEASURES
WHICH FAILED TO PASS AT GENERAL
ELECTION HELD OCTOBER 3rd, 1933.

(On Official Ballot Nos. 100-101)
CHAPTER 23
(HOUSE BILL NO. 36)"""
P675 = """LAWS OF ARIZONA 615

(Signed) B. B. MOEUR,
Governor

IN WITNESS WHEREOF, I have
hereunto set my hand

(On Official Ballot Nos. 300-301)
INITIATIVE MEASURE"""


def test_measures_under_the_volumes_failed_heading_were_rejected(tmp_path):
    con = _con()
    s = "12th-legislature-1st-regular-session"
    vol = tmp_path / "1935" / s / "session-laws"
    _write(vol / "pages" / "p0660.md", P660)
    _write(vol / "pages" / "p0664.md", "(On Official Ballot Nos. 106-107)")
    _write(vol / "pages" / "p0675.md", P675)
    # the measure before the heading: its text holds the heading, and its own note its result
    before = "(On Official Ballot Nos. 306-307)\n\nSection 1. ...\n\nINITIATIVE AND REFERENDUM MEASURES WHICH FAILED TO PASS AT GENERAL ELECTION HELD OCTOBER 3rd, 1933."
    _measure(con, tmp_path, 1918, s, 1935, "BALLOT-306-307", "session-laws", 658, 660, before, "1933 General")
    _measure(con, tmp_path, 1911, s, 1935, "BALLOT-100-101", "session-laws", 660, 663, "(On Official Ballot Nos. 100-101)")
    _measure(con, tmp_path, 1912, s, 1935, "BALLOT-106-107", "session-laws", 664, 665, "(On Official Ballot Nos. 106-107)")
    # after a proclamation's signature: the heading's reach has ended
    _measure(con, tmp_path, 1915, s, 1935, "BALLOT-300-301", "session-laws", 675, 677, "(On Official Ballot Nos. 300-301)")
    con.execute("UPDATE acts SET note_proclaimed = '1933-10-28' WHERE id = 1918")
    index.fix_measure_effective(con, LOG, tmp_path)
    got = _got(con)
    for aid in (1911, 1912):  # had been dated 1934-11-06, the next general election's day
        assert got[aid][:2] == ("rejected", None), aid
        assert (
            "October 3, 1933" in got[aid][3]
            and "failed to pass at general election held october 3rd, 1933" in got[aid][3].lower()
        )
    assert got[1918][:2] == ("proclamation", "1933-10-28")
    assert got[1915][:2] == (None, None)  # no result found, and not under the heading


def test_a_measure_not_certified_never_reached_the_ballot(tmp_path):
    con = _con()
    s = "40th-legislature-1st-regular-session"
    # Laws 1991, vol. 2, p. 872
    text = (
        "PROPOSITION 303\n\nTHE REFERENDUM NUMBERED PROPOSITION 303 WAS NOT CERTIFIED BY THE SECRETARY OF STATE. THE "
        "PROPOSITION DID NOT QUALIFY TO APPEAR ON THE GENERAL ELECTION BALLOT.\n\nREFERENDUM ORDERED BY PETITION OF THE PEOPLE"
    )
    _measure(con, tmp_path, 13528, s, 1991, "PROP-303", "session-laws-volume-2-chapters-218-to-end", 872, 891, text)
    _ballot(con, [(s, 1991, 303, "1990 General", None, None, None, None)])
    index.fix_measure_effective(con, LOG, tmp_path)
    kind, date, uncertain, note = _got(con)[13528]
    assert (kind, date, uncertain) == ("not_on_ballot", None, 0)  # had been proclaimed, dated 1990-11-06
    assert "WAS NOT CERTIFIED BY THE SECRETARY OF STATE. THE PROPOSITION DID NOT QUALIFY" in note


def test_a_measure_the_volume_does_not_number_takes_the_proposition_printed_above_it(tmp_path):
    con = _con()
    s = "44th-legislature-1st-regular-session"
    vol = "session-laws-volume-2-chapters-224-to-end"
    # Laws 1999, vol. 2, p. 953: Prop 301 of 1998, rejected 464,776 to 494,520, which the volume's chapter calls MEASURE-1
    page = (
        "1998 ELECTION RESULTS\n\nPROPOSITION 301\nOFFICIAL TITLE\nREFERENDUM PETITION\nREFERENDUM ORDERED BY PETITION OF "
        "THE PEOPLE\n\nAN ACT\nAMENDING SECTIONS 13-901.01, 13-3420, 134304 AND 13-4314; ARIZONA\nREVISED STATUTES; "
        "RELATING TO DRUG OFFENSES."
    )
    _write(tmp_path / "1999" / s / vol / "pages" / "p0953.md", page)
    text = (
        "REFERENDUM PETITION REFERENDUM ORDERED BY PETITION OF THE PEOPLE\n\nAN ACT AMENDING SECTIONS 13-901.01, "
        "13-3420, 134304 AND 13-4314; ARIZONA REVISED STATUTES; RELATING TO DRUG OFFENSES."
    )
    _measure(con, tmp_path, 16458, s, 1999, "MEASURE-1", vol, 953, 958, text)
    _ballot(con, [(s, 1999, 301, "1998 General", 464776, 494520, 0, None)])
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, eff_kind, eff_date) VALUES (16458, 'amend', ?, 'stated', '1999-01-01')",
        [("13-901.01",), ("13-3420",), ("13-4304",)],
    )
    index.fix_measure_effective(con, LOG, tmp_path)
    assert _got(con)[16458][:2] == ("rejected", None)
    # its three amendments read as never in effect, a section's own date gone with the act's
    assert con.execute("SELECT DISTINCT effective_kind, effective FROM events WHERE act_id = 16458").fetchall() == [
        ("rejected", None)
    ]
