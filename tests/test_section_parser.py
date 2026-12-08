from azlex.parsers.section import parse_creation_date, parse_section


def test_modern_short_section(fixture_text):
    data = parse_section(fixture_text("live/ars_1_00101.htm"))
    assert data["section"] == "1-101"
    assert data["heading"] == "Designation and citation"
    assert len(data["paragraphs"]) == 1
    assert data["paragraphs"][0].startswith("The Arizona Revised Statutes adopted")
    assert '"A.R.S."' in data["paragraphs"][0]  # entities unescaped
    assert data["creation_date"] == "2026-09-08"


def test_modern_long_definitions(fixture_text):
    data = parse_section(fixture_text("live/ars_13_00105.htm"))
    assert data["section"] == "13-105"
    assert data["heading"] == "Definitions"
    assert len(data["paragraphs"]) > 60
    assert data["paragraphs"][0] == "In this title, unless the context otherwise requires:"
    assert data["paragraphs"][1].startswith('1. "Absconder" means')
    assert "\xa0" not in "".join(data["paragraphs"])  # nbsp collapsed


def test_underline_rendering_in_tax_tables(fixture_text):
    data = parse_section(fixture_text("live/ars_43_01011.htm"))
    assert data["section"] == "43-1011"
    joined = "\n".join(data["paragraphs"])
    assert "_If taxable income is:_" in joined
    assert "__" not in joined  # no empty underline markers from the malformed </p><p></u>


def test_old_era_hard_wrapped_page(fixture_text):
    data = parse_section(fixture_text("wayback/ars_2001_1_00101.htm"))
    assert data["section"] == "1-101"
    assert data["heading"] == "Designation and citation"
    assert len(data["paragraphs"]) == 1
    text = data["paragraphs"][0]
    assert "\n" not in text and "  " not in text
    assert "section 1-106, shall be known" in text
    assert data["creation_date"] is None  # "00/12/80" is garbage


def test_old_era_2010_definitions(fixture_text):
    data = parse_section(fixture_text("wayback/ars_2010_13_00105.htm"))
    assert data["section"] == "13-105"
    assert data["paragraphs"][1].startswith('1. "Absconder" means')
    assert data["creation_date"] is None  # "15/26/95"


def test_creation_date_parsing():
    assert parse_creation_date("<!Creation Date: 09/09/24>") == "2024-09-09"
    assert parse_creation_date("<!Creation Date: 12/01/99>") == "1999-12-01"
    assert parse_creation_date("<!Creation Date: 15/26/95>") is None
    assert parse_creation_date("no comment") is None


def test_falls_back_to_title_tag():
    html = "<html><head><title>12-345 - Something odd</title></head><body><p>Body only.</p></body></html>"
    data = parse_section(html)
    assert data["section"] == "12-345"
    assert data["heading"] == "Something odd"
    assert data["paragraphs"] == ["Body only."]


def test_ucc_letter_numbered_section(fixture_text):
    data = parse_section(fixture_text("live/ars_47_2A101.htm"))
    assert data["section"] == "47-2A101"
    assert data["heading"] == "Short Title"
    assert data["paragraphs"] == ["This chapter shall be known and may be cited as the uniform commercial code-leases."]
