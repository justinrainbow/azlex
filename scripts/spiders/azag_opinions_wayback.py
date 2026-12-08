"""Arizona Attorney General opinions (azag.gov/opinions) as the Wayback Machine holds them: the opinions' index
pages, each opinion's own page and its PDF, 1999 on (pre-1999 opinions are Arizona Memory node 41, read in a human
reviewer's browser).

The site has had three layouts, all captured:

- before 2012: a year's index ``/opinions/2005.html`` and the opinions as ``/opinions/2005/I05-001.pdf`` (a few
  1999-2004 as ``.html``);
- Drupal 7 (2012-2018): PDFs under ``/sites/default/files/sites/all/docs/Opinions/2015/I15-001.pdf``;
- Drupal 8 on (2018-): year pages ``/opinions/2010``, the paged index ``/opinions?page=1``, one page per opinion
  ``/opinions/i25-001-r24-020`` (number, date posted, title, the text as HTML) and its PDF
  ``/sites/default/files/2025-02/I25-001.pdf``.

One CDX query per folder (``collapse=digest``, 200s only; the PDF folders with an ``original`` filter on the opinion
number, since ``sites/`` holds the whole site's files) lists the captures; each URL's newest capture is fetched raw
(``id_``), a PDF whose bytes another URL already gives is fetched once. Files are saved under
``<root>/wayback/<host>/<path>`` and each is recorded as it lands in ``<root>/opinions.jsonl`` (one record per
file: ``kind`` index, page or pdf), so a run resumes. The metadata is a first reading for the later analysis
(statutes found unconstitutional, preempted or superseded): opinion number, date, title, and the A.R.S. sections the
page, PDF text or index title cites.

azag.gov answers code itself (robots.txt allows /opinions, no Crawl-delay; ``azag_opinions_live.py``), but its
Wayback captures cost it nothing; one request every 3 s (ADR 0004). HTML and PDF only: the listings name no Word or
WordPerfect files.

    uv run scrapy runspider scripts/spiders/azag_opinions_wayback.py   # no -o: it writes opinions.jsonl itself
    # -a years=2005,2025  only those years' index pages and opinions (a test)
    # -a old_domains=1    also the AG's earlier hosts (ag.state.az.us, attorney_general.state.az.us; 1994-2005): their
    #                     1994-1997 year lists and 1998's date-named pages ("98_01-16.html"), numbered from 1998's index
    # -a pending=1        also the pending requests' pages ("/opinions/r25-010"), kind "pending"
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlencode, urljoin, urlsplit

import pymupdf
import scrapy
from parsel import Selector
from scrapy import Request

from azlex.wayback import capture_url, page_url

# the patterns the index reads opinions with too: number, request, date and the A.R.S. sections cited
from azlex_tools.ag_opinions import (  # noqa: F401  (_MONTHS, year_of and the rest are the live spider's too)
    _MONTHS,
    ARS,
    DATE,
    NUMBER,
    REQUEST,
    ars_sections,
    first_date,
    opinion_number,
    request_number,
    year_of,
)
from azlex_tools.safepath import inside

ROOT = Path("data/research/azag_opinions")
CDX = "https://web.archive.org/cdx/search/cdx"
HOSTS = ["azag.gov"]
OLD_HOSTS = ["ag.state.az.us", "attorney_general.state.az.us"]
PDF_FOLDERS = ["azag.gov/sites/default/files/"]  # the Drupal 7 PDFs too: sites/default/files/sites/all/docs/Opinions/

OLD_SITE_UNTIL = "2013"  # the redesign: the old site's "/opinions/2005.html" captures after it are the new site's page
LISTED = re.compile(rf"{DATE.pattern}\s*\|\s*I\s?(\d{{2}})-(\d{{3}})(?:\s*\(\s*(R\s?\d{{2}}-\d{{3}})\s*\))?")
ITEM = ":is(.field__item, .field--item)"  # ".field__item" (2023-), ".field--item" (the 2018 theme)


def _text(sel) -> str:
    return " ".join(" ".join(sel.css("::text").getall()).split())


def _re_title(text: str) -> str | None:
    """The subject after "Re:", up to the opinion number, the addressee or the questions; None when "Re:" gives only
    the number (the 1999-2002 opinions: their subjects are in the year's index)."""
    m = re.search(
        r"\bRe:\s*(?:Re:\s*)*(.+?)(?=\s+(?:No\.?\s*)?I\s?\d{2}-\d{3}|\s+(?i:To:|Dear|To the Honorable|Questions? Presented)|$)",
        text[:6000],
    )
    if not m or NUMBER.match(m[1]):
        return None
    return m[1][:300].strip() or None


def _date_of(sel, year: int | None = None) -> str | None:
    """A ``time[datetime]``, else the first "Month D, YYYY"; else, given the page's year, "Month D," (the 2003-2012
    year pages print no year in their rows)."""
    for t in sel.css("time::attr(datetime)").getall():
        if re.match(r"\d{4}-\d{2}-\d{2}", t):
            return t[:10]
    text = _text(sel)
    if (d := first_date(text)) or year is None:
        return d
    m = re.search(rf"\b({'|'.join(_MONTHS)})\s+(\d{{1,2}})\b(?!,?\s+\d{{4}})", text)
    return first_date(f"{m[1]} {m[2]}, {year}") if m else None


def parse_index(sel: Selector, base: str) -> list[dict]:
    """An index page's opinions, one entry each: the innermost row (a Drupal ``.views-row``, a paragraph, list item
    or table row) that names one opinion number gives its number, request, date, subject and link."""
    listed = list(LISTED.finditer(_text(sel)))
    if len(listed) >= 2:  # the old host's 1994-1998 lists: "January 16, 1998 | I98-001 (R97-051)", no rows
        links = {}
        for a in sel.css("a"):
            if (num := opinion_number(_text(a))) and num not in links:
                links[num] = canonical(urljoin(base, a.attrib.get("href", "")))
        found_listed = {}
        for m in listed:
            num = f"I{m[4]}-{m[5]}"
            found_listed.setdefault(num, {"opinion_number": num, "request_number": request_number(m[6]),
                                          "date": first_date(m[0]), "title": None, "amended": False,
                                          "links": [links[num]] if num in links else [], "ars_sections": []})  # fmt: skip
        return sorted(found_listed.values(), key=lambda e: e["opinion_number"])
    rows = sel.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' views-row ')] | //p | //li | //tr")
    found = []
    for row in rows:
        text = _text(row)
        nums = {opinion_number(m[0]) for m in NUMBER.finditer(text)}
        if len(nums) == 1:
            found.append((len(row.xpath("ancestor::*")), row, text, nums.pop()))
    found.sort(key=lambda r: -r[0])  # innermost first: an outer wrapper of one row repeats it
    entries: dict[str, dict] = {}
    year = index_year(base)
    for _, row, text, num in found:
        title, date = _re_title(text), _date_of(row, year)
        if num in entries or not (title or date):  # "For example, I11-003 would be..." in the page's preamble
            continue
        hrefs = [urljoin(base, h) for h in row.css("a::attr(href)").getall()]
        entries[num] = {
            "opinion_number": num,
            "request_number": request_number(text),
            "date": date,
            "title": title,
            "amended": bool(re.search(r"(?i)\bamended\b", text)),
            "links": [canonical(h) for h in hrefs],
            "ars_sections": ars_sections(text),
        }
    return sorted(entries.values(), key=lambda e: e["opinion_number"])


def parse_page(sel: Selector, base: str, url_number: str | None) -> dict:
    """One opinion's page: the Drupal fields when it has them, else the old pages' plain text."""
    slug = urlsplit(base).path.rsplit("/", 1)[-1]  # "i25-001-r24-020"
    main = sel.css("main, #content, .region-content")[:1] or sel.css("body")[:1]
    body_sel = main.css(".field--name-body")[:1] or main
    body = _text(body_sel)
    field = _text(sel.css(".field--name-field-opinion-number " + ITEM)) or None
    # "field-date-posted" (2023-) or "field-date" (older nodes); the Drupal 7 pages and the old ones have neither
    dated = sel.css("[class*='field--name-field-date'] time, main time")
    h1 = (_text(main.css("h1")[:1]) or None) if field else None  # the old pages' headings are not subjects
    title = h1 or _text(sel.css(".field--name-field-regarding " + ITEM)) or _re_title(body)
    pdfs = [canonical(urljoin(base, h)) for h in sel.css("a::attr(href)").getall() if ".pdf" in h.lower()]
    return {
        "opinion_number": opinion_number(field) or url_number or opinion_number(body),
        "request_number": request_number(field) or request_number(slug) or request_number(body),
        "date": _date_of(dated[:1]) if dated else first_date(body),
        "title": title,
        "amended": bool(re.search(r"(?i)\bamended\b", (field or "") + " " + (h1 or ""))),
        "attorney_general": _text(sel.css("[class*='field--name-field-attorney-general'] " + ITEM)) or None,
        "pdf_urls": list(dict.fromkeys(pdfs)),
        "ars_sections": ars_sections(f"{title or ''} {body}"),
        "text_chars": len(body),
    }


def parse_pdf(body: bytes) -> dict:
    """A PDF's text layer: its first date and "Re:" subject, the sections it cites. A scan with no text layer gives
    ``text_chars`` 0 (to be OCR'd later)."""
    try:
        doc = pymupdf.open(stream=body, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        return {"pages": None, "text_chars": 0, "date": None, "title": None, "request_number": None, "ars_sections": []}
    pages = [str(p.get_text()) for p in doc]
    text = "\n".join(pages)
    first = " ".join((pages[0] if pages else "").split())
    return {
        "pages": len(pages),
        "text_chars": len(text.strip()),
        "date": first_date(first),
        "title": _re_title(" ".join(text[:6000].split())),
        "request_number": request_number(first),
        "ars_sections": ars_sections(text),
    }


def canonical(url: str) -> str:
    """``/index%2ephp/opinions/x`` (the live index's links) as ``/opinions/x``; fragment dropped."""
    url = url.split("#")[0]
    return re.sub(r"(?i)/index(?:%2e|\.)php/", "/", url)


def classify(original: str) -> tuple[str, str, str | None] | None:
    """(kind, key, opinion number) of a captured URL, or None for anything not an opinion document: the key joins
    http/https, ``www.`` and ``:80`` forms of one address."""
    u = urlsplit(original)
    host = (u.hostname or "").lower().removeprefix("www.")
    path, query = unquote(u.path), u.query
    key = f"{host}{path.lower().rstrip('/')}" + (f"?{query}" if query else "")
    low = path.lower().rstrip("/")
    if low in ("/opinions", "/opinions.html", "/opinions/index.html") and (not query or re.fullmatch(r"page=\d+", query)):
        return "index", key, None
    if query:
        return None  # "?ref=...", "?fbclid=...": a copy of a page already listed
    if re.fullmatch(r"/opinions/(?:\d{4}(?:\.html?)?|\d{2}_opinions\.html?)", low):
        return "index", key, None  # "/opinions/2005", "/opinions/2005.html", the old host's "/opinions/97_opinions.html"
    if re.fullmatch(r"/opinions/\d{2}_\d{2}-\d{2}\.html?", low):
        return "datepage", key, None  # 1998's "/opinions/98_01-16.html": numbered from the year's index
    if m := re.fullmatch(r"/opinions/(r\d{2}-\d{3})", low):
        return "pending", key, request_number(m[1])  # a request not yet answered (-a pending=1)
    if m := re.fullmatch(r"/opinions/(i\d{2}-\d{3}(?:-r\d{2}-\d{3})?(?:-amended)?)", low):  # or "i20-003"
        return "page", key, opinion_number(m[1])
    if m := re.fullmatch(r"/opinions/\d{4}/(i\d{2}-\d{3}[a-z0-9_-]*)\.html?", low):
        return "page", key, opinion_number(m[1])
    name = path.rsplit("/", 1)[-1]
    if low.endswith(".pdf") and re.match(r"(?i)I\s?\d{2}-\d{3}", name) and low.startswith(("/opinions/", "/sites/")):
        return "pdf", key, opinion_number(name)
    return None


def index_year(key: str) -> int | None:
    if m := re.search(r"/opinions/(\d{4})", key):
        return int(m[1])
    m = re.search(r"/opinions/(\d{2})_opinions", key)
    return 1900 + int(m[1]) if m else None


def cdx_query(prefix: str, number_filter: bool) -> str:
    params = [("url", prefix), ("matchType", "prefix"), ("output", "json"), ("collapse", "digest"),
              ("filter", "statuscode:200"), ("fl", "timestamp,original,mimetype,statuscode,digest,length")]  # fmt: skip
    if number_filter:
        params.append(("filter", "original:.*[Ii][0-9][0-9]-[0-9][0-9][0-9].*"))
    return f"{CDX}?{urlencode(params)}"


def file_for(root: Path, sub: str, original: str) -> Path:
    """Where a fetched document is saved: ``<root>/<sub>/<host>/<path>``, a page with no extension as ``.html`` and an
    index's ``?page=N`` in its name."""
    u = urlsplit(original)
    host = (u.hostname or "").lower().removeprefix("www.")
    path = unquote(u.path).strip("/") or "index"
    if u.query:
        path += "__" + re.sub(r"[^A-Za-z0-9=_-]", "_", u.query)
    if not re.search(r"\.(?:pdf|html?)$", path, re.I):
        path += ".page.html"  # "/opinions/2005" beside the old site's "/opinions/2005.html"
    return inside(root, root / sub / host / path)


def read_log(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(x) for x in log.read_text().splitlines() if x.strip()]


class AzagOpinionsWaybackSpider(scrapy.Spider):
    name = "azag_opinions_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": 300,
        "DOWNLOAD_MAXSIZE": 100 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: asked to slow down, not retried
        "ITEM_PIPELINES": {},
        "FEEDS": {},  # the spider writes <root>/opinions.jsonl itself, record by record
    }

    def __init__(self, root: str = str(ROOT), years: str = "", old_domains: str = "", pending: str = "", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.years = {int(y) for y in years.split(",") if y.strip()}
        self.hosts = HOSTS + (OLD_HOSTS if old_domains not in ("", "0") else [])
        self.with_pending = pending not in ("", "0")
        self.listings = len(self.hosts) + len(PDF_FOLDERS)
        self.rows: list[dict] = []
        self.datepages: dict[str, dict] = {}  # key -> newest capture of a date-named page, fetched from its index
        self.done: set[str] = set()

    async def start(self):
        for host in self.hosts:
            yield Request(cdx_query(f"{host}/opinions", False), callback=self.parse_cdx, dont_filter=True)
        for folder in PDF_FOLDERS:
            yield Request(cdx_query(folder, True), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        """Collect the listings; once all have come, choose each URL's newest capture and fetch them."""
        head, *rows = response.json() or [[]]
        self.rows += [dict(zip(head, r)) for r in rows]
        self.logger.info("%s: %d captures", response.url, len(rows))
        self.listings -= 1
        if self.listings:
            return
        newest: dict[str, tuple[str, dict]] = {}
        for row in self.rows:
            mime = row.get("mimetype", "")
            got = classify(row["original"])
            if not got or not ("html" in mime or "pdf" in mime):
                continue
            kind, key, num = got
            if (kind == "pdf") != ("pdf" in mime):
                continue
            if kind == "index" and key.endswith((".html", ".htm")) and row["timestamp"] >= OLD_SITE_UNTIL:
                continue  # the new site answers the old year pages' addresses with its own page, no list
            if key not in newest or row["timestamp"] > newest[key][1]["timestamp"]:
                newest[key] = (kind, row)
        self.datepages = {key: row for key, (kind, row) in newest.items() if kind == "datepage"}
        if not self.with_pending:
            newest = {k: v for k, v in newest.items() if v[0] != "pending"}
        by_digest: dict[str, tuple[str, str, dict]] = {}  # one fetch per content: the newest URL that gives it
        for key, (kind, row) in newest.items():
            if kind == "datepage":
                continue
            d = row["digest"]
            if d not in by_digest or row["timestamp"] > by_digest[d][2]["timestamp"]:
                by_digest[d] = (key, kind, row)
        self.done = done = {r["wayback_url"] for r in read_log(self.root / "opinions.jsonl")}
        chosen = []
        for key, kind, row in by_digest.values():
            got = classify(row["original"])
            num = got[2] if got else None
            year = index_year(key) if kind == "index" else year_of((num or "").replace("R", "I"))
            if self.years and year not in self.years:
                continue
            if page_url(row["timestamp"], row["original"]) in done:
                continue
            chosen.append((kind != "index", (num or "").replace("R", "~"), key, kind, num, row))  # pending last
        chosen.sort(key=lambda c: c[:3])  # index pages first, then by opinion number
        self.logger.info("%d documents to fetch (%d already held)", len(chosen), len(done))
        for i, (*_, kind, num, row) in enumerate(chosen):
            yield Request(
                capture_url(row["timestamp"], row["original"]),
                callback=self.save,
                priority=len(chosen) - i,  # the scheduler is last-in first-out: keep the order chosen
                cb_kwargs={"kind": kind, "number": num or None, "row": row},
            )

    def save(self, response, kind: str, number: str | None, row: dict, numbers: list[str] | None = None):
        body = response.body
        is_pdf = body.startswith(b"%PDF")
        if (kind == "pdf") != is_pdf or (not is_pdf and not re.search(rb"(?i)<html|<body|<p\b", body[:8192])):
            self.logger.warning("not the %s expected: %s", kind, response.url)
            return
        m = re.search(r"/web/(\d{14})id_/", response.url)  # a redirect may land on another capture
        ts = m[1] if m else row["timestamp"]
        original = row["original"]
        out = file_for(self.root, "wayback", original)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        rec = record(kind, number, body, original, response.url, ts, out, "wayback")
        rec["wayback_url"] = page_url(row["timestamp"], original)
        if numbers and len(numbers) > 1:
            rec["opinion_numbers"] = numbers  # one page for two opinions
        with (self.root / "opinions.jsonl").open("a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        yield rec
        if kind == "index":
            yield from self.date_pages(rec["entries"])

    def date_pages(self, entries: list[dict]):
        """1998's opinions, on pages named by date ("98_01-16.html"): the index's entries give their numbers."""
        numbers: dict[str, list[str]] = {}
        for e in entries:
            for link in e["links"]:
                got = classify(link)
                if got and got[0] == "datepage" and got[1] in self.datepages:
                    numbers.setdefault(got[1], []).append(e["opinion_number"])
        for key, nums in numbers.items():
            row = self.datepages[key]
            if self.years and year_of(nums[0]) not in self.years or page_url(row["timestamp"], row["original"]) in self.done:
                continue
            yield Request(capture_url(row["timestamp"], row["original"]), callback=self.save,
                          cb_kwargs={"kind": "page", "number": nums[0], "row": row, "numbers": sorted(set(nums))})  # fmt: skip


def record(kind: str, number: str | None, body: bytes, original: str, fetched: str, ts: str, out: Path,
           source: str) -> dict:  # fmt: skip
    """One fetched document's record, the same for both spiders."""
    rec: dict = {"kind": kind, "opinion_number": number, "request_number": None, "date": None, "title": None,
                 "ars_sections": []}  # fmt: skip
    if kind == "pdf":
        rec.update(parse_pdf(body))
    else:
        sel = Selector(text=body.decode("utf-8", errors="replace"))
        if kind == "index":
            rec["entries"] = parse_index(sel, original)
            rec["title"] = _text(sel.css("title")) or None
        elif kind == "pending":  # a request: its number is an R number, and no opinion number yet
            rec.update(parse_page(sel, original, None))
            rec["opinion_number"] = None
            rec["request_number"] = number or rec["request_number"]
        else:
            rec.update(parse_page(sel, original, number))
    rec.update({"source": source, "url": original, "wayback_url": None, "timestamp": ts, "fetched_url": fetched,
                "file": str(out), "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})  # fmt: skip
    return rec
