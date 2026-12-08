"""data/districts/school_districts.tsv: the House's "School Districts and Legislative Districts" volumes, FY 1987-88 to 1999-2000."""

from __future__ import annotations

import re
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data/districts/school_districts.tsv"
FIELDS = ["fiscal_year", "county", "school_district", "ctd", "legislative_district", "share", "node_id", "page"]
COUNTIES = {"Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz", "Maricopa", "Mohave", "Navajo",
            "Pima", "Pinal", "Santa Cruz", "Yavapai", "Yuma"}  # fmt: skip
YEARS = {"1987-88", "1992-93", "1994-95", "1995-96", "1999-2000"}
NODES = {"1987-88": "331085", "1992-93": "331086", "1994-95": "331087", "1995-96": "331089", "1999-2000": "331088"}


def rows() -> list[dict[str, str]]:
    lines = [ln for ln in FILE.read_text().splitlines() if ln and not ln.startswith("#")]
    assert lines[0].split("\t") == FIELDS
    return [dict(zip(FIELDS, ln.split("\t"), strict=True)) for ln in lines[1:]]


def test_header_comment_names_the_source():
    head = [ln for ln in FILE.read_text().splitlines() if ln.startswith("#")]
    text = "\n".join(head)
    assert "School Districts and Legislative Districts" in text
    assert all(n in text for n in NODES.values())
    assert all(f in text for f in FIELDS)


def test_every_line_has_the_right_field_count():
    for ln in FILE.read_text().splitlines():
        if ln and not ln.startswith("#"):
            assert len(ln.split("\t")) == len(FIELDS), ln


def test_counties_are_arizonas_fifteen():
    assert {r["county"] for r in rows()} <= COUNTIES


def test_legislative_districts_are_1_to_30():
    for r in rows():
        assert 1 <= int(r["legislative_district"]) <= 30, r


def test_fiscal_year_is_one_of_the_five_and_matches_its_node():
    rs = rows()
    assert {r["fiscal_year"] for r in rs} == YEARS
    for r in rs:
        assert r["node_id"] == NODES[r["fiscal_year"]], r
        assert int(r["page"]) > 0


def test_ctd_codes_have_a_valid_county_and_agree_with_the_county_column():
    codes = {"01": "Apache", "02": "Cochise", "03": "Coconino", "04": "Gila", "05": "Graham", "06": "Greenlee", "07": "Maricopa",
             "08": "Mohave", "09": "Navajo", "10": "Pima", "11": "Pinal", "12": "Santa Cruz", "13": "Yavapai", "14": "Yuma",
             "15": "La Paz"}  # fmt: skip
    for r in rows():
        assert re.fullmatch(r"\d\d-\d\d-\d\d", r["ctd"]), r
        assert codes[r["ctd"][:2]] == r["county"], r


def test_one_row_per_year_district_and_legislative_district():
    keys = [(r["fiscal_year"], r["ctd"], r["legislative_district"]) for r in rows()]
    assert len(keys) == len(set(keys))


def test_every_legislative_district_has_school_districts_each_year():
    rs = rows()
    for year in YEARS:
        assert {int(r["legislative_district"]) for r in rs if r["fiscal_year"] == year} == set(range(1, 31)), year
