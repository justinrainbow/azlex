"""Compare the index's bill numbers with Legislative Council's Digest of Laws.

Each digest prints a Chapter-Bill table and a Bill-Chapter table for one
regular session (special sessions only appear in the Table of Sections
Affected, with no bill numbers).  Only facts (session, chapter, bill) are read.

Run:  uv run python -I scripts/compare/digest_bills.py [--out report.md]

Needs pdftoppm, pdftotext and tesseract on PATH.  The PDFs are read in place
(never written to); OCR output is cached under SCRATCH.
"""

import os
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict

from azlex_tools import downloads

PDFS = str(downloads.files() or "azleg-downloads/files")  # AZLEX_DOWNLOADS
SCRATCH = os.environ.get("AZLEX_DIGEST_OCR", "data/research/digest_ocr")  # an OCR cache, untracked
DB = "dist/azlex.sqlite"

# year: (node, session slug, chapter-bill pages, bill-chapter pages)
VOLUMES = {
    1986: ("196188", "37th-legislature-2nd-regular-session", range(110, 115), range(115, 120)),
    1987: ("196189", "38th-legislature-1st-regular-session", range(82, 86), range(86, 90)),
    1991: ("196190", "40th-legislature-1st-regular-session", range(50, 54), range(54, 58)),
    1992: ("196191", "40th-legislature-2nd-regular-session", range(63, 67), range(59, 63)),
    1995: ("196192", "42nd-legislature-1st-regular-session", range(117, 121), range(121, 125)),
    1997: ("196193", "43rd-legislature-1st-regular-session", range(144, 149), range(149, 153)),
    1998: ("196194", "43rd-legislature-2nd-regular-session", range(77, 81), range(81, 84)),
    1999: ("321699", "44th-legislature-1st-regular-session", range(64, 68), range(68, 72)),
    2002: ("196195", "45th-legislature-2nd-regular-session", range(48, 53), range(53, 58)),
    2004: ("196196", "46th-legislature-2nd-regular-session", range(40, 45), range(45, 49)),
    2007: ("269293", "48th-legislature-1st-regular-session", range(33, 41), range(41, 49)),
    2008: ("337083", "48th-legislature-2nd-regular-session", range(42, 50), range(50, 58)),
}

# Readings made by eye from the page images where the OCR readings did not
# settle a chapter: (year, chapter) -> bill number as printed in the digest.
MANUAL = {
    (1997, "172"): "SB1133",
    (1999, "5"): "HB2078",
    (1999, "50"): "SB1051",
    (1999, "58"): "SB1173",
    (1999, "115"): "HB2332",
    (1999, "162"): "SB1172",
    (1999, "177"): "HB2015",
    (2002, "2"): "HB2750",
    (2002, "143"): "HB2373",
    (2002, "217"): "SB1360",
    (2002, "343"): "HB2707",
    (2004, "79"): "SB1055",
    (2004, "155"): "SB1237",
    (1992, "199"): "HB2354",
    (1995, "150"): "SB1354",
    (1998, "22"): "SB1116",
    (2007, "77"): "HB2367",
    (2007, "144"): "SB1123",
    (2007, "168"): "SB1430",
    (2007, "178"): "HB2016",
    (2007, "180"): "HB2491",
    (2007, "185"): "HB2226",
    (2007, "188"): "HB2627",
    (2007, "191"): "SB1122",
    (2007, "231"): "SB1255",
    (2007, "266"): "HB2792",
    (2007, "271"): "HB2195",
    (2008, "1"): "HB2705",
    (2008, "17"): "SB1449",
    (2008, "106"): "HB2408",
    (2008, "167"): "HB2682",
    (2008, "222"): "HB2694",
    (2008, "237"): "HB2321",
    (2008, "258"): "SB1165",
    (2008, "267"): "HB2368",
    (2008, "271"): "SB1491",
    (2008, "290"): "HB2391",
}
# cover page: "Cumulative through Chapter N" (the digest holds acts 1..N of the regular session)
COVER = {
    1986: 420,
    1987: 369,
    1991: 322,
    1992: 361,
    1995: 300,
    1997: 300,
    1998: 303,
    1999: 353,
    2002: 344,
    2004: 343,
    2007: 296,
    2008: 315,
}
# digest chapters the index has no act for (digest bill read from the tables)
DIGEST_ONLY = {(2004, "13"): "SB1063"}
VERDICTS = {
    (
        1992,
        "199",
    ): "index right: the act's heading reads H.B. 2331 and the digest's own Bill-Chapter table lists 2331 for chapter 199; the Chapter-Bill table prints 2354 for chapters 199 and 200 (a repeated line)",
    (2002, "2"): "index right: the act's heading reads H. B. 2570; the digest prints 2750 in both tables (transposed digits)",
}

DIGITS = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "D": "0",
        "Q": "0",
        "I": "1",
        "l": "1",
        "L": "1",
        "i": "1",
        "t": "1",
        "|": "1",
        "]": "1",
        "!": "1",
        "Z": "2",
        "z": "2",
        "S": "5",
        "s": "5",
        "B": "8",
        "G": "6",
        "g": "9",
        "b": "6",
    }
)


def page_text(node, page, mode):
    if mode == "layer":
        r = subprocess.run(
            ["pdftotext", "-layout", "-f", str(page), "-l", str(page), f"{PDFS}/{node}.pdf", "-"], capture_output=True, text=True
        )
        return r.stdout
    base = f"{SCRATCH}/{node}_p-{page}"
    if not os.path.exists(base + ".txt"):
        os.makedirs(SCRATCH, exist_ok=True)
        subprocess.run(
            [
                "pdftoppm",
                "-r",
                "300",
                "-gray",
                "-f",
                str(page),
                "-l",
                str(page),
                "-png",
                f"{PDFS}/{node}.pdf",
                f"{SCRATCH}/{node}_p",
            ],
            check=True,
        )
        png = [
            f
            for f in os.listdir(SCRATCH)
            if f.startswith(f"{node}_p-") and (m := re.search(r"-(\d+)\.png$", f)) and int(m.group(1)) == page
        ][0]
        subprocess.run(["tesseract", f"{SCRATCH}/{png}", base, "--psm", "6"], capture_output=True)
    return open(base + ".txt").read()


def norm(tok):
    tok = re.sub(r"[^0-9A-Za-z|\]!]", "", tok)
    if not tok:
        return None
    t = tok.translate(DIGITS)
    return t if t.isdigit() else None


def tokens_numeric(line):
    out = []
    for tok in line.split():
        n = norm(tok)
        if n is not None:
            out.append(n)
    return out


BILLTOK = re.compile(r"\b([HhSs])\s*[BbH8]\s*([0-9OIlLtTzZsSi|\]!\s.,'{}]{3,8})")


def parse_numeric(text, bill_first):
    """Pairs from a 1000/2000-series table: 4-digit tokens are bills, shorter are chapters."""
    pairs = []
    for line in text.split("\n"):
        toks = tokens_numeric(line)
        i = 0
        while i < len(toks) - 1:
            a, b = toks[i], toks[i + 1]
            if bill_first and len(a) == 4 and len(b) <= 3 and a[0] in "12":
                pairs.append((a, b))
                i += 2
            elif not bill_first and len(b) == 4 and len(a) <= 3 and b[0] in "12":
                pairs.append((b, a))
                i += 2
            else:
                i += 1
    return pairs  # (bill, chapter)


def parse_prefixed(text, bill_first):
    """2007/2008: SB/HB prefixed bills beside a chapter number."""
    pairs = []
    for line in text.split("\n"):
        line = line.replace("{", "").replace("}", "")
        ms = list(BILLTOK.finditer(line))
        for m in ms:
            digs = norm(re.sub(r"[\s.,']", "", m.group(2)))
            if not digs or len(digs) != 4:
                continue
            bill = ("HB" if m.group(1) in "Hh" else "SB") + digs
            before = tokens_numeric(line[: m.start()])
            after = tokens_numeric(line[m.end() : m.end() + 14])
            if bill_first:
                cand = after[:1]
            else:
                cand = before[-1:]
            if cand and len(cand[0]) <= 3:
                pairs.append((bill, cand[0]))
    return pairs


def read_digest(year):
    node, slug, cb, bc = VOLUMES[year]
    prefixed = year >= 2007
    src = {}
    for mode in ("ocr", "layer"):
        cbp, bcp = [], []
        for p in cb:
            t = page_text(node, p, mode)
            cbp += parse_prefixed(t, False) if prefixed else parse_numeric(t, False)
        for p in bc:
            t = page_text(node, p, mode)
            bcp += parse_prefixed(t, True) if prefixed else parse_numeric(t, True)
        src[mode] = (cbp, bcp)
    return src


def series_bill(num):
    return ("SB" if num[0] == "1" else "HB") + num if num[:2] not in ("HB", "SB") else num


def index_acts(year):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    node, slug = VOLUMES[year][:2]
    rows = con.execute("select chapter,bill,bill_source from acts where session_slug=? and kind='act'", (slug,)).fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def analyse(year):
    src = read_digest(year)
    idx = index_acts(year)
    # evidence for chapter c -> bill b, by reading
    ev = defaultdict(lambda: defaultdict(set))
    for mode, (cbp, bcp) in src.items():
        for b, c in cbp:
            ev[c][series_bill(b)].add(f"{mode}:cb")
        for b, c in bcp:
            ev[c][series_bill(b)].add(f"{mode}:bc")
    res = []
    for ch in sorted(idx, key=lambda x: int(x) if x.isdigit() else 10**6):
        bill, bsrc = idx[ch]
        digits = {k: sorted(v) for k, v in ev.get(ch, {}).items()}
        others = {k: v for k, v in digits.items() if k != bill}
        key = (year, ch)
        if key in MANUAL:
            status = "agree" if MANUAL[key] == bill else "disagree"
        elif bill in digits and not others:
            status = "agree"
        elif bill in digits:
            status = "agree+noise"
        elif digits:
            status = "conflict"
        else:
            status = "unread"
        res.append((ch, bill, bsrc, status, MANUAL.get(key), digits))
    return res


def special_counts():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = {}
    for y in VOLUMES:
        out[y] = con.execute(
            "select count(*) from acts where year=? and kind='act' and session_slug like '%special%'", (y,)
        ).fetchone()[0]
    return out


def report():
    sp = special_counts()
    lines = [
        "# Digest of Laws bill check, 2026-11-23",
        "",
        "Source: Legislative Council, Digest of Laws, Chapter-Bill and Bill-Chapter tables "
        "(tesseract 300 dpi reading of the table pages, the PDF text layer as a second reading, "
        "rows that the readings did not settle read by eye from the page image). "
        "Index: dist/azlex.sqlite, acts(kind='act'). Rerun: scripts/compare/digest_bills.py.",
        "",
        "## Per year",
        "",
        "| year | session | digest covers chapters | index acts (regular) | matched | bill agrees | bill differs | digest has, index lacks | index has, digest lacks | special-session acts in index (digest gives no bills) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    diffs = []
    for y in VOLUMES:
        r = analyse(y)
        slug = VOLUMES[y][1]
        n = len(r)
        unread = [x for x in r if x[3] == "unread"]
        differ = [x for x in r if x[3] in ("disagree", "conflict")]
        agree = [x for x in r if x[3] in ("agree", "agree+noise")]
        digest_only = [c for (yy, c) in DIGEST_ONLY if yy == y]
        index_only = [x[0] for x in r if int(x[0]) > COVER[y]] + [x[0] for x in unread]
        lines.append(
            f"| {y} | {slug} | 1-{COVER[y]} | {n} | {n - len(unread)} | {len(agree)} | {len(differ)} | "
            f"{', '.join('ch ' + c for c in digest_only) or 0} | {', '.join(index_only) or 0} | {sp[y]} |"
        )
        for x in differ:
            diffs.append((y, slug, x))
    lines += [
        "",
        "## Bill differs",
        "",
        "| year | session | chapter | index bill | index bill_source | digest bill | act heading | verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for y, slug, x in diffs:
        ch, bill, bsrc, st, man, dg = x
        head = {(1992, "199"): "H.B. 2331", (2002, "2"): "H. B. 2570"}.get((y, ch), "")
        lines.append(f"| {y} | {slug} | {ch} | {bill} | {bsrc} | {man} | {head} | {VERDICTS.get((y, ch), '')} |")
    lines += ["", "## Digest has, index lacks", ""]
    for (y, c), b in DIGEST_ONLY.items():
        lines.append(f"- {y} {VOLUMES[y][1]} chapter {c}: {b} (digest Chapter-Bill and Bill-Chapter tables both)")
    lines += [
        "",
        "## Index has, digest lacks",
        "",
        "- Regular sessions: none (every index chapter is within the digest's cumulative range).",
        "- Special sessions: the digests print only a Table of Sections Affected for them, with no bill numbers; "
        "the acts listed in the last column above cannot be checked from these volumes.",
        "- 1997: 43rd-legislature-2nd-special-session chapter 2 (index bill empty) is a special-session act; "
        "the 1997 digest gives no bill for it (Table of Sections Affected only).",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/../..")
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
        open(out, "w").write(report())
    else:
        print(report())
