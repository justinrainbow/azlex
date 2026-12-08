"""The Secretary of State's unofficial results as its results vendor exports them: one JSON file per election,
``app.enhancedvoting.com/cdn/results/Arizona/export-<election>.json``, the file the SoS results site's export link
gives (linked from azsos.gov). The user's decision, 2026-11-20 (ADR 0004): it replaces civicAPI's later count.

The host has no robots.txt (404) and no challenge in front of the file. One request: the file (about 73 MB for the
2026 general) is saved raw to ``data/research/sos_unofficial/export-<election>_<created>.json``, ``created`` from the
file's own ``createdAt``, and recorded in ``exports.jsonl`` there (url, fetched, last_modified, sha256, bytes).
``azlex_tools.elections.sos_results_export`` turns it into the reading ``azlex_tools.elections.unofficial_results`` reads.

    uv run scrapy runspider scripts/spiders/sos_results_export.py -a election=110326GeneralElection
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import scrapy

ROOT = Path("data/research/sos_unofficial")
URL = "https://app.enhancedvoting.com/cdn/results/Arizona/export-{election}.json"


class SosResultsExportSpider(scrapy.Spider):
    name = "sos_results_export"
    allowed_domains = ["app.enhancedvoting.com"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 5,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
        "DOWNLOAD_MAXSIZE": 400 * 1024 * 1024,
        "DOWNLOAD_WARNSIZE": 200 * 1024 * 1024,
        "DOWNLOAD_TIMEOUT": 600,
        "USER_AGENT": "azlex-research (Arizona legislative data; +bot@azlex.ai)",
    }

    def __init__(self, election: str = "110326GeneralElection", **kw):
        super().__init__(**kw)
        if not re.fullmatch(r"\w+", election):
            raise ValueError(f"not an election id: {election!r}")
        self.election = election
        ROOT.mkdir(parents=True, exist_ok=True)

    async def start(self):
        yield scrapy.Request(URL.format(election=self.election), callback=self.parse)

    def parse(self, response):
        body = response.body
        created = json.loads(body[:4096].split(b',"results"')[0] + b"}").get("createdAt", "")
        stamp = re.sub(r"\D", "", created)[:14] or dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")
        out = ROOT / f"export-{self.election}_{stamp}.json"
        out.write_bytes(body)
        record = {
            "url": response.url,
            "fetched": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "last_modified": (response.headers.get("Last-Modified") or b"").decode(),
            "created": created,
            "file": str(out),
            "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
        }
        with (ROOT / "exports.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        yield record
