"""The counties' own results exports the Secretary of State posts beside a scanned statewide canvass
(``apps.azsos.gov/election/2018/general_county/2018_<id>_<county>_detail.txt``, the 2018 general): each county's
votes by race and candidate, an independent witness for the county columns the canvass scan is read for.

The CDX listing ``data/research/sos/cdx/apps_election.txt`` names the files; this fetches each from apps.azsos.gov
itself (robots.txt allows ``/election/`` at a 5 s crawl delay; ``-a source=wayback`` takes the latest capture
instead, at its 3 s) into ``data/research/sos/county_detail/<year>/<folder>/<file>`` and records the URL, where it was fetched
from and its sha256 in ``county_detail.jsonl``.

    uv run scrapy runspider scripts/spiders/sos_county_detail.py -o data/research/sos/county_detail.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.wayback import capture_url

ROOT = Path("data/research/sos")
NAME = re.compile(r"/election/(?P<year>\d{4})/(?P<folder>[^/ ]*_county)/(?P<file>[^/ ]+_detail\.txt)$", re.I)


def captures(listing: Path) -> list[dict]:
    """The county detail files a CDX listing names, the latest capture of each."""
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200":
            continue
        url = f[1].split("?")[0]
        if not (m := NAME.search(url)):
            continue
        key = url.lower()
        if key not in best or f[0] > best[key]["timestamp"]:
            best[key] = {"url": url, "timestamp": f[0], "year": m["year"], "folder": m["folder"].lower(), "file": m["file"]}
    return [best[k] for k in sorted(best)]


class SosCountyDetailSpider(scrapy.Spider):
    name = "sos_county_detail"
    allowed_domains = ["web.archive.org", "apps.azsos.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 5,
        "DOWNLOAD_TIMEOUT": 300,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, root: str = str(ROOT), source: str = "live", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.source = source

    @classmethod
    def from_crawler(cls, crawler, *args, **kw):
        if kw.get("source") == "wayback":
            crawler.settings.set("DOWNLOAD_DELAY", 3, priority="spider")
        return super().from_crawler(crawler, *args, **kw)

    async def start(self):
        log = self.root / "county_detail.jsonl"
        done = {json.loads(x)["url"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        for c in captures(self.root / "cdx" / "apps_election.txt"):
            if c["url"] in done:
                continue
            live = re.sub(r"^http://", "https://", c["url"])
            src = capture_url(c["timestamp"], c["url"]) if self.source == "wayback" else live
            yield Request(src, callback=self.save, cb_kwargs={"c": c, "src": src})

    def save(self, response, c: dict, src: str):
        if response.body.lstrip()[:1] == b"<":
            self.logger.warning("an HTML page, not the export: %s", src)
            return
        out = self.root / "county_detail" / c["year"] / c["folder"] / c["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {
            "file": str(out),
            "url": c["url"],
            "fetched_from": src,
            "timestamp": c["timestamp"],
            "year": c["year"],
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "bytes": len(response.body),
        }
