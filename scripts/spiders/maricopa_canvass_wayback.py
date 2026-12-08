"""Maricopa County's own official canvasses (the Board of Supervisors' summary reports), from their Wayback
captures: the county's figures for every state race on its ballot, a second witness for the Maricopa column of a
scanned statewide canvass, and the whole result of a district inside the county.

elections.maricopa.gov and recorder.maricopa.gov sit behind a Cloudflare challenge and are never fetched; their Wayback
captures are allowed (decided 2026-11-05), at Wayback's 3 s or slower. The CDX listings in ``data/research/maricopa/cdx/`` (``LISTINGS``) name the files; ``WANTED`` picks the canvasses by
the date and words in their names. Each is saved to ``data/research/maricopa/canvass/<file>`` and logged with its
URL, capture and sha256 in ``data/research/maricopa/canvass.jsonl``.

    uv run scrapy runspider scripts/spiders/maricopa_canvass_wayback.py -o data/research/maricopa/canvass.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import scrapy
from scrapy import Request

from azlex.wayback import capture_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/maricopa")
# the summary reports of the state primaries and generals (not a city's election, not the precinct-level books)
WANTED = re.compile(
    r"(?i)^(?:08-30-2016 1 Canvass BOS SUMMARY AUG 2016|08-28-2018 Final Summary Report|"
    r"08-04-2020 -0 Canvass BOS SUMMARY AUG2020|07-30-2024-2a Final SOV and Official Canvass Report|"
    r"11-06-2018 Final Official Summary Report NOV 2018|11-08-2016 1 Canvass BOS SUMMARY NOV 2016|"
    r"11-03-2020-0 Canvass BOS SUMMARY NOV2020-two-sided print|08-02-2022-0 Canvass BOS SUMMARY CANVASS AUG2022|"
    r"11-08-2022-0 Canvass BOS SUMMARY CANVASS|08-28-2012 Final Summary Report|11-06-2012 Final Summary Report|"
    r"11-05-2024-0 CANVASS COMPLETE)\.pdf$"
)
# the CDX listings searched: the county's current site, and the Recorder's archive of 2000-2020
LISTINGS = ("elections_maricopa_gov_asset_.txt", "recorder_maricopa_gov_electionarchives_.txt")


def captures(listing: Path) -> list[dict]:
    """The wanted canvasses a CDX listing names, the latest good capture of each."""
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200":
            continue
        url = f[1].split("?")[0]
        name = unquote(url.rsplit("/", 1)[-1])
        if not WANTED.match(name):
            continue
        if name not in best or f[0] > best[name]["timestamp"]:
            best[name] = {"url": url, "timestamp": f[0], "file": name}
    return [best[k] for k in sorted(best)]


class MaricopaCanvassWaybackSpider(scrapy.Spider):
    name = "maricopa_canvass_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        # slower than Wayback's 3 s: another crawl may be fetching from it at the same time
        "DOWNLOAD_DELAY": 20,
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
        log = self.root / "canvass.jsonl"
        done = {json.loads(x)["file"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        # a canvass in both listings (the Recorder's archive kept the same files) is fetched once, from the first
        for c in [c for listing in LISTINGS for c in captures(self.root / "cdx" / listing)]:
            if c["file"] in done:
                continue
            done.add(c["file"])
            src = capture_url(c["timestamp"], c["url"])
            yield Request(src, callback=self.save, cb_kwargs={"c": c, "src": src})

    def save(self, response, c: dict, src: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", src)
            return
        out = inside(self.root, self.root / "canvass" / c["file"])  # the file name comes from the capture list
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {**c, "wayback_url": src, "path": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
