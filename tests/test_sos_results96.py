from azlex_tools.elections.sos_results96 import parse_page

GENERAL = """<HTML><HEAD><TITLE>STATE SENATOR - DISTRICT NO. 4</TITLE></HEAD><table>
<tr><td></td><td><b><sp>FARNSWORTH<br>REP</b></td><td><b><sp>BROWN<br>DEM</b></td><td><b>Precincts</b></td>
<td><b>Precincts<br>Reporting</b></td><td><b>Percent of<br>Precincts</b></td></tr>
<tr><td><b>APACHE</b></td><td>2102</td><td>2946</td><td>9</td><td>9</td><td>100.0%</td></tr>
<tr><td><b>MARICOPA</b></td><td>1</td><td>0</td><td>1</td><td>1</td><td>100.0%</td></tr>
<tr><td><b>SANTA CRUZ</b></td><td>0</td><td>0</td><td>1</td><td>1</td><td>100.0%</td></tr>
<tr><td><b>Total</b></td><td>2103</td><td>2946</td><td>11</td><td>11</td><td>100.0%</td></tr>
<tr><td><b>Percentages</b></td><td>41.6%</td><td>58.3%</td><td>-</td><td>-</td><td>-</td></tr>
</table><p>Last Updated on Monday, November 25, 1996 at 11:41:53 AM</HTML>"""

PRIMARY = """<HTML><HEAD><TITLE>Republican Party - STATE SENATOR - DISTRICT NO. 2</TITLE></HEAD><table>
<tr><td></td><td><b><sp>WETTAW<sp></b></td><td><b>Totals</b></td><td><b>Precincts</b></td></tr>
<tr><td><b>COCONINO</b></td><td>3010</td><td>3010</td><td>48</td></tr>
<tr><td><b>Total</b></td><td>3010</td><td>3010</td><td>48</td></tr></table></HTML>"""


def test_general_page_columns_by_candidate_and_county():
    got = parse_page(GENERAL)
    assert got is not None
    assert got["race"] == "STATE SENATOR - DISTRICT NO. 4" and got["updated"] == "November 25, 1996"
    far, brown = got["candidates"]
    assert (far["name"], far["party"], far["votes"]) == ("FARNSWORTH", "REP", 2103)
    assert far["counties"] == {"Apache": 2102, "Maricopa": 1, "Santa Cruz": 0}
    assert brown["counties"]["Apache"] == 2946 and brown["votes"] == 2946


def test_primary_page_takes_the_party_from_the_title_and_skips_totals_column():
    got = parse_page(PRIMARY)
    assert got is not None
    assert got["race"] == "STATE SENATOR - DISTRICT NO. 2" and got["party"] == "REP"
    assert [(c["name"], c["party"], c["votes"]) for c in got["candidates"]] == [("WETTAW", "REP", 3010)]


def test_the_pages_settle_a_scanned_row_and_add_the_ones_the_readers_missed(tmp_path):
    from azlex_tools.elections import sos_results96 as s

    (tmp_path / "1996general").mkdir()
    (tmp_path / "1996general" / "gen3104.htm").write_text(GENERAL)
    rows = [
        {"file": s.GE, "race": "STATE SENATOR DISTRICT NO. 4", "party": "REP", "name": "David Christian Farnsworth",
         "votes": 2108, "counties": {"Apache": 2102, "Maricopa": 6}, "checks": "no TOTAL", "read": "ocr"},
    ]  # fmt: skip
    key = (s.GE, ("State Senator", 4), "DEM", "brown")
    got, n = s.with_results96(rows, root=tmp_path, names={key: "Jack A. Brown"})
    assert n == 2
    far, brown = got
    assert far["votes"] == 2103 and far["counties"] == {"Apache": 2102, "Maricopa": 1} and far["checks"] is None
    assert far["name"] == "David Christian Farnsworth" and far["read"] == "ocr+results96"
    assert (brown["name"], brown["party"], brown["votes"], brown["read"]) == ("Jack A. Brown", "DEM", 2946, "results96")
