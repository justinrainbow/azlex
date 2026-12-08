"""The House's and the Senate's summaries of each session's enacted legislation.

Each chamber's research staff publishes, after the session, a plain-language summary of every bill that became
law, grouped by committee, with bill and chapter indexes (``www.azleg.gov/alispdfs/57leg/1R/House/SummaryComplete.pdf``;
the azleg.gov "Session Summaries" page links the current session's). The complete book of each chamber is fetched:

- ``-a source=wayback`` (the default): the latest capture of every ``SummaryComplete.pdf`` the Wayback Machine holds,
  one CDX query per Legislature from ``-a first=`` (46, 2003-04) to ``-a last=`` (57), one request every 3 seconds.
  A capture that is not the book (cut short, or another document under the name) gives way to the next older one;
  ``-a only=54leg/1R/senate,...`` fetches just those books.
- ``-a source=live``: the books for ``-a sessions=57leg/2R,...`` that ``-a skip=`` (the Wayback feed) does not hold;
  robots.txt obeyed, the 120 second delay azleg.gov asks for, never while another crawler is on azleg.gov.

Each PDF is saved to ``-a out=`` (default data/research/summaries) as ``<leg>-<session>-<chamber>.pdf``.

    uv run scrapy runspider scripts/spiders/session_summaries.py -O data/research/summaries/summaries.wayback.jsonl
    uv run scrapy runspider scripts/spiders/session_summaries.py -a source=live -a sessions=57leg/2R \\
        -a skip=data/research/summaries/summaries.wayback.jsonl -o data/research/summaries/summaries.live.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import cast

import pymupdf
import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url
from azlex_tools.session_laws import summaries

_BOOK = re.compile(r"/alispdfs/(\d{2}leg)/(\d+[RS])/(house|senate)/summarycomplete\.pdf$", re.I)


class SessionSummariesSpider(scrapy.Spider):
    name = "session_summaries"
    allowed_domains = ["web.archive.org", "www.azleg.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": 300,
    }

    def __init__(
        self,
        source: str = "wayback",
        first: str = "46",
        last: str = "57",
        sessions: str = "",
        skip: str | None = None,
        only: str = "",
        out: str = "data/research/summaries",
        **kw,
    ):
        super().__init__(**kw)
        self.source, self.out = source, Path(out)
        self.legs = range(int(first), int(last) + 1)
        self.sessions = [s for s in sessions.split(",") if s]
        self.only = {tuple(k.split("/")) for k in only.lower().split(",") if k}  # "54leg/1r/senate": re-fetch just these
        self.held = (
            {(r["legislature"], r["session"], r["chamber"]) for r in map(json.loads, open(skip))}
            if skip and Path(skip).exists()
            else set()
        )

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        crawler.settings.set("DOWNLOAD_DELAY", 120 if kwargs.get("source") == "live" else 3, priority="spider")
        return super().from_crawler(crawler, *args, **kwargs)

    async def start(self):
        if self.source == "live":
            for s in self.sessions:
                leg, session = s.split("/")
                for chamber in ("House", "Senate"):
                    if (leg, session.upper(), chamber.lower()) in self.held:
                        continue
                    url = f"https://www.azleg.gov/alispdfs/{leg}/{session}/{chamber}/SummaryComplete.pdf"
                    yield Request(
                        url,
                        callback=self.parse_pdf,
                        dont_filter=True,
                        cb_kwargs={"key": (leg, session.upper(), chamber.lower()), "timestamp": None, "original": url},
                    )
            return
        for leg in self.legs:
            yield Request(cdx_url(f"azleg.gov/alispdfs/{leg}leg/", matchType="prefix"), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        captures: dict[tuple, list[dict]] = {}
        for row in cdx_rows(response):
            m = _BOOK.search(row["original"])
            if m and "pdf" in (row.get("mimetype") or ""):
                captures.setdefault((m.group(1).lower(), m.group(2).upper(), m.group(3).lower()), []).append(row)
        for key, rows in sorted(captures.items()):
            if self.only and (key[0], key[1].lower(), key[2]) not in self.only:
                continue
            yield self._capture(key, sorted(rows, key=lambda r: r["timestamp"], reverse=True))

    def _capture(self, key: tuple, rows: list[dict]) -> Request:
        """The newest capture first; parse_pdf falls back to the next when one is not the book."""
        row = rows[0]
        return Request(
            snapshot_url(row["timestamp"], row["original"]),
            callback=self.parse_pdf,
            dont_filter=True,
            cb_kwargs={"key": key, "timestamp": row["timestamp"], "original": row["original"], "older": rows[1:]},
        )

    def parse_pdf(self, response, key: tuple, timestamp: str | None, original: str, older: list | None = None):
        if not is_summary(response.body):  # cut short, or another document posted under the name (2024's House journal)
            self.logger.warning("%s: not the summary at %s", "/".join(key), response.url)
            if older:
                yield self._capture(key, older)
            return
        leg, session, chamber = key
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / f"{leg}-{session}-{chamber}.pdf"
        path.write_bytes(response.body)
        yield {
            "legislature": leg,
            "session": session,
            "chamber": chamber,
            "url": original,
            "source": self.source,
            "timestamp": timestamp,
            "wayback_url": page_url(timestamp, original) if timestamp else None,
            "pdf": str(path),
            "sha256": hashlib.sha256(response.body).hexdigest(),
        }


def is_summary(body: bytes) -> bool:
    """A whole PDF with at least 20 entries naming a bill and its chapter (covers vary: "Summary of Legislation",
    "2016 Legislative Summary"); a journal posted under the name has none."""
    if not body.startswith(b"%PDF"):
        return False
    try:
        doc = pymupdf.open(stream=body, filetype="pdf")
    except (RuntimeError, ValueError):
        return False
    found = 0
    for page in doc:
        for line in cast(str, page.get_text()).split("\n"):
            line = " ".join(line.split())
            found += bool(summaries._HOUSE.match(line) or summaries._SENATE.search(line))
        if found >= 20:
            return True
    return False
