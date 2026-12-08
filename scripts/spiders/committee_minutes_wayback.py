"""The chambers' committee minutes as the Wayback Machine holds them (``azleg.gov/legtext/<NN>leg/<session>/comm_min/``).

Each standing committee's minutes of a meeting are a PDF on azleg.gov (``legtext/49leg/2R/comm_min/House/011410 ED.PDF``),
printing each bill heard, the motion on it and the roll call's counts ("The motion carried by a roll call vote of
8-0-0-2 (Attachment 4)"; the attachment with the members' votes is not in the file). The CDX listings in
``data/research/committee_minutes/cdx/<NN>leg_<session>.txt`` (one prefix query per session folder, ``collapse=urlkey``)
name the captures; this fetches each file's latest capture that served a PDF, in its raw form (``id_``), at the
Wayback Machine's pace (one request every 3 s, PDF only), into ``pdf/<NN>leg_<session>/<chamber>/<file>``, and records
the file's URL, the capture's URL and timestamp, and its sha256 and page count in ``minutes.jsonl``.

    uv run scrapy runspider scripts/spiders/committee_minutes_wayback.py -o data/research/committee_minutes/minutes.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import pymupdf
import scrapy
from scrapy import Request

from azlex.wayback import capture_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/committee_minutes")


def captures(cdx_dir: Path) -> list[dict]:
    """The latest PDF capture of each minutes file the listings name, one per file (the site served ``2R`` and ``2r``,
    ``Senate`` and ``senate``: one file)."""
    best: dict[str, dict] = {}
    for listing in sorted(cdx_dir.glob("*leg_*.txt")):
        session = listing.stem
        for line in listing.read_text().splitlines():
            f = line.split()
            if len(f) < 4 or f[2] != "application/pdf" or f[3] != "200":
                continue
            timestamp, original = f[0], f[1]
            m = re.search(r"/comm_min/([^/]+)/([^/?#]+\.pdf)$", original, re.I)
            if not m:
                continue
            chamber, name = m[1].lower(), unquote(m[2])
            key = f"{session}/{chamber}/{name.lower()}"
            if key not in best or timestamp > best[key]["timestamp"]:
                best[key] = {"session": session, "chamber": chamber, "name": name, "url": original, "timestamp": timestamp}
    return [best[k] for k in sorted(best)]


class CommitteeMinutesWaybackSpider(scrapy.Spider):
    name = "committee_minutes_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_MAXSIZE": 50 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
    }

    def __init__(self, root: str = str(ROOT), **kw):
        super().__init__(**kw)
        self.root = Path(root)

    async def start(self):
        done = set()
        log = self.root / "minutes.jsonl"
        if log.exists():
            done = {json.loads(line)["wayback_url"] for line in log.read_text().splitlines() if line.strip()}
        for c in captures(self.root / "cdx"):
            wayback = capture_url(c["timestamp"], c["url"])
            if wayback in done:
                continue
            yield Request(wayback, callback=self.save, cb_kwargs={"c": c, "wayback": wayback})

    def save(self, response, c: dict, wayback: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", wayback)
            return
        out = self.root / "pdf" / c["session"] / c["chamber"] / c["name"]
        out = inside(self.root, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        try:
            pages = len(pymupdf.open(out))
        except (pymupdf.FileDataError, RuntimeError):
            pages = None
        yield {
            "pdf": str(out),
            "url": c["url"],
            "wayback_url": wayback,
            "timestamp": c["timestamp"],
            "session_folder": c["session"],
            "chamber": c["chamber"],
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pages": pages,
        }
