"""Chaptered acts of sessions the Session Laws volumes do not reach yet, from azleg.gov's legtext pages.

azleg.gov publishes each chaptered act as ``/legtext/<n>leg/<session>/laws/<chapter>.htm`` (and ``.pdf``). For
sessions Arizona Memory has no volume of (2025 on), these are the only print of the acts. This spider reads them as
the Wayback Machine captured them: one CDX query per session lists the captures, and per chapter the latest HTML
capture (else the latest PDF, read from its text layer) is fetched raw. Chapters with no capture are logged as
``missing`` for a live fetch at azleg.gov's 120 s crawl delay.

    uv run scrapy crawl laws_wayback -a sessions=57leg/1R,57leg/2R -O data/research/laws/57leg.jsonl
"""

from __future__ import annotations

import re
from typing import cast

import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

_CHAPTER = re.compile(r"/laws/(\d{4})\.(htm|pdf)$", re.I)


def page_text(response) -> str:
    """The act's text: the HTML's text, or a PDF's text layer."""
    if response.url.lower().endswith(".pdf") or response.headers.get("Content-Type", b"").startswith(b"application/pdf"):
        import pymupdf

        with pymupdf.open(stream=response.body, filetype="pdf") as doc:
            return "\n".join(cast(str, page.get_text()) for page in doc)
    body = response.xpath("//body")
    parts = body.xpath(".//text()[not(ancestor::script) and not(ancestor::style)]").getall()
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", "\n".join(p.strip() for p in parts)))


class LawsWaybackSpider(scrapy.Spider):
    name = "laws_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: too many requests is a sign to stop
    }

    def __init__(self, sessions: str = "57leg/1R,57leg/2R", **kwargs):
        super().__init__(**kwargs)
        self.sessions = [s.strip() for s in sessions.split(",") if s.strip()]

    async def start(self):
        for s in self.sessions:
            yield Request(
                cdx_url(f"www.azleg.gov/legtext/{s}/laws/*"), callback=self.parse_cdx, cb_kwargs={"session": s}, dont_filter=True
            )

    def parse_cdx(self, response, session: str):
        best: dict[int, dict] = {}
        for row in cdx_rows(response):
            m = _CHAPTER.search(row["original"])
            if not m:
                continue
            chapter, kind = int(m.group(1)), m.group(2).lower()
            rank = (kind == "htm", row["timestamp"])  # HTML over PDF, then the latest
            if chapter not in best or rank > best[chapter]["rank"]:
                best[chapter] = {**row, "rank": rank, "kind": kind}
        top = max(best, default=0)
        missing = [n for n in range(1, top + 1) if n not in best]
        self.logger.info("%s: %d chapters captured up to %d; missing %s", session, len(best), top, missing)
        yield {"session": session, "kind": "summary", "captured": sorted(best), "missing": missing}
        for chapter, row in sorted(best.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_law,
                cb_kwargs={
                    "session": session,
                    "chapter": chapter,
                    "timestamp": row["timestamp"],
                    "original": row["original"],
                    "format": row["kind"],
                },
            )

    def parse_law(self, response, session: str, chapter: int, timestamp: str, original: str, format: str):
        yield {
            "session": session,
            "kind": "law",
            "chapter": chapter,
            "format": format,
            "timestamp": timestamp,
            "original": original,
            "wayback_url": page_url(timestamp, original),
            "text": page_text(response),
        }


class LawsLiveSpider(scrapy.Spider):
    """The chapters the Wayback Machine has no capture of, from azleg.gov itself at its 120 s crawl delay. Reads the
    ``summary`` items of a ``laws_wayback`` run for each session's missing chapters, and goes on past the last
    captured chapter until ``tail`` numbers in a row are not found. Never run it beside another azleg.gov crawl.

        uv run scrapy crawl laws_live -a summary=data/research/laws/57leg.jsonl -o data/research/laws/57leg-live.jsonl \\
            -s JOBDIR=state/laws_live

    Use ``-o`` (append), not ``-O``: resuming a stopped run with ``-O`` would truncate the acts already fetched.
    """

    name = "laws_live"
    allowed_domains = ["www.azleg.gov", "azleg.gov"]
    custom_settings = {
        "DOWNLOAD_DELAY": 120,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(self, summary: str, tail: int = 3, **kwargs):
        super().__init__(**kwargs)
        import json

        self.summaries = [json.loads(l) for l in open(summary, encoding="utf-8") if '"kind": "summary"' in l]
        self.tail = int(tail)

    def _url(self, session: str, chapter: int) -> str:
        return f"https://www.azleg.gov/legtext/{session}/laws/{chapter:04d}.htm"

    async def start(self):
        for s in self.summaries:
            for chapter in s["missing"]:
                yield Request(
                    self._url(s["session"], chapter),
                    callback=self.parse_law,
                    cb_kwargs={"session": s["session"], "chapter": chapter},
                )
            top = max(s["captured"], default=0)
            yield Request(
                self._url(s["session"], top + 1),
                callback=self.parse_law,
                cb_kwargs={"session": s["session"], "chapter": top + 1, "probe": 0},
            )

    def parse_law(self, response, session: str, chapter: int, probe: int | None = None):
        found = response.status == 200 and re.search(r"\bAN\s+ACT\b", response.text, re.I) is not None  # "An\nAct"
        if found:
            yield {
                "session": session,
                "kind": "law",
                "chapter": chapter,
                "format": "htm",
                "timestamp": None,
                "original": response.url,
                "wayback_url": None,
                "text": page_text(response),
            }
        if probe is not None:  # past the last captured chapter: go on until `tail` misses in a row
            misses = 0 if found else probe + 1
            if misses < self.tail:
                yield Request(
                    self._url(session, chapter + 1),
                    callback=self.parse_law,
                    cb_kwargs={"session": session, "chapter": chapter + 1, "probe": misses},
                )
