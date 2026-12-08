"""The Joint Legislative Budget Committee's and the Joint Committee on Capital Review's members, from the Wayback
Machine's captures of the JLBC's pages: azleg.gov's ``jlbc/jlbcback.htm`` and ``jlbc/aboutjcc.htm`` (2006-2022), then
azjlbc.gov's ``jlbc-background/`` and ``jccr-background/`` (2021 on). Each page lists the committee's sixteen (JLBC)
or twelve (JCCR) members, "Senator" or "Representative" before each name, and its chairmen ("Chairman 2012"). The
last capture of each page in each year that served it is fetched in its raw form (``id_``), at the Wayback Machine's
pace (one request every 3 s), into ``data/research/joint_committees/<page>/<timestamp>.html``, and recorded with its
capture URL, timestamp and sha256 in ``pages.jsonl``. azjlbc.gov's robots.txt allows all but its WordPress admin.

    uv run scrapy runspider scripts/spiders/joint_committees_wayback.py -o data/research/joint_committees/pages.jsonl
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.wayback import capture_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/joint_committees")
PAGES = {
    "jlbc-azleg": ("JLBC", "www.azleg.gov/jlbc/jlbcback.htm"),
    "jccr-azleg": ("JCCR", "www.azleg.gov/jlbc/aboutjcc.htm"),
    "jlbc-azjlbc": ("JLBC", "www.azjlbc.gov/jlbc-background/"),
    "jccr-azjlbc": ("JCCR", "www.azjlbc.gov/jccr-background/"),
}


class JointCommitteesWaybackSpider(scrapy.Spider):
    name = "joint_committees_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 4,
    }

    async def start(self):
        for key, (committee, url) in PAGES.items():
            cdx = f"https://web.archive.org/cdx/search/cdx?url={url}&fl=timestamp,original&filter=statuscode:200&output=json"
            yield Request(cdx, callback=self.listed, cb_kwargs={"key": key, "committee": committee})

    def listed(self, response, key: str, committee: str):
        rows = json.loads(response.text or "[]")[1:]
        last: dict[str, tuple[str, str]] = {}
        for ts, original in rows:  # the year's last capture: the roster as that year left it
            last[ts[:4]] = max(last.get(ts[:4], ("", "")), (ts, original))
        for ts, original in sorted(last.values()):
            wayback = capture_url(ts, original)
            yield Request(wayback, callback=self.save, cb_kwargs={"key": key, "committee": committee, "ts": ts, "url": original})

    def save(self, response, key: str, committee: str, ts: str, url: str):
        out = inside(ROOT, ROOT / key / f"{ts}.html")  # key and ts come from the CDX listing
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {
            "page": key,
            "committee": committee,
            "url": url,
            "wayback_url": response.url,
            "timestamp": ts,
            "path": str(out),
            "sha256": hashlib.sha256(response.body).hexdigest(),
        }
