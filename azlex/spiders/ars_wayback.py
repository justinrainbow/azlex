"""Recover prior ARS compilations from the Wayback Machine.

Two stages, both driven by the CDX index so no request is guessed:

Stage A (priority 20): title listings. One CDX query per listing style
  (ArizonaRevisedStatutes.asp on both historical hosts, arsDetail on
  azleg.gov). For each (title, compilation year) the latest capture is
  fetched raw (id_ mode) and parsed with the matching parser.

Stage B: sections. One CDX query per title per host for /ars/<title>/*.
  Captures are bucketed into compilation years (a capture before October
  reflects the previous session's compilation). Per (section, year) the
  latest capture wins; identical digests across years are fetched once and
  emitted once per year.

web.archive.org is a different host from azleg.gov, so this spider runs at
one request every 3 seconds (the Wayback Machine's pace, ADR 0004) and can run
alongside ars_live.

    uv run scrapy crawl ars_wayback -a titles=1 -a years=2003-2004
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import cast
from urllib.parse import urlencode

import scrapy
from scrapy import Request

from azlex.items import SectionItem, TitleIndexItem
from azlex.parsers.common import derive_version, normalize_source_path
from azlex.parsers.index_accordion import parse_accordion
from azlex.parsers.index_asp import parse_asp
from azlex.parsers.section import parse_section
from azlex.sessions import compilation_year_from_capture, compilation_year_from_creation, parse_banner, session_label
from azlex.spiders.ars_live import now_iso, parse_title_arg

CDX = "http://web.archive.org/cdx/search/cdx"
SECTION_HOSTS = ["azleg.state.az.us", "azleg.gov"]
LISTING_SOURCES = [
    ("azleg.state.az.us/ArizonaRevisedStatutes.asp*", "asp"),
    ("azleg.gov/ArizonaRevisedStatutes.asp*", "asp"),
    ("azleg.gov/arsDetail*", "accordion"),
]
_TS_IN_URL = re.compile(r"/web/(\d{14})(?:[a-z]{2}_)?/")
_TITLE_Q = re.compile(r"[?&]title=(\d+)", re.I)
# /ars/<title>/<file>.htm where <file> starts with a digit: 00101, 00101-01, 2A101.
# Excludes index pages such as /ars/19/title19.htm.
_SECTION_PATH = re.compile(r"^/ars/(\d{1,2})/(\d[0-9A-Za-z.\-]*)\.htm$")


def anchor_distance(ts: str, year: int) -> int:
    """How far (in whole days, roughly) a capture is from 1 January of the
    following year, the point safest from both republication boundaries.
    Used to pick the representative capture for a (section, year)."""
    y, m, d = int(ts[:4]), int(ts[4:6]), int(ts[6:8])
    return abs((y - (year + 1)) * 365 + (m - 1) * 30 + (d - 1))


def parse_years(value: str) -> set[int]:
    out: set[int] = set()
    for part in str(value).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def cdx_url(url_pattern: str, **extra: str) -> str:
    params = [
        ("url", url_pattern),
        ("output", "json"),
        ("fl", "timestamp,original,statuscode,digest,mimetype"),
        ("filter", "statuscode:200"),
        ("collapse", "digest"),
    ]
    for k, v in extra.items():
        params.append((k, v))
    return f"{CDX}?{urlencode(params)}"


def snapshot_url(ts: str, original: str) -> str:
    return f"http://web.archive.org/web/{ts}id_/{original}"


def ts_from_url(url: str) -> str | None:
    m = _TS_IN_URL.search(url)
    return m.group(1) if m else None


def cdx_rows(response) -> list[dict]:
    data = response.json()
    if not data:
        return []
    head, rows = data[0], data[1:]
    return [dict(zip(head, r)) for r in rows]


class ArsWaybackSpider(scrapy.Spider):
    name = "ars_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "DOWNLOAD_WARNSIZE": 64 * 1024 * 1024,
    }

    def __init__(self, titles: str = "all", years: str = "1997-2026", listings: str = "yes", sections: str = "yes", **kwargs):
        super().__init__(**kwargs)
        self.titles = parse_title_arg(titles)
        self.years = parse_years(years)
        self.do_listings = listings.lower() not in ("no", "0", "false")
        self.do_sections = sections.lower() not in ("no", "0", "false")

    async def start(self):
        if self.do_listings:
            for pattern, style in LISTING_SOURCES:
                yield Request(
                    cdx_url(pattern),
                    callback=self.parse_listing_cdx,
                    priority=30,
                    cb_kwargs={"style": style},
                    dont_filter=True,
                )
        if self.do_sections:
            for title in self.titles:
                for host in SECTION_HOSTS:
                    yield Request(
                        cdx_url(f"{host}/ars/{title}/*", **{"filter": "mimetype:text/html"}),
                        callback=self.parse_section_cdx,
                        priority=0,
                        cb_kwargs={"title": title},
                        dont_filter=True,
                    )

    # ---- Stage A: listings -------------------------------------------------

    def parse_listing_cdx(self, response, style: str):
        best: dict[tuple[int, int], tuple[str, str]] = {}
        for row in cdx_rows(response):
            m = _TITLE_Q.search(row["original"])
            if not m:
                continue
            title = int(m.group(1))
            if title not in self.titles:
                continue
            year = compilation_year_from_capture(row["timestamp"])
            if year not in self.years:
                continue
            key = (title, year)
            if key not in best or row["timestamp"] > best[key][0]:
                best[key] = (row["timestamp"], row["original"])
        self.logger.info("%s listings: %d (title, year) captures selected", style, len(best))
        for (title, year), (ts, original) in sorted(best.items()):
            yield Request(
                snapshot_url(ts, original),
                callback=self.parse_listing,
                priority=20,
                cb_kwargs={"title": title, "style": style, "year": year},
            )

    def parse_listing(self, response, title: int, style: str, year: int):
        parser = parse_asp if style == "asp" else parse_accordion
        idx = parser(response.text, response.url)
        ts = ts_from_url(response.url)
        session, heuristic = session_label(year), "capture_date"
        banner = parse_banner(idx.get("banner"))
        if banner:
            year, session = banner
            heuristic = "banner"
        if not idx["chapters"]:
            self.crawler.stats.inc_value("azlex/wayback_listing_empty")
            self.logger.warning("empty listing parse for title %s at %s", title, response.url)
            return
        yield TitleIndexItem(
            source="wayback",
            title=idx["title"] or title,
            title_name=idx["title_name"],
            source_url=response.url,
            fetched_at=now_iso(),
            compilation_year=year,
            session=session,
            banner=idx.get("banner"),
            wayback_timestamp=ts,
            year_heuristic=heuristic,
            chapters=idx["chapters"],
        )

    # ---- Stage B: sections -------------------------------------------------

    def parse_section_cdx(self, response, title: int):
        # (section path, compilation year) -> representative (timestamp, original, digest):
        # the capture nearest 1 Jan of the following year.
        best: dict[tuple[str, int], tuple[str, str, str]] = {}
        skipped_other_title = 0
        for row in cdx_rows(response):
            original = row["original"]
            path = normalize_source_path(original)
            m = _SECTION_PATH.match(path or "")
            if not m:
                continue
            if int(m.group(1)) != title:
                # The CDX prefix "ars/1/*" also matches ars/10/ .. ars/19/.
                skipped_other_title += 1
                continue
            year = compilation_year_from_capture(row["timestamp"])
            if year not in self.years:
                continue
            key = (cast(str, path).lower(), year)  # matched above, so not None
            if key not in best or anchor_distance(row["timestamp"], year) < anchor_distance(best[key][0], year):
                best[key] = (row["timestamp"], original, row["digest"])
        if skipped_other_title:
            self.logger.debug("title %s: ignored %d CDX rows from other titles", title, skipped_other_title)

        by_digest: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
        for (path, year), (ts, original, digest) in best.items():
            by_digest[digest].append((year, ts, original))

        self.logger.info("title %s: %d (section, year) pairs, %d distinct bodies", title, len(best), len(by_digest))
        self.crawler.stats.inc_value("azlex/wayback_section_years", len(best))
        for digest, entries in by_digest.items():
            entries.sort()
            _, rep_ts, rep_original = entries[-1]
            yield Request(
                snapshot_url(rep_ts, rep_original),
                callback=self.parse_section,
                cb_kwargs={"title": title, "captures": [(y, ts, o) for y, ts, o in entries], "digest": digest},
            )

    def parse_section(self, response, title: int, captures: list, digest: str):
        data = parse_section(response.text)
        sha = hashlib.sha256(response.body).hexdigest()
        fetched = now_iso()
        for year, ts, original in captures:
            heuristic = "capture_date"
            if data["creation_date"]:
                # Modern pages carry the compilation date; it settles captures
                # taken around the September republication.
                by_creation = compilation_year_from_creation(data["creation_date"])
                if by_creation != year and data["creation_date"].replace("-", "") <= ts[:8]:
                    year, heuristic = by_creation, "creation_date"
            yield SectionItem(
                source="wayback",
                title=title,
                section=data["section"],
                heading=data["heading"],
                paragraphs=data["paragraphs"],
                source_url=snapshot_url(ts, original),
                fetched_at=fetched,
                sha256=sha,
                compilation_year=year,
                session=session_label(year),
                year_heuristic=heuristic,
                creation_date=data["creation_date"],
                original_url=original,
                wayback_timestamp=ts,
                version=derive_version(data["section"], normalize_source_path(original)),
            )
