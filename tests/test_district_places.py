"""Census places in districts: ``districts.places`` on a small place file written as a TIGER shapefile (Flagstaff
and Tusayan with their real names, codes and internal points; outlines simplified to boxes, Tusayan's its real
bounding box) and real 2020 block groups (centre, county and population as the Esri layer gives them), two
districts split along a line of latitude, the index's places tables, and get_district(place=..., include_places=True)."""

import json
import sqlite3
import struct
import zipfile

import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.elections import districts

# real block groups: two of Flagstaff's (in LD 6 and LD 7 on the 2022 map), and the one nearest Tusayan, whose
# centre lies outside the town
BLOCK_GROUPS = [
    {"GEOID": "040050002001", "County_Name": "Coconino County", "P0010001": 1717, "x": -111.634722, "y": 35.205308},
    {"GEOID": "040050011012", "County_Name": "Coconino County", "P0010001": 1921, "x": -111.671882, "y": 35.178744},
    {"GEOID": "040050023011", "County_Name": "Coconino County", "P0010001": 1784, "x": -112.162325, "y": 36.047440},
]


def _square(x0, y0, x1, y1):
    return [(x0, y1), (x1, y1), (x1, y0), (x0, y0), (x0, y1)]  # clockwise: an outer ring


def _shapefile(rings: list[list[tuple]]) -> bytes:
    out = bytearray(100)
    for i, ring in enumerate(rings, 1):
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        body = struct.pack("<i4d2ii", 5, min(xs), min(ys), max(xs), max(ys), 1, len(ring), 0)
        body += b"".join(struct.pack("<dd", *p) for p in ring)
        out += struct.pack(">ii", i, len(body) // 2) + body
    return bytes(out)


def _dbf(rows: list[dict]) -> bytes:
    fields = list(rows[0])
    widths = {f: max(len(f), *(len(r[f]) for r in rows)) for f in fields}
    size = 1 + sum(widths.values())
    header = 32 + 32 * len(fields) + 1
    out = bytearray(struct.pack("<BBBBIHH", 3, 0, 0, 0, len(rows), header, size) + bytes(20))
    for f in fields:
        out += f.encode().ljust(11, b"\0") + b"C" + bytes(4) + bytes([widths[f]]) + bytes(15)
    out += b"\r"
    for r in rows:
        out += b" " + b"".join(r[f].encode().ljust(widths[f]) for f in fields)
    return bytes(out)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "irc-2022").mkdir()
    feats = [{"attributes": {k: b[k] for k in ("GEOID", "County_Name", "P0010001")}, "centroid": {"x": b["x"], "y": b["y"]}}
             for b in BLOCK_GROUPS]  # fmt: skip
    (tmp_path / "irc-2022" / "block_groups_0.json").write_text(json.dumps({"features": feats}))
    places = [
        {"STATEFP": "04", "GEOID": "0423620", "NAME": "Flagstaff", "NAMELSAD": "Flagstaff city", "LSAD": "25",
         "CLASSFP": "C1", "INTPTLAT": "+35.1852121", "INTPTLON": "-111.6206977"},
        {"STATEFP": "04", "GEOID": "0477585", "NAME": "Tusayan", "NAMELSAD": "Tusayan town", "LSAD": "43",
         "CLASSFP": "C1", "INTPTLAT": "+35.9549610", "INTPTLON": "-112.1201953"},
        {"STATEFP": "04", "GEOID": "0470320", "NAME": "Sun City", "NAMELSAD": "Sun City CDP", "LSAD": "57",
         "CLASSFP": "U1", "INTPTLAT": "+33.6155005", "INTPTLON": "-112.2831084"},
        {"STATEFP": "04", "GEOID": "0470530", "NAME": "Sun Lakes", "NAMELSAD": "Sun Lakes CDP", "LSAD": "57",
         "CLASSFP": "U1", "INTPTLAT": "+33.2149546", "INTPTLON": "-111.8699729"},
    ]  # fmt: skip
    (tmp_path / "tiger").mkdir()
    with zipfile.ZipFile(tmp_path / "tiger" / districts.PLACES_ZIP, "w") as z:
        z.writestr("tl_2020_04_place.dbf", _dbf(places))
        z.writestr(
            "tl_2020_04_place.shp",
            _shapefile(
                [
                    _square(-111.7, 35.1, -111.5, 35.3),
                    _square(-112.172587, 35.926495, -112.052402, 35.99191),
                    _square(-112.30, 33.60, -112.26, 33.63),
                    _square(-111.89, 33.20, -111.85, 33.23),
                ]
            ),
        )
    return tmp_path


def _rows():
    def d(n, ring):
        return {"map": "irc-2022", "kind": "legislative", "district": n, "geometry": {"type": "Polygon", "coordinates": [ring]}}

    return [
        d(6, [list(p) for p in _square(-113, 35.19, -110, 36.5)]),
        d(7, [list(p) for p in _square(-113, 34.0, -110, 35.19)]),
    ]


def test_places_count_block_groups_by_centre_and_split_them_by_district(root):
    got = {p["name"]: p for p in districts.places(_rows(), root)}
    flag = got["Flagstaff"]
    assert (flag["kind"], flag["incorporated"], flag["population"], flag["block_groups"]) == ("city", True, 3638, 2)
    assert [(d["district"], d["population"]) for d in flag["districts"]] == [(6, 1717), (7, 1921)]
    assert flag["counties"] == ["Coconino"]
    tus = got["Tusayan"]
    assert (tus["kind"], tus["population"], tus["districts"]) == ("town", 0, [])
    assert tus["point_districts"] == [{"map": "irc-2022", "kind": "legislative", "district": 6}]


@pytest.fixture
def con(root, tmp_path):
    path = tmp_path / "places.jsonl"
    path.write_text("".join(json.dumps(p) + "\n" for p in districts.places(_rows(), root)))
    c = sqlite3.connect(":memory:")
    c.executescript(index.SCHEMA)
    for n in (6, 7):
        c.execute("INSERT INTO districts (map, kind, district, name, first_year, last_year, population, figures, counties,"
                  " source) VALUES ('irc-2022', 'legislative', ?, ?, 2022, 2030, 238000, '{}', '{}', 'IRC')",
                  (n, f"District {n}"))  # fmt: skip
    c.execute("INSERT INTO members (session_slug, year, chamber, name, party, district) VALUES"
              " ('57th-legislature-1st-regular-session', 2025, 'senate', 'Theresa Hatathlie', 'D', 6)")  # fmt: skip
    assert index.index_places(c, lambda *a: None, path) == {"places": 4, "without_block_groups": 3, "district_places": 2}
    c.row_factory = sqlite3.Row
    return c


def test_get_district_by_place_gives_each_district_s_share(con):
    got = store.get_district(con, place="City of Flagstaff, AZ")
    res = got["result"]
    assert res["place"]["name"] == "Flagstaff" and res["place"]["population"] == 3638
    assert [(d["district"], d["share_pct"]) for d in res["districts"]] == [(7, 52.8), (6, 47.2)]
    assert res["districts"][1]["members"][0]["name"] == "Theresa Hatathlie"
    assert any("approximate" in c["text"] for c in got["caveats"])


def test_a_place_with_no_block_group_centre_gets_its_internal_point_s_district(con):
    got = store.get_district(con, place="tusayan")
    assert [(d["district"], d["population"]) for d in got["result"]["districts"]] == [(6, None)]
    assert any("internal point" in c["text"] for c in got["caveats"])
    assert store.get_district(con, place="Nowhere")["caveats"][0]["code"] == "not_found"


def test_include_places_lists_a_district_s_places_and_the_default_does_not(con):
    plain = store.get_district(con, 6)
    assert "places" not in plain["result"]
    six = store.get_district(con, 6, include_places=True)["result"]["places"]
    assert [(p["name"], p["population"], p["share_of_place_pct"]) for p in six] == [
        ("Flagstaff", 1717, 47.2),
        ("Tusayan", None, None),
    ]


def test_a_name_ending_in_city_is_looked_up_whole_first(con):
    assert store.get_district(con, place="Sun City")["result"]["place"]["namelsad"] == "Sun City CDP"
    assert store.get_district(con, place="Flagstaff city")["result"]["place"]["name"] == "Flagstaff"
    sun = store.get_district(con, place="Sun")
    assert sun["caveats"][0]["code"] == "ambiguous" and len(sun["result"]["places"]) == 2
