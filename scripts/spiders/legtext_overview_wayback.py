"""Later Wayback captures of bills' status overviews (``legtext/<NN>leg/<session>/bills/<bill>o.htm``).

``legtext_wayback.py`` took one capture per document from CDX listings made with ``collapse=urlkey``, which keep a
URL's first capture: for 2001-2002 many overviews were captured early in the session, before any vote, so their roll
calls cannot be dated (``azlex_tools.bill_status.bill_status_votes``). For each overview in ``overview_refetch.jsonl`` this asks
the CDX server for all of that URL's captures (azleg.state.az.us and azleg.gov), takes the latest one that served HTML
with status 200, and, when it is later than the one held, fetches it raw (``id_``) into
``files/<NN>leg_<session>/bills_late/<bill>o.htm``, recording it in ``overview_late.jsonl``. One request every 3 s,
the Wayback Machine's pace; a run resumes.

    uv run scrapy runspider scripts/spiders/legtext_overview_wayback.py
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.wayback import capture_url

ROOT = Path("data/research/legtext")


class LegtextOverviewWaybackSpider(scrapy.Spider):
    name = "legtext_overview_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "LOG_LEVEL": "INFO",
    }

    def __init__(self, root: str = str(ROOT), **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.out = self.root / "overview_late.jsonl"

    async def start(self):
        done = set()
        if self.out.exists():
            done = {json.loads(line)["bill_file"] for line in self.out.read_text().splitlines() if line.strip()}
        for line in (self.root / "overview_refetch.jsonl").read_text().splitlines():
            r = json.loads(line)
            if r["file"] in done:
                continue
            path = re.sub(r"^https?://[^/]+", "", r["url"])
            cdx = (
                "https://web.archive.org/cdx/search/cdx?url=azleg.state.az.us" + path + "&output=json"
                "&filter=statuscode:200&filter=mimetype:text/html&fl=timestamp,original"
            )
            yield Request(cdx, callback=self.listed, cb_kwargs={"r": r, "path": path, "tried": ["azleg.state.az.us"]})

    def listed(self, response, r, path, tried):
        if b"<html" in response.body[:500].lower():
            self.logger.warning("CDX served HTML (offline?) for %s", r["file"])
            return
        rows = json.loads(response.text or "[]")[1:]
        if not rows and "azleg.gov" not in tried:
            cdx = response.url.replace("url=azleg.state.az.us", "url=azleg.gov")
            yield Request(cdx, callback=self.listed, cb_kwargs={"r": r, "path": path, "tried": [*tried, "azleg.gov"]})
            return
        best = max(rows, default=None, key=lambda x: x[0])
        if not best or best[0] <= r["timestamp"]:
            yield self._record(r, None, None, "no later capture")
            return
        url = capture_url(best[0], best[1])
        yield Request(url, callback=self.fetched, cb_kwargs={"r": r, "ts": best[0], "original": best[1]})

    def fetched(self, response, r, ts, original):
        dest = Path(r["file"]).parent.parent / "bills_late" / Path(r["file"]).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(response.body)
        yield self._record(r, ts, str(dest), "fetched", original, hashlib.sha256(response.body).hexdigest(), response.url)

    def _record(self, r, ts, dest, status, original=None, sha=None, wayback=None):
        rec = {"bill_file": r["file"], "file": dest, "url": original, "wayback_url": wayback, "timestamp": ts,
               "held_timestamp": r["timestamp"], "status": status, "sha256": sha}  # fmt: skip
        with self.out.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        return rec
