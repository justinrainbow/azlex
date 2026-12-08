"""Bills' texts by version, from azleg.gov's ``legtext/<NN>leg/<session>/bills/`` files as the Wayback Machine holds them
(``scripts/spiders/legtext_wayback.py``).

A file is one version of one bill: ``HB2001P.htm`` (or ``.pdf``) is House Bill 2001 as introduced, and the letter after
the number is the version: P introduced, H House engrossed, S Senate engrossed, C conference engrossed, the only four
the folders hold. The 1997-2006 folders' other letters are not versions: ``hb2001o.htm`` is the bill's status overview
and ``hb2001a.htm`` the list of its amendments' links; ``parse_file`` returns None for them. The 1997-2002 files print a head ("HB2070 - 431R - S Ver - Title: corrections;
release of INS detainees"); the PDFs (2003 on) a label ("House Engrossed", "Senate Engrossed House Bill") and a
reference title. A file named with a committee or a floor action after a dot (``hb2353.sges.1.htm``, ``hb2285.sthird.1
.htm``) is not a version: ``parse_file`` returns None for it.

    uv run python -m azlex_tools.bill_status.bill_texts data/research/legtext --no-text > data/research/legtext/versions.jsonl
    uv run python -m azlex_tools.bill_status.bill_texts data/research/legtext --write data/research/legtext/versions.jsonl
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

# every measure's prefix in azleg.gov's file names, simple resolutions (hr, sr) too: one pattern for the bill status
# readers, which had three copies without them
MEASURE = r"(?:hb|sb|hcr|scr|hjr|sjr|hm|sm|hcm|scm|hr|sr)"


LEGTEXT_LOG = Path("data/research/legtext/legtext.jsonl")


def wayback_urls(keep: Callable[[str], object], log: Path = LEGTEXT_LOG, live: bool = False) -> dict[str, str]:
    """file -> the Wayback page of its capture, from the bill-text crawl's log, for the lines ``keep(line)`` takes (a
    cheap test on the raw line before it is parsed): the one reader of that log the bill status modules share."""
    out: dict[str, str] = {}
    if log.is_file():
        for line in log.read_text().splitlines():
            if keep(line):
                r = json.loads(line)
                if r.get("wayback_url"):
                    out[r["file"]] = r["wayback_url"].replace("id_/", "/", 1)
                elif live and r.get("url"):  # fetched from azleg.gov itself: its own address
                    out[r["file"]] = r["url"]
    return out


def session_main(
    argv: list[str] | None,
    doc: str | None,
    *,
    read_session: Callable[..., list[dict]],
    render: Callable[..., str],
    out_name: str,
    describe: Callable[[list[dict]], str],
    max_legislature: int | None = None,
    also: frozenset[tuple[int, str, str]] = frozenset(),
    urls: Callable[[], dict[str, str]] | None = None,
    held: Callable[[Path], str | None] | None = None,
    write_help: str | None = None,
    pass_session_dir: bool = False,
) -> int:
    """The command line every bill status reader shares: read each session folder of the bill-text crawl
    (``read_session(folder, urls)``), print what it found (``describe(rows)``), and with ``--write`` render it as
    ``out_name`` in the session's folder under ``--root`` (sessions past ``max_legislature`` only where ``also`` names them); ``held(out)``, where it gives a reason, keeps a file another
    source wrote (said, and left). With ``pass_session_dir`` the session's folder under ``--root`` (None where there is
    none) is passed too: ``read_session(folder, urls, session_dir)``."""
    import argparse

    ap = argparse.ArgumentParser(description=(doc or "").split("\n\n")[0])
    ap.add_argument("files", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--write", action="store_true", help=write_help)
    args = ap.parse_args(argv)
    folders = {d.name: d for d in args.root.glob("*/*") if d.is_dir()}
    found = urls() if urls else {}
    for folder in sorted(args.files.iterdir()):
        s = session_of(folder.name)
        if not s or (max_legislature is not None and s[0] > max_legislature and s not in also):
            continue
        slug = session_slug(*s)
        d = folders.get(slug)
        rows = read_session(folder, found, d) if pass_session_dir else read_session(folder, found)
        if not rows:
            continue
        print(f"{folder.name} {slug}: {describe(rows)}" + ("" if d else " (no session folder)"))
        if args.write and d is not None:
            out = d / out_name
            if held and (why := held(out)):
                print(f"  {out} {why}: left as it is")
                continue
            out.write_text(render(slug, int(d.parent.name), rows, folder.name), encoding="utf-8")
    return 0


def mdy(mm: str | int, dd: str | int, yy: str | int) -> str | None:
    """azleg.gov's two-digit dates ("03/11/97", "_04-09-05_") as ISO: 50-99 the 1900s, 00-49 the 2000s (the bill status
    pages run 1997 on); None for a month or day that is not one."""
    y = int(yy)
    try:
        return dt.date(1900 + y if y >= 50 else 2000 + y, int(mm), int(dd)).isoformat()
    except ValueError:
        return None


VERSIONS = {"p": "introduced", "h": "House engrossed", "s": "Senate engrossed", "c": "conference engrossed"}
# a version's file: the letter after the number one of VERSIONS' (not O, a status overview, or A, an amendment link list)
_NAME = re.compile(r"^(hb|sb|hcr|scr|hjr|sjr|hm|sm|hr|sr|hcm|scm)(\d{4})([phsc])\.(?:html?|pdf)$", re.I)
_SESSION = re.compile(r"^(\d+)leg_(\d+)([RS])$", re.I)
# "REFERENCE TITLE: corrections; release of INS detainees" / "HB2070 - 431R - S Ver - Title: ..."
_TITLE = re.compile(r"(?:REFERENCE\s+TITLE|Reference\s+Title|\bVer\s+-\s+Title)\s*:\s*(.+?)(?:\n|\s{2,}|$)")
# the enacting clause's head: "AN ACT AMENDING SECTIONS 36-1163 AND 36-1164, ARIZONA REVISED STATUTES; RELATING TO ..."
# the reference title in a Word-exported file: what follows "REFERENCE TITLE:" to the end of its paragraph or cell,
# however many spans and source lines it runs over
_RTITLE = re.compile(r"(?is)REFERENCE\s+TITLE\s*:((?:(?!</p>|</td>).){0,400}?class=[\"']?RTITLE\b.*?)(?:</p>|</td>|<br\b|</h\d>)")
# to the enacting clause however long the head runs (43leg_1R hb2255c.htm names 109 sections in 3,000-odd characters);
# where no "AN ACT" has one, a head ending the text within 3,000 characters, under an "AN ACT" on its own line (a
# measure referred to the voters, 45leg_2R hcr2012p.htm): a resolution's words "an act that provides for a net increase"
# (43leg_1R scr1014p.htm) or "signed into law H.R. 1151, an act supporting" (56leg_1R scr1021p.htm) begin no head
_ACT_HEAD = re.compile(r"\bAN\s+ACT\b(.{0,60000}?)(?:\bBe\s+it\s+enacted\b|\(TEXT\s+OF\s+BILL\s+BEGINS)", re.I | re.S)
_ACT_HEAD_END = re.compile(r"^AN\s+ACT[ \t]*\n(.{0,3000}?)\Z", re.I | re.S | re.M)
# a dash between a section's title and number other than the hyphen: the non-breaking hyphen the 2006-2021 Word files
# print (U+2011, "33&#8209;1247"), an en dash (a Windows-1252 file's \x96, "15\x961864"; a PDF's "9\u2013499.07"), the
# hyphen, figure dash and minus signs
_DASH = re.compile(r"(\d)[\u2010\u2011\u2012\u2013\u2212](\d)")
# a section's number split at a line's wrap ("6-" / "942", 44leg_1R hb2375p.htm) or spaced ("25 - 327", 44leg_2R
# sb1529p.htm): a title of one or two digits (not the end of another section's number, as in a range "6-941 - 6-942")
_SPACED = re.compile(r"(?<![\d.-])(\d{1,2}(?:\.\d)?)(?:\s*-\s+|\s+-\s*)(\d{2,5}\b)")
_SECTION = re.compile(r"\b(\d{1,2}(?:\.\d)?-\d{2,5}(?:\.\d{1,2})?)\b")
# the 1997-2000 files' line for the label: "HB2001 - 431R - H Ver", the House (H), Senate (S) or conference (C) engrossed
# version or the introduced one (I, which prints no label)
_VER = re.compile(r"^[A-Z]+\d{4} - \d+[RS] - ([IHSC]) Ver$")
VER_LABELS = {"H": "House Engrossed", "S": "Senate Engrossed", "C": "Conference Engrossed"}
# where the head begins: a label is printed above it ("chapter 10" below it is a heading of the bill's text, 43leg_1R
# hb2043p.htm)
_HEAD_LINE = re.compile(r"^(?:AN\s+ACT\b|A\s+(?:CONCURRENT|JOINT)\b|Be\s+it\s+enacted\b)", re.I)
_LABEL = re.compile(
    r"^(?:(?:House|Senate|Conference)\s+Engrossed(?:\s+(?:House|Senate)\s+(?:Bill|Concurrent\s+Resolution|Joint\s+Resolution))?"
    r"|Chapter\s+\d+|Final\s+Version|Senate\s+Engrossed|House\s+Engrossed)$",
    re.I,
)


def read_html(path: Path) -> str:
    """A Word-exported file's text: UTF-8 where it is, else Windows-1252, the files' own ("Din\xe9 College",
    53leg_2R SB1238P.htm; read as UTF-8 the "\xe9" was lost)."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def html_text(raw: str) -> str:
    """The words of a Word-exported HTML file, one line a paragraph; added wording as ``++…++`` and struck as
    ``~~…~~`` (the ``<u>`` and ``<strike>``/``<s>`` the files mark them with)."""
    t = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", raw)
    t = re.sub(r"(?is)<(strike|s|del)\b[^>]*>(.*?)</\1>", lambda m: f"~~{m[2]}~~", t)
    t = re.sub(r"(?is)<(u|ins)\b[^>]*>(.*?)</\1>", lambda m: f"++{m[2]}++", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>|</tr>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")]
    text = "\n".join(l for l in lines if l)
    # the markers around nothing but spaces, and the key the head prints ("NEW LANGUAGE APPEARS LIKE THIS")
    text = re.sub(r"(\+\+|~~)\s*\1", "", text)
    return text


def pdf_text(path: Path) -> str:
    import pymupdf

    with pymupdf.open(path) as doc:
        pages = [cast(str, p.get_text()) for p in doc]
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in "\n".join(pages).split("\n")]
    # page numbers ("- 2 -", "- i -") and line numbers down the margin (a line of 1-2 digits alone)
    return "\n".join(l for l in lines if l and not re.fullmatch(r"-\s*[\divxl]{1,4}\s*-|\d{1,2}", l))


def _parse_safe(path: Path) -> dict | None:
    """``parse_file`` in a worker: a PDF pymupdf cannot open is reported and skipped."""
    try:
        return parse_file(path)
    except (OSError, RuntimeError, ValueError) as e:
        print(f"{path}: {e}", file=sys.stderr)
        return None


def _pdf_title_wrapped(text: str, t: re.Match[str], title: str) -> str:
    """A PDF's reference title with the line it wraps onto, which is the last before the "State of Arizona" heading
    ("undocumented persons; postsecondary assistance;" / "prohibition", 47leg_2R hb2068p.pdf; "50" / "th anniversary;
    ordination; Msgr. Carrillo", a superscript, 47leg_2R hcr2052p.pdf)."""
    if not t[0].endswith("\n"):
        return title
    nxt, _, rest = text[t.end() :].partition("\n")
    if rest.partition("\n")[0].strip() != "State of Arizona" or not re.search(r"[a-z]", nxt) or "Arizona" in nxt:
        return title
    nxt = nxt.strip().rstrip(".")
    return title + nxt if re.match(r"(?:st|nd|rd|th)\b", nxt) and title[-1:].isdigit() else f"{title} {nxt}"


_BOX_LINE = re.compile(r"^\xa6\s*(.*?)\s*\xa6$")


def _box_title_wrapped(text: str, t: re.Match[str], title: str) -> str:
    """The 2001-2006 <pre> box's reference title with the box lines it wraps onto, to the box's rule or an empty box
    line ("fiscal years 2001-2002 and 2002-2003 appropriations;" / "adjustments", 45leg_2S hb2001p.htm)."""
    rest = text[t.end() :] if t[0].endswith("\n") else text[t.end() :].partition("\n")[2]
    for line in rest.split("\n")[:4]:
        m = _BOX_LINE.match(line.strip())
        if not m or not m[1] or m[1] == "State of Arizona" or re.search(r"(?i)\bAN\s+ACT\b", m[1]):
            break
        title = f"{title} {m[1].strip(' .')}"
    return title


def _pdf_engrossed_title(top: list[str], label: str) -> str | None:
    """An engrossed PDF's short title, printed with no "REFERENCE TITLE:" on the line under its label and over the
    "State of Arizona" heading ("House Engrossed" / "appropriation; Colorado River litigation fund", 57leg_2R
    HB2116H.pdf); a strike-everything's "(now: ...)" lines after it are not the reference title. None where no such
    line is printed (the 2003-2019 PDFs print none) or the line is no title: lowercase words, at most 200
    characters, no "AN ACT", "State of Arizona", "Be it enacted" or box rule."""
    if not re.match(r"(?i)(?:House|Senate|Conference)\s+Engrossed\b", label):
        return None
    rest = top[top.index(label) + 1 :]
    if "State of Arizona" not in rest[1:4]:
        return None
    line = re.sub(r"\s+", " ", rest[0]).strip(" .")
    if (
        len(line) > 200
        or not re.search(r"[a-z]", line)
        or line.startswith("(now:")
        or re.search(r"(?i)\bAN\s+ACT\b|State\s+of\s+Arizona|Be\s+it\s+enacted|\xa6", line)
    ):
        return None
    return line


def _html_engrossed_title(raw: str, label: str) -> str | None:
    """The same line in a Word-exported engrossed file (2022 on: "Senate Engrossed" / "government mask mandate;
    prohibition" / "State of Arizona", 55leg_2R SB1298S.htm), read by paragraph: the source wraps a title, and the
    heading under it, across lines."""
    paras = []
    for para in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", raw)[:12]:
        words = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", para)).replace("\xa0", " ")).strip()
        if words:
            paras.append(words)
    if label not in paras:
        return None
    return _pdf_engrossed_title(paras, label)


def parse_file(path: Path) -> dict | None:
    m = _NAME.match(path.name)
    if not m:
        return None
    prefix, number, suffix = m[1].upper(), m[2], m[3].lower()
    raw = None if path.suffix.lower() == ".pdf" else read_html(path)
    text = pdf_text(path) if raw is None else html_text(raw)
    top = []
    for line in text.split("\n")[:12]:
        if _HEAD_LINE.match(line):
            break
        top.append(line)
    label = next((l for l in top if _LABEL.match(l)), None)
    if label is None and (v := next((m for l in top if (m := _VER.match(l))), None)):
        label = VER_LABELS.get(v[1])
    # (the 2001-2006 <pre> box's rule after it, "immunity \xa6": no title's)
    title = (t := _TITLE.search(text)) and re.sub(r"\s+", " ", t[1].replace("\xa6", " ")).strip(" .")
    if raw is not None and t and title and "\xa6" in t[0]:
        title = _box_title_wrapped(text, t, title)
    # a Word-exported file's reference title wrapped across the source's lines ("ambulance services;\n rural areas",
    # 55leg_2R SB1014P.htm) or split over spans ("Arizona" + " state university; budget units"): its paragraph whole
    if raw is not None and (rt := _RTITLE.search(raw)):
        whole = html.unescape(re.sub(r"<[^>]+>", "", rt[1])).replace("\xa0", " ").replace("\ufffd", " ")
        whole = re.sub(r"\s+;", ";", re.sub(r"\s+", " ", whole)).strip(" .")
        # only the Word layout's span (2007 on), never the 1997-2000 <RTITLE> tag or the 2001-2006 <pre> box, whose
        # paragraphs run on into the bill (43leg_1R sb1320p); a reading too long to be a title is not one
        if whole and len(whole) <= 200 and not re.search(r"(?i)\bAN\s+ACT\b|&brvbar;|\xa6", whole):
            title = whole
    # no title where the box prints the act's opening or the version's name in its place (43leg_2R hcr2372p
    # "AN ACT"; 44leg_1R sb1098c "Conference Engrossed")
    if title and re.fullmatch(r"(?i)an\s+act|(?:house|senate|conference)\s+engrossed(?:\s+version)?", title):
        title = None
    if raw is None and t and title:
        title = _pdf_title_wrapped(text, t, title)
    if raw is None and not title and label:
        title = _pdf_engrossed_title(top, label)
    if raw is not None and not title and label:
        title = _html_engrossed_title(raw, label)
    if h := _ACT_HEAD.search(text) or _ACT_HEAD_END.search(text):
        head = _SPACED.sub(r"\1-\2", _DASH.sub(r"\1-\2", re.sub(r"\s+", " ", h[1]).strip()))
    else:
        head = None
    # struck wording ("~~16-946,~~") is no longer the head's
    cited = sorted(
        set(_SECTION.findall(re.sub(r"~~.*?~~", " ", head or ""))),
        key=lambda s: [int(x) if x.isdigit() else x for x in re.split(r"[-.]", s)],
    )
    return {
        "bill": f"{prefix}{number}",
        "version": suffix,
        "version_name": VERSIONS[suffix],
        "label": label,
        "title": title or None,
        "act_head": head or None,
        "sections_cited": cited,
        "chars": len(text),
        "text": text,
    }


def session_of(folder: str) -> tuple[int, str, str] | None:
    """``56leg_1R`` as (56, "1", "R"): the legislature, the session's number and R regular or S special."""
    m = _SESSION.match(folder)
    return (int(m[1]), m[2], m[3].upper()) if m else None


OUT_NAME = "bill-versions.md"
_RANK = {v: i for i, v in enumerate("phsc")}  # a bill's versions in the order they are made
FIELDS = ["bill", "version", "version_name", "label", "title", "act_head", "sections_cited", "chars", "url",
          "wayback_url", "timestamp", "sha256"]  # fmt: skip


def session_slug(leg: int, n: str, kind: str) -> str:
    """(48, "1", "R") -> "48th-legislature-1st-regular-session"."""
    from azlex_tools.people.committees import _suffixed

    return f"{_suffixed(leg)}-legislature-{_suffixed(int(n))}-{'regular' if kind == 'R' else 'special'}-session"


def render(slug: str, year: int, rows: list[dict]) -> str:
    from azlex_tools import frontmatter

    fm = {"kind": "bill-versions", "session": slug, "year": year, "version": 1, "bills": len({r["bill"] for r in rows}),
          "versions": len(rows)}  # fmt: skip
    lines = [
        frontmatter.dump(fm),
        "Every version of a bill azleg.gov posted (`legtext/<NN>leg/<session>/bills/`), as the Wayback Machine holds it "
        "(`azlex_tools.bill_status.bill_texts`): introduced (p), House (h), Senate (s) or conference (c) engrossed. `title` is the "
        "reference title; `act_head` the enacting clause's head (a strike-everything amendment's new one under the "
        "bill's old title); `sections_cited` the A.R.S. sections the head names.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "|".join("---" for _ in FIELDS) + "|",
    ]
    for r in rows:
        cells = []
        for f in FIELDS:
            v = r.get(f)
            if f == "sections_cited":
                v = ", ".join(v or [])
            cells.append("" if v is None else str(v).replace("|", "/").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    from azlex_tools import frontmatter

    fm, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| bill |"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) != len(FIELDS):
            continue
        r: dict = {f: (c or None) for f, c in zip(FIELDS, cells)}
        r["sections_cited"] = [x for x in (r["sections_cited"] or "").split(", ") if x]
        r["chars"] = int(r["chars"]) if r["chars"] else None
        rows.append(r)
    return fm, rows


def write_sessions(versions: Path, root: Path, sessions_path: Path | None = None) -> dict[str, int]:
    """The versions (``main``'s JSON lines) written beside their sessions, the latest capture of a file kept. A
    session ``data/sessions.yaml`` holds with no volume yet (one under way, whose bills are fetched as they are filed:
    ``scripts/spiders/session_bills_live.py``) gets its folder made, under its year; any other session needs one."""
    from azlex_tools import sessions_data

    folders = {d.name: d for d in root.glob("*/*") if d.is_dir()}
    for s in sessions_data.load(sessions_path or sessions_data.DEFAULT_PATH).values():
        if not s.volumes and s.slug not in folders:
            folders[s.slug] = root / str(s.year) / s.slug  # made only if versions are written to it
    by: dict[str, dict[tuple, dict]] = {}
    for line in versions.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        s = session_of(r["session_folder"])
        if not s:
            continue
        slug = session_slug(*s)
        k = (r["bill"], r["version"] or "", r.get("url") or "")
        old = by.setdefault(slug, {}).get(k)
        if not old or (r.get("timestamp") or "") > (old.get("timestamp") or ""):
            by[slug][k] = r
    counts: dict[str, int] = {}
    for slug, got in sorted(by.items()):
        d = folders.get(slug)
        if d is None:
            print(f"bill versions of {slug}: no session folder to write {len(got)} beside", file=sys.stderr)
            counts[f"skipped {slug}"] = len(got)
            continue
        rows = [
            got[k] for k in sorted(got, key=lambda k: (k[0][:1], int(re.sub(r"\D", "", k[0]) or 0), k[0], _RANK.get(k[1], 9), k))
        ]
        d.mkdir(parents=True, exist_ok=True)
        (d / OUT_NAME).write_text(render(slug, int(d.parent.name), rows), encoding="utf-8")
        counts[slug] = len(rows)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("root", type=Path, help="data/research/legtext")
    ap.add_argument("--no-text", action="store_true", help="leave the text out (heads and citations only)")
    ap.add_argument("--write", type=Path, metavar="VERSIONS", help="write the versions' JSON lines beside the sessions")
    ap.add_argument("--ars", type=Path, default=Path("ars"))
    args = ap.parse_args(argv)
    if args.write:
        for slug, n in write_sessions(args.write, args.ars).items():
            print(f"{slug}: {n}")
        return 0
    log = {}
    if (p := args.root / "legtext.jsonl").exists():
        for line in p.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                log[r["file"]] = r
    # a version saved both as .htm and as .pdf (the old and new domains' captures) is kept once: the HTML, whose text
    # is the page itself rather than a PDF's extraction
    paths: dict[tuple[str, str], Path] = {}
    for path in sorted((args.root / "files").glob("*/bills/*")):
        key = (path.parent.parent.name, path.stem.lower())
        if key not in paths or path.suffix.lower() != ".pdf":
            paths[key] = path
    # each file's parse kept (with --no-text, heads only) and keyed by the file's size and time and this module's own:
    # an archived capture never changes, so a run reads only new files (the PDFs' text took 92% of an hour-long run)
    cache_path = args.root / "parse_cache.jsonl"
    me = Path(__file__).stat()
    stamp = f"{me.st_size}:{me.st_mtime_ns}"
    cache: dict[str, dict] = {}
    if args.no_text and cache_path.exists():
        for line in cache_path.read_text().splitlines():
            if line.strip():
                c = json.loads(line)
                if c.get("stamp") == stamp:
                    cache[c["key"]] = c["got"]
    key_of = lambda p: f"{p}:{(st := p.stat()).st_size}:{st.st_mtime_ns}"  # noqa: E731
    ordered = sorted(paths.values())
    missing = [p for p in ordered if key_of(p) not in cache] if args.no_text else ordered
    parsed: dict[Path, dict | None] = {}
    if missing:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 2))) as pool:
            for path, got in zip(missing, pool.map(_parse_safe, missing, chunksize=32)):
                parsed[path] = got
        if args.no_text:
            with cache_path.open("a") as f:
                for path, got in parsed.items():
                    if got is not None:
                        got = {k: v for k, v in got.items() if k != "text"}
                    f.write(json.dumps({"stamp": stamp, "key": key_of(path), "got": got}, ensure_ascii=False) + "\n")
    for path in ordered:
        got = parsed[path] if path in parsed else cache.get(key_of(path))
        if not got:
            continue
        src = log.get(str(path), {})
        got = {
            "session_folder": path.parent.parent.name,
            **got,
            "url": src.get("url"),
            "wayback_url": src.get("wayback_url"),
            "timestamp": src.get("timestamp"),
            "sha256": src.get("sha256"),
        }
        if args.no_text:
            got.pop("text", None)
        print(json.dumps(got, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
