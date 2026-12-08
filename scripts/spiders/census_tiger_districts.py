"""Arizona's earlier legislative and congressional maps from the Census Bureau's TIGER/Line shapefiles (public domain,
www2.census.gov; its robots.txt has no rule for other crawlers): the 2016 files hold the districts drawn in 2011
(elections 2012-2020; Arizona's house and senate districts are the same 30), the 2010 files those of 2002 (the
congressional map from 2002, the legislative map from 2004: the 2002 election used a federal court's interim plan).
The 2012-2020 congressional map is only in the national file (``azlex_tools.elections.districts`` keeps Arizona's, STATEFP 04).
The 2020 place file holds Arizona's cities, towns and census-designated places, matched with the 2020 block groups.

Files are saved under ``data/research/districts/tiger/`` and logged with their URL and sha256 in ``fetch.jsonl``;
requests are 5 s apart.

    uv run scrapy runspider scripts/spiders/census_tiger_districts.py -o data/research/districts/tiger/fetch.jsonl
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import scrapy
from scrapy import Request

ROOT = Path("data/research/districts/tiger")
BASE = "https://www2.census.gov/geo/tiger"
FILES = (
    "TIGER2016/SLDU/tl_2016_04_sldu.zip",
    "TIGER2016/CD/tl_2016_us_cd115.zip",
    "TIGER2010/SLDU/2010/tl_2010_04_sldu10.zip",
    "TIGER2010/CD/111/tl_2010_04_cd111.zip",
    "TIGER2020/PLACE/tl_2020_04_place.zip",  # Arizona's incorporated places and CDPs, for a place's districts
)


class CensusTigerDistrictsSpider(scrapy.Spider):
    name = "census_tiger_districts"
    allowed_domains = ["www2.census.gov"]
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
        for f in FILES:
            if not (self.root / Path(f).name).is_file():
                yield Request(f"{BASE}/{f}", callback=self.save, cb_kwargs={"name": Path(f).name})

    def save(self, response, name: str):
        if not response.body.startswith(b"PK"):
            self.logger.warning("not a zip: %s", response.url)
            return
        out = self.root / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {"url": response.url, "file": name, "path": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
