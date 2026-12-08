"""The Secretary of State's filed chapter PDFs (Legislative Filings, 1996 on), from the Wayback Machine.

The live pages sit under apps.azsos.gov/apps/, which that host's robots.txt disallows, so the PDFs come from the
Wayback Machine's captures only (the maintainer's decision, 2026-11-16), at its pace. The CDX listing of
``apps.azsos.gov/apps/publicservices/LegislativeFilings/`` (``data/research/sos/legislative_filings/cdx.txt``,
``scripts/spiders/cdx_listing.py``) names them: each PDF's latest capture with status 200, raw (``id_``), saved
under ``data/research/sos/legislative_filings/pdf/`` at its path after ``LegislativeFilings/``
(``PDFs/2016/52nd_Legislature_2nd_Regular_Session/CH_01.pdf``) and logged in ``pdfs.jsonl`` with its addresses and
sha256. A file already saved is not fetched again, so a run resumes.

    uv run scrapy runspider scripts/spiders/sos_filings_wayback.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import scrapy
from scrapy import Request

from azlex.wayback import capture_url, page_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/sos/legislative_filings")
_PDF = re.compile(r"/LegislativeFilings/(PDFs/[^?#]+\.pdf)$", re.I)


def captures(listing: Path = ROOT / "cdx.txt") -> dict[str, tuple[str, str]]:
    """The PDF's path after LegislativeFilings/ -> (timestamp, original) of its latest capture with status 200."""
    best: dict[str, tuple[str, str]] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200":
            continue
        m = _PDF.search(f[1])
        if not m:
            continue
        key = unquote(m[1])
        if key not in best or f[0] > best[key][0]:
            best[key] = (f[0], f[1])
    return best


class SosFilingsWaybackSpider(scrapy.Spider):
    name = "sos_filings_wayback"
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "AUTOTHROTTLE_ENABLED": False,
        "ROBOTSTXT_OBEY": True,
        "RETRY_TIMES": 3,
        "DOWNLOAD_WARNSIZE": 0,
        "HTTPCACHE_ENABLED": False,  # each PDF is saved below once: a cached copy doubled the 7 GB
    }

    async def start(self):
        for key, (ts, original) in sorted(captures().items()):
            out = ROOT / "pdf" / key
            if out.exists():
                continue
            yield Request(capture_url(ts, original), callback=self.save, cb_kwargs={"out": out, "ts": ts, "original": original})

    def save(self, response, out: Path, ts: str, original: str):
        body = response.body
        if not body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", response.url)
            return
        out = inside(ROOT / "pdf", out)  # a decoded name never writes outside pdf/ (which may link to another disk)
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + ".part")  # a killed run leaves a .part, never a short PDF skipped for good
        part.write_bytes(body)
        part.replace(out)
        # the capture Wayback served, where it redirected to another timestamp than the listing's
        served = re.search(r"/web/(\d{14})id_/", response.url)
        ts = served[1] if served else ts
        rec = {"file": str(out), "url": original, "wayback_url": page_url(ts, original), "timestamp": ts,
               "served": response.url,
               "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
               "fetched": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")}  # fmt: skip
        with (ROOT / "pdfs.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        yield rec
