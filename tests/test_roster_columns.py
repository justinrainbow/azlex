"""The 1967-1974 Session Laws' district lists: a senator and a representative on one line, the representative's party
mark lost or a footnote's star in its place (``azlex_tools.people.rosters.parse_district_pages``)."""

from azlex_tools.people import rosters


def _members(lines, page):
    return [
        (m["chamber"], m["name"], m["district"], m.get("note")) for m in rosters.parse_district_pages([(page, {"lines": lines})])
    ]


def test_a_senator_beside_a_starred_representative():
    """1969 Session Laws p. 25 (Arizona Memory 20969): "John B. Conlan (R) *Peter Kay" under 8-C's "Senator:
    Representatives:" is Senator Conlan and Representative Kay, not Representative Conlan."""
    lines = [
        [902, 927, "DISTRICT NO. 8—MARICOPA COUNTY", 1041, 1195],
        [1588, 1612, "8-C", 228, 281],
        [1621, 1660, "Senator: Representatives:", 848, 1113],
        [1661, 1690, "John B. Conlan (R) *Peter Kay", 951, 1016],
        [1690, 1720, "5937 E. Cheney Road 5002 Calle Redonda", 1022, 1162],
        [1720, 1749, "Scottsdale, Arizona 85251 Phoenix, Arizona 85018", 1143, 1224],
        [1750, 1775, "Sam Flake (R)", 1050, 1098],
    ]
    assert _members(lines, 25) == [
        ("senate", "John B. Conlan", 8, "subdistrict 8-C"),
        ("house", "Peter Kay", 8, "subdistrict 8-C"),
        ("house", "Sam Flake", 8, "subdistrict 8-C"),
    ]


def test_a_senator_beside_a_representative_whose_party_mark_was_lost():
    """1971 Session Laws p. 22 (20971): "F. T. "Limie" Gibbings (D) Etta Mae Hutcheson"."""
    lines = [
        [2150, 2178, "DISTRICT NO. 11—PIMA COUNTY", 1048, 1206],
        [2212, 2252, "Senator: Representatives:", 928, 1172],
        [2264, 2296, "F. T. “Limie” Gibbings (D) Etta Mae Hutcheson", 1085, 1245],
        [2296, 2330, "145 E. University Blvd. 337 South Fourth Ave.", 1218, 1285],
    ]
    assert [(c, n) for c, n, _, _ in _members(lines, 22)] == [
        ("senate", "F. T. “Limie” Gibbings"),
        ("house", "Etta Mae Hutcheson"),
    ]
