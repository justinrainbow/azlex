"""Crawl the current ARS compilation from azleg.gov.

Honors the site's robots.txt Crawl-delay of 120 s (set explicitly below
because Scrapy's robots middleware ignores Crawl-delay). A full run is
~25,200 requests ≈ 35 days; run with -s JOBDIR=state/ars_live so it can be
stopped and resumed. For a smoke test:

    uv run scrapy crawl ars_live -a titles=1 -s CLOSESPIDER_ITEMCOUNT=5

A targeted refresh fetches only the sections listed in a file, one number per line (the title listings are still
read, one request per title):

    uv run scrapy crawl ars_live -a only=data/research/refresh_sections.txt -s JOBDIR=state/ars_live_refresh \
        -s HTTPCACHE_ENABLED=False   # a refresh refetches: the cache would serve the old pages
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

import scrapy
from scrapy import Request

from azlex.items import SectionItem, TitleIndexItem
from azlex.parsers.index_accordion import parse_accordion
from azlex.parsers.section import parse_section
from azlex.sessions import compilation_year_from_capture, parse_banner, session_label

BASE = "https://www.azleg.gov"
ALL_TITLES = [t for t in range(1, 50) if t not in (2, 24)]  # Titles 2 and 24 are repealed


def parse_title_arg(value: str | None) -> list[int]:
    if not value or value == "all":
        return ALL_TITLES
    out: list[int] = []
    for part in str(value).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return [t for t in out if t in ALL_TITLES]


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def header(response, name: str) -> str | None:
    value = response.headers.get(name)
    return value.decode("latin-1") if value else None


class ArsLiveSpider(scrapy.Spider):
    name = "ars_live"
    allowed_domains = ["azleg.gov"]
    custom_settings = {
        "DOWNLOAD_DELAY": 120,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
    }

    def __init__(self, titles: str = "all", only: str | None = None, **kwargs):
        super().__init__(**kwargs)
        self.titles = parse_title_arg(titles)
        # -a only=<file>: fetch just the sections listed one per line (a targeted refresh); others are skipped
        self.only = {l.strip() for l in open(only, encoding="utf-8") if l.strip()} if only else None

    async def start(self):
        yield Request(f"{BASE}/arstitle/", callback=self.parse_title_index)

    def parse_title_index(self, response):
        seen: set[int] = set()
        for href in response.css('a[href*="arsDetail"]::attr(href)').getall():
            m = re.search(r"title=(\d+)", href, re.I)
            if not m:
                continue
            title = int(m.group(1))
            if title in seen or title not in self.titles:
                continue
            seen.add(title)
            yield response.follow(href, callback=self.parse_title, priority=10, cb_kwargs={"title": title})
        missing = set(self.titles) - seen
        if missing:
            self.logger.warning("titles not linked from /arstitle/: %s", sorted(missing))

    def parse_title(self, response, title: int):
        idx = parse_accordion(response.text, response.url)
        banner = parse_banner(idx["banner"])
        if banner:
            year, session = banner
            heuristic = "banner"
        else:
            year = compilation_year_from_capture(datetime.now(UTC).strftime("%Y%m%d"))
            session = session_label(year)
            heuristic = "current_date"
        fetched = now_iso()
        yield TitleIndexItem(
            source="live",
            title=idx["title"] or title,
            title_name=idx["title_name"],
            source_url=response.url,
            fetched_at=fetched,
            compilation_year=year,
            session=session,
            banner=idx["banner"],
            year_heuristic=heuristic,
            chapters=idx["chapters"],
        )
        count = 0
        for chapter in idx["chapters"]:
            for article in chapter["articles"]:
                for sec in article["sections"]:
                    if self.only is not None and sec["number"] not in self.only:
                        continue
                    count += 1
                    yield Request(
                        BASE + sec["source_path"],
                        callback=self.parse_section,
                        cb_kwargs={
                            "title": idx["title"] or title,
                            "compilation_year": year,
                            "session": session,
                            "expected_section": sec["number"],
                            "version": sec.get("version"),
                        },
                        meta={"handle_httpstatus_list": [404]},
                    )
        self.crawler.stats.inc_value("azlex/sections_listed", count)

    def parse_section(
        self, response, title: int, compilation_year: int, session: str, expected_section: str, version: int | None = None
    ):
        if response.status == 404:
            self.crawler.stats.inc_value("azlex/sections_404")
            self.logger.warning("404 for %s (%s)", expected_section, response.url)
            return
        data = parse_section(response.text)
        yield SectionItem(
            source="live",
            title=title,
            section=data["section"] or expected_section,
            heading=data["heading"],
            paragraphs=data["paragraphs"],
            source_url=response.url,
            fetched_at=now_iso(),
            sha256=hashlib.sha256(response.body).hexdigest(),
            compilation_year=compilation_year,
            session=session,
            year_heuristic="banner",
            creation_date=data["creation_date"],
            etag=header(response, "ETag"),
            last_modified=header(response, "Last-Modified"),
            expected_section=expected_section,
            version=version,
        )
