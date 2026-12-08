"""data/directories: members, committee assignments and officers read from the Legislature's directories (1915-2002).

The volumes are in copyright, so the files keep facts and page numbers only, and no contact details; these tests hold
that line and check each file's shape."""

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "directories"

COLUMNS = {
    "members.tsv": ["legislature", "chamber", "district", "party", "name", "city", "node_id", "page"],
    "committees.tsv": ["legislature", "chamber", "committee", "member", "role", "node_id", "page"],
    "officers.tsv": ["legislature", "chamber", "office", "name", "node_id", "page"],
}
NODE_LEGISLATURE = {
    "102985": "2",
    "102986": "3",
    "102987": "9",
    "102988": "15",
    "102989": "19",
    "102990": "22",
    "102991": "23",
    "102992": "25",
    "102993": "27",
    "102994": "30",
    "102995": "33",
    "102996": "35",
    "102997": "42",
    "102998": "43",
    "102999": "44",
    "103000": "45",
}
OFFICES = {
    "President",
    "Speaker",
    "President Pro Tempore",
    "Speaker Pro Tempore",
    "Secretary",
    "Secretary of the Senate",
    "Chief Clerk",
    "Majority Leader",
    "Majority Floor Leader",
    "Minority Leader",
    "Minority Floor Leader",
    "Assistant Majority Leader",
    "Assistant Minority Leader",
    "Majority Whip",
    "Minority Whip",
    "Republican Leader",
    "Democratic Leader",
    "Republican Whip",
    "Democratic Whip",
    "Floor Leader",
    "Assistant Floor Leader",
}
FIELD_LIMIT = 80
ADDRESS_LIKE = [
    re.compile(r"\d{3}-\d{4}"),
    re.compile(r"(?<!\d)\d{5}(-\d{4})?$"),
    re.compile(r"(Street|St\.|Ave|Drive|Road|Rd\.|Blvd)\W*\d"),
    re.compile(r"\(\d{3}\)"),
    re.compile(r"@"),
]


def _read(name: str) -> tuple[list[str], list[dict[str, str]]]:
    """(header comment lines, rows), checking each row's field count."""
    comments: list[str] = []
    lines = (DIR / name).read_text().splitlines()
    body = []
    for ln in lines:
        if ln.startswith("#"):
            comments.append(ln)
        else:
            body.append(ln)
    reader = csv.reader(body, delimiter="\t", quoting=csv.QUOTE_NONE)
    header = next(reader)
    assert header == COLUMNS[name], header
    rows = []
    for fields in reader:
        assert len(fields) == len(header), fields
        rows.append(dict(zip(header, fields)))
    return comments, rows


def test_headers_name_the_source_and_the_limits():
    for name, cols in COLUMNS.items():
        comments, _ = _read(name)
        text = " ".join(comments).lower()
        assert "arizona legislative council" in text, name
        assert "facts and page numbers only; no addresses or telephone numbers" in text, name
        assert cols[0] in text and "page" in text, name


def test_every_file_parses_with_allowed_values():
    for name in COLUMNS:
        _, rows = _read(name)
        assert rows, name
        for r in rows:
            assert r["chamber"] in {"house", "senate"}, r
            assert r["node_id"] in NODE_LEGISLATURE, r
            assert r["legislature"] == NODE_LEGISLATURE[r["node_id"]], r
            assert r["page"].isdigit() and 1 <= int(r["page"]) <= 60, r
            if name == "committees.tsv":
                assert r["role"] in {"chair", "vice chair", "member"}, r
                assert r["committee"] and r["member"], r
            if name == "members.tsv":
                assert r["party"] in {"", "D", "R"}, r
                assert re.match(r"^[A-Za-z][A-Za-z'.\- ]+, [A-Za-z]", r["name"]), r
                assert not re.search(r"\d", r["city"]), r
            if name == "officers.tsv":
                assert r["office"] in OFFICES, r
                assert r["name"], r


def test_no_address_phone_or_zip_and_no_long_fields():
    for name in COLUMNS:
        _, rows = _read(name)
        for r in rows:
            for col, value in r.items():
                assert len(value) <= FIELD_LIMIT, (name, col, value)
                for pat in ADDRESS_LIKE:
                    assert not pat.search(value), (name, col, value)


def test_officers_are_the_elected_and_chief_staff_officers_only():
    _, rows = _read("officers.tsv")
    for r in rows:
        assert not re.search(
            r"sergeant|assistant (secretary|chief)|aide|attach|steno|clerk of|chaplain|counsel",
            r["name"] + " " + r["office"],
            re.I,
        ), r
    chambers = {(r["legislature"], r["chamber"], r["office"]) for r in rows}
    assert ("33", "house", "Speaker") in chambers
    assert ("42", "senate", "President") in chambers


def test_each_directory_with_members_has_both_chambers_and_the_expected_layouts():
    _, members = _read("members.tsv")
    _, committees = _read("committees.tsv")
    by_node: dict[str, set[str]] = {}
    for r in members:
        by_node.setdefault(r["node_id"], set()).add(r["chamber"])
    for node in NODE_LEGISLATURE:
        if node != "102985":
            assert by_node.get(node) == {"house", "senate"}, node
    with_committees = {r["node_id"] for r in committees}
    # the directories that print committee assignments
    for node in ("102986", "102987", "102988", "102990", "102992", "102995", "102997", "102998", "102999", "103000"):
        assert node in with_committees, node
    # and those that do not (pocket lists and excerpts)
    for node in ("102989", "102991", "102993", "102994", "102996"):
        assert node not in with_committees, node


def test_committee_chairs_are_marked_where_the_directory_marks_them():
    _, rows = _read("committees.tsv")
    chairs = {(r["node_id"], r["chamber"], r["committee"]) for r in rows if r["role"] == "chair"}
    assert len([c for c in chairs if c[0] == "102998"]) >= 20
    only_members = {r["node_id"] for r in rows if r["role"] != "member"}
    assert "102986" not in only_members  # 1917 marks no chairs


def test_disagreements_file_lists_equal_quality_pairs_without_contact_details():
    path = DIR / "disagreements.tsv"
    lines = path.read_text().splitlines()
    comments = [ln for ln in lines if ln.startswith("#")]
    body = [ln for ln in lines if not ln.startswith("#")]
    assert "facts and page numbers only; no addresses or telephone numbers" in " ".join(comments).lower()
    reader = csv.reader(body, delimiter="\t", quoting=csv.QUOTE_NONE)
    header = next(reader)
    assert header == ["table", "node_id", "chamber", "page", "text_layer", "tesseract"]
    n = 0
    for fields in reader:
        assert len(fields) == len(header), fields
        r = dict(zip(header, fields))
        assert r["table"] in {"members", "committees", "officers"}, r
        assert r["node_id"] in NODE_LEGISLATURE and r["chamber"] in {"house", "senate"}, r
        assert r["page"].isdigit(), r
        for col, value in r.items():
            assert len(value) <= FIELD_LIMIT, (col, value)
            for pat in ADDRESS_LIKE:
                assert not pat.search(value), (col, value)
        n += 1
    assert n > 50


def test_both_readings_recover_the_2002_speaker_and_the_1941_house_page_19():
    _, officers = _read("officers.tsv")
    assert any(r["legislature"] == "45" and r["chamber"] == "house" and r["office"] == "Speaker" for r in officers)
    _, members = _read("members.tsv")
    assert sum(1 for r in members if r["node_id"] == "102988" and r["page"] == "19") >= 10
