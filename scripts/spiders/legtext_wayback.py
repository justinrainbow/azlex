"""Bills' texts, fact sheets, fiscal notes and amendments as the Wayback Machine holds them
(``azleg.gov/legtext/<NN>leg/<session>/{bills,summary,fiscal,adopted,proposed}/``).

azleg.gov posts each version of a bill (``bills/HB2001P.htm``: P introduced, H House engrossed, S Senate engrossed,
and so on), the chambers' fact sheets and summaries (``summary/H.2001ED.pdf``), JLBC fiscal notes
(``fiscal/HB2003.DOCX.pdf``) and floor and committee amendments (``adopted/``, ``proposed/``). The CDX listings in
``data/research/legtext/cdx/<NN>leg.txt`` (one prefix query per legislature, ``collapse=urlkey``) name the captures;
this fetches, for each document, its latest capture that served HTML, else its latest PDF one (never .doc or .docx),
in its raw form (``id_``), at the Wayback Machine's pace (one request every 3 s), into
``files/<NN>leg_<session>/<folder>/<name>``, and records the file's URL, the capture's URL and timestamp, the type and
its sha256 in ``legtext.jsonl``. A run resumes: captures already recorded are skipped. Bills come
first, then fact sheets, fiscal notes and amendments, each the latest legislature first.

    uv run scrapy runspider scripts/spiders/legtext_wayback.py -a legs=56 -a folders=bills -o data/research/legtext/legtext.jsonl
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

ROOT = Path("data/research/legtext")
FOLDERS = ("bills", "summary", "fiscal", "adopted", "proposed")
_DOC = re.compile(r"/legtext/(\d+)leg/(\w+)/([a-z]+)/([^/?#]+?\.(?:html?|pdf))$", re.I)
_EXT = re.compile(r"\.(?:docx?\.)?(?:html?|pdf)$", re.I)
TYPES = {"text/html": "html", "application/pdf": "pdf"}


def captures(cdx_dir: Path, legs: set[int] | None = None, folders=FOLDERS) -> list[dict]:
    """One capture per document the listings name: the latest HTML one, else the latest PDF one. The site served
    ``1R`` and ``1r``, ``HB2001P.htm`` and ``hb2001p.htm``: one document."""
    best: dict[str, dict] = {}
    for listing in sorted(cdx_dir.glob("*leg.txt")):
        for line in listing.read_text(errors="replace").splitlines():
            f = line.split()
            if len(f) < 4 or f[3] != "200" or f[2] not in TYPES:
                continue
            timestamp, original = f[0], f[1]
            m = _DOC.search(original)
            if not m or m[3].lower() not in folders or (legs and int(m[1]) not in legs):
                continue
            kind = TYPES[f[2]]
            if kind == "pdf" and not m[4].lower().endswith(".pdf") or kind == "html" and m[4].lower().endswith(".pdf"):
                continue  # a type the name does not say: an error page served as 200
            session = f"{m[1]}leg_{m[2].upper()}"
            name = unquote(m[4])
            key = f"{session}/{m[3].lower()}/{_EXT.sub('', name).lower()}"
            c = {"session": session, "folder": m[3].lower(), "name": name, "url": original, "timestamp": timestamp, "type": kind}
            rank = (kind == "html", timestamp)  # HTML over PDF, then the latest
            if key not in best or rank > best[key]["rank"]:
                best[key] = {**c, "rank": rank}
    return [best[k] for k in sorted(best)]


class LegtextWaybackSpider(scrapy.Spider):
    name = "legtext_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_MAXSIZE": 50 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
    }

    def __init__(self, root: str = str(ROOT), legs: str = "", folders: str = "", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.folders = tuple(x for x in folders.split(",") if x.strip()) or FOLDERS
        self.legs = {int(x) for x in legs.split(",") if x.strip()} or None

    async def start(self):
        done = set()
        log = self.root / "legtext.jsonl"
        if log.exists():
            done = {json.loads(line)["wayback_url"] for line in log.read_text().splitlines() if line.strip()}
        todo = captures(self.root / "cdx", self.legs, self.folders)
        # Bills before fact sheets and amendments, the latest legislature first: a long run is useful early.
        todo.sort(key=lambda c: (FOLDERS.index(c["folder"]), -int(c["session"].split("leg")[0])))
        for c in todo:
            wayback = capture_url(c["timestamp"], c["url"])
            if wayback in done:
                continue
            yield Request(wayback, callback=self.save, cb_kwargs={"c": c, "wayback": wayback})

    def save(self, response, c: dict, wayback: str):
        body = response.body
        if c["type"] == "pdf" and not body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", wayback)
            return
        if c["type"] == "html" and not re.search(rb"<html|<body|<p\b", body[:4096], re.I):
            self.logger.warning("not HTML: %s", wayback)
            return
        out = self.root / "files" / c["session"] / c["folder"] / c["name"]
        out = inside(self.root, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        yield {
            "file": str(out),
            "url": c["url"],
            "wayback_url": wayback,
            "timestamp": c["timestamp"],
            "session_folder": c["session"],
            "folder": c["folder"],
            "type": c["type"],
            "sha256": hashlib.sha256(body).hexdigest(),
        }
