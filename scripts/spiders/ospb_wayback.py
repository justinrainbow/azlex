"""The Governor's Office of Strategic Planning and Budgeting's budget documents as the Wayback Machine holds them:
the Executive Budget books (the summary, the agency detail or "State Agency Budgets" book, the appendix), the State
Funds and Federal Funds reports, the agencies' budget reports and the Master List of state government programs, under
azospb.gov's ``documents/<year>/`` (FY2007 on) and ospb.az.gov's ``sites/default/files/`` (2025 on).

ospb.az.gov sits behind a Cloudflare challenge and is never fetched; its Wayback captures are allowed (decided
2026-11-08; ADR 0004). The CDX listings in ``data/research/ospb/cdx/`` (one prefix query per host,
``collapse=urlkey``, PDFs only) name the files; every PDF's latest 200 capture is fetched, raw (``id_``), at 10 s
(slower than Wayback's 3 s while another crawl uses it), into ``data/research/ospb/files/<path>``, logged with its
capture and sha256 in ``data/research/ospb/files.jsonl``. Manuals, user guides, training calendars and
presentations to outside groups are left out.

    uv run scrapy runspider scripts/spiders/ospb_wayback.py -o data/research/ospb/files.jsonl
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

ROOT = Path("data/research/ospb")
_HOST = re.compile(r"(?i)^https?://(?:www\.)?(?:azospb\.gov|ospb\.az\.gov)(?::80)?/")
_SKIP = re.compile(r"(?i)user\s*guide|userguide|training|ecivis|manual|atra|flyer|description|all about|cms|shut ?down")


def captures(cdx: Path) -> list[dict]:
    """Every budget PDF the listings name, each file's latest 200 capture (paths compared without case: the old site
    served ``Documents/`` and ``documents/`` alike)."""
    best: dict[str, dict] = {}
    for listing in sorted(cdx.glob("*.txt")):
        for line in listing.read_text(errors="replace").splitlines():
            f = line.split()
            if len(f) < 4 or f[3] != "200" or f[2] != "application/pdf":
                continue
            url = f[1]
            if "?" in url or "&utm" in url:
                continue
            path = _HOST.sub("", url)
            name = unquote(path)
            if path == url or not name.lower().endswith(".pdf") or _SKIP.search(name):
                continue
            key = name.lower()
            if key not in best or f[0] > best[key]["timestamp"]:
                best[key] = {"url": url, "timestamp": f[0], "path": name}
    return [best[k] for k in sorted(best)]


class OspbWaybackSpider(scrapy.Spider):
    name = "ospb_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 10,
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
        log = self.root / "files.jsonl"
        done = {json.loads(x)["path"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        for c in captures(self.root / "cdx"):
            if c["path"] in done:
                continue
            src = capture_url(c["timestamp"], c["url"])
            yield Request(src, callback=self.save, cb_kwargs={"c": c, "src": src})

    def save(self, response, c: dict, src: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", src)
            return
        out = self.root / "files" / c["path"]
        out = inside(self.root, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {**c, "wayback_url": src, "file": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
