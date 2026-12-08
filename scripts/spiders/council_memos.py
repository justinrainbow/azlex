"""Legislative Council's reference lists on azleg.gov: what each session's laws did to the statutes.

Council posts its lists under ``www.azleg.gov/alisPDFs/council/``, with names that changed over the years
(``2009%20Affected%20Session%20Laws.PDF``, ``2013_renumbering_memo.pdf``, ``TOSA_55th_2nd_Regular.pdf``). The
series (``SERIES``):

- tosa: the Table of Sections Affected for a session, every A.R.S. section its acts affected (2006 on).
- renumbering-memo: sections Council renumbered where two acts used one number.
- delayed-effective-dates, statutory-delayed-repeals, sections-effective: provisions taking effect or repealed later.
- affected-session-laws: session laws amended by later session laws.
- election-results-memo: the ballot measures' statewide results (general election years).
- blends: sections two or more of a session's acts amended, whose versions Council blended into one text.

- ``-a source=wayback`` (the default): every PDF the Wayback Machine holds in the folder, the latest capture of
  each, one request every 3 seconds.
- ``-a source=live``: the current names of the series for ``-a years=`` that ``-a skip=`` (the Wayback feed) does
  not hold; robots.txt obeyed, the 120 second delay azleg.gov asks for, never while another crawler is on azleg.gov.

Each PDF is saved to ``-a out=`` (default data/research/council) under its own file name.

    uv run scrapy runspider scripts/spiders/council_memos.py -O data/research/council/memos.wayback.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import cast
from urllib.parse import unquote

import scrapy
from scrapy import Request

from azlex.sessions import legislature_for_year, ordinal, year_for
from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

SERIES = [
    ("tosa", r"^tosa"),
    ("renumbering-memo", r"renumbering"),
    ("delayed-effective-dates", r"delayed.effective"),
    ("statutory-delayed-repeals", r"statutory.(?:delayed.)?repeals"),
    ("sections-effective", r"sections.effective"),
    ("affected-session-laws", r"affected.session.laws"),
    ("election-results-memo", r"election.results"),
    ("blends", r"blend"),
]
# the names the live site uses now, by year (the legislature's sessions for the TOSA)
LIVE = {
    "renumbering-memo": "{year}_renumbering_memo.pdf",
    "delayed-effective-dates": "{year}_Delayed_effective_dates.pdf",
    "statutory-delayed-repeals": "{year}_Statutory_Repeals.pdf",  # "_Delayed_" until 2024
    "affected-session-laws": "{year}_Affected_Session_Laws.pdf",
    "election-results-memo": "{year}_election_results_memo.pdf",
    "blends": "{year}_Blends.pdf",
}
_FOLDER = re.compile(r"/alisPDFs/council/([^/?]+\.pdf)$", re.I)


def series_of(name: str) -> tuple[str, int | None]:
    """The series a file belongs to and its year, if its name gives one."""
    flat = re.sub(r"[\s_]+", " ", unquote(name)).lower()
    kind = next((k for k, rx in SERIES if re.search(rx, flat.replace(" ", "."))), "other")
    year = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", flat)
    if not year and (
        m := re.search(r"(\d{2})(?:st|nd|rd|th)?\D{0,20}?([12])(?:st|nd)?\s*r", flat)
    ):  # "tosa491R": the 49th, 1st Regular
        return kind, year_for(int(m.group(1)), int(m.group(2)))
    return kind, int(year.group(1)) if year else None


class CouncilMemosSpider(scrapy.Spider):
    name = "council_memos"
    allowed_domains = ["web.archive.org", "www.azleg.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": 300,
    }

    def __init__(
        self, source: str = "wayback", years: str = "", skip: str | None = None, out: str = "data/research/council", **kw
    ):
        super().__init__(**kw)
        self.source, self.out = source, Path(out)
        self.years = [int(y) for y in years.split(",") if y]
        # A ballot-proposition table ("TOSA_2024_election.pdf") is not the session's own table.
        self.held = (
            {
                (r["kind"], r["year"])
                for r in map(json.loads, open(skip))
                if "election" not in r["name"].lower() or r["kind"] != "tosa"
            }
            if skip and Path(skip).exists()
            else set()
        )

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        crawler.settings.set("DOWNLOAD_DELAY", 120 if kwargs.get("source") == "live" else 3, priority="spider")
        return super().from_crawler(crawler, *args, **kwargs)

    async def start(self):
        if self.source == "live":
            for year in self.years:
                names = [
                    n.format(year=year)
                    for k, n in LIVE.items()
                    if (k, year) not in self.held and (k != "election-results-memo" or year % 2 == 0)
                ]
                leg, nth = legislature_for_year(year), "1st" if year % 2 else "2nd"  # 2025: the 57th, 1st Regular
                if ("tosa", year) not in self.held:
                    names.append(f"TOSA_{ordinal(leg)}_{nth}_Regular.pdf")
                for name in names:
                    yield Request(
                        f"https://www.azleg.gov/alisPDFs/council/{name}",
                        callback=self.parse_pdf,
                        cb_kwargs={"name": name, "timestamp": None},
                        dont_filter=True,
                    )
            return
        yield Request(cdx_url("www.azleg.gov/alisPDFs/council/", matchType="prefix"), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        latest: dict[str, dict] = {}
        for row in cdx_rows(response):
            m = _FOLDER.search(row["original"])
            if not m or "pdf" not in (row.get("mimetype") or ""):
                continue
            key = unquote(m.group(1)).lower()
            if key not in latest or row["timestamp"] > latest[key]["timestamp"]:
                latest[key] = row
        self.logger.info("%d PDFs captured", len(latest))
        for key, row in sorted(latest.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_pdf,
                cb_kwargs={
                    "name": unquote(cast("re.Match[str]", _FOLDER.search(row["original"])).group(1)),
                    "timestamp": row["timestamp"],
                    "original": row["original"],
                },
            )

    def parse_pdf(self, response, name: str, timestamp: str | None, original: str | None = None):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("%s: not a PDF at %s", name, response.url)
            return
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / re.sub(r"[^\w.()-]+", "_", name)
        path.write_bytes(response.body)
        kind, year = series_of(name)
        yield {
            "kind": kind,
            "year": year,
            "name": name,
            "url": original or response.url,
            "source": self.source,
            "timestamp": timestamp,
            "wayback_url": page_url(timestamp, original) if timestamp and original else None,
            "pdf": str(path),
            "sha256": hashlib.sha256(response.body).hexdigest(),
        }
