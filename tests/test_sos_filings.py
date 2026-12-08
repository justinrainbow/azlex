from azlex_tools.session_laws import sos_filings as s


def test_session_names_map_to_slugs():
    assert s.session_slug("Forty-second Legislature - Second Regular Session (1996)") == "42nd-legislature-2nd-regular-session"
    assert s.session_slug("Fiftieth Legislature - Fourth Special Session (2011)") == "50th-legislature-4th-special-session"
    assert s.session_slug("Fifty-eight Legislature – First Regular Session (2027)") == "58th-legislature-1st-regular-session"


def test_a_filings_row_is_read():
    page = ('<table id="ctl00_PageContent_FilingsGridView"><tr><th>Bill</th></tr><tr valign="top"> <td>HB2468</td><td>CH1</td>'
            '<td class="noprint"><a href="PDFs/2016/x/CH_01.pdf">View</a></td><td>02/10/16</td><td>02/11/16</td>'
            "<td>RELATING TO INTERNET CRIMES</td><td>Emergency</td> </tr></table>")  # fmt: skip
    (r,) = s.rows(page)
    assert (r["bill"], r["chapter"], r["approved"], r["filed"], r["effective"]) == (
        "HB2468",
        1,
        "2016-02-10",
        "2016-02-11",
        "Emergency",
    )
    assert r["pdf"].endswith("PDFs/2016/x/CH_01.pdf")


def test_check_counts_both_ways():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (session_slug TEXT, kind TEXT, chapter TEXT, bill TEXT, signed_date TEXT)")
    con.executemany(
        "INSERT INTO acts VALUES (?, 'act', ?, ?, ?)",
        [("s", "1", "HB2001", "2016-02-10"), ("s", "2", "SB1002", "2016-02-11"), ("s", "3", "HB2003", None)],
    )
    filings = [
        {"session_slug": "s", "chapter": 1, "bill": "HB2001", "approved": "2016-02-10"},  # matches
        {"session_slug": "s", "chapter": 2, "bill": "SB1009", "approved": "2016-02-12"},  # bill and date differ
        {"session_slug": "s", "chapter": 4, "bill": "HB2004", "approved": "2016-02-13"},  # no act of ours
    ]
    c = s.check(con, filings)
    assert (c["matched"], c["bill_differs"], c["signed_differs"], c["no_act"], c["acts_not_filed"]) == (2, 1, 1, 1, 1)


def test_bills_dates_and_ordinals_are_read_as_printed_slips_allow():
    assert [s._bill(x) for x in ("HB_2211", "HB2819W/", "JB2335", "1095")] == ["HB2211", "HB2819", "HB2335", "SB1095"]
    assert s._date("02/30/05") is None and s._ordinal("Fifty-nineth") == 59
