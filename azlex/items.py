"""Item types exported to the JSONL feeds.

Both items are plain dataclasses; nested structure (chapters/articles/
sections in TitleIndexItem) is kept as dicts so the JSON feed is flat and
`azlex-render` can read it back without importing Scrapy.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TitleIndexItem:
    source: str  # "live" | "wayback"
    title: int
    title_name: str | None
    source_url: str
    fetched_at: str
    compilation_year: int | None = None
    session: str | None = None
    banner: str | None = None
    wayback_timestamp: str | None = None
    year_heuristic: str | None = None
    # [{"number": "1", "name": "...", "articles": [{"number": "1", "name": "...",
    #   "sections": [{"number": "1-101", "heading": "...", "source_path": "/ars/1/00101.htm"}]}]}]
    chapters: list[dict] = field(default_factory=list)
    kind: str = "index"


@dataclass
class SectionItem:
    source: str  # "live" | "wayback"
    title: int
    section: str
    heading: str | None
    paragraphs: list[str]
    source_url: str
    fetched_at: str
    sha256: str
    compilation_year: int | None = None
    session: str | None = None
    year_heuristic: str | None = None
    creation_date: str | None = None
    original_url: str | None = None
    wayback_timestamp: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    expected_section: str | None = None
    version: int | None = None  # alternate text of the same section (azleg.gov's 'Version 2')
    kind: str = "section"
