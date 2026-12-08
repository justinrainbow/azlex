"""The staff's fact sheets of 1999-2006's bills, as azleg.gov posted them and the bill-text crawl saved them
(``data/research/legtext/files/<NN>leg_<n><R|S>/summary/``): one for each stage a bill reached, in each chamber
("For Committee on COMMERCE", "Caucus and COW", "As Passed the House", "As Transmitted to the Governor"), written
beside each session as ``bill-summaries.md`` (one JSON object a line).

The file's name gives the chamber (h, s), the bill and the stage ("h.hb2001.com.htm": the House's, HB2001, for the
Commerce committee; "h.hb2111_04-09-05_astransmittedtogovernor.doc.htm": dated, as transmitted to the Governor). The
text is kept whole, cleaned of the site's links; the title is the one the sheet prints where it is found. Staff's
words, not the bill's (the release approves staff summaries, 2026-10-28).

    uv run python -m azlex_tools.bill_status.bill_status_summaries data/research/legtext/files --root ars --write
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_texts

OUT_NAME = "bill-summaries.md"
_FILE = re.compile(rf"^(?P<ch>[hs])\.(?P<bill>(?:{bill_texts.MEASURE} ?)?\d{{4}})(?P<rest>.*?)(?:\.doc)?\.html?$", re.I)
# A sheet named by the number alone ("s.2002hcr.fin.htm", "s.1001scm_fin.doc.htm") prints the measure's type after it:
# the three-letter types may run straight into the committee ("s.2001hcmed", "s.1001scmnrae_revised"); the two-letter
# ones are read only before a separator, or one revision letter and a separator ("s.1001sm-c.gr", "s.1001sr_strikermemo"),
# so a committee ("s.2002hea", "s.1001str.ed") is never read as one. With no type it is the chamber's bill.
_FAMILY = {"1": ("SCR", "SJR", "SCM", "SB", "SM", "SR"), "2": ("HCR", "HJR", "HCM", "HB", "HM", "HR")}
_HEAD_REF = re.compile(r"\b([HS])\s*\.\s*(B|C\s*\.\s*R|J\s*\.\s*R|C\s*\.\s*M|M|R)\s*\.\s*(\d{4})\b")
_NAV = re.compile(r"\n\s*Bills \|.*$", re.S)
# The title is read only where the sheet prints it under the bill's own heading; a committee cell ("Assigned to ++ GES &
# FIN ++"), a status label ("++ REVISED ++", "Current Status", "Provisions:") or a heading in the text is never taken,
# and a sheet with no such heading has none. The bill's reference: "H.B. 2575", "HB\n2584", "S.C.R. 1005", "House Bill 2084".
_REF = (
    r"(?:(?:House|Senate)\s+(?:Bill|Concurrent\s+Resolution|Joint\s+Resolution|Concurrent\s+Memorial|Memorial|Resolution)"
    r"\s+\d{4}|[HS]\s*\.?\s*(?:B|C\s*\.?\s*R|J\s*\.?\s*R|C\s*\.?\s*M|M|R)\s*\.?\s*\d{4})"
)
_MARK = r"(?:\+\+|~~)"
_LABEL = (
    r"(?i:(?:AS\s+PASSED\s+(?:BY\s+)?(?:THE\s+)?(?:SENATE|HOUSE)|FOR\s+(?:COMMITTEE|CAUCUS\s*(?:&|AND)\s*FLOOR(?:\s+ACTION)?)"
    r"|(?:SECOND\s+|THIRD\s+|VETOED\s+)?(?:FINAL\s+)?(?:CORRECTED\s+)?(?:REVISED|CORRECTED|AMENDED|FINAL))\b)"
)
# The Senate's fact sheet, 1997-2006: "FACT SHEET FOR H.B. 2575 ++ theme parks; infrastructure revenue sources Purpose ++",
# past a label printed between ("FACT SHEET FOR S.B. 1004 FOR COMMITTEE ++ adult adoption ++", "... ++ REVISED ++ AHCCCS;")
_SENATE = re.compile(
    rf"FACT\s+SHEET\s+FOR\s+(?:{_REF}(?:\s*/\s*{_REF})*|\d{{4}})\b(?:\s*{_MARK}|\s*{_LABEL})*\s*(?P<t>.{{3,300}}?)"
    rf"\s*(?:{_MARK}|Purpose\b|Background\b|Provisions\b|$)",
    re.S,
)
# The House's, 1997-2000: "Bill Summary for HB 2098 / military airports; baseline study / Sponsors: ...",
# "Abstract for HB 2135 / (detoxification; behavioral heath services)", "Summary of HB2651", "Summary for House Bill 2084"
_HOUSE_OLD = re.compile(
    rf"(?:^|\n)\s*(?:Bill\s+)?(?:Summary|Abstract)(?:\s+(?:for|of))?\s+(?:{_REF}|\d{{4}})\b[ \t]*\n(?P<t>.{{3,300}})", re.I | re.S
)
# The House's, 2000-2006: "House of Representatives / HB / 2584 / state construction projects; / bonds; insurance. / Sponsors:"
_HOUSE_NEW = re.compile(
    rf"(?:\A|\n)\s*\w?(?:House\s+)?House\s+of\s+Representatives\s*\n(?:[^\n]{{1,40}}\n)?\s*(?:{_REF}|\d{{4}})\b[^\n]*\n"
    rf"(?P<t>.{{3,300}})",
    re.I | re.S,
)
# A Senate memo's subject: "Re: ++ Strike Everything Amendment to S.B. 1193 (school resources; technical correction)",
# "SUBJECT: ++H.B. 2321 - JPs; qualifications", "... to S.B. 1409, relating to full-day kindergarten; expansion___"
_SUBJECT = rf"(?:^|\n)\s*(?-i:Re|RE|SUBJECT|Subject)\b\s*:?\s*(?:{_MARK}\s*)*[^(+~]{{0,120}}?{_REF}"
_MEMO = re.compile(rf"{_SUBJECT}\s*\((?P<t>[^)]{{3,200}})\)", re.S | re.I)
_MEMO_AFTER = re.compile(
    rf"{_SUBJECT}(?:\s*[-,;:]+\s*|\s+)(?:relat(?:ing|ed)\s+to\s+|now\s*:\s*)?(?P<t>[^(+~_]{{3,200}}?)"
    rf"\s*(?:\(\s*now\b|{_MARK}|Purpose\b|_{{3}}|\n\s*\n|$)",
    re.S | re.I,
)
_SPONSOR = re.compile(
    r"(?:^|\n)\s*(?:Sponsor|Introduced\s+by|Sponsored\s+by)|\s(?:Sponsors?\s*:|Introduced\s+by|Sponsored\s+by)", re.I
)
_NOW = re.compile(r"\(?\s*(?:\bnow|\bS/E)\s*[:;]", re.I)
_ORD = r"(?:\d+\s*(?:st|nd|rd|th)|First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth)"
_LEAD = re.compile(
    rf"^\s*(?:\([^)]*\bsubstituted\b[^)]*\)|{_ORD}\s+(?:Regular|Special)\s+Session(?:\s*,?\s*(?:of\s+the\s+)?{_ORD}\s+Legislature)?)\s*",
    re.I,
)
_NOT_TITLE = re.compile(
    rf"(?i)^summary\b|strike[- ]everything|^[\d\W]+$|^(?:purpose|provisions|background|now|adopted|dated|as\s+amended)\b"
    rf"|{_LABEL}|{_REF}"
)
_DATED = re.compile(r"_(\d{2})-(\d{2})-(\d{2})_")


def _stage(rest: str) -> tuple[str | None, str | None]:
    """The stage's label and its date where the file's name prints one: ".com" -> ("com", None),
    "_04-09-05_astransmittedtogovernor" -> ("astransmittedtogovernor", "2005-04-09")."""
    date = None
    if m := _DATED.search(rest):
        date = bill_texts.mdy(m.group(1), m.group(2), m.group(3))
        rest = rest[m.end() :]
    return re.sub(r"^[._\s]+", "", rest).lower() or None, date


def measure_of(number: str, rest: str, text: str = "") -> tuple[str, str]:
    """The measure a sheet named by its number alone is on, and the rest of the name after the measure's type. The number
    gives the chamber (House measures are numbered from 2001, the Senate's from 1001); the type is the one the name prints
    after the number ("2002", "hcr.fin" -> ("HCR2002", ".fin")), else the one the sheet's head prints for that number in
    that chamber ("STRIKE EVERYTHING MEMORANDUM H.C.M. 2003"; a head's "S.B. 2014" is a slip for H.B.), else the bill."""
    family = _FAMILY.get(number[:1], _FAMILY["1"])
    for t in family:
        tt = t.lower()
        pat = rf"^[._ -]?{tt}(?=[._ -]|$|[a-z][._ -]|[a-z]$)" if len(t) == 2 else rf"^[._ -]?{tt}"
        if m := re.match(pat, rest, re.I):
            return t + number, rest[m.end() :]
    for t in family:  # once, the type ends the name: "s.1014fr.scr"
        if m := re.search(rf"[._ -]{t.lower()}$", rest, re.I):
            return t + number, rest[: m.start()]
    for m in _HEAD_REF.finditer(text[:1500]):
        t = (m.group(1) + re.sub(r"[\s.]", "", m.group(2))).upper()
        if m.group(3) == number and t in family:
            return t + number, rest
    return family[3] + number, rest


def clean(text: str) -> str:
    text = _NAV.sub("", text).replace("�", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _house_title(t: str, need_sponsor: bool) -> str | None:
    """The lines a House sheet prints between the bill's heading and its sponsors; with no sponsors' line, the first line
    (the 2000-2006 layout always prints one). Of "surplus lines insurance (now: tobacco products; ...)" the title it was
    introduced with; of "(now: vital records ...)" alone, the one it bears now."""
    if s := _SPONSOR.search(t):
        t = t[: s.start()]
    elif need_sponsor:
        return None
    else:
        lines = [x for x in t.split("\n") if x.strip()]
        out: list[str] = []
        for x in lines:
            out.append(x)
            if x.strip() not in "()":
                break
        if len(lines) > len(out) and lines[len(out)].strip() == ")":
            out.append(")")
        t = "\n".join(out)
    if n := _NOW.search(t):
        t = t[: n.start()] if re.search(r"[a-z]{3}", t[: n.start()]) else t[n.end() :].rstrip(" )\n")
    return t


def title_of(text: str) -> str | None:
    """The bill's title as the sheet prints it under the bill's heading ("FACT SHEET FOR H.B. 2575 ++ theme parks;
    infrastructure revenue sources", "Abstract for HB 2135 (detoxification; ...)", a memo's "Re: ... to S.B. 1193 (school
    resources; technical correction)"), else None: never a committee's cell or a status label."""
    head = re.sub(rf";\s*{_MARK}\s*{_MARK}\s*", "; ", text[:3000])  # "collective bargaining; ++ ++public safety employees"
    for pat in (_SENATE, _HOUSE_OLD, _HOUSE_NEW, _MEMO, _MEMO_AFTER):
        if not (m := pat.search(head)):
            continue
        t = m.group("t")
        if pat is _HOUSE_OLD or pat is _HOUSE_NEW:
            if (h := _house_title(t, pat is _HOUSE_NEW)) is None:
                continue
            t = h
        elif pat is _MEMO_AFTER and not re.match(r"[a-z]|[^;]*;", t.strip()):
            continue  # a subject's words that are not a title: "... to S.B. 1177 Adopted by the Senate Finance Committee"
        elif n := _NOW.search(t):
            t = t[: n.start()]
        t = _LEAD.sub("", re.sub(_MARK, " ", t))
        t = re.sub(r"^\s*\(?\s*short\s+title\b\s*:?", "", t, flags=re.I)
        t = re.sub(r"\s+", " ", t).strip(" .:;,*→")
        t = re.sub(r"\)\s*(?:short\s+)?title$", ")", t, flags=re.I)
        t = re.sub(r"^\(\s*(.*?)\s*\)$", r"\1", t)
        if t.count("(") != t.count(")"):
            t = t.strip("()")
        t = t.strip(" .:;,*→")
        return t if 3 < len(t) < 200 and not _NOT_TITLE.search(t) else None
    return None


def read_session(folder: Path, urls: dict[str, str]) -> list[dict]:
    d = folder / "summary"
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir()):
        m = _FILE.match(p.name)
        if not m:
            continue
        text = clean(bill_texts.html_text(p.read_text(errors="replace")))
        if len(text) < 80:
            continue
        bill, rest = m.group("bill").upper().replace(" ", ""), m.group("rest")
        if bill[:1].isdigit():  # "s.1001jud", "s.2002hcr.fin": the Senate's sheets name the measure by its number
            bill, rest = measure_of(bill, rest, text)
        stage, date = _stage(rest)
        out.append({"chamber": "house" if m.group("ch").lower() == "h" else "senate", "bill": bill, "stage": stage,
                    "date": date, "title": title_of(text), "text": text, "file": p.name, "url": urls.get(str(p))})  # fmt: skip
    return out


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    return bill_texts.wayback_urls(lambda line: '"folder": "summary"' in line, log)


def render(slug: str, year: int, rows: list[dict], folder: str) -> str:
    fm = {"kind": "bill-summaries", "session": slug, "year": year, "version": 1,
          "source": f"azleg.gov's staff fact sheets ({folder}, as the bill-text crawl saved them)",
          "summaries": len(rows), "bills": len({r["bill"] for r in rows})}  # fmt: skip
    out = [frontmatter.dump(fm), "",
           "The staff's fact sheets azleg.gov posted for the session's bills (`azlex_tools.bill_status.bill_status_summaries`), one "
           "for each stage a bill reached in each chamber: staff's words, not the bill's. One JSON object a line.", ""]  # fmt: skip
    for r in sorted(
        rows, key=lambda r: (r["bill"][:1], int(re.sub(r"\D", "", r["bill"]) or 0), r["chamber"], r["date"] or "", r["file"])
    ):
        out.append(json.dumps(r, ensure_ascii=False))
    return "\n".join(out) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    fm, body = frontmatter.read(path)
    return fm, [json.loads(line) for line in body.splitlines() if line.startswith("{")]


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        render=render,
        out_name=OUT_NAME,
        max_legislature=47,
        urls=_urls,
        describe=lambda rows: (
            f"{len(rows)} fact sheets on {len({r['bill'] for r in rows})} bills, {sum(1 for r in rows if r['title'])} titled"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
