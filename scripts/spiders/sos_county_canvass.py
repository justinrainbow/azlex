"""The counties' own official canvasses the Secretary of State posts beside the statewide one
(``apps.azsos.gov/election/2024/pe/canvass/Official_2024_Primary_Canvass_<County>_County.pdf``,
``.../2024/ge/canvass/202411GeneralElectionCanvass-<County>.pdf``): each county's votes by race and candidate, a
second witness for its column of the statewide canvass.

The URLs are listed in ``data/research/sos/county_canvass_urls.txt`` (from the SOS's election-information page and
the CDX listing; Maricopa's are left out, its own canvasses come from ``maricopa_canvass_wayback.py``). robots.txt
allows ``/election/`` at a 5 s crawl delay. Each PDF is saved to ``data/research/sos/county_canvass/<year>/<kind>/<file>``
and logged with its URL and sha256 in ``county_canvass.jsonl``.

    uv run scrapy runspider scripts/spiders/sos_county_canvass.py -o data/research/sos/county_canvass.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex_tools.safepath import inside

ROOT = Path("data/research/sos")
NAME = re.compile(r"/election/(?P<year>\d{4})/(?P<kind>pe|ge)/canvass/(?P<file>[^/]+\.pdf)$", re.I)


class SosCountyCanvassSpider(scrapy.Spider):
    name = "sos_county_canvass"
    allowed_domains = ["apps.azsos.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 5,
        "DOWNLOAD_TIMEOUT": 600,
        "DOWNLOAD_MAXSIZE": 200 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, root: str = str(ROOT), **kw):
        super().__init__(**kw)
        self.root = Path(root)

    async def start(self):
        log = self.root / "county_canvass.jsonl"
        done = {json.loads(x)["url"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        for url in (self.root / "county_canvass_urls.txt").read_text().split():
            if url in done or not (m := NAME.search(url)):
                continue
            yield Request(url, callback=self.save, cb_kwargs={"m": m.groupdict()})

    def save(self, response, m: dict):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", response.url)
            return
        out = inside(self.root, self.root / "county_canvass" / m["year"] / m["kind"].lower() / m["file"])  # names from the page
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {"url": response.url, "year": m["year"], "kind": m["kind"].lower(), "file": m["file"], "path": str(out),
               "bytes": len(response.body), "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
