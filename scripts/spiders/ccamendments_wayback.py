"""Conference committee amendments from the Wayback Machine, before azleg.gov itself is asked for them.

Two kinds of capture, both named by the CDX listing of ``azleg.gov/ccamendments/``
(``data/research/legtext/cdx/ccamendments.txt``, ``scripts/spiders/cdx_listing.py``):

- each session's index of its conference amendments (``ccamendments/45leg/1r/ccamendments.htm``: 2001-2006 only),
  saved to ``data/research/legtext/cc_index/<NNleg_SR>.htm``: a list, not an amendment, so not where the amendment
  reader looks;
- each amendment the validator collected (``data/research/legtext_live/urls_cc_*.txt``) that Wayback holds as an
  HTML page with status 200 and that is not on disk yet, saved where the live fetch would put it
  (``data/research/legtext/files/<session>/ccamendments/<name>``) and logged in ``legtext.jsonl`` with its
  ``wayback_url``, so the live fetch (``committee_minutes_live``) skips it when its queue is next built.

The latest such capture of each URL, raw (``id_``), one request every 3 s.

    uv run scrapy runspider scripts/spiders/ccamendments_wayback.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.wayback import capture_url, page_url
from azlex_tools.safepath import inside

LEGTEXT = Path("data/research/legtext")
LISTING = LEGTEXT / "cdx" / "ccamendments.txt"
QUEUED = Path("data/research/legtext_live")
_INDEX = re.compile(r"/ccamendments/+(\d+)leg/(\d)([rs])/ccamendments\.htm$", re.I)


def _doc_target():
    # the live spider's own mapping from an address to the file it writes (one place for the layout)
    spec = importlib.util.spec_from_file_location("committee_minutes_live", Path(__file__).with_name("committee_minutes_live.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.doc_target


def _key(url: str) -> str:
    return re.sub(r"/+", "/", re.sub(r"^https?://[^/]+(?::80)?", "", url)).lower()


def captures(listing: Path = LISTING) -> dict[str, tuple[str, str]]:
    """path (lower case, host and doubled slashes dropped) -> (timestamp, original) of its latest HTML capture with
    status 200."""
    best: dict[str, tuple[str, str]] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200" or f[2] != "text/html":
            continue
        k = _key(f[1])
        if k not in best or f[0] > best[k][0]:
            best[k] = (f[0], f[1])
    return best


class CcAmendmentsWaybackSpider(scrapy.Spider):
    name = "ccamendments_wayback"
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "AUTOTHROTTLE_ENABLED": False,
        "ROBOTSTXT_OBEY": True,
        "RETRY_TIMES": 3,
    }

    async def start(self):
        caps = captures()
        for k, (ts, original) in sorted(caps.items()):
            if m := _INDEX.search(k):
                out = LEGTEXT / "cc_index" / f"{m[1]}leg_{m[2]}{m[3].upper()}.htm"
                if not out.exists():
                    yield Request(
                        capture_url(ts, original),
                        callback=self.save_index,
                        cb_kwargs={"out": out, "ts": ts, "original": original},
                    )
        doc_target = _doc_target()
        for f in sorted(QUEUED.glob("urls_cc_*.txt")):
            for url in f.read_text().split():
                got = doc_target(url)
                cap = caps.get(_key(url))
                if not got or not cap:
                    continue
                session, folder, name = got
                out = LEGTEXT / "files" / session / folder / name
                if out.exists():
                    continue
                ts, original = cap
                yield Request(capture_url(ts, original), callback=self.save_doc,
                              cb_kwargs={"out": out, "session": session, "folder": folder, "url": url, "ts": ts,
                                         "original": original})  # fmt: skip

    def save_index(self, response, out: Path, ts: str, original: str):
        out = inside(LEGTEXT, out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {"file": str(out), "url": original, "wayback_url": page_url(ts, original), "timestamp": ts}

    def save_doc(self, response, out: Path, session: str, folder: str, url: str, ts: str, original: str):
        body = response.body
        if not re.search(rb"<html|<body|<p\b", body[:4096], re.I):
            self.logger.warning("not an HTML page: %s", response.url)
            return
        out = inside(LEGTEXT, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        rec = {"file": str(out), "url": url, "wayback_url": capture_url(ts, original), "timestamp": ts,
               "session_folder": session, "folder": folder, "type": "html", "sha256": hashlib.sha256(body).hexdigest(),
               "source": "wayback", "fetched": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")}  # fmt: skip
        with (LEGTEXT / "legtext.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        yield rec
