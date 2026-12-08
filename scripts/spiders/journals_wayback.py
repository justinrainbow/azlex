"""A chamber's journal for a year its own site no longer lists, from a Wayback Machine capture.

azhouse.gov lists the House journals from 2014 on; the Wayback Machine holds the 2009 one as the site served it in
2011 (``www.azhouse.gov/HouseJournals/2009 house journal.pdf``). Each capture is named on the command line as
``<chamber>-<year>=<timestamp>/<original url>``, fetched in its raw form (``id_``) at the Wayback Machine's pace (one
request every 3 s, PDF only), saved beside the others as ``<chamber>-<year>.pdf``, and recorded with its capture URL,
sha256 and page count.

    uv run scrapy runspider scripts/spiders/journals_wayback.py \\
        -a captures="house-2009=20110718145404/http://www.azhouse.gov/HouseJournals/2009%20house%20journal.pdf" \\
        -o data/research/journals/journals.jsonl
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import cast

import pymupdf
import scrapy
from scrapy import Request

from azlex.wayback import capture_url


class JournalsWaybackSpider(scrapy.Spider):
    name = "journals_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_MAXSIZE": 200 * 1024 * 1024,
        "DOWNLOAD_WARNSIZE": 0,
        "HTTPCACHE_ENABLED": False,
    }

    def __init__(self, captures: str = "", out: str = "data/research/journals", **kw):
        super().__init__(**kw)
        self.captures = [c.strip() for c in captures.split(",") if c.strip()]
        self.out = Path(out)

    async def start(self):
        for c in self.captures:
            name, spec = c.split("=", 1)
            ts, url = spec.split("/", 1)
            yield Request(capture_url(ts, url), cb_kwargs={"name": name, "url": url, "ts": ts})

    def parse(self, response, name: str, url: str, ts: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("%s: not a PDF (%s)", name, response.headers.get("Content-Type"))
            return
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / f"{name}.pdf"
        path.write_bytes(response.body)
        doc = pymupdf.open(path)
        chamber, year = name.split("-")
        yield {
            "chamber": chamber,
            "year": int(year),
            "url": url,
            "wayback_url": response.url,
            "timestamp": ts,
            "pdf": str(path),
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pages": len(doc),
            "text_pages": sum(1 for p in doc if cast(str, p.get_text()).strip()),
        }
