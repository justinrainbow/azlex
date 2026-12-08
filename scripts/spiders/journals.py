"""The Senate and House journals, one PDF per year, from the chambers' own sites.

``www.azsenate.gov/senate-journals/`` lists ``SenateJournals/2007 Senate Journal.pdf`` to the current year and
``www.azhouse.gov/house-journal/`` lists ``HouseJournals/2014 House Journal.pdf`` on. A journal records each day's
proceedings, among them the committee appointments the presiding officer announces. Each listing page is read for
its PDF links; each PDF is saved to ``-a out=`` (default data/research/journals) as ``<chamber>-<year>.pdf`` and
the item records where, with its sha256 and page count.

The chambers' sites are run by the same legislature as azleg.gov, so the same etiquette applies: robots.txt obeyed
(both allow everything but WordPress admin) and 120 seconds between requests.

    uv run scrapy runspider scripts/spiders/journals.py -a years=2023 -a chambers=senate \\
        -o data/research/journals/journals.jsonl
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import cast

import pymupdf
import scrapy
from scrapy import Request

LISTINGS = {"senate": "https://www.azsenate.gov/senate-journals/", "house": "https://www.azhouse.gov/house-journal/"}
_PDF = re.compile(
    r"/(?:Senate|House)Journals/(\d{4})%20(?:Senate|House)%20Journal\.pdf$|/(?:Senate|House)Journals/(\d{4}) (?:Senate|House) Journal\.pdf$",
    re.I,
)


class JournalsSpider(scrapy.Spider):
    name = "journals"
    allowed_domains = ["www.azsenate.gov", "www.azhouse.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": 120,
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": 900,
        "DOWNLOAD_MAXSIZE": 400 * 1024 * 1024,
        "DOWNLOAD_WARNSIZE": 0,
    }

    def __init__(self, years: str | None = None, chambers: str = "senate,house", out: str = "data/research/journals", **kw):
        super().__init__(**kw)
        self.years = {int(y) for y in years.split(",")} if years else None
        self.chambers = chambers.split(",")
        self.out = Path(out)

    async def start(self):
        for chamber in self.chambers:
            yield Request(LISTINGS[chamber], callback=self.parse_listing, cb_kwargs={"chamber": chamber})

    def parse_listing(self, response, chamber: str):
        for href in response.css("a::attr(href)").getall():
            m = _PDF.search(href)
            year = int(m.group(1) or m.group(2)) if m else None
            if year and (self.years is None or year in self.years):
                yield response.follow(href, callback=self.parse_pdf, cb_kwargs={"chamber": chamber, "year": year})

    def parse_pdf(self, response, chamber: str, year: int):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("%s %d: not a PDF at %s", chamber, year, response.url)
            return
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / f"{chamber}-{year}.pdf"
        path.write_bytes(response.body)
        doc = pymupdf.open(stream=response.body, filetype="pdf")
        text_pages = sum(1 for p in doc if len(cast(str, p.get_text()).strip()) > 200)
        yield {
            "chamber": chamber,
            "year": year,
            "url": response.url,
            "pdf": str(path),
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pages": doc.page_count,
            "text_pages": text_pages,
        }
