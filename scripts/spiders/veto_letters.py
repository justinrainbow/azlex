"""The governor's veto letters for sessions that have no printed Session Laws volume yet.

The volumes print the veto letters (``azlex_tools.governor.vetoes`` reads them there); until a session's volume is printed
they are only on azleg.gov, one PDF per bill: ``www.azleg.gov/govlettr/57leg/1R/HB2004.pdf``. The bills come
from a checklist (``-a checklist=``, a TSV with ``bill`` and ``action`` columns; rows with action ``V``), e.g. the
Open States extract in data/research/openstates/chapters/.

- ``-a source=wayback`` (the default): the latest PDF capture of each letter the Wayback Machine holds, at one
  request every 3 seconds (web.archive.org is a different host from azleg.gov).
- ``-a source=live``: azleg.gov itself, robots.txt obeyed and the 120 second delay it asks for. Run it only when no
  other crawler is on azleg.gov, and after the Wayback pass, with ``-a skip=`` naming that pass's feed so letters
  already held are not fetched again.

The letters are scans with no text layer: each PDF is written to ``-a pdf_dir=`` (default
data/research/govlettr/pdf) as ``<legislature>-<session>/<bill>.pdf`` for ``azlex_tools.governor.govlettr`` to OCR, and the
item records where.

    uv run scrapy runspider scripts/spiders/veto_letters.py -a session=57leg/1R \\
        -a checklist=data/research/openstates/chapters/57th-1st-regular.tsv \\
        -O data/research/govlettr/57leg-1R.wayback.jsonl
"""

from __future__ import annotations

import csv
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

_LETTER = re.compile(r"/govlettr/(\d+)leg/(\d[RS])/([HS]B\d{4})\.pdf$", re.I)


def vetoed_bills(path: str) -> list[str]:
    with open(path, newline="") as f:
        return sorted({r["bill"] for r in csv.DictReader(f, delimiter="\t") if r["action"] == "V"})


def held_bills(paths: str | None) -> set[str]:
    """Bills an earlier pass's feed already holds."""
    held = set()
    for p in (paths or "").split(","):
        if p and Path(p).exists():
            held |= {json.loads(line)["bill"] for line in open(p) if line.strip()}
    return held


class VetoLettersSpider(scrapy.Spider):
    name = "veto_letters"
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
        session: str,
        checklist: str,
        source: str = "wayback",
        skip: str | None = None,
        pdf_dir: str = "data/research/govlettr/pdf",
        **kw,
    ):
        super().__init__(**kw)
        self.pdf_dir = Path(pdf_dir) / session.replace("/", "-")  # "57leg-1R"
        self.leg, self.sess = session.split("/")  # "57leg", "1R"
        self.source = source
        self.bills = [b for b in vetoed_bills(checklist) if b not in held_bills(skip)]

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        # settings are frozen only after the spider is built: azleg.gov's robots.txt asks for 120 seconds
        crawler.settings.set("DOWNLOAD_DELAY", 120 if kwargs.get("source") == "live" else 3, priority="spider")
        return super().from_crawler(crawler, *args, **kwargs)

    async def start(self):
        if self.source == "live":
            for bill in self.bills:
                yield Request(
                    f"https://www.azleg.gov/govlettr/{self.leg}/{self.sess}/{bill}.pdf",
                    callback=self.parse_letter,
                    cb_kwargs={"bill": bill, "timestamp": None},
                )
            return
        prefix = f"www.azleg.gov/govlettr/{self.leg}/{self.sess}/"
        yield Request(cdx_url(prefix, matchType="prefix"), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        latest: dict[str, dict] = {}
        for row in cdx_rows(response):
            # captures under a query string ("?utm_source=") are the same letter; the plain URL is kept
            m = _LETTER.search(row["original"])
            if not m or row.get("statuscode") != "200" or "pdf" not in (row.get("mimetype") or ""):
                continue
            bill = m.group(3).upper()
            if bill in self.bills and (bill not in latest or row["timestamp"] > latest[bill]["timestamp"]):
                latest[bill] = row
        self.logger.info("%s/%s: %d of %d letters captured", self.leg, self.sess, len(latest), len(self.bills))
        for bill, row in sorted(latest.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_letter,
                cb_kwargs={"bill": bill, "timestamp": row["timestamp"], "original": row["original"]},
            )

    def parse_letter(self, response, bill: str, timestamp: str | None, original: str | None = None):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("%s: not a PDF at %s", bill, response.url)
            return
        doc = pymupdf.open(stream=response.body, filetype="pdf")
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        path = self.pdf_dir / f"{bill}.pdf"
        path.write_bytes(response.body)
        yield {
            "legislature": self.leg,
            "session": self.sess,
            "bill": bill,
            "url": original or response.url,
            "source": self.source,
            "timestamp": timestamp,
            "wayback_url": page_url(timestamp, original) if timestamp and original else None,
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pages": doc.page_count,
            "pdf": str(path),
            "text": "\n\n".join(cast(str, page.get_text()) for page in doc),
        }
