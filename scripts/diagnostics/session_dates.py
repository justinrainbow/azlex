"""Session dates read from the Session Laws: the Secretary of State's authentication certificate ("The
First Regular Session of the Thirty-third Legislature ... convened at the Capitol in the City of
Phoenix, January 10, 1977 and was adjourned sine die on May 28, 1977") and, before 1931, the title page
("Session Began January 10, 1921 / Session Adjourned March 10, 1921").

    uv run python scripts/diagnostics/session_dates.py [--root ars]          # score against data/sessions.yaml
    uv run python scripts/diagnostics/session_dates.py --add                 # add the sessions it lacks

The legislature is taken from the year the session convened, not from the certificate (the 2013 one
prints "Fiftieth" for the 51st); the session's ordinal and kind from the certificate. A sine die more
than a year after convening is a misread year and is dropped. ``--add`` writes a session only when every
reading of it gives one convened date and one sine die date; the rest are listed for reading by hand
(two specials bound as one, a title page and a certificate a day apart).
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import re
import sys
from pathlib import Path

import yaml

from azlex.sessions import legislature_for_year
from azlex.sessions import ordinal as suffixed
from azlex.sessions import ordinal_word_to_int as ordinal

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools import frontmatter, sessions_data  # noqa: E402
from azlex_tools.ocr import vlm  # noqa: E402

MONTHS = {
    m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)
}
ORDW = r"(?:[A-Za-z]+(?:[- ]?[A-Za-z]+)?|\d+(?:st|nd|rd|th))"
SESSION = re.compile(
    rf"(?:the\s+)?(?:({ORDW})\s+)?(Regular|Special|Extraordinary)\s+Session\W{{0,3}}\s*(?:of\s+the\s+)?({ORDW})\W{{0,3}}\s*Legis",
    re.I,
)
# the day in figures or words ("January Eleventh, 1915", "April Twenty-Third", "June first"), a weekday before the
# month ("Tuesday January 1st, 1929") and a period for the comma ("April 15th. 1922"): a human reviewer's readings, 2026-11-15
_WEEKDAY = r"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?"
_DAYWORD = r"(?:twenty-?|thirty-?)?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth)|twentieth|thirtieth"
SESSION_AFTER = re.compile(
    rf"({ORDW})\W{{0,3}}\s*Legislature\W{{0,3}}\s*(?:of\s+the\s+State\s+of\s+Arizona\W{{0,3}}\s*)?(?:({ORDW})\s+)?(Regular|Special|Extraordinary)\s+Session",
    re.I,
)
DATE1 = (
    _WEEKDAY + r"([A-Z][a-z]+)\.?\s+(\d{1,2}(?:st|nd|rd|th|d)?|(?i:" + _DAYWORD + r"))\s*[,.]?\s*(\d{4})"
)  # January 12, 1931; "January 9th, 1933" (20987)
DATE2 = r"(?:the\s+)?(\d{1,2})\s*(?:st|nd|rd|th|d)?\s+day\s+of\s+([A-Z][a-z]+)\s*,?\s*(\d{4})"  # the 14th day of March, 1931
# the eighteenth day of March, A.D. 1912 ("A.D, 1913": 1913's second special session, volume 20954)
DATE3 = r"(?:the\s+)?([A-Za-z]+(?:-?[A-Za-z]+)?)\s+day\s+of\s+([A-Za-z]+)\s*,?\s*A\.?\s*D[.,]?\s*(\d{4})"
# the hour, where printed ("at 10:00 a.m., June 29, 1978", "sine die at 11:31 a.m. on June 29, 1978": the 1978-79 specials)
TIME = r"(?:at\s+\d{1,2}:\d{2}\s*[ap]\.?\s*m\.?,?\s+)?"
# "Convened and Sine Die June 29, 1978" (a one-day special session's title page) gives both dates
CONVENED = re.compile(
    rf"(?:Session\s+Began\W{{0,3}}\s*(?:on\s+)?|Session\s+Begun\s+on\s+|(?<![Rr]e)con-?\s?vened\s+(?:and\s+Sine\s+Die\s+)?(?:in\s+\w+\s+session\s+)?"
    rf"(?:at\s+the\s+(?:State\s+)?Capitol(?:\s+Building)?,?\s+in\s+the\s+City\s+of\s+Phoenix,?\s+)?{TIME}(?:on\s+)?)(?:{DATE1}|{DATE2}|{DATE3})",
    re.I,
)
RANGE = re.compile(rf"{DATE1}\s*[-–—]?\s*{DATE1}")  # the dash is gone with the line-end hyphens
SINE_DIE = re.compile(
    rf"(?:sine\s+die|Session\s+Adjourned|and\s+ended\s+on)\W{{0,3}}\s*{TIME}(?:on\s+)?(?:{DATE1}|{DATE2}|{DATE3})", re.I
)


def _date(g: tuple) -> dt.date | None:
    if g[0]:
        mon, day, year = g[0], g[1], g[2]
        day = re.sub(r"(?:st|nd|rd|th|d)$", "", day) if day[:1].isdigit() else ordinal(day)
        if not day:
            return None
    elif g[3]:
        mon, day, year = g[4], g[3], g[5]
    else:  # the day in words, the year after "A.D." (1912's title pages)
        mon, day, year = g[7], ordinal(g[6]), g[8]
        if not day:
            return None
    m = MONTHS.get(mon.lower()) or next((v for k, v in MONTHS.items() if len(mon) >= 3 and mon.lower()[:3] == k[:3]), None)
    try:
        return dt.date(int(year), m, int(day)) if m else None
    except ValueError:
        return None


def readings(text: str) -> list[dict]:
    """Each session the page dates: legislature, ordinal (0 when none is printed), kind, convened, sine die."""
    t = re.sub(r"-\s+", "", " ".join(text.split()))  # hyphenated line ends
    t = re.sub(r"(?<=\d)[\]|lI](?=\W)|(?<=\s)[\]|lI](?=\d)", "1", t)  # "January 1]" for 11
    t = re.sub(r"(?<=[a-z])\](?=\W)", "l", t)  # "Apri]"
    t = re.sub(r"(?<=[A-Z])'(?=[A-Z])", "I", t)  # "E'GHTEENTH" (1912)
    t = re.sub(r"(?<=\s)i(?=\d{3}\b)", "1", t)  # "A. D. i912"
    out = []
    for c in CONVENED.finditer(t):
        head = _head(t[max(0, c.start() - 400) : c.start()])
        if not head:
            continue
        n_word, kind, leg_word = head
        # "First Special Session Convened February 15, 1944 ... Second Special Session Convened February 25, 1944": the
        # session the line names, under a heading for both (1944's volume 20978)
        if own := re.search(
            rf"({ORDW})\s+(Regular|Special|Extraordinary)\s+Session\W{{0,3}}\s*$", t[max(0, c.start() - 60) : c.start()], re.I
        ):
            if ordinal(own.group(1)):
                n_word, kind = own.group(1), own.group(2)
        convened = _date(c.groups())
        if re.search(r"sine\s+die", c.group(0), re.I):  # "Convened and Sine Die June 29, 1978": one day
            sine_die = convened
        else:
            sd = SINE_DIE.search(t, c.end(), c.end() + 300)
            sine_die = _date(sd.groups()) if sd else None
        if sine_die and convened and not 0 <= sine_die.year - convened.year <= 1:
            sine_die = None
        out.append(_reading(n_word, kind, leg_word, convened, sine_die))
    # a title page's bare range under the session's heading ("Third Special Session / November 26, 1934 - December
    # 14, 1934", 1934): no word for which date is which, the first the convening
    if not out:
        for m in RANGE.finditer(t):
            head = _head(t[max(0, m.start() - 200) : m.start()])
            if head:
                g = m.groups()
                out.append(_reading(*head, _date(g[:3] + (None,) * 6), _date(g[3:6] + (None,) * 6)))
    return out


def _head(text: str) -> tuple[str | None, str, str] | None:
    """The last session heading in ``text``: (the session's ordinal, its kind, the legislature's ordinal), either
    "Third Special Session of the Eleventh Legislature" or "Eleventh Legislature Third Special Session"."""
    best = None
    for m in SESSION.finditer(text):
        best = (m.end(), (m.group(1), m.group(2), m.group(3)))
    for m in SESSION_AFTER.finditer(text):
        if best is None or m.end() > best[0]:
            best = (m.end(), (m.group(2), m.group(3), m.group(1)))
    return best[1] if best else None


def _reading(n_word, kind, leg_word, convened, sine_die) -> dict:
    if sine_die and convened and not 0 <= sine_die.year - convened.year <= 1:
        sine_die = None
    printed = ordinal(leg_word) if leg_word else None
    return {
        "legislature": max(1, legislature_for_year(convened.year)) if convened else printed,
        "printed_legislature": printed,
        "n": (ordinal(n_word) or 0) if n_word else 0,
        "kind": kind.lower().replace("extraordinary", "special"),
        "convened": convened,
        "sine_die": sine_die,
    }


REVIEW = Path("data/review/pages")


def _texts(root: Path, vlm_root: Path, review: Path = REVIEW):
    """(page file, reader, text) for every page OCR, for every vision-model reading of a page (``azlex_tools.ocr.vlm``),
    and for a human reviewer's own reading of a page saved from the review server (reader ``user``)."""
    nodes = {}
    for p in sorted(root.glob("*/*/session-laws*/pages/p*.md")):
        body = p.read_text(encoding="utf-8", errors="replace")
        vol = p.parent.parent
        if vol not in nodes:
            nodes[vol] = str(frontmatter.read(vol / "README.md")[0].get("node_id")) if (vol / "README.md").exists() else None
        yield p, "ocr", frontmatter.load(body)[1]
        for v in sorted((vlm_root / (nodes[vol] or "-")).glob(f"{p.stem}.*.md")) if nodes[vol] else []:
            yield p, v.name.split(".")[1], vlm.plain(frontmatter.read(v)[1])
        if nodes[vol] and (mine := review / nodes[vol] / f"{p.stem}.md").exists():
            yield p, "user", mine.read_text(encoding="utf-8").split("---\n", 2)[-1]


def collect(root: Path, vlm_root: Path = Path("data/azmemory/vlm")) -> dict[str, list[dict]]:
    """session slug -> its readings, over every page of every volume (the OCR, and each vision-model reader)."""
    dirs = {p.name for p in root.glob("*/*-session")}
    found: dict[str, list[dict]] = collections.defaultdict(list)
    for p, reader, text in _texts(root, vlm_root):
        if reader != "user" and not any(k in text.lower() for k in ("sine", "vened", "began", "begun")):
            continue  # a human reviewer's page is read whatever it says (1934's bare range)
        for r in readings(text):
            r["reader"] = reader
            if not r["legislature"]:
                continue
            cands = [
                f"{suffixed(r['legislature'])}-legislature-{suffixed(r['n'] or 1)}-{r['kind']}-session",
                f"{suffixed(r['legislature'])}-legislature-{r['kind']}-session",
            ]
            r["page"] = str(p.relative_to(root))
            found[next((c for c in cands if c in dirs), cands[0])].append(r)
    return found


def settled(rs: list[dict]) -> tuple[dt.date, dt.date] | None:
    """The session's dates: with the page OCR alone, every reading must give one convened and one sine die date;
    with vision-model readings too, a date two readers (of the OCR, GLM-OCR, DeepSeek-OCR-2) give, where no other
    date is given by two. A human reviewer's own reading of a page, where there is one, decides."""
    mine = [r for r in rs if r.get("reader") == "user"]
    if mine:
        conv = {r["convened"] for r in mine if r["convened"]}
        sd = {r["sine_die"] for r in mine if r["sine_die"]}
        return (conv.pop(), sd.pop()) if len(conv) == 1 and len(sd) == 1 else None
    if all(r.get("reader", "ocr") == "ocr" for r in rs):
        conv = {r["convened"] for r in rs if r["convened"]}
        sd = {r["sine_die"] for r in rs if r["sine_die"]}
        return (conv.pop(), sd.pop()) if len(conv) == 1 and len(sd) == 1 else None

    def agreed(key):
        by = collections.defaultdict(set)
        for r in rs:
            if r[key]:
                by[r[key]].add(r.get("reader", "ocr"))
        two = [d for d, readers in by.items() if len(readers) >= 2]
        return two[0] if len(two) == 1 else None

    conv, sd = agreed("convened"), agreed("sine_die")
    return (conv, sd) if conv and sd else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--sessions", type=Path, default=sessions_data.DEFAULT_PATH)
    ap.add_argument("--add", action="store_true", help="append the settled sessions the YAML lacks")
    args = ap.parse_args(argv)
    found = collect(args.root)
    known = {s["slug"]: s for s in yaml.safe_load(args.sessions.read_text())["sessions"]}
    score = collections.Counter()
    for slug, s in known.items():
        got = settled(found.get(slug, []))
        if not found.get(slug):
            score["not found"] += 1
        elif got is None:
            score["unsettled"] += 1
        elif (str(got[0]), str(got[1])) == (str(s["convened"]), str(s.get("sine_die"))):
            score["match"] += 1
        else:
            score["differ"] += 1
            print(f"differs: {slug} yaml {s['convened']}..{s.get('sine_die')} read {got[0]}..{got[1]}")
    print(f"against {args.sessions.name}: {dict(score)}")
    new, unsettled = [], []
    for slug, rs in sorted(found.items(), key=lambda kv: min(r["convened"] or dt.date.max for r in kv[1])):
        if slug in known or not (args.root.glob(f"*/{slug}")):
            continue
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            continue
        got = settled(rs)
        if got is None:
            unsettled.append((slug, sorted({str(r["convened"]) for r in rs}), sorted({str(r["sine_die"]) for r in rs})))
            continue
        vols = [
            str(frontmatter.read(v / "README.md")[0].get("node_id"))
            for d in dirs
            for v in sorted(d.glob("session-laws*"))
            if (v / "README.md").exists()
        ]
        leg, rest = slug.split("-legislature-")
        label = " ".join(w.capitalize() if not w[0].isdigit() else w for w in rest.split("-"))
        new.append(
            {
                "slug": slug,
                "year": int(dirs[0].parent.name),
                "legislature": int(re.sub(r"\D.*", "", leg)),
                "session": label,
                "convened": got[0],
                "sine_die": got[1],
                "source_note": (
                    "read from the volume: a human reviewer's reading of "
                    + ", ".join(
                        sorted(
                            {
                                "p. " + str(int(m.group(1)))
                                for r in rs
                                if r.get("reader") == "user" and (m := re.search(r"p(\d+)", r["page"]))
                            }
                        )
                    )
                    + f" ({dt.date.today()})"
                    if any(r.get("reader") == "user" for r in rs)
                    else f"read from the volume ({len(rs)} reading{'s' if len(rs) > 1 else ''}, OCR)"
                    if all(r.get("reader", "ocr") == "ocr" for r in rs)
                    else "read from the volume: "
                    + ", ".join(sorted({r.get("reader", "ocr") for r in rs}))
                    + " readings, two or more agreeing on each date"
                ),
                "volumes": [v for v in vols if v != "None"],
            }
        )
    print(f"{len(new)} sessions settled that the YAML lacks; {len(unsettled)} unsettled:")
    for u in unsettled:
        print(f"  {u[0]}: convened {u[1]}, sine die {u[2]}")
    if args.add and new:
        header = "  # Sessions before 1997, dates read from each volume's authentication certificate or title page by"
        lines = (
            []
            if header in args.sessions.read_text(encoding="utf-8")
            else [
                "",
                header,
                "  # scripts/diagnostics/session_dates.py: every OCR reading agrees, or two readers (the OCR, GLM-OCR, DeepSeek-OCR-2)",
                "  # give the date and no other date has two (source_note says which). Not checked by hand.",
            ]
        )
        for s in new:
            vols = ", ".join(f'"{v}"' for v in s["volumes"])
            lines.append(
                f"  - {{slug: {s['slug']}, year: {s['year']}, legislature: {s['legislature']}, session: {s['session']}, "
                f'convened: {s["convened"]}, sine_die: {s["sine_die"]}, source_note: "{s["source_note"]}", volumes: [{vols}]}}'
            )
        with args.sessions.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"added {len(new)} sessions to {args.sessions}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
