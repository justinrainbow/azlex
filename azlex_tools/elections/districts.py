"""The Arizona Independent Redistricting Commission's approved legislative and congressional maps
(``scripts/spiders/irc_districts.py``): each district's figures as the commission gives them, and the counties it
covers, worked out from the 2020 census block groups whose centre falls inside it (a block group is assigned whole,
so a county's share is to within one block group; a county with none inside a district is not counted in it).

No geometry library: a point-in-polygon test (even-odd rule, holes and multipolygons included) on the outlines.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path("data/research/districts")
# the maps fetched, the elections they apply to (the 2022 primary to the 2030 general), and the source to cite
MAPS = {
    "irc-2022": {
        "years": (2022, 2030),
        "source": "Arizona Independent Redistricting Commission, Approved Official Legislative and Congressional Maps "
        "(irc-az.maps.arcgis.com); counties from the 2020 census block groups (Esri Living Atlas)",
    }
}
# the commission's field names, as the columns they become
FIELDS = {
    "POPULATION": "population",
    "TARGET_DEV": "deviation",
    "TARGET_D_1": "deviation_pct",
    "TOTAL18": "voting_age_population",
    "CompDemVot": "competitiveness_dem_pct",
    "CompRepVot": "competitiveness_rep_pct",
    "Pres2016_D": "pres_2016_dem_pct",
    "Pres2020_D": "pres_2020_dem_pct",
    "Sen2018_DE": "senate_2018_dem_pct",
    "Sen2020_DE": "senate_2020_dem_pct",
    "Gov2018_DE": "governor_2018_dem_pct",
    "AtG2018_DE": "attorney_general_2018_dem_pct",
    "SecState20": "secretary_of_state_2018_dem_pct",
    "Treas2018_": "treasurer_2018_dem_pct",
    "SuptEd2018": "superintendent_2018_dem_pct",
    "Mine2018_D": "mine_inspector_2018_dem_pct",
    "OMB_LATINO": "latino_pct",
    "OMB_NH_WHT": "white_non_hispanic_pct",
    "OMB_BLK_P": "black_pct",
    "OMB_ASNPI_": "asian_pacific_islander_pct",
    "OMB_NATIVE": "native_american_pct",
    "ST1519_M2_": "cvap_2015_2019",
    "ST1519_M21": "cvap_latino_pct",
    "ST1519_M22": "cvap_white_non_hispanic_pct",
    "ST1519_M23": "cvap_black_pct",
    "ST1519_M24": "cvap_native_american_pct",
    "ST1519_M25": "cvap_asian_pacific_islander_pct",
    "G_AINH18": "native_american_voting_age_population",
    "G_AINH18_P": "native_american_voting_age_pct",
}


# the Census Bureau's TIGER/Line maps (``scripts/spiders/census_tiger_districts.py``): the districts drawn before 2022,
# outlines only. (map, kind) -> the zip, the district number's field, and the elections the map was used for
TIGER = {
    ("tiger-2012", "legislative"): ("tl_2016_04_sldu.zip", "SLDUST", (2012, 2020)),
    ("tiger-2012", "congressional"): ("tl_2016_us_cd115.zip", "CD115FP", (2012, 2020)),
    # the commission's 2002 legislative plan was used from 2004 (the 2002 election ran on a federal court's interim plan)
    ("tiger-2002", "legislative"): ("tl_2010_04_sldu10.zip", "SLDUST10", (2004, 2010)),
    ("tiger-2002", "congressional"): ("tl_2010_04_cd111.zip", "CD111FP", (2002, 2010)),
}
TIGER_SOURCE = "U.S. Census Bureau, TIGER/Line Shapefiles ({file}); counties from the 2020 census block groups"


def _dbf(data: bytes) -> list[dict]:
    """The records of a dBASE table (a shapefile's attributes)."""
    import struct

    n, header, size = struct.unpack("<xxxxIHH", data[:12])
    fields, pos = [], 32
    while data[pos] != 0x0D:
        name = data[pos : pos + 11].split(b"\0")[0].decode("ascii")
        fields.append((name, data[pos + 16]))
        pos += 32
    out = []
    for i in range(n):
        rec = data[header + i * size : header + (i + 1) * size]
        if rec[:1] == b"*":  # deleted
            continue
        row, at = {}, 1
        for name, length in fields:
            row[name] = rec[at : at + length].decode("latin-1").strip()
            at += length
        out.append(row)
    return out


def _shp(data: bytes) -> list[dict | None]:
    """The polygons of a shapefile as GeoJSON geometries: each clockwise ring an outer ring, a counter-clockwise one
    a hole in the outer ring before it."""
    import struct

    out, pos = [], 100
    while pos < len(data):
        _, length = struct.unpack(">ii", data[pos : pos + 8])
        rec = data[pos + 8 : pos + 8 + 2 * length]
        pos += 8 + 2 * length
        if struct.unpack("<i", rec[:4])[0] != 5:  # not a polygon (a null shape)
            out.append(None)
            continue
        n_parts, n_points = struct.unpack("<ii", rec[36:44])
        parts = list(struct.unpack(f"<{n_parts}i", rec[44 : 44 + 4 * n_parts])) + [n_points]
        base = 44 + 4 * n_parts
        pts = [struct.unpack("<dd", rec[base + 16 * k : base + 16 * k + 16]) for k in range(n_points)]
        polygons: list[list] = []
        for a, b in zip(parts, parts[1:]):
            ring = [[round(x, 6), round(y, 6)] for x, y in pts[a:b]]
            area = sum(ring[k][0] * ring[k + 1][1] - ring[k + 1][0] * ring[k][1] for k in range(len(ring) - 1))
            if area < 0 or not polygons:  # clockwise: an outer ring
                polygons.append([ring])
            else:
                polygons[-1].append(ring)
        out.append(
            {"type": "MultiPolygon", "coordinates": polygons}
            if len(polygons) > 1
            else {"type": "Polygon", "coordinates": polygons[0]}
        )
    return out


def tiger_districts(root: Path = ROOT) -> list[dict]:
    """Arizona's districts of the TIGER/Line maps held, with their counties (as ``districts``) and no commission
    figures."""
    import zipfile

    folder = root / "tiger"
    if not folder.is_dir():
        return []
    bgs = block_groups(root / "irc-2022")
    out = []
    for (map_id, kind), (zname, field, years) in TIGER.items():
        path = folder / zname
        if not path.is_file():
            continue
        with zipfile.ZipFile(path) as z:
            stem = zname.removesuffix(".zip")
            rows, shapes = _dbf(z.read(f"{stem}.dbf")), _shp(z.read(f"{stem}.shp"))
        for row, g in zip(rows, shapes):
            if g is None or row.get("STATEFP", row.get("STATEFP10", "04")) != "04" or not row[field].isdigit():
                continue  # another state's, or "ZZ" (no district: water)
            out.append(_with_counties({"map": map_id, "kind": kind, "district": int(row[field]),
                                       "name": row.get("NAMELSAD") or row.get("NAMELSAD10"), "geometry": g,
                                       "first_year": years[0], "last_year": years[1],
                                       "source": TIGER_SOURCE.format(file=zname)}, bgs))  # fmt: skip
    return sorted(out, key=lambda r: (r["map"], r["kind"], r["district"]))


def _with_counties(row: dict, bgs: list[dict]) -> dict:
    g = row["geometry"]
    x0, y0, x1, y1 = _bbox(g)
    by_county: dict[str, int] = defaultdict(int)
    for b in bgs:
        if x0 <= b["x"] <= x1 and y0 <= b["y"] <= y1 and contains(g, b["x"], b["y"]):
            by_county[b["county"]] += b["population"]
    row["counties"] = dict(sorted(by_county.items(), key=lambda kv: -kv[1]))
    return row


def _in_ring(x: float, y: float, ring: list) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def contains(geometry: dict, x: float, y: float) -> bool:
    """Whether a GeoJSON Polygon or MultiPolygon holds a point (even-odd over all its rings, so holes count)."""
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    return any(sum(_in_ring(x, y, ring) for ring in polygon) % 2 == 1 for polygon in polygons)


def _bbox(geometry: dict) -> tuple[float, float, float, float]:
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    xs = [p[0] for poly in polygons for ring in poly for p in ring]
    ys = [p[1] for poly in polygons for ring in poly for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def block_groups(folder: Path) -> list[dict]:
    """The census block groups' centre points, county and population, from the fetched pages."""
    out = []
    for f in sorted(folder.glob("block_groups_*.json")):
        for feat in json.loads(f.read_text())["features"]:
            a, c = feat["attributes"], feat.get("centroid")
            if c:
                out.append({"geoid": a["GEOID"], "county": a["County_Name"].removesuffix(" County"),
                            "population": a["P0010001"] or 0, "x": c["x"], "y": c["y"]})  # fmt: skip
    return out


def districts(map_id: str = "irc-2022", root: Path = ROOT) -> list[dict]:
    """Every district of one map, both chambers: its number, the commission's figures, and its counties with the
    population of each inside it (``counties``: county -> population), largest first."""
    folder = root / map_id
    if not folder.is_dir():
        return []
    bgs = block_groups(folder)
    out = []
    for kind in ("legislative", "congressional"):
        path = folder / f"{kind}.geojson"
        if not path.is_file():
            continue
        for feat in json.loads(path.read_text())["features"]:
            p, g = feat["properties"], feat["geometry"]
            x0, y0, x1, y1 = _bbox(g)
            by_county: dict[str, int] = defaultdict(int)
            for b in bgs:
                if x0 <= b["x"] <= x1 and y0 <= b["y"] <= y1 and contains(g, b["x"], b["y"]):
                    by_county[b["county"]] += b["population"]
            row = {"map": map_id, "kind": kind, "district": int(p["DISTRICT"]), "name": p.get("LONGNAME")}
            row.update({col: p.get(src) for src, col in FIELDS.items()})
            row["counties"] = dict(sorted(by_county.items(), key=lambda kv: -kv[1]))
            row["geometry"] = g
            out.append(row)
    return sorted(out, key=lambda r: (r["kind"], r["district"]))


# the Census Bureau's 2020 places (``scripts/spiders/census_tiger_districts.py``): Arizona's cities, towns and
# census-designated places, matched with the same 2020 block groups as the districts' counties
PLACES_ZIP = "tl_2020_04_place.zip"
PLACES_SOURCE = (
    "U.S. Census Bureau, TIGER/Line Shapefiles (tl_2020_04_place.zip); population from the 2020 census block groups "
    "whose centre falls inside the place"
)
# the place file's legal/statistical area codes, as a reader names them
PLACE_KINDS = {"25": "city", "43": "town", "57": "CDP"}


def places(rows: list[dict], root: Path = ROOT) -> list[dict]:
    """Each Census place with its population (the 2020 block groups whose centre falls inside it, each assigned whole)
    and, for every district of ``rows`` (the maps' districts with their outlines), the population of those block
    groups inside the district. A place holding no block group's centre (a small town or CDP inside a larger block
    group) has population 0 and no districts; every place also has the district of each map holding its internal
    point (``point_districts``: the Census Bureau's point inside the place), which names its district without a
    population."""
    import zipfile

    path = root / "tiger" / PLACES_ZIP
    if not path.is_file():
        return []
    with zipfile.ZipFile(path) as z:
        stem = PLACES_ZIP.removesuffix(".zip")
        attrs, shapes = _dbf(z.read(f"{stem}.dbf")), _shp(z.read(f"{stem}.shp"))
    bgs = block_groups(root / "irc-2022")
    found = [(a, g, _bbox(g)) for a, g in zip(attrs, shapes) if g is not None and a.get("STATEFP") == "04"]
    # each block group to the one place holding its centre (places do not overlap)
    place_of: dict[str, str] = {}
    for b in bgs:
        for a, g, (x0, y0, x1, y1) in found:
            if x0 <= b["x"] <= x1 and y0 <= b["y"] <= y1 and contains(g, b["x"], b["y"]):
                place_of[b["geoid"]] = a["GEOID"]
                break
    placed = [b for b in bgs if b["geoid"] in place_of]
    # each district's block groups, of those inside a place: {geoid: [(map, kind, district), ...]}
    shaped = [(r, _bbox(r["geometry"])) for r in rows if r.get("geometry")]
    district_of: dict[str, list[tuple]] = defaultdict(list)
    for r, (x0, y0, x1, y1) in shaped:
        for b in placed:
            if x0 <= b["x"] <= x1 and y0 <= b["y"] <= y1 and contains(r["geometry"], b["x"], b["y"]):
                district_of[b["geoid"]].append((r["map"], r["kind"], r["district"]))
    mine: dict[str, list[dict]] = defaultdict(list)
    for b in placed:
        mine[place_of[b["geoid"]]].append(b)
    out = []
    for a, _g, _ in found:
        own = mine.get(a["GEOID"], [])
        by: dict[tuple, dict] = {}
        for b in own:
            for key in district_of.get(b["geoid"], ()):
                d = by.setdefault(key, {"map": key[0], "kind": key[1], "district": key[2], "population": 0, "block_groups": 0})
                d["population"] += b["population"]
                d["block_groups"] += 1
        x, y = float(a["INTPTLON"]), float(a["INTPTLAT"])
        point = [{"map": r["map"], "kind": r["kind"], "district": r["district"]} for r, (x0, y0, x1, y1) in shaped
                 if x0 <= x <= x1 and y0 <= y <= y1 and contains(r["geometry"], x, y)]  # fmt: skip
        out.append({"geoid": a["GEOID"], "name": a["NAME"], "namelsad": a["NAMELSAD"],
                    "kind": PLACE_KINDS.get(a["LSAD"], a["LSAD"]), "incorporated": a.get("CLASSFP") == "C1",
                    "population": sum(b["population"] for b in own), "block_groups": len(own),
                    "counties": sorted({b["county"] for b in own}),
                    "districts": sorted(by.values(), key=lambda d: (d["map"], d["kind"], d["district"])),
                    "point_districts": point, "point": [x, y], "source": PLACES_SOURCE})  # fmt: skip
    return sorted(out, key=lambda p: p["geoid"])


OUT = Path("data/districts/districts.jsonl")
PLACES_OUT = Path("data/districts/places.jsonl")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Write the districts of the fetched maps, with their counties, for the index.")
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--places-out", type=Path, default=PLACES_OUT)
    args = ap.parse_args(argv)
    rows = [{**r, "first_year": MAPS[m]["years"][0], "last_year": MAPS[m]["years"][1], "source": MAPS[m]["source"]}
            for m in MAPS for r in districts(m, args.root)]  # fmt: skip
    rows += tiger_districts(args.root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{args.out}: {len(rows)} districts")
    found = places(rows, args.root)
    if found:
        args.places_out.parent.mkdir(parents=True, exist_ok=True)
        with args.places_out.open("w") as f:
            for p in found:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        empty = sum(1 for p in found if not p["block_groups"])
        print(f"{args.places_out}: {len(found)} places, {empty} holding no block group's centre")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
