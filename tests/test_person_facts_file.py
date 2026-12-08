"""data/person_facts: the facts read from Richards' legislative biographies, and their links to the persons table.

The volumes are in copyright, so the files keep facts and page numbers only; these tests hold that line."""

import csv
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FACTS = ROOT / "data" / "person_facts" / "richards_biographies.tsv"
LINKS = ROOT / "data" / "person_facts" / "richards_biographies_links.tsv"
DB = ROOT / "dist" / "azlex.sqlite"

FACT_COLUMNS = [
    "name",
    "born",
    "birthplace",
    "died",
    "death_place",
    "party",
    "counties",
    "service",
    "occupation",
    "node_id",
    "page",
]
LINK_COLUMNS = ["bio_row", "person_id", "how"]
DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?")
SERVICE = re.compile(
    r"(?:(?:House|Senate|Leg) \d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)(?:; (?:House|Senate|Leg) \d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)*"
)
COUNTIES = {
    "Apache",
    "Cochise",
    "Coconino",
    "Gila",
    "Graham",
    "Greenlee",
    "La Paz",
    "Maricopa",
    "Mohave",
    "Navajo",
    "Pima",
    "Pinal",
    "Santa Cruz",
    "Yavapai",
    "Yuma",
}
PARTIES = {"Democratic", "Republican", "Populist", "Progressive", "Socialist"}
FIELD_LIMIT = 80  # every field but name and service
UNLIMITED = {"name", "service"}
NAME_LIMIT = 120
SERVICE_LIMIT = 200


def _read(path: Path, columns: list[str]) -> list[dict[str, str]]:
    """Rows of a TSV that opens with '#' comment lines then its header, checking every row's field count."""
    lines = [ln for ln in path.read_text().split("\n") if ln and not ln.startswith("#")]
    reader = list(csv.reader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))
    assert reader[0] == columns
    rows = []
    for i, fields in enumerate(reader[1:], start=2):
        assert len(fields) == len(columns), f"{path.name} data row {i}: {len(fields)} fields, expected {len(columns)}"
        rows.append(dict(zip(columns, fields)))
    return rows


def test_facts_header_names_source_and_the_facts_only_rule():
    head = [ln for ln in FACTS.read_text().split("\n") if ln.startswith("#")]
    text = "\n".join(head)
    assert "Source:" in text
    assert "facts and page numbers only" in text.lower()
    for col in FACT_COLUMNS:
        assert re.search(rf"^#\s+{col}\s", text, re.M), f"header does not describe {col}"


def test_facts_parse_with_the_right_number_of_fields():
    rows = _read(FACTS, FACT_COLUMNS)
    assert len(rows) > 500
    assert all(r["name"] for r in rows)


def test_no_prose_columns():
    banned = {"quote", "text", "bio", "biography", "summary", "notes", "note", "description"}
    for path, cols in ((FACTS, FACT_COLUMNS), (LINKS, LINK_COLUMNS)):
        header = [ln for ln in path.read_text().split("\n") if ln and not ln.startswith("#")][0].split("\t")
        assert header == cols
        assert not banned & {h.lower() for h in header}


def test_dates_match_the_allowed_formats():
    for r in _read(FACTS, FACT_COLUMNS):
        for col in ("born", "died"):
            assert not r[col] or DATE.fullmatch(r[col]), (r["name"], col, r[col])


def test_no_field_is_over_its_limit():
    for r in _read(FACTS, FACT_COLUMNS):
        for col, val in r.items():
            if col == "name":
                assert len(val) <= NAME_LIMIT, (col, val)
            elif col == "service":
                assert len(val) <= SERVICE_LIMIT, (r["name"], col, val)
            else:
                assert len(val) <= FIELD_LIMIT, (r["name"], col, val)


def test_value_shapes():
    for r in _read(FACTS, FACT_COLUMNS):
        assert not r["service"] or SERVICE.fullmatch(r["service"]), (r["name"], r["service"])
        assert not r["party"] or r["party"] in PARTIES, (r["name"], r["party"])
        assert all(c in COUNTIES for c in r["counties"].split(";") if c), (r["name"], r["counties"])
        assert re.fullmatch(r"4\d{4}", r["node_id"])
        assert r["page"].isdigit() and int(r["page"]) >= 1
        assert len(r["occupation"].split()) <= 3, (r["name"], r["occupation"])


def test_links_parse_and_use_known_labels():
    facts = _read(FACTS, FACT_COLUMNS)
    keys = {f"{r['node_id']}:{r['page']}:{r['name']}" for r in facts}
    links = _read(LINKS, LINK_COLUMNS)
    assert links
    for r in links:
        assert r["how"] in {"exact", "close", "ambiguous"}, r
        assert r["person_id"].isdigit()
        assert r["bio_row"] in keys, r


@pytest.mark.skipif(not DB.exists(), reason="dist/azlex.sqlite is not built")
def test_every_linked_person_id_exists_in_the_index():
    ids = {r["person_id"] for r in _read(LINKS, LINK_COLUMNS)}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        known = {str(i) for (i,) in con.execute("SELECT id FROM persons")}
    finally:
        con.close()
    assert ids <= known, sorted(ids - known)[:10]
