"""The state's financial reports from the General Accounting Office (ADOA GAO) as the Wayback Machine holds them:
the Annual Financial Report (AFR, Legal Budgetary Basis, FY2002-FY2024) and the Annual Comprehensive Financial
Report (ACFR, CAFR before 2021; FY1999-FY2023).

gao.az.gov sits behind a Cloudflare challenge and is never fetched; its Wayback captures are allowed (decided
2026-11-08; ADR 0004). The CDX listing ``data/research/gao/cdx/files.txt`` (one prefix query on
``gao.az.gov/sites/default/files/``, ``collapse=urlkey``) names the files; every 200 capture of an AFR or ACFR/CAFR
PDF is fetched (a report filed twice, at the top and under a dated folder, is fetched twice: the reader keeps the
whole one), raw (``id_``), at 10 s (slower than Wayback's 3 s while another crawl uses it), into
``data/research/gao/files/<path>``, logged with its capture and sha256 in ``data/research/gao/files.jsonl``.

    uv run scrapy runspider scripts/spiders/gao_wayback.py -o data/research/gao/files.jsonl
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

ROOT = Path("data/research/gao")
REPORT = re.compile(r"(?i)afr|annual\s*financial|^AY\d{2}")  # acfr and cafr hold afr


def captures(listing: Path) -> list[dict]:
    """The AFR and ACFR/CAFR PDFs a listing names, each file's latest 200 capture."""
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200":
            continue
        url = f[1]
        if "&" in url or "?" in url:  # a search engine's link with its tracking tail
            continue
        path = re.sub(r"^https?://(?:www\.)?gao\.az\.gov(?::80)?/sites/default/files/", "", url)
        name = unquote(unquote(path))
        if path == url or not name.lower().endswith(".pdf") or not REPORT.search(Path(name).name):
            continue
        if re.search(r"(?i)\b1015\b", name):  # the accounting manual's section about the reports, not a report
            continue
        if name not in best or f[0] > best[name]["timestamp"]:
            best[name] = {"url": url, "timestamp": f[0], "path": name}
    return [best[k] for k in sorted(best)]


class GaoWaybackSpider(scrapy.Spider):
    name = "gao_wayback"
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
        for c in captures(self.root / "cdx" / "files.txt"):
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
