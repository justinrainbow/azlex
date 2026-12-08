"""The Secretary of State's 1992-1996 results archive: the 1996 election-night results pages (``www.azsos.gov/results/1996general/genNNNN.htm``,
``/results/1996primary/{DEM,REP,LBT,RPA}N.htm``), from their Wayback captures: each race's votes by county as the
final unofficial count printed them, a second witness, in text, for the scanned 1996 canvasses; the 1996 ``eresults.csv`` (the same count in one file); and the
counties' own result files the archive kept for 1992-1996 (``counties/<County>/<file>``), witnesses for a county's
column of the scanned canvasses.

The CDX listing ``data/research/sos/cdx/azsos_results.txt`` (one prefix query on ``www.azsos.gov/results/``,
``collapse=urlkey``) names the pages. Wayback captures (HTML, PDF, CSV, plain text, Word, Excel, WordPerfect and Lotus files are allowed), at 10 s, slower than Wayback's 3 s, since another crawl uses it. Each page is saved to
``data/research/sos/results96/<election>/<file>`` and logged with its capture and sha256 in ``results96.jsonl``.

    uv run scrapy runspider scripts/spiders/sos_results96_wayback.py -o data/research/sos/results96.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.wayback import capture_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/sos")
PAGE = re.compile(r"(?i)/results/(1996general|1996primary)/((?:gen|dem|rep|lbt|rpa)\d+\.htm|eresults\.csv)$")
# a county's own results file, 1992-1996, in any form but an image (text, Excel, WordPerfect, Lotus...);
# Coconino's and Pinal's hundreds of precinct files are left out unless the county is named in the file
COUNTY = re.compile(
    r"(?i)/results/((?:1992|1994|1996)(?:general|primary))/(counties/([a-z]+)/([^/]+?(?<!\.gif)(?<!\.jpg)(?<!\.dcx)))$"
)


def captures(listing: Path) -> list[dict]:
    """The race pages a listing names, the latest 200 capture of each."""
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200":
            continue
        url = f[1].split("?")[0]
        if m := PAGE.search(url):
            election, file = m[1].lower(), m[2].lower()
        elif (m := COUNTY.search(url)) and (m[3].lower() not in ("coconino", "pinal") or m[3].lower() in m[4].lower()):
            election, file = m[1].lower(), m[2]
        else:
            continue
        key = f"{election}/{file.lower()}"
        if key not in best or f[0] > best[key]["timestamp"]:
            best[key] = {"url": url, "timestamp": f[0], "election": election, "file": file}
    return [best[k] for k in sorted(best)]


class SosResults96WaybackSpider(scrapy.Spider):
    name = "sos_results96_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 10,
        "DOWNLOAD_TIMEOUT": 120,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, root: str = str(ROOT), **kw):
        super().__init__(**kw)
        self.root = Path(root)

    async def start(self):
        log = self.root / "results96.jsonl"
        done = {json.loads(x)["path"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        for c in captures(self.root / "cdx" / "azsos_results.txt"):
            out = inside(self.root, self.root / "results96" / c["election"] / c["file"])  # names from the capture list
            if str(out) in done:
                continue
            src = capture_url(c["timestamp"], c["url"])
            yield Request(src, callback=self.save, cb_kwargs={"c": c, "src": src, "out": out})

    def save(self, response, c: dict, src: str, out: Path):
        if c["file"].lower().endswith(".htm") and b"<" not in response.body[:2000]:
            self.logger.warning("not HTML: %s", src)
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {**c, "wayback_url": src, "path": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
