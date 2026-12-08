"""Past legislators from the Arizona State Library's "Arizona State Legislators: Then & Now" database, as the Wayback
Machine captured it.

The live site (``apps.azlibrary.gov/officials``) answers with a Cloudflare challenge and is never fetched; its Wayback
captures are (decided 2026-10-30). Each legislator has a page of their own: ``Detail.aspx?ID=1047`` until
2022, then ``Legislators/Person/1047`` (the same ID). One CDX query per path prefix lists the captures; the latest capture of each page is
fetched raw (id_ mode), saved under ``--raw-dir`` and read into its label/value pairs. The result is evidence for
linking a legislator's roster entries (``azlex_tools.people.azlibrary``): a legislator the library names joins their
entries in the persons table (decided 2026-10-30).

Wayback is asked once every 3 seconds. The spider runs on its own:

    uv run scrapy runspider scripts/spiders/azlibrary_legislators_wayback.py \
        -O data/azlibrary/legislators.jsonl
"""

from __future__ import annotations

import hashlib
import html
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

PREFIXES = ["apps.azlibrary.gov/officials/Detail.aspx", "apps.azlibrary.gov/officials/Legislators/"]
_ID = re.compile(r"(?:[?&]ID=|/Person/)(\d+)(?!\d)", re.I)  # "Detail.aspx?ID=1047" (to 2022), "Legislators/Person/1047"


def _text(sel) -> str:
    return " ".join(" ".join(sel.css("::text").getall()).split())


def parse_detail(response) -> dict:
    """A legislator's page as label/value pairs (table rows of a label cell and a value cell, or a definition list),
    with the page's heading and its text, kept whole so the fields can be read again without fetching."""
    pairs = []
    for row in response.css("tr"):
        cells = [_text(c) for c in row.css("th, td")]
        cells = [c for c in cells if c]
        if len(cells) >= 2:
            pairs.append(cells)
    for dt in response.css("dt"):
        dd = dt.xpath("following-sibling::dd[1]")
        pairs.append([_text(dt), _text(dd)])
    body = response.css("main, #content, .container, body")
    return {
        "heading": _text(response.css("h1, h2").xpath("(.)[1]")) or None,
        "title": _text(response.css("title")) or None,
        "pairs": pairs,
        "text": _text(body[:1]) if body else None,
    }


class AzlibraryLegislatorsWaybackSpider(scrapy.Spider):
    name = "azlibrary_legislators_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: asked to slow down, not retried
    }

    def __init__(self, raw_dir: str = "data/azlibrary/pages", *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.raw_dir = Path(raw_dir)

    async def start(self):
        for prefix in PREFIXES:
            yield Request(cdx_url(prefix, matchType="prefix"), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        latest: dict[str, dict] = {}  # legislator ID -> the latest HTML capture
        for row in cdx_rows(response):
            m = _ID.search(html.unescape(row["original"]))
            if not m or "html" not in row.get("mimetype", "") or "/Errors/" in row["original"]:  # "NotFound?...Person/291"
                continue
            if m.group(1) not in latest or row["timestamp"] > latest[m.group(1)]["timestamp"]:
                latest[m.group(1)] = row
        self.logger.info("%s: %d legislators", response.url, len(latest))
        for lid, row in sorted(latest.items(), key=lambda kv: int(kv[0])):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_page,
                cb_kwargs={"legislator_id": lid, "timestamp": row["timestamp"], "original": row["original"]},
            )

    def parse_page(self, response, legislator_id: str, timestamp: str, original: str):
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        (self.raw_dir / f"{legislator_id}.html").write_bytes(response.body)
        yield {
            "legislator_id": int(legislator_id),
            "timestamp": timestamp,
            "original": original,
            "wayback_url": page_url(timestamp, original),
            "sha256": hashlib.sha256(response.body).hexdigest(),
            **parse_detail(response),
        }
