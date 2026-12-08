"""The chaptered laws of sessions that have no printed Session Laws volume yet, from azleg.gov's HTML.

Each enacted bill's chaptered version is at ``www.azleg.gov/legtext/57leg/1R/laws/0005.htm``: the act as the
volume will print it (added wording in ``span.UP``, struck wording in ``span.O``), ending in the governor's
approval and the Secretary of State's filing. ``azlex_tools.session_laws.legtext`` turns the items into a session-law tree that
the index reads like a scanned volume.

The chapters to fetch come from a checklist (``-a checklist=``, a TSV with a ``chapter`` column, e.g. the Open
States extract in data/research/openstates/chapters/), so a missing page is noticed rather than skipped.

- ``-a source=wayback`` (the default): the latest capture of each chapter the Wayback Machine holds as HTML (under
  azleg.gov or, for sessions to about 2005, the older azleg.state.az.us), or
  else as PDF (``laws/0002.pdf``, born-digital; ``azlex_tools.session_laws.legtext.pdf_to_html`` reads it into the same shape and
  the PDF is kept in ``-a pdf_dir=``), one request every 3 seconds (web.archive.org is a different host from
  azleg.gov, and blocks faster clients for a while).
- ``-a source=live``: azleg.gov itself, robots.txt obeyed and the 120 second delay it asks for. Run it only when no
  other crawler is on azleg.gov, and after the Wayback pass, with ``-a skip=`` naming that pass's feed so pages
  already held are not fetched again.

    uv run scrapy runspider scripts/spiders/chaptered_laws.py -a session=57leg/1R \\
        -a checklist=data/research/openstates/chapters/57th-1st-regular.tsv \\
        -O data/research/legtext/57leg-1R.wayback.jsonl
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url
from azlex_tools.session_laws.legtext import pdf_to_html

_LAW = re.compile(r"/legtext/(\d+)leg/(\d[RS])/laws/(\d{4})\.(htm|pdf)$", re.I)
# azleg.gov, and the legislature's domain before it (to about 2005), whose paths are lower case: "44leg/1r"
WAYBACK_PREFIXES = (
    "www.azleg.gov/legtext/{leg}/{sess}/laws/",
    "azleg.state.az.us/legtext/{leg}/{sess_lower}/laws/",
)


def checklist_chapters(path: str) -> list[int]:
    with open(path, newline="") as f:
        return sorted({int(r["chapter"]) for r in csv.DictReader(f, delimiter="\t") if r["chapter"].isdigit()})


def held_chapters(paths: str | None) -> set[int]:
    """Chapters an earlier pass's feed already holds."""
    held = set()
    for p in (paths or "").split(","):
        if p and Path(p).exists():
            held |= {json.loads(line)["chapter"] for line in open(p) if line.strip()}
    return held


class ChapteredLawsSpider(scrapy.Spider):
    name = "chaptered_laws"
    allowed_domains = ["web.archive.org", "www.azleg.gov"]

    def __init__(
        self,
        session: str,
        checklist: str,
        source: str = "wayback",
        skip: str | None = None,
        pdf_dir: str = "data/research/legtext/pdf",
        **kw,
    ):
        super().__init__(**kw)
        self.pdf_dir = Path(pdf_dir) / session.replace("/", "-")  # "57leg-1R"
        self.leg, self.sess = session.split("/")  # "57leg", "1R"
        self.source = source
        self.chapters = [c for c in checklist_chapters(checklist) if c not in held_chapters(skip)]

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        # settings are frozen only after the spider is built: azleg.gov's robots.txt asks for 120 seconds
        crawler.settings.set("DOWNLOAD_DELAY", 120 if kwargs.get("source") == "live" else 3, priority="spider")
        return super().from_crawler(crawler, *args, **kwargs)

    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": 300,
    }

    def law_url(self, chapter: int) -> str:
        return f"https://www.azleg.gov/legtext/{self.leg}/{self.sess}/laws/{chapter:04d}.htm"

    async def start(self):
        if self.source == "live":
            for c in self.chapters:
                yield Request(self.law_url(c), callback=self.parse_law, cb_kwargs={"chapter": c, "timestamp": None})
            return
        yield self.cdx_request(0, [])

    def cdx_request(self, i: int, rows: list[dict]) -> Request:
        prefix = WAYBACK_PREFIXES[i].format(leg=self.leg, sess=self.sess, sess_lower=self.sess.lower())
        return Request(
            cdx_url(prefix, matchType="prefix"), callback=self.parse_cdx, cb_kwargs={"i": i, "rows": rows}, dont_filter=True
        )

    def parse_cdx(self, response, i: int = 0, rows: list[dict] | None = None):
        rows = (rows or []) + cdx_rows(response)
        if i + 1 < len(WAYBACK_PREFIXES):
            yield self.cdx_request(i + 1, rows)
            return
        latest: dict[str, dict[int, dict]] = {"htm": {}, "pdf": {}}
        for row in rows:
            m = _LAW.search(row["original"])
            kind = m.group(4).lower() if m else None
            if not m or row.get("statuscode") != "200" or ("html" if kind == "htm" else "pdf") not in (row.get("mimetype") or ""):
                continue
            assert kind is not None  # m matched above
            c, got = int(m.group(3)), latest[kind]
            if c in self.chapters and (c not in got or row["timestamp"] > got[c]["timestamp"]):
                got[c] = row
        pdfs = {c: r for c, r in latest["pdf"].items() if c not in latest["htm"]}
        self.logger.info(
            "%s/%s: of %d chapters, %d captured as HTML and %d more as PDF",
            self.leg,
            self.sess,
            len(self.chapters),
            len(latest["htm"]),
            len(pdfs),
        )
        for c, row in sorted({**pdfs, **latest["htm"]}.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_law,
                cb_kwargs={"chapter": c, "timestamp": row["timestamp"], "original": row["original"]},
            )

    def parse_law(self, response, chapter: int, timestamp: str | None, original: str | None = None):
        pdf = None
        if response.body.startswith(b"%PDF"):
            self.pdf_dir.mkdir(parents=True, exist_ok=True)
            pdf = self.pdf_dir / f"{chapter:04d}.pdf"
            pdf.write_bytes(response.body)
            page = pdf_to_html(response.body)
        else:
            page = response.text
        if "CHAPTER" not in page[:20000].upper() and "<FTITLE" not in page[:20000].upper():  # 1997: a blank heading
            self.logger.warning("chapter %d: no chapter heading at %s", chapter, response.url)
            return
        yield {
            "legislature": self.leg,
            "session": self.sess,
            "chapter": chapter,
            "url": original or response.url,
            "source": self.source,
            "timestamp": timestamp,
            "wayback_url": page_url(timestamp, original) if timestamp and original else None,
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pdf": str(pdf) if pdf else None,
            "html": page,
        }
