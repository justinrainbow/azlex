from pathlib import Path

from azlex_tools import frontmatter


def test_dump_load_round_trip():
    fields = {
        "section": "13-105",
        "version": None,
        "title": 13,
        "pages": [12, 13],
        "heuristic": True,
        "heading": 'Definitions; "quoted" text: colons, too',
        "ocr_confidence": 92.5,
    }
    text = frontmatter.dump(fields) + "\n# 13-105. Definitions\n\nBody para.\n"
    loaded, body = frontmatter.load(text)
    assert loaded == fields
    assert body == "# 13-105. Definitions\n\nBody para.\n"


def test_load_without_front_matter_and_hand_edited_scalar():
    assert frontmatter.load("just text\n") == ({}, "just text\n")
    fields, body = frontmatter.load("---\nslug: 57th-regular\nyear: 2026\n---\nx\n")
    assert fields == {"slug": "57th-regular", "year": 2026} and body == "x\n"


def test_write_if_changed(tmp_path: Path):
    p = tmp_path / "a" / "b.md"
    assert frontmatter.write_if_changed(p, "one") is True
    assert frontmatter.write_if_changed(p, "one") is False
    assert frontmatter.write_if_changed(p, "two") is True and p.read_text() == "two"
