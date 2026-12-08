"""The Secretary of State's official statewide canvasses (``apps.azsos.gov/election/<year>/...``) as the Wayback
Machine lists them: every race's votes by county, general, primary, presidential preference, special and recall
elections, 1998 on.

The CDX listing ``data/research/sos/cdx/apps_election.txt`` (one prefix query, ``collapse=urlkey``) names the
captures; this fetches each statewide canvass they name (a county's own canvass file, named for the county, is left
out: the statewide one prints every county) from apps.azsos.gov itself, whose robots.txt allows ``/election/`` at a
5 s crawl delay (the Wayback Machine is kept for discovery while another crawl uses it; ``-a source=wayback`` takes
the latest capture instead, at its 3 s, for a file the site no longer serves; the 2024-on canvasses under
www.azsos.gov, a Cloudflare site, are always taken from the Wayback Machine), into
``data/research/sos/canvass/<year>/<file>``, and records the URL, where it was fetched from and its sha256 in
``canvass.jsonl``.

    uv run scrapy runspider scripts/spiders/sos_canvass.py -o data/research/sos/canvass.jsonl
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import scrapy
from scrapy import Request

from azlex.wayback import capture_url
from azlex_tools.safepath import inside

ROOT = Path("data/research/sos")
COUNTIES = (
    "apache", "cochise", "coconino", "gila", "graham", "greenlee", "la_paz", "lapaz", "la paz", "maricopa", "mohave",
    "navajo", "pima", "pinal", "santa_cruz", "santa cruz", "yavapai", "yuma",
)  # fmt: skip


def captures(listing: Path) -> list[dict]:
    """The statewide canvasses a listing names: apps.azsos.gov's ``/election/`` (1988, 1998-2026) or azsos.gov's
    ``/sites/default/files/docs/`` (2024 on: the 2024 primary's statewide canvass is only there)."""
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        # a redirect or revisit still names a file the live site may serve (the 1974-1996 canvasses under
        # files/hist/ were last captured as 301s); only a 200 capture can be fetched from the Wayback Machine
        if len(f) < 4 or not (
            (f[2] == "application/pdf" and f[3] == "200")
            or (re.search(r"/election/files/hist/[^/]+\.pdf$", f[1].split("?")[0], re.I) and f[3] in ("301", "302", "-"))
        ):
            continue
        timestamp, original = f[0], f[1]
        path = re.sub(
            r"^https?://(?:apps\.azsos\.gov(?::80)?/election/|(?:www\.)?azsos\.gov(?::80)?/sites/default/files/docs/)",
            "",
            original.split("?")[0],
            flags=re.I,
        )
        if path == original.split("?")[0]:
            continue
        name = unquote(path.rsplit("/", 1)[-1])
        low = unquote(path).lower()
        if "canvass" not in low or any(c in low for c in COUNTIES) or re.search(r"provisional|notice|press", low):
            continue
        year = (m := re.search(r"(19|20)\d\d", path)) and m[0]
        key = unquote(path).lower()
        ok = f[3] == "200"
        if key not in best or (ok, timestamp) > (best[key]["ok"], best[key]["timestamp"]):
            best[key] = {
                "url": original.split("?")[0], "path": unquote(path), "name": name, "year": year, "timestamp": timestamp, "ok": ok,
            }  # fmt: skip
    return [best[k] for k in sorted(best)]


class SosCanvassSpider(scrapy.Spider):
    name = "sos_canvass"
    # not www.azsos.gov: Cloudflare, off-limits to code; its files come from the Wayback Machine only
    allowed_domains = ["web.archive.org", "apps.azsos.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 5,
        "DOWNLOAD_MAXSIZE": 200 * 1024 * 1024,
        "DOWNLOAD_WARNSIZE": 0,
        "DOWNLOAD_TIMEOUT": 600,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, root: str = str(ROOT), source: str = "live", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.source = source

    async def start(self):
        done = set()
        log = self.root / "canvass.jsonl"
        if log.exists():
            done = {json.loads(line)["url"] for line in log.read_text().splitlines() if line.strip()}
        for c in [
            c
            for name in ("apps_election.txt", "azsos_docs.txt")
            if (self.root / "cdx" / name).exists()
            for c in captures(self.root / "cdx" / name)
        ]:
            # only apps.azsos.gov is fetched live (robots allows /election/ at 5 s); azsos.gov's own files, 2024 on, are
            # always taken from their capture
            wayback = self.source == "wayback" or not re.match(r"https?://apps\.azsos\.gov(?::80)?/", c["url"], re.I)
            if c["url"] in done or (wayback and not c["ok"]):
                continue
            live = re.sub(r"^http://(apps\.azsos\.gov)(?::80)?/", r"https://\1/", c["url"])
            src = capture_url(c["timestamp"], c["url"]) if wayback else live
            yield Request(src, callback=self.save, cb_kwargs={"c": c, "wayback": src}, meta={"download_slot": "sos"})

    def save(self, response, c: dict, wayback: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", wayback)
            return
        out = self.root / "canvass" / (c["year"] or "undated") / c["path"].replace("/", "__")
        out = inside(self.root, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {
            "file": str(out),
            "url": c["url"],
            "fetched_from": wayback,
            "timestamp": c["timestamp"],
            "year": c["year"],
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "bytes": len(response.body),
        }
