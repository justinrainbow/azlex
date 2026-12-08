"""The Secretary of State's candidate lists on azsos.gov (2024 on: the candidates who filed, the write-in and withdrawn
candidates, the nominations filed) as the Wayback Machine holds them.

azsos.gov sits behind a Cloudflare challenge and is never fetched; its Wayback captures are allowed (decided
2026-11-09; ADR 0004). The CDX listing ``data/research/sos/cdx/azsos_files.txt`` (one prefix query on
``azsos.gov/sites/default/files/``, ``collapse=urlkey``, 200s) names the files; each candidate list's latest capture is
fetched raw (``id_``) at 10 s into ``data/research/sos/azsos/<file>``, logged with its capture and sha256 in
``data/research/sos/azsos/files.jsonl``. The 1998-2016 lists are apps.azsos.gov's (``sos_election_info.py``).

    uv run scrapy runspider scripts/spiders/azsos_candidates_wayback.py -o data/research/sos/azsos/files.jsonl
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

ROOT = Path("data/research/sos/azsos")
LISTING = Path("data/research/sos/cdx/azsos_files.txt")
_LIST = re.compile(r"(?i)cad?idates?filed|candidate-list|candidate_list|write-?in|nominations-and-petitions-filed")
_NOT = re.compile(r"(?i)form|guide|handbook|procedure|checklist|affidavit|policy")


def captures(listing: Path = LISTING) -> list[dict]:
    best: dict[str, dict] = {}
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 4 or f[3] != "200" or "?" in f[1]:
            continue
        name = unquote(f[1].rsplit("/", 1)[-1])
        if not name.lower().endswith(".pdf") or not _LIST.search(name) or _NOT.search(name):
            continue
        if name not in best or f[0] > best[name]["timestamp"]:
            best[name] = {"url": f[1], "timestamp": f[0], "path": name}
    return [best[k] for k in sorted(best)]


class AzsosCandidatesWayback(scrapy.Spider):
    name = "azsos_candidates_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {"ROBOTSTXT_OBEY": True, "CONCURRENT_REQUESTS": 1, "DOWNLOAD_DELAY": 10,
                       "DOWNLOAD_TIMEOUT": 600, "HTTPCACHE_ENABLED": False, "ITEM_PIPELINES": {}}  # fmt: skip

    async def start(self):
        log = ROOT / "files.jsonl"
        done = {json.loads(x)["path"] for x in log.read_text().splitlines() if x.strip()} if log.exists() else set()
        for c in captures():
            if c["path"] not in done:
                src = capture_url(c["timestamp"], c["url"])
                yield Request(src, callback=self.save, cb_kwargs={"c": c, "src": src})

    def save(self, response, c: dict, src: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", src)
            return
        out = ROOT / c["path"]
        out = inside(ROOT, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {**c, "wayback_url": src, "file": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
