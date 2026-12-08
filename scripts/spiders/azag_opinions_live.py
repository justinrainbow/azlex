"""Arizona Attorney General opinions from www.azag.gov itself: the opinions index (``/opinions``, 15 a page,
``?page=N``; issued opinions 2011 on), each opinion's page (``/opinions/i25-001-r24-020``) and its PDF
(``/sites/default/files/2025-02/I25-001.pdf``). For older opinions, and for earlier versions, see
``azag_opinions_wayback.py``, which reads the same layouts; this spider shares its parsing and its feed.

robots.txt (checked 2026-11-28) is Drupal's default: it disallows only /admin/, /search/, /user/... and core files,
names no Crawl-delay, and allows /opinions and /sites/default/files. With no delay named, one request every 10 s (ADR
0004). The site sits behind Cloudflare, which served the index to this User-Agent without a challenge on
2026-11-28; a challenge (403/503 with Cloudflare's "Just a moment" interstitial) or a 429 stops the spider at once,
never retried or worked around. The index's pending requests (``/opinions/r26-001``) are followed only with
``-a pending=1`` (kind "pending": request number, date, subject, the A.R.S. sections it names).

Files land under ``<root>/live/<host>/<path>`` and are recorded in ``<root>/opinions.jsonl`` (``source``
"azag.gov", ``wayback_url`` null) as they land. A run resumes: opinion pages and PDFs already recorded from
azag.gov are skipped; the index pages are always fetched again.

    uv run scrapy runspider scripts/spiders/azag_opinions_live.py   # no -o: it writes opinions.jsonl itself
    # -a pending=1  also the pending requests' pages
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import scrapy
from scrapy import Request
from scrapy.exceptions import CloseSpider

_spec = importlib.util.spec_from_file_location("azag_opinions_wayback", Path(__file__).with_name("azag_opinions_wayback.py"))
assert _spec is not None and _spec.loader is not None
_wb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_wb)  # the parsing, file names and record shape shared with the Wayback spider

ROOT = _wb.ROOT
START = "https://www.azag.gov/opinions"
_PAGE = re.compile(r"(?i)^/opinions/i\d{2}-\d{3}(?:-r\d{2}-\d{3})?(?:-amended)?$")  # or "i20-003"
_PENDING = re.compile(r"(?i)^/opinions/r\d{2}-\d{3}$")


def challenged(response) -> bool:
    """A bot challenge, not a page. Cloudflare's passive script (``/cdn-cgi/challenge-platform/scripts/jsd/``) is on
    every normal page, so the test is the status and the interstitial's own markers."""
    if response.status not in (403, 429, 503):
        return False
    head = response.body[:20000]
    return response.status == 429 or any(m in head for m in (b"_cf_chl_opt", b"Just a moment", b"cf-chl", b"cf_chl"))


class AzagOpinionsLiveSpider(scrapy.Spider):
    name = "azag_opinions_live"
    allowed_domains = ["www.azag.gov", "azag.gov"]
    handle_httpstatus_list = [403, 429, 503]  # seen by the callbacks, so a challenge closes the spider
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 10,  # robots.txt names no Crawl-delay
        "DOWNLOAD_DELAY_JITTER": 0,
        "COOKIES_ENABLED": False,
        "HTTPCACHE_ENABLED": False,
        "DOWNLOAD_MAXSIZE": 100 * 1024 * 1024,
        "RETRY_TIMES": 2,
        "RETRY_HTTP_CODES": [500, 502, 504, 522, 524, 408],  # not 403/429/503: a challenge or a request to slow down
        "ITEM_PIPELINES": {},
        "FEEDS": {},  # the spider writes <root>/opinions.jsonl itself, record by record
    }

    def __init__(self, root: str = str(ROOT), pending: str = "", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.with_pending = pending not in ("", "0")
        self.held = {r["url"] for r in _wb.read_log(self.root / "opinions.jsonl") if r.get("source") == "azag.gov"}

    async def start(self):
        yield Request(START, callback=self.parse_index)

    def check(self, response) -> bool:
        if challenged(response):
            raise CloseSpider(f"challenge or rate limit ({response.status}) at {response.url}: stopped")
        if response.status != 200:
            self.logger.warning("%s: %s", response.status, response.url)
            return False
        return True

    def parse_index(self, response):
        if not self.check(response):
            return
        rec = self.save(response, "index", None)
        yield rec
        for entry in rec["entries"]:
            for link in entry["links"]:
                if _PAGE.match(urlsplit(link).path) and link not in self.held:
                    yield Request(link, callback=self.parse_opinion, cb_kwargs={"number": entry["opinion_number"]})
        if self.with_pending:  # the "Currently Pending Opinion Requests" rows, on the index's first page
            for href in response.css("a::attr(href)").getall():
                url = _wb.canonical(urljoin(response.url, href))
                if _PENDING.match(urlsplit(url).path) and url not in self.held:
                    yield Request(url, callback=self.parse_pending)
        for href in response.css("a[href*='page=']::attr(href)").getall():
            url = _wb.canonical(urljoin(response.url, href))
            if re.fullmatch(r"/opinions", urlsplit(url).path) and re.fullmatch(
                r"page=[1-9]\d*", urlsplit(url).query
            ):  # 0 is /opinions
                yield Request(url, callback=self.parse_index)  # the dupefilter drops pages already asked for

    def parse_opinion(self, response, number: str | None):
        if not self.check(response):
            return
        rec = self.save(response, "page", number)
        yield rec
        for pdf in rec["pdf_urls"]:
            got = _wb.classify(pdf)  # the opinion's own PDF, by the Wayback spider's rule; not the letters it links
            if got and got[0] == "pdf" and urlsplit(pdf).hostname in ("www.azag.gov", "azag.gov") and pdf not in self.held:
                yield Request(pdf, callback=self.parse_pdf, cb_kwargs={"number": _wb.opinion_number(pdf) or number})

    def parse_pending(self, response):
        if self.check(response):
            yield self.save(response, "pending", _wb.request_number(urlsplit(response.url).path))

    def parse_pdf(self, response, number: str | None):
        if not self.check(response):
            return
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", response.url)
            return
        yield self.save(response, "pdf", number)

    def save(self, response, kind: str, number: str | None) -> dict:
        url = response.url
        out = _wb.file_for(self.root, "live", url)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        ts = dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")
        rec = _wb.record(kind, number, response.body, url, url, ts, out, "azag.gov")
        with (self.root / "opinions.jsonl").open("a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
