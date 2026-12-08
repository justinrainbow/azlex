"""The sponsors of 1997-2006's bills, and 2026's (no journal of the 57th Legislature's 2nd regular session is posted,
so no history of bills gives them), from what the bill-text crawl saved of azleg.gov at the time
(``data/research/legtext/files/<NN>leg_<n><R|S>/bills/``), written beside each session as ``status-sponsors.md``
for the sessions the journals' histories of bills do not cover:
- a bill's status overview (``hb2173o.htm``, 1997-2003): "SPONSORS:" then each surname and its role, P (prime) or
  C (co-sponsor);
- a bill's introduced text (``hb2015p.htm``, 1999-2006) where no overview is held: "Introduced by Representatives
  Hubbs, Konopnicki", every name there with no role told apart (``sponsor``).

    uv run python -m azlex_tools.bill_status.bill_status_sponsors data/research/legtext/files --root ars --write
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_texts

OUT_NAME = "status-sponsors.md"
_OVERVIEW = re.compile(rf"^({bill_texts.MEASURE}\d{{4}})o\.html?$", re.I)
_INTRODUCED = re.compile(rf"^({bill_texts.MEASURE}\d{{4}})p\.(html?|pdf)$", re.I)
_BY = re.compile(
    r"Introduced\s+by\s+(.+?)(?:\s*-{5,}|\s+AN ACT|\s+A (?:CONCURRENT|JOINT) |\s+(?:A )?(?:MEMORIAL|RESOLUTION)|$)", re.I | re.S
)
_ROLE = {"P": "prime", "C": "cosponsor"}


def from_overview(text: str) -> list[dict]:
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    if "SPONSORS:" not in toks:
        return []
    i = toks.index("SPONSORS:") + 1
    out = []
    while i + 1 < len(toks) and not toks[i].endswith(":"):
        name, role = toks[i], toks[i + 1]
        if role not in _ROLE:
            break
        name = re.sub(r"\b(Mc|Mac|O')([a-z])", lambda m: m.group(1) + m.group(2).upper(), name.title())  # "McGrath", "O'Halleran"
        out.append({"name": name, "role": _ROLE[role]})
        i += 2
    return out


def _read_page(p: Path) -> str:
    """A saved page's text: UTF-8, else Windows-1252 (2026's introduced bills: "Márquez", a no-break space before
    "Senator"), not U+FFFD for each such byte."""
    raw = p.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _is_name(name: str) -> bool:
    """A sponsor's printed name: a capital, then letters of any script ("Luna-Nájera", "Gabaldón"), apostrophes,
    stops, hyphens and spaces."""
    core = re.sub(r"['.\- ]", "", name)
    return bool(name) and name[0].isupper() and core.isalpha()


def from_introduced(text: str, bill: str) -> list[dict]:
    flat = re.sub(r"[¦|\xa0]", " ", text)
    m = _BY.search(re.sub(r"\s+", " ", flat))
    if not m:
        return []
    out = []
    # "Representatives Hubbs, Konopnicki" / "Senator Bee; Representatives A, B" / "Senators A, B: C". As in the
    # journals' histories, every name before the colon, of either chamber, is a prime sponsor and those after it
    # co-sponsors ("Senators Guenther, ...; Representatives ..., Weiers: Senators Aguirre, ...", 2001 SJR1001); with no
    # colon all are prime sponsors, as the journals' colon-less heads are (journal_sponsors, bill_histories): 2003
    # HB2004's lone "Representative Gray L" is "Prime (1st Signer)" on apps.azleg.gov (the validator's round 54). A
    # note after a name ("Weason (with permission of Rules)") is no name's.
    text = re.sub(r"\s*\([^()]{0,80}\)", "", m.group(1))
    # a chamber's title within the list starts that chamber's names: "..., Miranda B, Senator Garcia: Representatives
    # Aguirre A, ..., Senators Brotherton, Hale, Miranda, Rios" (2006 HB2631), not a House sponsor "Senator Garcia"
    # and three more House "Hale", "Miranda", "Rios"
    text = re.sub(r"\s*(?:,|\band\b)?\s*\b(?=(?:Senators?|Representatives?)\s)", "; ", text)
    colon, past = ":" in text, False
    for part in text.split(";"):
        part = part.strip()
        cm = re.match(r"(?i)(Senators?|Representatives?)\s+(.*)$", part)
        if not cm:
            continue
        chamber = "senate" if cm.group(1).lower().startswith("sen") else "house"
        rest = cm.group(2)
        if colon and not past and ":" in rest:
            groups = [("prime", rest.split(":", 1)[0]), ("cosponsor", rest.split(":", 1)[1])]
            past = True
        else:
            groups = [("cosponsor" if past else "prime", rest)]
        for role, names in groups:
            for name in re.split(r",|:|\band\b", names):
                name = name.strip(" .")
                if name and len(name) < 40 and _is_name(name):
                    out.append({"name": name, "role": role, "chamber": chamber})
    return out


def read_session(folder: Path, urls: dict[str, str]) -> list[dict]:
    bills = folder / "bills"
    if not bills.is_dir():
        return []
    rows: dict[str, list[dict]] = {}
    for p in sorted(bills.iterdir()):
        if m := _OVERVIEW.match(p.name):
            bill = m.group(1).upper()
            got = from_overview(bill_texts.html_text(_read_page(p)))
            chamber = "house" if bill.startswith("H") else "senate"
            if got:
                rows[bill] = [{**g, "chamber": chamber, "source": "status overview", "url": urls.get(str(p))} for g in got]
    # the introduced version as HTML, else as a PDF's text layer (2003-2006 posted many only as PDF: 2006 HB2824's
    # Farnsworth and Gorman had no sponsor row, as the validator's round 56 found)
    for p in sorted(bills.iterdir(), key=lambda p: (p.suffix.lower() == ".pdf", p.name.lower())):
        if (m := _INTRODUCED.match(p.name)) and m.group(1).upper() not in rows:
            if p.suffix.lower() == ".pdf":
                import pymupdf

                try:
                    text = "".join(str(page.get_text()) for page in pymupdf.open(p))
                except Exception as e:  # one unreadable file is not the session's
                    print(f"{p}: {e}", file=sys.stderr)
                    continue
            else:
                text = bill_texts.html_text(_read_page(p))
            got = from_introduced(text, m.group(1))
            if got:
                rows[m.group(1).upper()] = [{**g, "source": "introduced text", "url": urls.get(str(p))} for g in got]
    return [{"measure": b, **r} for b in sorted(rows) for r in rows[b]]


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    # a file fetched from azleg.gov itself (no Wayback capture) cites its own address
    return bill_texts.wayback_urls(
        lambda line: '"wayback_url"' in line and re.search(r"[op]\.(?:htm|pdf)\b", line, re.I), log, live=True
    )


def render(slug: str, year: int, rows: list[dict], folder: str) -> str:
    fm = {"kind": "status-sponsors", "session": slug, "year": year, "version": 1,
          "source": f"azleg.gov's bill status overviews and introduced bills ({folder}, as the bill-text crawl saved them)",
          "measures": len({r["measure"] for r in rows}), "sponsors": len(rows)}  # fmt: skip
    out = [frontmatter.dump(fm), "",
           "Each bill's sponsors as azleg.gov printed them at the time (`azlex_tools.bill_status.bill_status_sponsors`): the status "
           "overview's names with their roles (prime, co-sponsor), else the introduced bill's \"Introduced by\" names "
           "(the names before its colon prime, those after it co-sponsors). Names as printed.", "",
           "| measure | sponsor | chamber | role | source | url |", "|---|---|---|---|---|---|"]  # fmt: skip
    for r in rows:
        out.append(f"| {r['measure']} | {r['name']} | {r['chamber']} | {r['role']} | {r['source']} | {r['url'] or ''} |")
    return "\n".join(out) + "\n"


_ROW = re.compile(r"^\| ([A-Z]+\d+) \| ([^|]+) \| (house|senate) \| (prime|cosponsor|sponsor) \| ([^|]+) \| ([^|]*) \|$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    fm, body = frontmatter.read(path)
    rows = [{"measure": m[1], "name": m[2].strip(), "chamber": m[3], "role": m[4], "source": m[5].strip(),
             "url": m[6].strip() or None} for line in body.splitlines() if (m := _ROW.match(line))]  # fmt: skip
    return fm, rows


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        render=render,
        out_name=OUT_NAME,
        max_legislature=47,
        also=frozenset({(57, "2", "R")}),
        urls=_urls,
        describe=lambda rows: (
            f"{len({r['measure'] for r in rows})} measures, {len(rows)} sponsors {sorted({r['source'] for r in rows})}"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
