"""A Wayback Machine CDX listing of one URL prefix, saved as text for a later spider to read (discovery only: no
capture is fetched).

One prefix query per run (``matchType=prefix``, ``collapse=urlkey``, every status), at the Wayback Machine's pace, written
one capture a line (``timestamp original mimetype statuscode digest length``) to ``-a out=``, the format the other
spiders' ``captures()`` read (``legtext_wayback``, ``gao_wayback``, ...); the conference committee amendments' listing
has no such reader yet (those documents are fetched live, ``committee_minutes_live``). A listing served as an HTML
page ("Temporarily Offline") is refused by ``FreshListingsMiddleware`` and nothing is written; a listing shorter than
the one already saved (an empty or cut-off answer) is not written over it unless ``-a replace=1``.

    uv run scrapy runspider scripts/spiders/cdx_listing.py -a prefix=azleg.gov/ccamendments/ \\
        -a out=data/research/legtext/cdx/ccamendments.txt
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlencode

import scrapy
from scrapy import Request

CDX = "https://web.archive.org/cdx/search/cdx"


def listing_url(prefix: str) -> str:
    return f"{CDX}?" + urlencode(
        [("url", prefix), ("matchType", "prefix"), ("collapse", "urlkey"), ("output", "json"),
         ("fl", "timestamp,original,mimetype,statuscode,digest,length")]
    )  # fmt: skip


def lines(body: bytes) -> list[str]:
    """The listing's captures, one a line; the JSON header row left out."""
    rows = json.loads(body or b"[]")
    return [" ".join(r) for r in rows[1:]]


class CdxListingSpider(scrapy.Spider):
    name = "cdx_listing"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_TIMEOUT": 600,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, prefix: str, out: str, replace: str = "", **kw):
        super().__init__(**kw)
        self.prefix, self.out, self.replace = prefix, Path(out), replace not in ("", "0")

    async def start(self):
        yield Request(listing_url(self.prefix), callback=self.save, dont_filter=True)

    def save(self, response):
        got = lines(response.body)
        had = len(self.out.read_text().splitlines()) if self.out.exists() else 0
        if len(got) < had and not self.replace:
            self.logger.warning("%s: %d captures, fewer than the %d in %s: kept (-a replace=1 to write)", self.prefix,
                                len(got), had, self.out)  # fmt: skip
            return
        self.out.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.out.with_name(self.out.name + ".tmp")
        tmp.write_text("".join(line + "\n" for line in got))
        tmp.replace(self.out)
        self.logger.info("%s: %d captures -> %s", self.prefix, len(got), self.out)
