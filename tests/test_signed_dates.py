"""Approval days the OCR misread 3 as 8, read against the act's filing line and its bill file (signed_dates.settle)."""

import datetime as dt
import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import signed_dates

# Laws 1983, ch. 112 (SB 1062), as the OCR reads the act's closing lines
CLOSE_1983_112 = (
    "Sec. 4. Effective date\nThis act is effective from and after ...\n\n"
    "Approved by the Governor, April 18, 1983.\n\nFiled in the Office of the Secretary of State, April 13, 1983.\n"
)
# Laws 1992, ch. 304 (SB 1017) and ch. 312: both lines read "18"; the session adjourned July 1, 1992
CLOSE_1992 = "Approved by the Governor, July 18, 1992.\n\nFiled in the Office of the Secretary of State, July 18, 1992.\n"
# Laws 1953, ch. 10 (HB 54): the approval's year and day misread, the filing line right
CLOSE_1953_10 = "Approved by the Governor—March 8, 1958.\n\nFiled in the Office of the Secretary of State—March 3, 1953.\n"


def _db(acts: list[tuple]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, sine_die) VALUES ('s83', 1983, '1983-04-23')")
    con.execute("INSERT INTO sessions (slug, year, sine_die) VALUES ('s92', 1992, '1992-07-01')")
    con.execute("INSERT INTO sessions (slug, year, sine_die) VALUES ('s53', 1953, '1953-03-19')")
    for aid, slug, year, ch, bill, signed, printed, ekind, close in acts:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, signed_date, signed_date_printed,"
            " signed_source, effective_kind, effective_date) VALUES (?,?,?,'act',?,?,?,?,?,'ocr',?,?)",
            (aid, slug, year, ch, bill, f"p{aid}", signed, printed, ekind, signed if ekind == "emergency" else "1983-07-27"),
        )
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (?, '1', ?)", (aid, index.z("Sec. 1. ...")))
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (?, '2', ?)", (aid, index.z(close)))
    return con


def _row(con, aid):
    return dict(con.execute("SELECT * FROM acts WHERE id = ?", (aid,)).fetchone())


def test_the_filing_line_gives_the_day(monkeypatch, tmp_path):
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: {})
    con = _db([(9983, "s83", 1983, "112", "SB1062", "1983-04-18", None, "general", CLOSE_1983_112)])
    out = signed_dates.settle(con, tmp_path, log=lambda *a: None)
    r = _row(con, 9983)
    assert (r["signed_date"], r["signed_date_printed"]) == ("1983-04-13", "1983-04-18")
    assert "filing with the Secretary of State on April 13, 1983" in r["signed_source"]
    assert r["signed_note"] is None and out["corrected"] == 1


def test_an_emergency_measure_moves_with_its_day(monkeypatch, tmp_path):
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: {})
    con = _db([(9983, "s83", 1983, "112", "SB1062", "1983-04-18", None, "emergency", CLOSE_1983_112)])
    signed_dates.settle(con, tmp_path, log=lambda *a: None)
    assert _row(con, 9983)["effective_date"] == "1983-04-13"


def test_the_bill_file_gives_the_day_and_the_rest_are_noted(monkeypatch, tmp_path):
    file = {("s92", "SB1017"): {"1992-07-13": "the bill file's record of the signing (senate file 73128 pp. 1-2)"}}
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: file)
    con = _db(
        [
            (13859, "s92", 1992, "304", "SB1017", "1992-07-18", None, "general", CLOSE_1992),
            (13867, "s92", 1992, "312", "SB1035", "1992-07-18", None, "general", CLOSE_1992),
        ]
    )
    out = signed_dates.settle(con, tmp_path, log=lambda *a: None)
    r = _row(con, 13859)
    assert r["signed_date"] == "1992-07-13" and "senate file 73128" in r["signed_source"]
    # no record gives ch. 312's day: the print kept, and said to be impossible as printed
    r = _row(con, 13867)
    assert r["signed_date"] == "1992-07-18" and r["signed_date_printed"] is None
    assert "after the last day the Governor could act on it (July 13, 1992" in r["signed_note"]
    assert out == {"corrected": 1, "corrected by the bill file": 1, "noted uncertain": 1}


def test_a_misread_filing_year_is_no_witness(monkeypatch, tmp_path):
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: {})
    # the index has corrected the approval's year (1958 -> 1953); the filing line reads 1953: a witness
    con = _db([(3700, "s53", 1953, "10", "HB54", "1953-03-08", "1958-03-08", "general", CLOSE_1953_10)])
    signed_dates.settle(con, tmp_path, log=lambda *a: None)
    r = _row(con, 3700)
    assert (r["signed_date"], r["signed_date_printed"]) == ("1953-03-03", "1958-03-08")
    assert "the print reads March 8, 1958" in r["signed_source"]
    # a filing line read "1958" witnesses nothing
    con = _db([(3700, "s53", 1953, "10", "HB54", "1953-03-08", None, "general", CLOSE_1953_10.replace("3, 1953", "3, 1958"))])
    signed_dates.settle(con, tmp_path, log=lambda *a: None)
    assert _row(con, 3700)["signed_date"] == "1953-03-08"


def test_a_day_not_ending_in_8_is_never_moved():
    assert signed_dates.corrected_day(dt.date(1983, 4, 19), dt.date(1983, 4, 14), {}) is None


def test_governor_deadline_skips_sundays():
    # 1992: adjourned Wednesday July 1; ten days, Sundays (July 5, 12) excepted: Monday July 13
    assert signed_dates.governor_deadline(dt.date(1992, 7, 1)) == dt.date(1992, 7, 13)


def test_get_act_says_the_date_may_be_misread(monkeypatch, tmp_path):
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: {})
    con = _db([(13867, "s92", 1992, "312", "SB1035", "1992-07-18", None, "general", CLOSE_1992)])
    signed_dates.settle(con, tmp_path, log=lambda *a: None)
    cav = [c for c in store.get_act(con, act_id=13867)["caveats"] if c["code"] == "signed_uncertain"]
    assert cav and "may be misread" in cav[0]["text"]
