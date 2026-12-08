import json

from azlex_tools import render


def _index(year, title, source="live", ts=None):
    return {
        "kind": "index",
        "source": source,
        "title": title,
        "title_name": "General Provision",
        "source_url": "u",
        "fetched_at": "2026-01-01T00:00:00Z",
        "compilation_year": year,
        "session": f"{year} session",
        "wayback_timestamp": ts,
        "chapters": [
            {
                "number": "1",
                "name": "ARIZONA REVISED STATUTES",
                "articles": [
                    {
                        "number": "1",
                        "name": "In General",
                        "sections": [{"number": "1-101", "heading": "Designation", "source_path": "/ars/1/00101.htm"}],
                    }
                ],
            }
        ],
    }


def _section(year, number, source="live", ts=None):
    return {
        "kind": "section",
        "source": source,
        "title": 1,
        "section": number,
        "heading": "Designation",
        "paragraphs": ["Para one.", "Para two."],
        "source_url": "u",
        "fetched_at": "2026-01-01T00:00:00Z",
        "sha256": "abc",
        "compilation_year": year,
        "session": f"{year} session",
        "wayback_timestamp": ts,
    }


def test_render_places_and_falls_back(tmp_path):
    feeds = tmp_path / "feeds"
    feeds.mkdir()
    rows = [
        _index(2026, 1),
        _section(2026, "1-101"),
        _section(2026, "1-999"),  # unknown to any listing
        _section(2003, "1-101", "wayback", "20030101000000"),  # no 2003 listing -> use 2026's
    ]
    (feeds / "x.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    out = tmp_path / "ars"
    assert render.main(["--feeds", str(feeds), "--out", str(out)]) == 0

    placed = out / "2026" / "2026-session" / "title-1" / "chapter-1" / "article-1" / "1-101.md"
    assert placed.exists()
    text = placed.read_text(encoding="utf-8")
    assert text.startswith('---\nsection: "1-101"\n')
    assert "# 1-101. Designation\n\nPara one.\n\nPara two.\n" in text
    assert 'structure_source: "live"' in text

    assert (out / "2026" / "2026-session" / "title-1" / "_unplaced" / "1-999.md").exists()

    old = out / "2003" / "2003-session" / "title-1" / "chapter-1" / "article-1" / "1-101.md"
    assert old.exists()
    assert 'structure_source: "live (year 2026)"' in old.read_text(encoding="utf-8")

    readme = (out / "2026" / "2026-session" / "title-1" / "README.md").read_text(encoding="utf-8")
    assert "[1-101](chapter-1/article-1/1-101.md)" in readme
    assert (out / "2026" / "2026-session" / "README.md").exists()

    # second run is a no-op
    assert render.main(["--feeds", str(feeds), "--out", str(out)]) == 0


def test_live_beats_wayback_for_same_key(tmp_path):
    feeds = tmp_path / "feeds"
    feeds.mkdir()
    wb = _section(2026, "1-101", "wayback", "20261001000000")
    wb["paragraphs"] = ["wayback copy"]
    rows = [_index(2026, 1), wb, _section(2026, "1-101")]
    (feeds / "x.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    out = tmp_path / "ars"
    render.main(["--feeds", str(feeds), "--out", str(out)])
    text = (out / "2026" / "2026-session" / "title-1" / "chapter-1" / "article-1" / "1-101.md").read_text(encoding="utf-8")
    assert "Para one." in text and "wayback copy" not in text


def test_versions_get_distinct_files(tmp_path):
    feeds = tmp_path / "feeds"
    feeds.mkdir()
    idx = _index(2026, 1)
    idx["chapters"][0]["articles"][0]["sections"].append(
        {"number": "1-101", "version": 2, "heading": "Designation", "source_path": "/ars/1/00101.01.htm"}
    )
    v2 = _section(2026, "1-101")
    v2["version"] = 2
    v2["paragraphs"] = ["second version"]
    (feeds / "x.jsonl").write_text("\n".join(json.dumps(r) for r in [idx, _section(2026, "1-101"), v2]), encoding="utf-8")
    out = tmp_path / "ars"
    render.main(["--feeds", str(feeds), "--out", str(out)])
    art = out / "2026" / "2026-session" / "title-1" / "chapter-1" / "article-1"
    assert (art / "1-101.md").exists() and (art / "1-101.v2.md").exists()
    text = (art / "1-101.v2.md").read_text(encoding="utf-8")
    assert "version: 2" in text and "# 1-101. Designation (Version 2)" in text and "second version" in text
    readme = (out / "2026" / "2026-session" / "title-1" / "README.md").read_text(encoding="utf-8")
    assert "[1-101; Version 2](chapter-1/article-1/1-101.v2.md)" in readme
