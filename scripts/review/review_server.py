"""A local page for reading the review queue against the volumes: the scanned page on the left, a text box on the right
filled with the best machine reading of it (GLM-OCR, else the volume's own text layer, else our Tesseract text), and
the queue rows the page covers above it. Correct the text to what the page prints and save; the reading is written to
``data/review/pages/<node>/p<NNNN>.md`` (in git), and Claude settles the rows from it as from a pasted page.

A second queue holds names and bill files. A name (``data/review/names-queue.tsv``, ``/name/<item>``) shows each of a
person's roster rows on its page with the index's reading and the State Library's spelling; the answer, what the page
prints, is written to ``data/review/names/<item>.md`` and ``names_apply.py`` turns it into a roster-row correction. A
bill file (``data/review/bill-files-queue.tsv``, ``/bill/<item>``) shows a file's page with the question asked of it;
the answer goes to ``data/review/bill-files/<item>.md``.

A third queue holds the Attorney General opinion pages Tesseract read under 70 (``data/review/opinions-queue.tsv``,
written by ``opinions_queue.py``; ``/opinion/<node>/<page>``): the scan beside a text box filled with the best reading
(a vision model's where the GPU worker has one, else Tesseract's), the opinion's number, year and cites above. The
corrected page is saved to ``data/review/opinions/<node>/p<NNNN>.md`` and replaces that page's OCR in the index.

Local only (127.0.0.1); nothing is sent anywhere. The page images are rendered from the PDFs already on disk: the
session-law volumes (``data/azmemory/pdf``), the journals (``data/research/azmemory_downloads/journals``,
``data/research/journals_early/pdf``) and the downloads folder (``AZLEX_DOWNLOADS``'s ``files``, or ``--downloads``).

    uv run python scripts/review/review_server.py            # http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import re
import secrets
import urllib.parse
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast

from azlex_tools import downloads


def _sibling(name: str):
    """A module beside this script, loaded by its path (this script is run as a file, not imported from a package)."""
    import importlib.util
    import sys

    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


audit_pages = _sibling("audit_pages")

QUEUE = Path("data/review/low-confidence.md")
PAGES = Path("data/review/pages")
PDF = Path("data/azmemory/pdf")
VLM = Path("data/azmemory/vlm")
OCR = Path("data/azmemory/ocr")
CACHE = Path("data/research/review_images")
# where else a node's PDF may be: the journals, then the downloads folder (``AZLEX_DOWNLOADS``, or ``--downloads``)
JOURNALS = [Path("data/research/azmemory_downloads/journals"), Path("data/research/journals_early/pdf")]
DOWNLOADS: list[Path] = []
NAMES = Path("data/review/names-queue.tsv")
NAME_ANSWERS = Path("data/review/names")
BILLS = Path("data/review/bill-files-queue.tsv")
BILL_ANSWERS = Path("data/review/bill-files")
OPINIONS = Path("data/review/opinions-queue.tsv")
OPINION_ANSWERS = Path("data/review/opinions")  # ag_opinions.REVIEWED: the index reads them from there
# Claude's readings of the queued scans, one file a page: the reviewer's starting text, never read by the index.
OPINION_CLAUDE = Path("data/research/opinions_vision/claude")
# a page served from this process carries this token in its form: a save without it is refused (another site's page in
# the same browser could otherwise post a "reading" credited to the reviewer)
TOKEN = secrets.token_urlsafe(16)
_ROW = re.compile(r"^\| (\d+) \|")
_PAGE = re.compile(r"\[p\. (\d+)\]\(https://azmemory\.azlibrary\.gov/nodes/view/(\d+)\)")
COLS = ("n", "year", "chapter", "act_section", "action", "as_read", "why", "hint", "page", "says")
# sessions whose dates no reading settled (``scripts/diagnostics/session_dates.py``): one row a page that prints them
DATES = Path("data/review/session-dates.md")
DCOLS = ("n", "year", "session", "needed", "as_read", "page", "says")
_DROW = re.compile(r"^\| (D\d+) \|")


def queue() -> dict[tuple[str, int], list[dict]]:
    """The queue's rows by the page they point to."""
    out: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for line in (QUEUE.read_text() if QUEUE.exists() else "").splitlines():
        if not _ROW.match(line) or not (m := _PAGE.search(line)):
            continue
        cells = [c.strip() for c in line.strip()[1:-1].split("|")]
        out[(m.group(2), int(m.group(1)))].append(dict(zip(COLS, cells)))
    return out


def date_queue() -> dict[tuple[str, int], list[dict]]:
    """The session-date rows by the page they point to."""
    out: dict[tuple[str, int], list[dict]] = defaultdict(list)
    if DATES.exists():
        for line in DATES.read_text().splitlines():
            if _DROW.match(line) and (m := _PAGE.search(line)):
                cells = [c.strip() for c in line.strip()[1:-1].split("|")]
                row = dict(zip(DCOLS, cells))
                if row.get("says"):  # settled: the dates taken are written in its last column
                    continue
                out[(m.group(2), int(m.group(1)))].append(row)
    return out


def all_rows() -> dict[tuple[str, int], list[dict]]:
    """Both queues: the act rows and the session-date rows."""
    out: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for q in (queue(), date_queue()):
        for k, v in q.items():
            out[k] += v
    return out


def pdf_path(node: str) -> Path | None:
    """The node's PDF, wherever it is on disk: a session-law volume, a journal, or a downloaded file."""
    files = downloads.files()
    for d in [PDF, *JOURNALS, *DOWNLOADS, *([files] if files else [])]:
        if (p := d / f"{node}.pdf").exists():
            return p
    return None


def saved(node: str, page: int) -> Path:
    return PAGES / node / f"p{page:04d}.md"


def _plain(t: str) -> str:
    """GLM-OCR prints a list it takes for a table as HTML: one line a row, cells separated by spaces."""
    t = re.sub(r"(?i)</t[dh]>\s*", " ", t)
    t = re.sub(r"(?i)</tr>|<br\s*/?>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", t)).strip()


def reading(node: str, page: int, own: bool = True) -> tuple[str, str]:
    """The text to start from, and where it came from: a human reviewer's own saved reading first (``own``)."""
    f = saved(node, page)
    if own and f.exists():
        return f.read_text().split("---\n", 2)[-1].lstrip("\n"), "your saved reading"
    g = VLM / node / f"p{page:04d}.glm-ocr.md"
    if g.exists():
        t = g.read_text().split("---", 2)[-1]
        return _plain(re.sub(r"<\|ref\|>.*?<\|/det\|>", "", t, flags=re.S)), "GLM-OCR (a vision model)"
    if p := pdf_path(node):
        import pymupdf

        with pymupdf.open(p) as d:
            if 0 < page <= d.page_count and len(t := cast(str, d[page - 1].get_text()).strip()) > 40:
                return t, "the volume's own text layer"
    if (o := OCR / node / f"p{page:04d}.txt").exists():
        return o.read_text(errors="replace").strip(), "our Tesseract OCR"
    return "", "no reading"


def image(node: str, page: int) -> bytes | None:
    f = CACHE / node / f"p{page:04d}.png"
    if not f.exists():
        import pymupdf

        p = pdf_path(node)
        if p is None:
            return None
        with pymupdf.open(p) as d:
            if not 0 < page <= d.page_count:
                return None
            f.parent.mkdir(parents=True, exist_ok=True)
            d[page - 1].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).save(f)
    return f.read_bytes()


STYLE = """
body{font:15px/1.45 system-ui,sans-serif;margin:0;color:#222;background:#faf8f4}
a{color:#0b5cad}header{padding:.6rem 1rem;background:#fff;border-bottom:1px solid #ddd;display:flex;gap:1rem;align-items:center}
main{padding:1rem}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #e4e0d8;padding:.35rem .5rem;
text-align:left;vertical-align:top}th{font-weight:600;background:#f1ede6}.split{display:grid;grid-template-columns:1fr 1fr;
gap:1rem;height:calc(100vh - 3.2rem);padding:0 1rem 1rem;box-sizing:border-box}.scan{overflow:auto;background:#fff;
border:1px solid #ddd}.scan img{width:100%;display:block}.scan.zoom img{width:180%}.right{display:flex;flex-direction:column;
gap:.6rem;min-height:0}.rows{max-height:30vh;overflow:auto;background:#fff;border:1px solid #ddd;font-size:13px}
textarea{flex:1;width:100%;box-sizing:border-box;font:14px/1.5 ui-monospace,Menlo,monospace;padding:.6rem;
border:1px solid #bbb}button{font:inherit;padding:.45rem 1rem;cursor:pointer}.note{color:#666;font-size:13px}
.done{color:#2a7a2a}.diff{background:#ffe3a3;font-weight:600}tr[onclick]{cursor:pointer}summary{padding:.4rem .5rem;cursor:pointer}
"""


# Turn the scan a quarter at a time (view only: nothing saved), remembered per page in the browser
ROTATE = """<span class="rotbar">turn <button type="button" data-r="-90" title="turn counter-clockwise ([)">⟲</button>
<button type="button" data-r="90" title="turn clockwise (])">⟳</button></span>
<script>document.addEventListener('DOMContentLoaded',function(){
var k='rot:'+location.pathname,r=0;try{r=parseInt(localStorage.getItem(k))||0}catch(e){}
var els=[].slice.call(document.querySelectorAll('.scan .pin, .scan > img'));
els.forEach(function(el){var w=document.createElement('div');w.className='rotwrap';el.parentNode.insertBefore(w,el);w.appendChild(el);});
function apply(){els.forEach(function(el){var w=el.parentNode;el.style.transformOrigin='top left';
var t={0:'',90:'rotate(90deg) translateY(-100%)',180:'rotate(180deg) translate(-100%,-100%)',270:'rotate(270deg) translateX(-100%)'}[r];
el.style.transform=t;var side=(r===90||r===270);w.style.height=(side?el.offsetWidth:el.offsetHeight)+'px';});
try{localStorage.setItem(k,r)}catch(e){}}
function turn(d){r=((r+d)%360+360)%360;apply();}
document.querySelectorAll('.rotbar button').forEach(function(b){b.onclick=function(){turn(+b.dataset.r)}});
document.addEventListener('keydown',function(e){if(/TEXTAREA|INPUT/.test(e.target.tagName))return;
if(e.key==='[')turn(-90);else if(e.key===']')turn(90);});
els.forEach(function(el){var i=el.tagName==='IMG'?el:el.querySelector('img');if(i&&!i.complete)i.addEventListener('load',apply);});
window.addEventListener('resize',apply);var sc=document.querySelector('.scan');if(sc)new MutationObserver(apply).observe(sc,{attributes:true,attributeFilter:['style','class']});apply();});</script>"""


def context(text: str, number: str) -> str:
    """Where the row's number stands in the starting text ("45-1538 as 48-2990"), marked, or that it is not there (the
    number may be on the next page)."""
    if not number:
        return "(no number)"
    m = re.search(rf"(?<![\d.-]){re.escape(number)}(?![\d])", text)
    if not m:
        return "<strong>not on this page's text</strong>; it may be on the next page"
    a, b = max(0, m.start() - 40), min(len(text), m.end() + 30)
    return html.escape(text[a : m.start()]) + "<mark>" + html.escape(m.group(0)) + "</mark>" + html.escape(text[m.end() : b])


_PAIR = re.compile(r"(\d{1,2}-\d{3,5}(?:\.\d+)?)\s+as\s+(\d{1,2}-\d{3,5}(?:\.\d+)?)")


def _pairs(text: str | None) -> dict[str, str]:
    return dict(_PAIR.findall(re.sub(r"\s+", " ", text or ""))) if text else {}


def _source_texts(node: str, page: int) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for reader, label in (("glm-ocr", "GLM-OCR"), ("deepseek-ocr-2", "DeepSeek")):
        f = VLM / node / f"p{page:04d}.{reader}.md"
        out[label] = (
            _plain(re.sub(r"<\|ref\|>.*?<\|/det\|>", "", f.read_text().split("---", 2)[-1], flags=re.S)) if f.exists() else None
        )
    out["text layer"] = None
    if p := pdf_path(node):
        import pymupdf

        with pymupdf.open(p) as d:
            if 0 < page <= d.page_count:
                out["text layer"] = cast(str, d[page - 1].get_text()) or None
    return out  # not our Tesseract text: it is what misread these lists in the first place


def _index_pairs(rows: list[dict]) -> dict[str, str] | None:
    """The index's renumbering pairs for the act the page's rows belong to."""
    import sqlite3

    from azlex_tools.session_laws import reviewed

    acts = {(r["year"], re.sub(r"\s*\(.*\)$", "", r["chapter"]), r["chapter"]) for r in rows}
    if len(acts) != 1 or not Path("dist/azlex.sqlite").exists():
        return None
    year, ch, label = acts.pop()
    row = {"year": int(year), "chapter": ch, "act_section": None, "action": "renumber", "as_read": None}
    if m := re.search(r"\((?:(\d+)\w\w S\.S\.|(regular))\)", label):
        row["session"] = m.group(1) or "regular"
    with sqlite3.connect("dist/azlex.sqlite") as con:
        aid = reviewed._act(con, row, [])
        if aid is None:
            return None
        return dict(con.execute(
            "SELECT section, new_number FROM act_sections WHERE act_id = ? AND action = 'renumber' AND new_number IS NOT NULL",
            (aid,)))  # fmt: skip


def _key(s: str) -> tuple:
    a, _, b = s.partition("-")
    return (a, float(b) if re.fullmatch(r"[\d.]+", b) else 0)


def doubtful_pairs(node: str, page: int, text: str, rows: list[dict]) -> tuple[list[tuple], int]:
    """The renumbering pairs on the page worth a look: the readers (and the index) disagree, or the pair breaks its own
    list (a new number given twice, outside the run of its neighbours, or in another title). The rest agree everywhere."""
    base = _PAIR.findall(re.sub(r"\s+", " ", text))
    if len(base) < 3:
        return [], len(base)
    srcs = {k: _pairs(v) for k, v in _source_texts(node, page).items() if v}
    if (ix := _index_pairs(rows)) is not None:
        srcs["index"] = ix
    news = [n for _, n in base]
    olds: dict[str, int] = defaultdict(int)
    for o, _ in base:
        olds[o] += 1
    count = defaultdict(int)
    for n in news:
        count[n] += 1
    title = max(set(n.split("-")[0] for n in news), key=lambda t: sum(n.startswith(t + "-") for n in news))
    out = []
    for i, (o, n) in enumerate(base):
        why = []
        seen = {k: v.get(o) for k, v in srcs.items()}
        if any(v is not None and v != n for v in seen.values()):
            why.append("readers differ")
        if count[n] > 1:
            why.append("new number given twice")
        if olds[o] > 1:
            why.append("old number given twice (the columns may show its other pair)")
        if not n.startswith(title + "-"):
            why.append(f"not in title {title}")
        if 0 < i < len(base) - 1:
            lo, hi = _key(news[i - 1]), _key(news[i + 1])
            if lo < hi and not lo < _key(n) < hi:
                why.append("new number breaks the run")
            # the old numbers run too: 45-1538 between 45-1587 and 45-1589 (1985 p. 514, where readers and index agreed)
            lo, hi = _key(base[i - 1][0]), _key(base[i + 1][0])
            if lo < hi and not lo < _key(o) < hi:
                why.append("old number breaks the run")
        if why:
            out.append((o, n, seen, why))
    return out, len(base)


def page_html(node: str, page: int, rows: list[dict], nxt: tuple[str, int] | None) -> str:
    text, source = reading(node, page)
    acts = [x for x in rows if "act_section" in x]
    r = "".join(
        f"<tr><td>#{html.escape(x['n'])}</td><td>{html.escape(x['year'])} ch. {html.escape(x['chapter'])} "
        f"sec. {html.escape(x['act_section'])}</td><td>{html.escape(x['action'])} {html.escape(x['as_read'])}</td>"
        f'<td>{html.escape(x["why"])}<br><span class="note">starting text: {context(text, x["as_read"])}</span></td></tr>'
        for x in acts
    ) + "".join(
        f"<tr><td>#{html.escape(x['n'])}</td><td>{html.escape(x['year'])} {html.escape(x['session'])}</td>"
        f'<td>{html.escape(x["needed"])}</td><td>machines read: {html.escape(x["as_read"])}<br><span class="note">'
        f'keep the session\'s dates as the page prints them ("Session Began ...", "convened ...", "sine die ...")</span></td></tr>'
        for x in rows
        if "session" in x
    )
    nl = f'<a href="/page/{nxt[0]}/{nxt[1]}">next page →</a>' if nxt else ""
    doubt, total = doubtful_pairs(node, page, text, acts)
    pairs = ""
    if total >= 3:
        cols = sorted({k for _, _, seen, _ in doubt for k in seen}, key=["GLM-OCR", "text layer", "DeepSeek", "index"].index)
        body = "".join(
            f"<tr onclick=\"find('{html.escape(o)}')\"><td><b>{html.escape(o)}</b></td><td><b>{html.escape(n)}</b></td>"
            + "".join(
                f'<td class="{"diff" if seen.get(c) not in (None, n) else ""}">{html.escape(seen.get(c) or "–")}</td>'
                for c in cols
            )
            + f"<td>{html.escape('; '.join(why))}</td></tr>"
            for o, n, seen, why in doubt
        )
        head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
        pairs = (
            f'<details class="rows" open><summary>Renumbering pairs: <b>{len(doubt)}</b> of {total} need a look; the'
            f" rest agree in every reader and fit the run of both numbers, but readers can agree and still be wrong. Click a"
            f" pair to find it in the text.</summary>"
            f"<table><tr><th>old</th><th>text box</th>{head}<th>why</th></tr>{body}</table></details>"
            if doubt
            else f'<p class="note">Renumbering pairs: all {total} agree in every reader and fit the run of both numbers (readers can agree and still be wrong).</p>'
        )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Volume {node}, p. {page}</title>
<style>{STYLE}</style><header><a href="/">← queue</a><strong>Volume {node}, page {page}</strong>
<a href="https://azmemory.azlibrary.gov/nodes/view/{node}" target="_blank" rel="noopener">Arizona Memory</a>
<button type="button" onclick="document.querySelector('.scan').classList.toggle('zoom')">zoom</button>{ROTATE}{nl}</header>
<div class="split"><div class="scan"><img src="/img/{node}/{page}.png" alt="Volume {node}, page {page}"></div>
<form class="right" method="post"><input type="hidden" name="token" value="{TOKEN}"><div class="rows"><table><tr><th>row</th><th>act</th><th>read as</th><th>why in doubt</th>
</tr>{r}</table></div><label class="note" for="t">Starting text: {html.escape(source)}. Correct it to what the page
prints (strike-outs as ~text~, insertions as they print; text the Governor item-vetoed as ~~text~~, starting from its Sec. N. heading); only the part the rows need is required.</label>
{pairs}<textarea id="t" name="text" spellcheck="false">{html.escape(text)}</textarea>
<fieldset class="note"><legend>What I checked</legend>
<label><input type="radio" name="checked" value="page" required> every number on this page</label>
<label><input type="radio" name="checked" value="listed"> the listed pairs and the rows' numbers</label>
<label><input type="radio" name="checked" value="rows"> only the numbers the rows ask about</label></fieldset>
<div><button type="submit">Save reading</button> <span class="note">Saving the text unchanged records that
you checked it and the page prints it so.</span> <span class="note">Saved to data/review/pages/{node}/p{page:04d}.md
</span></div></form></div>
<script>function find(o){{const t=document.getElementById('t');const i=t.value.indexOf(o+' as');
if(i<0)return;const j=t.value.indexOf(',',i);t.focus();t.setSelectionRange(i,j<0?i+20:j);
t.scrollTop=Math.max(0,(t.value.slice(0,i).split(String.fromCharCode(10)).length-3)*21);}}</script></html>"""


def saved_html() -> str:
    """Every page a human reviewer saved, newest first: a page stays reachable after its rows are settled (to read again)."""
    files = sorted(PAGES.glob("*/p*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        return ""
    items = []
    for f in files:
        meta = dict(re.findall(r"(?m)^(\w+): (.*)$", f.read_text().split("---\n", 2)[1]))
        node, page = meta.get("node_id", "").strip('"'), int(meta.get("page", 0))
        state = "settled" if "settled" in meta else "waiting to be settled"
        items.append(
            f'<tr><td><a href="/page/{node}/{page}">{node} p. {page}</a></td><td>{html.escape(meta.get("saved", ""))}</td>'
            f"<td>{html.escape(meta.get('checked', ''))}</td><td>{state}</td></tr>"
        )
    return (
        "<h2>Pages you've saved</h2><table><tr><th>page</th><th>saved</th><th>checked</th><th>state</th></tr>"
        + "".join(items)
        + "</table>"
    )


def index_html(q: dict) -> str:
    items = sorted(q.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    body = []
    for (node, page), rows in items:
        acts = sorted(
            {f"{r['year']} ch. {r['chapter']}" if "chapter" in r else f"{r['year']} {r['session']}: dates" for r in rows}
        )
        mark = ' <span class="done">saved, waiting to be settled</span>' if saved(node, page).exists() else ""
        body.append(
            f'<tr><td><a href="/page/{node}/{page}">{node} p. {page}</a>{mark}</td><td>{len(rows)}</td>'
            f"<td>{html.escape(', '.join(acts))}</td></tr>"
        )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Review queue</title><style>{STYLE}</style>
<header><strong>Review queue</strong><span class="note">{sum(len(v) for v in q.values())} rows on {len(q)} pages,
the pages covering the most rows first</span></header><main><table><tr><th>page</th><th>rows</th><th>acts</th></tr>
{"".join(body)}</table>{queue2_html()}{opinions_queue_html()}{_audit_link()}{saved_html()}</main></html>"""


def _audit_link() -> str:
    """A line on the front page for the sampled audit's human items, where the packet has them."""
    its = audit_pages.items()
    if not its:
        return ""
    its = [d for d in its if d["item"] not in audit_pages.OPTIONAL]
    left = sum(audit_pages.saved(d["item"]).get("stage") != "verdicts" for d in its)
    return f'<h2>Audit</h2><p><a href="/audit">The audit\'s human items</a>: {left} of {len(its)} left.</p>'


def _tsv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))


def name_items() -> dict[str, list[dict]]:
    """The names queue's roster rows by item (one item a person), in the queue's order."""
    out: dict[str, list[dict]] = {}
    for r in _tsv(NAMES):
        out.setdefault(r["item"], []).append(r)
    return out


def bill_items() -> dict[str, dict]:
    return {r["item"]: r for r in _tsv(BILLS)}


def name_answer(item: str) -> Path:
    return NAME_ANSWERS / f"{item}.md"


def bill_answer(item: str) -> Path:
    return BILL_ANSWERS / f"{item}.md"


def saved_names(item: str, path: Path | None = None) -> dict[tuple[str, str, str], str]:
    """A saved name answer's rows: (session, chamber, as read) -> what the page prints."""
    f = path or name_answer(item)
    out = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("| ") and len(cells) == 6 and cells[0] not in ("session", "---"):
                out[(cells[0], cells[1], cells[2])] = cells[3]
    return out


_LETTERS = re.compile(r"[^a-z]")


def _surnames(*names: str) -> set[str]:
    """The surnames to look for on the page: each name's last word that is not a title or a suffix, lower case."""
    out = set()
    for n in names:
        for part in re.sub(r"\(.*?\)|,.*$", " ", n).split("/"):
            words = [_LETTERS.sub("", w.lower()) for w in part.split()]
            words = [w for w in words if w not in ("", "jr", "sr", "mrs", "mr", "miss")]
            if words:
                out.add(words[-1])
    return out


def hits(node: str, page: int, words: set[str]) -> list[tuple[float, float, float, float]]:
    """Where the page's text layer has one of the words (or a letter or so from it: OCR's "Riehards"), as fractions of
    the page, to mark on the image; none where the page has no text layer."""
    import difflib

    p = pdf_path(node)
    if p is None or not words:
        return []
    import pymupdf

    out = []
    with pymupdf.open(p) as d:
        if not 0 < page <= d.page_count:
            return []
        pg = d[page - 1]
        w, h = pg.rect.width, pg.rect.height
        for x0, y0, x1, y1, word, *_ in pg.get_text("words"):
            k = _LETTERS.sub("", str(word).lower())
            if len(k) >= 3 and any(k == t or (len(t) >= 4 and difflib.SequenceMatcher(None, k, t).ratio() >= 0.8) for t in words):
                out.append((x0 / w, y0 / h, x1 / w, y1 / h))
    return out


def scan_html(node: str, page: int, marks: list[tuple[float, float, float, float]]) -> str:
    """The page image with the marks drawn over it; a note where the PDF is not on disk."""
    if pdf_path(node) is None:
        return (
            f'<p class="note">The PDF of node {node} is not on disk here: is the drive mounted, and AZLEX_DOWNLOADS (or '
            f"--downloads) set to the downloads folder?</p>"
        )
    boxes = "".join(
        f'<div class="hit" style="left:{a * 100:.2f}%;top:{b * 100:.2f}%;width:{(c - a) * 100:.2f}%;'
        f'height:{(e - b) * 100:.2f}%"></div>'
        for a, b, c, e in marks
    )
    return f'<div class="pin"><img src="/img/{node}/{page}.png" alt="node {node}, page {page}" loading="lazy">{boxes}</div>'


QSTYLE = """
.item{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:1rem;margin:0 0 1.2rem;align-items:start}
.item .scan{max-height:78vh}.pin{position:relative}.pin img{width:100%;display:block}.zoom .pin{width:180%}
.zoom .pin img{width:100%}.hit{position:absolute;outline:2px solid #d22;background:rgba(255,220,0,.25)}
.ans{background:#fff;border:1px solid #ddd;padding:.7rem}.ans label{display:block;margin:.35rem 0}
.ans input[type=text]{width:100%;box-sizing:border-box;font:15px ui-monospace,Menlo,monospace;padding:.3rem}
.ref{font-size:13px;color:#444}textarea.small{flex:none;height:5rem;width:100%;box-sizing:border-box}
.op .item{grid-template-columns:minmax(0,1fr) minmax(0,1fr);margin:0}
.op .scan{max-height:calc(100vh - 5rem);position:sticky;top:.5rem}.op .scan .pin{width:var(--z,100%)}
textarea.optext{flex:none;height:calc(100vh - 14rem);min-height:20rem;font-size:15px;resize:vertical}
.zoombar{display:inline-flex;gap:.3rem;align-items:center;margin-left:auto;font-size:13px}
.zoombar button,.rotbar button{padding:.15rem .55rem}
.rotbar{display:inline-flex;gap:.3rem;align-items:center;font-size:13px}.rotwrap{position:relative;overflow:visible}
"""


def name_html(item: str, rows: list[dict], nxt: str | None) -> str:
    first = rows[0]
    answers = saved_names(item)
    lib = first["library_name"] or "(not in the State Library's list)"
    lib_link = (
        f' (<a href="https://apps.azlibrary.gov/officials/Legislators/Person/{html.escape(first["library_id"])}" '
        f'target="_blank" rel="noopener">its page</a>)'
        if first["library_id"]
        else ""
    )
    blocks = []
    for i, r in enumerate(rows):
        node, page = r["node"], int(r["page"])
        marks = hits(node, page, _surnames(r["as_read"], first["library_name"].split(",")[0]))
        prev = answers.get((r["session"], r["chamber"], r["as_read"]))
        same, other = prev is not None and prev == r["as_read"], prev is not None and prev != r["as_read"]
        blocks.append(
            f'<div class="item"><div class="scan">{scan_html(node, page, marks)}</div>'
            f'<div class="ans"><strong>{html.escape(r["session"])}, {html.escape(r["chamber"])}</strong>'
            f'<div class="ref">node {html.escape(node)}, page {page} <a href="https://azmemory.azlibrary.gov/nodes/view/'
            f'{html.escape(node)}" target="_blank" rel="noopener">Arizona Memory</a>'
            f"{'' if marks else '; the name is not marked (not found in the page text): look for it'}</div>"
            f'<label><input type="radio" name="how{i}" value="read" required{" checked" if same else ""}> the page prints'
            f" it as the index reads it: <b>{html.escape(r['as_read'])}</b></label>"
            f'<label><input type="radio" name="how{i}" value="typed"{" checked" if other else ""}> the page prints:'
            f'<input type="text" name="name{i}" value="{html.escape(prev if other and prev else r["as_read"])}" '
            f'spellcheck="false" oninput="this.form.how{i}[1].checked=true"></label>'
            f'<p class="ref">Type it as the page prints it, initials and all ("Mrs", "(Mrs.)", "Jr" too); the State'
            f" Library's spelling is only a reference.</p></div></div>"
        )
    nl = f'<a href="/name/{nxt}">next name →</a>' if nxt else ""
    note = ""
    if (f := name_answer(item)).exists() and (m := re.search(r"(?m)^note: (.*)$", f.read_text(encoding="utf-8"))):
        note = m.group(1).strip()
    many = "s" if len(rows) > 1 else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Name {item}</title>
<style>{STYLE}{QSTYLE}</style><header><a href="/">← queue</a><strong>{item}: {html.escape(first["label"])}</strong>{ROTATE}{nl}</header>
<main><p>The index reads this person from {len(rows)} roster row{many}. The State Library spells the name
<b>{html.escape(lib)}</b>{lib_link}. For each row, say what the page prints. The name is marked on the page where the
page's text layer has it; click a page to zoom.</p>
<form method="post"><input type="hidden" name="token" value="{TOKEN}">{"".join(blocks)}
<label class="note" for="note">A note (optional, one line):</label><input type="text" id="note" name="note" value="{html.escape(note)}" style="width:100%">
<p><button type="submit">Save answer</button> <span class="note">Saved to data/review/names/{item}.md</span></p></form>
<script>document.querySelectorAll('.pin').forEach(p=>p.onclick=()=>p.closest('.scan').classList.toggle('zoom'));
window.addEventListener('load',()=>document.querySelectorAll('.scan').forEach(s=>{{const h=s.querySelector('.hit');
if(h)s.scrollTop=h.offsetTop-s.clientHeight/3;}}));</script></main></html>"""


def bill_html(item: str, r: dict, page: int, nxt: str | None) -> str:
    p = pdf_path(r["node"])
    pages = 0
    if p is not None:
        import pymupdf

        with pymupdf.open(p) as d:
            pages = d.page_count
    nav = " ".join(
        f'<a href="/bill/{item}?p={n}">{label}</a>' for n, label in ((page - 1, "← page"), (page + 1, "page →")) if 0 < n <= pages
    )
    f = bill_answer(item)
    prev = f.read_text(encoding="utf-8").split("---\n", 2)[-1].strip() if f.exists() else ""
    text, source = reading(r["node"], page, own=False)
    if not text and (o := downloads.ocr()) and (t := o / r["node"] / f"p{page:04d}.txt").exists():
        text, source = t.read_text(errors="replace").strip(), "our Tesseract OCR"
    nl = f'<a href="/bill/{nxt}">next file →</a>' if nxt else ""
    of = f" of {pages}" if pages else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>{item}: {html.escape(r["year"])} {html.escape(r["bill"])}</title>
<style>{STYLE}{QSTYLE}</style><header><a href="/">← queue</a><strong>{item}: {html.escape(r["year"])} {html.escape(r["bill"])},
{html.escape(r["file"])}; node {html.escape(r["node"])}, page {page}{of}</strong>{nav}
<a href="https://azmemory.azlibrary.gov/nodes/view/{html.escape(r["node"])}" target="_blank" rel="noopener">Arizona Memory</a>{ROTATE}{nl}</header>
<main><div class="item"><div class="scan">{scan_html(r["node"], page, [])}</div>
<form class="ans" method="post" action="/bill/{item}?p={page}"><input type="hidden" name="token" value="{TOKEN}">
<p><b>The question.</b> {html.escape(r["question"])}</p><p class="ref">The index reads: {html.escape(r["index_reading"])}</p>
<label for="a">Your answer: what the page prints, and the page(s) you read it on (turn pages with the links above).</label>
<textarea class="small" style="height:10rem" id="a" name="answer" required>{html.escape(prev)}</textarea>
<p><button type="submit">Save answer</button> <span class="note">Saved to data/review/bill-files/{item}.md</span></p>
<details><summary class="note">The page's text ({html.escape(source)})</summary>
<pre style="white-space:pre-wrap;font-size:12px">{html.escape(text)}</pre></details></form></div>
<script>document.querySelectorAll('.pin').forEach(p=>p.onclick=()=>p.closest('.scan').classList.toggle('zoom'));</script>
</main></html>"""


def queue2_html() -> str:
    """The second queue on the front page: the names and the bill files, each marked once answered."""
    names, bills = name_items(), bill_items()
    if not names and not bills:
        return ""
    done = ' <span class="done">answered</span>'
    rows = "".join(
        f'<tr><td><a href="/name/{k}">{k}</a>{done if name_answer(k).exists() else ""}</td><td>{html.escape(v[0]["label"])}'
        f"</td><td>{len(v)} roster row{'s' if len(v) > 1 else ''}</td><td>{html.escape(v[0]['library_name'])}</td></tr>"
        for k, v in names.items()
    ) + "".join(
        f'<tr><td><a href="/bill/{k}">{k}</a>{done if bill_answer(k).exists() else ""}</td><td>{html.escape(v["year"])}'
        f" {html.escape(v['bill'])}</td><td>{html.escape(v['file'])}</td><td>{html.escape(v['index_reading'])}</td></tr>"
        for k, v in bills.items()
    )
    left = sum(not name_answer(k).exists() for k in names) + sum(not bill_answer(k).exists() for k in bills)
    return (
        f'<h2>Names and bill files</h2><p class="note">{left} of {len(names) + len(bills)} left. A name asks what each'
        f" of a person's roster rows prints; a bill file asks a question of a file's page.</p><table><tr><th>item</th>"
        f"<th>name or bill</th><th>rows or file</th><th>State Library's spelling, or the index's reading</th></tr>"
        f"{rows}</table>"
    )


def _next(keys: list[str], here: str, done) -> str | None:
    """The next item after ``here`` not answered yet, round to the start."""
    if here not in keys:
        return None
    i = keys.index(here)
    later = [k for k in keys[i + 1 :] + keys[:i] if not done(k).exists()]
    return later[0] if later else None


def save_name(item: str, rows: list[dict], form: dict[str, list[str]]) -> Path:
    """The answer to a name: each row's reading and what the page prints, as a table, with who read it and when."""
    lines = []
    for i, r in enumerate(rows):
        how = form.get(f"how{i}", [""])[0]
        typed = re.sub(r"\s+", " ", form.get(f"name{i}", [""])[0].replace("|", "")).strip()
        prints = typed if how == "typed" and typed else r["as_read"]
        lines.append(f"| {r['session']} | {r['chamber']} | {r['as_read']} | {prints} | {r['node']} | {r['page']} |")
    note = re.sub(r"\s+", " ", form.get("note", [""])[0]).strip()
    f = name_answer(item)
    f.parent.mkdir(parents=True, exist_ok=True)
    first = rows[0]
    f.write_text(
        f"---\nitem: {item}\nperson_key: {first['person_key']}\nlibrary_id: {first['library_id']}\n"
        f'library_name: "{first["library_name"].replace(chr(34), chr(39))}"\n'
        f"saved: {dt.datetime.now().isoformat(timespec='seconds')}\nread_by: a human reviewer\n"
        + (f"note: {note}\n" if note else "")
        + "---\n\nWhat each roster row's page prints, as a human reviewer read it (`names_apply.py` makes the rows that"
        " differ from the index's reading corrections).\n\n| session | chamber | as read | page prints | node | page |\n"
        "|---|---|---|---|---|---|\n" + "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    return f


def save_bill(item: str, page: int, form: dict[str, list[str]]) -> Path:
    r = bill_items()[item]
    answer = form.get("answer", [""])[0].replace("\r\n", "\n").strip()
    f = bill_answer(item)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        f'---\nitem: {item}\nyear: {r["year"]}\nbill: {r["bill"]}\nsession: {r["session"]}\nnode_id: "{r["node"]}"\n'
        f"page: {page}\nsaved: {dt.datetime.now().isoformat(timespec='seconds')}\nread_by: a human reviewer\n---\n\n{answer}\n",
        encoding="utf-8",
    )
    return f


def opinion_items() -> list[dict]:
    """The opinions queue's pages, in its order (statute-citing opinions first, then the lowest confidence)."""
    return _tsv(OPINIONS)


def opinion_answer(node: str, page: int) -> Path:
    return OPINION_ANSWERS / node / f"p{page:04d}.md"


_VISION: dict[tuple[str, int], dict[str, list[Path]]] = {}


def _vision(node: str, page: int) -> tuple[str, str] | None:
    """A vision model's reading of a page (the GPU worker's batches, where the bill files' pages read them): GLM-OCR's,
    else DeepSeek's. The batch folders are listed once."""
    from azlex_tools.bill_files import pages

    if not _VISION:
        _VISION.update(pages.vision_index() or {("", 0): {}})
    found = _VISION.get((node, page))
    if not found:
        return None
    texts = pages.vision_texts(found)
    for key, label in (("glm", "GLM-OCR (a vision model)"), ("deepseek", "DeepSeek-OCR-2 (a vision model)")):
        if (t := texts.get(key)) and t.strip():
            return _plain(re.sub(r"<\|ref\|>.*?<\|/det\|>", "", t, flags=re.S)), label
    return None


def opinion_reading(node: str, page: int, own: bool = True) -> tuple[str, str]:
    """The text to start from: a human reviewer's saved reading first (``own``), then Claude's reading of the scan
    (``OPINION_CLAUDE``, a starting text only: it never enters the index), then the GPU worker's vision models', then
    Tesseract's."""
    f = opinion_answer(node, page)
    if own and f.exists():
        return f.read_text(encoding="utf-8").split("---\n", 2)[-1].strip(), "your saved reading"
    if (c := OPINION_CLAUDE / node / f"p{page:04d}.md").exists() and (t := c.read_text(encoding="utf-8").strip()):
        return t, "Claude (a vision model; check every line)"
    if got := _vision(node, page):
        return got
    if (o := downloads.ocr()) and (t := o / node / f"p{page:04d}.txt").exists():
        return t.read_text(errors="replace").strip(), "our Tesseract OCR"
    return "", "no reading"


def _opinion_at(items: list[dict], node: str, page: int) -> int | None:
    return next((i for i, r in enumerate(items) if r["node"] == node and int(r["page"]) == page), None)


def _opinion_link(r: dict) -> str:
    return f"/opinion/{r['node']}/{r['page']}"


def _opinion_next_open(items: list[dict], i: int) -> dict | None:
    """The next page after ``i`` not saved yet, round to the start."""
    for r in items[i + 1 :] + items[:i]:
        if not opinion_answer(r["node"], int(r["page"])).exists():
            return r
    return None


def opinion_html(items: list[dict], i: int) -> str:
    """One queued opinion page: the scan, and the text box with the best reading; previous, next and skip (the next
    page not saved) in the header, with the keys p, n and s."""
    r = items[i]
    node, page = r["node"], int(r["page"])
    text, source = opinion_reading(node, page)
    nav = []
    if i > 0:
        nav.append(f'<a href="{_opinion_link(items[i - 1])}" accesskey="p">← previous</a>')
    if i + 1 < len(items):
        nav.append(f'<a href="{_opinion_link(items[i + 1])}" accesskey="n">next →</a>')
    if (skip := _opinion_next_open(items, i)) is not None:
        nav.append(f'<a href="{_opinion_link(skip)}" accesskey="s">skip to the next unread</a>')
    left = sum(not opinion_answer(x["node"], int(x["page"])).exists() for x in items)
    done = ' <span class="done">saved</span>' if opinion_answer(node, page).exists() else ""
    of = f" of {r['pages']}" if r.get("pages") else ""
    cites = html.escape(r["cites"]) if r.get("cites") else "none found in the machine's reading"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Opinion {html.escape(r["number"])} p. {page}</title>
<style>{STYLE}{QSTYLE}</style><header><a href="/">← queue</a><strong>Opinion {html.escape(r["number"])}
({html.escape(r["year"])}), page {page}{of}</strong>{done}{" ".join(nav)}
<a href="https://azmemory.azlibrary.gov/nodes/view/{html.escape(node)}" target="_blank" rel="noopener">Arizona Memory</a>
<span class="note">{i + 1} of {len(items)}; {left} left</span>
<span class="zoombar">zoom <button type="button" data-z="-1" title="zoom out (-)">−</button><span id="zl">100%</span>
<button type="button" data-z="1" title="zoom in (+)">+</button><button type="button" data-z="0" title="fit the width (0)">fit</button></span>{ROTATE}</header>
<main class="op"><div class="item"><div class="scan">{scan_html(node, page, [])}</div>
<form class="ans" method="post" action="{_opinion_link(r)}" style="display:flex;flex-direction:column;gap:.5rem">
<input type="hidden" name="token" value="{TOKEN}">
<p class="ref">Node {html.escape(node)}; Tesseract's mean word confidence on this page {html.escape(r["confidence"])}.
Cites: {cites}.</p>
<label class="note" for="t">Starting text: {html.escape(source)}. Correct it to what the page prints, every word;
section numbers ("§ 43-5101") exactly as printed.</label>
<textarea id="t" class="optext" name="text" spellcheck="false">{html.escape(text)}</textarea>
<div><button type="submit">Save reading</button> <span class="note">Saving the text unchanged records that you checked
it and the page prints it so. Saved to data/review/opinions/{html.escape(node)}/p{page:04d}.md</span></div></form></div>
<script>
(function(){{var z=1;try{{z=parseFloat(localStorage.getItem('opzoom'))||1}}catch(e){{}}
var s=document.querySelector('.op .scan'),l=document.getElementById('zl');
function set(v){{z=Math.min(4,Math.max(1,Math.round(v*4)/4));s.style.setProperty('--z',z*100+'%');l.textContent=Math.round(z*100)+'%';
try{{localStorage.setItem('opzoom',z)}}catch(e){{}}}}
document.querySelectorAll('.zoombar button').forEach(b=>b.onclick=()=>{{var d=+b.dataset.z;set(d?z+d*0.25:1)}});
document.addEventListener('keydown',e=>{{if(e.target.tagName==='TEXTAREA')return;
if(e.key==='+'||e.key==='=')set(z+.25);else if(e.key==='-')set(z-.25);else if(e.key==='0')set(1)}});
s.addEventListener('wheel',e=>{{if(!e.ctrlKey&&!e.metaKey)return;e.preventDefault();set(z+(e.deltaY<0?.25:-.25))}},{{passive:false}});
set(z);}})();
</script>
</main></html>"""


def save_opinion(r: dict, form: dict[str, list[str]]) -> Path:
    """A human reviewer's reading of an opinion page, with who read it and when; ``ag_opinions.amp_pages`` puts it in
    place of the page's OCR."""
    node, page = r["node"], int(r["page"])
    text = form.get("text", [""])[0].replace("\r\n", "\n").strip()
    start, source = opinion_reading(node, page, own=False)
    f = opinion_answer(node, page)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        f'---\nnode_id: "{node}"\npage: {page}\nnumber: "{r["number"].replace(chr(34), chr(39))}"\nyear: {r["year"]}\n'
        f"ocr_confidence: {r['confidence']}\nsaved: {dt.datetime.now().isoformat(timespec='seconds')}\n"
        f"read_by: a human reviewer\nstarting_text: {source}\nedited: {'true' if text != start.strip() else 'false'}\n"
        f"---\n\n{text}\n",
        encoding="utf-8",
    )
    return f


def opinions_queue_html() -> str:
    """The third queue on the front page: the count left, a link to the next page to read, and the next few."""
    items = opinion_items()
    if not items:
        return ""
    open_ = [r for r in items if not opinion_answer(r["node"], int(r["page"])).exists()]
    rows = "".join(
        f'<tr><td><a href="{_opinion_link(r)}">{html.escape(r["number"])} p. {html.escape(r["page"])}</a></td>'
        f"<td>{html.escape(r['year'])}</td><td>{html.escape(r['confidence'])}</td><td>{html.escape(r['cites'])}</td></tr>"
        for r in open_[:15]
    )
    start = f' <a href="{_opinion_link(open_[0])}">Start with the next unread page →</a>' if open_ else ""
    return (
        f'<h2>Attorney General opinion pages</h2><p class="note">{len(open_)} of {len(items)} left: pages Tesseract read'
        f" under 70, the opinions citing a statute first, then the lowest confidence. A saved page replaces its OCR in"
        f" the index.{start}</p><table><tr><th>opinion, page</th><th>year</th><th>confidence</th><th>cites</th></tr>"
        f"{rows}</table>"
    )


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, kind: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _page(self) -> tuple[str, int] | None:
        m = re.fullmatch(r"/page/(\d+)/(\d+)", self.path)
        return (m.group(1), int(m.group(2))) if m else None

    def _local(self) -> bool:
        """The request is this server's own: its Host one of our names (no DNS rebinding), its Origin, if sent, too."""
        port = getattr(self.server, "server_port", None)  # HTTPServer's own port
        ours = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in ours and (origin is None or origin in {f"http://{h}" for h in ours})

    def do_GET(self) -> None:  # noqa: N802 - http.server's name
        if not self._local():
            return self._send(403, b"forbidden")
        q = all_rows()
        if self.path == "/":
            return self._send(200, index_html(q).encode())
        if m := re.fullmatch(r"/img/(\d+)/(\d+)\.png", self.path):
            png = image(m.group(1), int(m.group(2)))
            return self._send(200, png, "image/png") if png else self._send(404, b"no such page")
        if p := self._page():
            order = sorted(q, key=lambda k: (-len(q[k]), k))
            later = [k for k in order[order.index(p) + 1 :] if not saved(*k).exists()] if p in order else []
            return self._send(200, page_html(*p, q.get(p, []), later[0] if later else None).encode())
        if (m := re.fullmatch(r"/name/(N\d+)", self.path)) and (rows := name_items().get(m.group(1))):
            nxt = _next(list(name_items()), m.group(1), name_answer)
            return self._send(200, name_html(m.group(1), rows, nxt).encode())
        if m := re.fullmatch(r"/opinion/(\d+)/(\d+)", self.path):
            items = opinion_items()
            if (i := _opinion_at(items, m.group(1), int(m.group(2)))) is not None:
                return self._send(200, opinion_html(items, i).encode())
        if self.path == "/audit/practice":
            return self._send(200, audit_pages.practice_front_html(TOKEN, STYLE).encode())
        if (m := re.fullmatch(r"/audit/practice/(P\d{2})", self.path)) and (d := audit_pages.item(m.group(1), True)):
            nxt = audit_pages.next_open(d["item"], True)
            return self._send(200, audit_pages.page_html(d, TOKEN, nxt, STYLE, practice=True).encode())
        if (m := re.fullmatch(r"/audit/practice/(P\d{2})/unit/(\d+)", self.path)) and (d := audit_pages.item(m.group(1), True)):
            if (u := audit_pages.unit_html(d, int(m.group(2)))) is not None:
                return self._send(200, u.encode())
        if self.path == "/audit":
            return self._send(200, audit_pages.front_html(STYLE).encode())
        if self.path == "/audit/disagreements":
            return self._send(200, audit_pages.disagreements_front_html(STYLE).encode())
        if (m := re.fullmatch(r"/audit/disagreements/([0-9a-f]+)(/open)?", self.path)) and (
            d := audit_pages.disagreement(m.group(1))
        ):
            # an entry on a human item not yet judged: held back (a required item), or opened only once confirmed
            if (state := audit_pages.blind(d)) == "held":
                return self._send(403, audit_pages.held_html(d).encode())
            if state == "optional" and not m.group(2):
                return self._send(200, audit_pages.confirm_html(d, STYLE).encode())
            nxt = audit_pages.next_unpicked(d["id"])
            return self._send(200, audit_pages.disagreement_html(d, TOKEN, nxt, STYLE).encode())
        if (m := re.fullmatch(r"/audit/disagreements/([0-9a-f]+)/unit/(\d+)", self.path)) and (
            d := audit_pages.disagreement(m.group(1))
        ):
            if audit_pages.blind(d) == "held":
                return self._send(403, audit_pages.held_html(d).encode())
            if (u := audit_pages.disagreement_unit_html(d, int(m.group(2)))) is not None:
                return self._send(200, u.encode())
        if (m := re.fullmatch(r"/audit/([AB]\d{3})", self.path)) and (d := audit_pages.item(m.group(1))):
            return self._send(200, audit_pages.page_html(d, TOKEN, audit_pages.next_open(d["item"]), STYLE).encode())
        if (m := re.fullmatch(r"/audit/([AB]\d{3})/unit/(\d+)", self.path)) and (d := audit_pages.item(m.group(1))):
            if (u := audit_pages.unit_html(d, int(m.group(2)))) is not None:
                return self._send(200, u.encode())
        if (m := re.fullmatch(r"/bill/(B\d+)(?:\?p=(\d+))?", self.path)) and (r := bill_items().get(m.group(1))):
            nxt = _next(list(bill_items()), m.group(1), bill_answer)
            return self._send(200, bill_html(m.group(1), r, int(m.group(2) or r["page"]), nxt).encode())
        self._send(404, b"not found")

    def do_POST(self) -> None:  # noqa: N802 - http.server's name
        """The audit's practice forms here (saved apart, never counted); every other form in ``_post_forms``."""
        practice = re.fullmatch(r"/audit/practice/(?:(P\d{2})/(reading|verdict)|clear)", self.path)
        if not practice:
            return self._post_forms()
        if not self._local():
            return self._send(403, b"forbidden")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 2_000_000:
            return self._send(400, b"bad length")
        form = urllib.parse.parse_qs(self.rfile.read(n).decode())
        if not secrets.compare_digest(form.get("token", [""])[0], TOKEN):
            return self._send(403, b"not saved: this page was opened before the review server restarted; reload it")
        if practice.group(1) is None:
            audit_pages.clear_practice()
            to = "/audit/practice"
        elif (d := audit_pages.item(practice.group(1), True)) is None:
            return self._send(404, b"not a practice item")
        elif practice.group(2) == "reading":
            if audit_pages.saved(d["item"], True).get("reading"):
                return self._send(409, b"a reading is already saved for this item; clear the practice answers to start over")
            audit_pages.save_reading(d, form, practice=True)
            to = f"/audit/practice/{d['item']}"
        else:
            try:
                audit_pages.save_verdicts(d, form, practice=True)
            except audit_pages.AlreadySaved:
                return self._send(409, b"verdicts are already saved; clear the practice answers to start over")
            except ValueError:
                return self._send(409, b"save your own reading of the item first")
            to = f"/audit/practice/{d['item']}"  # the model answer, on the item's own page
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()
        return None

    def _post_forms(self) -> None:
        if not self._local():
            return self._send(403, b"forbidden")
        p = self._page()
        name = re.fullmatch(r"/name/(N\d+)", self.path)
        bill = re.fullmatch(r"/bill/(B\d+)\?p=(\d+)", self.path)
        opinion = re.fullmatch(r"/opinion/(\d+)/(\d+)", self.path)
        audit = re.fullmatch(r"/audit/([AB]\d{3})/(reading|verdict)", self.path)
        pick = re.fullmatch(r"/audit/disagreements/([0-9a-f]+)", self.path)
        if not (p or name or bill or opinion or audit or pick):
            return self._send(404, b"not found")
        n = int(self.headers.get("Content-Length") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(n).decode())
        if not secrets.compare_digest(form.get("token", [""])[0], TOKEN):
            # a page from before the server restarted (a new token): the reading typed into it is shown back, to copy
            # into the reloaded page, not lost
            typed = html.escape(
                form.get("text", form.get("answer", [""]))[0]
                + "\n".join(v[0] for k, v in form.items() if k.startswith("name") or k == "note")
            )
            return self._send(
                403,
                f"<!doctype html><meta charset='utf-8'><p>Not saved: this page was opened before the review server "
                f"restarted. <a href='{html.escape(self.path)}'>Reload the page</a>, then paste what you typed:</p>"
                f"<textarea rows='30' cols='100'>{typed}</textarea>".encode(),
            )
        if pick:
            if (d := audit_pages.disagreement(pick.group(1))) is None:
                return self._send(404, b"not among the disagreements")
            if audit_pages.blind(d) == "held":
                return self._send(409, audit_pages.held_html(d).encode())
            try:
                audit_pages.save_pick(d, form)
            except audit_pages.AlreadySaved:
                return self._send(409, b"a pick is already saved for this entry; it is not replaced")
            except ValueError:
                return self._send(400, b"not saved: pick one of the answers")
            nxt = audit_pages.next_unpicked(d["id"])
            self.send_response(303)
            self.send_header("Location", f"/audit/disagreements/{nxt}" if nxt else "/audit/disagreements")
            self.end_headers()
            return None
        if audit:
            if (d := audit_pages.item(audit.group(1))) is None:
                return self._send(404, b"not in the audit")
            if audit.group(2) == "reading":
                if audit_pages.saved(d["item"]).get("reading"):
                    return self._send(409, b"a reading is already saved for this item; it is not replaced")
                audit_pages.save_reading(d, form)
                to = f"/audit/{d['item']}"
            else:
                try:
                    audit_pages.save_verdicts(d, form)
                except audit_pages.AlreadySaved:
                    return self._send(409, b"verdicts are already saved for this item; they are not replaced")
                except ValueError:
                    return self._send(409, b"save your own reading of the item first")
                nxt = audit_pages.next_open(d["item"])
                to = f"/audit/{nxt}" if nxt else "/audit"
            self.send_response(303)
            self.send_header("Location", to)
            self.end_headers()
            return None
        if opinion:
            items = opinion_items()
            if (i := _opinion_at(items, opinion.group(1), int(opinion.group(2)))) is None:
                return self._send(404, b"not in the queue")
            save_opinion(items[i], form)
            nxt = _opinion_next_open(items, i)
            self.send_response(303)
            self.send_header("Location", _opinion_link(nxt) if nxt else "/")
            self.end_headers()
            return None
        if name or bill:
            return self._answer(name, bill, form)
        assert p is not None
        if p not in all_rows() and not saved(*p).exists():  # a page neither queued nor read before
            return self._send(404, b"not in the queue")
        text = form.get("text", [""])[0].replace("\r\n", "\n")
        checked = {"page": "page", "listed": "listed"}.get(form.get("checked", [""])[0], "rows")
        rows = [r["n"] for r in all_rows().get(p, [])]
        f = saved(*p)
        if f.exists() and (prev := re.search(r"(?m)^rows: \[(.*)\]$", f.read_text())):
            # a page read again keeps the rows it was saved for (settled ones have left the queue)
            rows = list(dict.fromkeys([x.strip() for x in prev.group(1).split(",") if x.strip()] + rows))
        start, source = reading(*p, own=False)  # edited means: changed from the machine's text
        edited = text.strip() != start.strip()
        f = saved(*p)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(
            f'---\nnode_id: "{p[0]}"\npage: {p[1]}\nrows: [{", ".join(rows)}]\n'
            f"saved: {dt.datetime.now().isoformat(timespec='seconds')}\nread_by: a human reviewer\nstarting_text: {source}\n"
            f"edited: {'true' if edited else 'false'}\nchecked: {checked}\n---\n\n{text.strip()}\n"
        )
        q = all_rows()
        order = sorted(q, key=lambda k: (-len(q[k]), k))
        later = [k for k in order if k != p and not saved(*k).exists()]
        self.send_response(303)
        self.send_header("Location", f"/page/{later[0][0]}/{later[0][1]}" if later else "/")
        self.end_headers()

    def _answer(self, name: re.Match | None, bill: re.Match | None, form: dict[str, list[str]]) -> None:
        """Save a name's or a bill file's answer, then on to the next item not answered (the front page at the end)."""
        if name:
            item, names = name.group(1), name_items()
            if item not in names:
                return self._send(404, b"not in the queue")
            save_name(item, names[item], form)
            nxt = _next(list(names), item, name_answer)
            to = f"/name/{nxt}" if nxt else "/"
        else:
            assert bill is not None
            item, bills = bill.group(1), bill_items()
            if item not in bills:
                return self._send(404, b"not in the queue")
            save_bill(item, int(bill.group(2)), form)
            nxt = _next(list(bills), item, bill_answer)
            to = f"/bill/{nxt}" if nxt else "/"
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:  # quiet
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--downloads", type=Path, help="the downloads folder (AZLEX_DOWNLOADS): its files/<node>.pdf")
    ap.add_argument("--pdf-dir", type=Path, action="append", default=[], help="another folder of <node>.pdf files")
    args = ap.parse_args(argv)
    DOWNLOADS[:] = [*([args.downloads / "files"] if args.downloads else []), *args.pdf_dir]
    print(f"http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
