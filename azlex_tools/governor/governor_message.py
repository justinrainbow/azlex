"""The governor's message to the legislature (from the 1980s "The State of the State"), as the Session Laws print it.

Most volumes from 1929 on print the governor's address that opened the session among the front pages: "Message of
the Governor" (1929), "Governor's Message" (1950s–70s), "Opening Message of Governor Wesley Bolin" (1978) and
"State of the State" (from the 1980s). A message begins on the page whose first lines carry one of those headings
and runs until a page opens with something else the volumes print (the acts' first chapter, the order of acts, the
chapter–bill tables, the index), or another message. Its text is the pages' OCR, the running heads and page numbers
taken off, written per session as ``governor-message.md`` with the heading as printed, the governor and the date
where the heading gives them. A session whose volumes print none may have its message from the copy the Arizona
Memory Project holds on its own (``azlex_tools.governor.message_pdf``); this module leaves that file in place.

    uv run python -m azlex_tools.governor.governor_message [--root ars] [--year 2017 ...]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter

VERSION = 1
OUT_NAME = "governor-message.md"
FRONT = 200  # the message stands among the first pages of a volume
MAX_PAGES = 60  # the longest, 1931's, runs to some 45 pages

HEADING = re.compile(
    r"(?:opening|annual|biennial|legislative|special|supplemental|budget|tax|governor['’]?s?|governors)\s+message"
    # not "the Secretary of State of the State of Arizona" in a memorial's lines (1981's 1st and 2nd special sessions)
    r"|message\s+of\s+(?:the\s+)?governor|state\s+of\s+the\s+state(?!\s+of\b)|governor['’]?s\s+address"
    # "MESSAGE / of / PAUL FANNIN / Governor of Arizona" (1957, 1961: the opening message, before a budget or a
    # supplemental message)
    r"|^\W*message\s+of\s+(?:(?:Mc|Mac|De)?[A-Z][\w.'’-]*\s+){1,4}governor\b",
    re.I,
)
# an act's running head: "Ch. 4, § 1 51st LEGISLATURE", "SECOND REGULAR SESSION—1978 Ch. 6", "CH - 3, 4"
ACT_HEAD = re.compile(
    r"^\W*(?:CH\s*[-.]\s*[\dIil]|Ch\.?\s*\d)|\bCh\.?\s*\d+\s*(?:,\s*§.*)?$|^\W*CHAPTER\s+\d+\s*$"
    r"|LEGISLATURE\s*$|SESSION\s+LAWS",
    re.I,
)
# what opens the page after a message
NEXT = re.compile(
    r"^\W*(?:CHAPTER\s+\d+\b|ORDER\s+OF\s+ACTS|CHAPTER\W{1,3}BILL|BILL\W{1,3}CHAPTER|TABLE\s+OF\s+CONTENTS"
    r"|INDEX|AUTHENTICATION|MEMBERS\s+OF\s+THE|(?:SENATE|HOUSE)\s+LEADERSHIP|ARIZONA\s+ELECTED"
    r"|A\s+PROCLAMATION|PROCLAMATION|EXECUTIVE\s+ORDER|VETO|GENERAL\s+LAWS|LAWS\s+OF\s+ARIZONA\s*$"
    r"|(?:SENATE|HOUSE)\s+(?:MEMORIAL|BILL|CONCURRENT|JOINT|RESOLUTION)|MEMORIALS?\s*$|RESOLUTIONS?\s*$"
    r"|CODES\W|ARIZONA\s+STATE\s+SENATE|HOUSE\s+OF\s+REPRESENTATIVES\s*$|OFFICERS\s*$|OFFICIALS\b"
    # a roster's column heads: "County / Apache / Cochise" (1963 2nd SS, the Senate's members after the message)
    r"|.*\bOFFICIALS\s*$|U\.\s*S\.\s+DISTRICT|[A-Z]+\s+COUNTY\s*$|COUNTY[ \t]*(?:\n|$)"
    r"|\d{4}\s+ACTS\s+OF|ACTS,?\s+RESOLUTIONS|ACTS\s*$|MEMORIALS\s+AND\s+RESOLUTIONS)",
    re.I,
)
# "GOVERNOR JANICE K. BREWER", "GOVERNOR JANE DEE HULL'S STATE OF THE STATE": a name in capitals on the line
GOVERNOR = re.compile(r"\bGOVERNOR\s+((?:(?:Mc|Mac|De)?[A-Z][A-Z.’'-]*\s+){1,3}(?:Mc|Mac|De)?[A-Z][A-Z’'-]+)(?=['’]S\b|\s*$|,)")
NAME_LINE = re.compile(r"^\s*((?:(?:Mc|Mac|De)?[A-Z][A-Z.’'-]*\s+){1,3}(?:Mc|Mac|De)?[A-Z][A-Za-z’'-]+)\s*$")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = re.compile(rf"\b({MONTHS}),?\s+(\d{{1,2}}),?\s+(\d{{4}})", re.I)  # also "NOVEMBER, 27, 1967"
RUNNING = re.compile(
    r"^\s*(?:[ivxlcdmIVXLCDM]+|\d{1,4})\s*$|^\s*(?:(?:[ivxlcdmIVXLCDM]+|\d{1,4})\s+)?(?:LAWS\s+OF\s+ARIZONA|[A-Z\s’']*MESSAGE[A-Z\s]*)?"
    r"(?:\s+(?:[ivxlcdmIVXLCDM]+|\d{1,4}))?\s*$"
)


def _lines(body: str) -> list[str]:
    return [l for l in body.splitlines() if l.strip()]


def messages(vol_dir: Path, first: int = FRONT) -> list[list[Path]]:
    """The pages of each message in a volume, in order."""
    pages = sorted((vol_dir / "pages").glob("p*.md"))[:first]
    out, cur, cur_title = [], None, None
    for p in pages:
        body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))[1]
        top = " ".join(_lines(body)[:6])
        starts = (
            bool(HEADING.search(top))
            and not re.search(r"\bCONTENTS\b", body, re.I)
            and not re.search(r"\bveto|GOVERNOR['’]?S\s+MESSAGES", top, re.I)
        )  # the plural heads the veto letters
        title = _norm(cast(re.Match[str], HEADING.search(top)).group(0)) if starts else None
        if starts and cur is not None and title != cur_title and _title_only(cur):
            # the message's title page ("GOVERNOR’S / MESSAGE"), then its first page under its own heading ("MESSAGE /
            # of / PAUL FANNIN / Governor of Arizona", 1961): one message
            cur.append(p)
            cur_title = title
        elif starts and (cur is None or title != cur_title):  # a running head repeating the heading continues it
            cur, cur_title = [p], title
            out.append(cur)
        elif cur is not None:
            head = _lines(body)[:3]
            # (not an act's running head under a title page: "MESSAGE TO THE 26TH ARIZONA LEGISLATURE" (1963 1st SS),
            # "PRESENTED TO THE LEGISLATURE / BY / GOVERNOR JACK WILLIAMS" (1967 1st SS) open the message's text)
            act_head = not _title_only(cur) and any(ACT_HEAD.search(l) for l in head)
            if NEXT.match("\n".join(head[:2])) or act_head or len(cur) >= MAX_PAGES:
                cur = None
            elif _lines(body) and not body.strip().startswith("*(no text"):
                cur.append(p)
                if _signed(body):  # "Respectfully submitted, GEO. W. P. HUNT, Governor." ends it (1931)
                    cur = None
    return out


TITLE_PAGE = 300  # a message's first page with fewer characters is its title page only ("GOVERNOR'S / MESSAGE")
_PROSE = re.compile(r"(?:\b[a-z][a-z’']*[\s,;]+){4}[a-z]")  # five words of a sentence on a line


def _title_only(pages: list[Path]) -> bool:
    """Whether a message's pages so far are its title page alone, with perhaps a picture's OCR noise after it ("fin ie
    ans Le / 5 Homans RTs VIE", 1967 2nd SS): few characters, no sentence."""
    text = "\n".join(_clean(frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))[1]) for p in pages)
    return len(text) < TITLE_PAGE and not any(_PROSE.search(l) for l in text.splitlines())


# the signature: "GEO. W. P. HUNT, Governor." on one line, or the name on the line above "Governor"
SIGNED = re.compile(r"^\s*((?:(?:Mc|Mac|De)?[A-Z][A-Z.’'-]*\s+){1,4}(?:Mc|Mac|De)?[A-Z][A-Za-z’'-]+),\s*Governor\.?\s*$", re.M)


def _signed(body: str) -> bool:
    lines = _lines(body)
    return bool(SIGNED.search(body)) or any(
        re.fullmatch(r"\s*Governor\.?\s*", lines[i]) and NAME_LINE.match(lines[i - 1]) for i in range(1, len(lines))
    )


def _norm(s: str) -> str:
    return re.sub(
        r"[^a-z]",
        "",
        s.lower().replace("governors", "governor").replace("governor's", "governor").replace("governor’s", "governor"),
    )


def _clean(body: str) -> str:
    """A page's text without its running head and page number."""
    lines = body.strip().splitlines()
    while lines and (not lines[0].strip() or RUNNING.match(lines[0])):
        lines.pop(0)
    while lines and (not lines[-1].strip() or RUNNING.match(lines[-1])):
        lines.pop()
    return "\n".join(lines).strip()


def describe(pages: list[Path]) -> dict:
    """The heading as printed, from the message's first page; the governor and the date from it, or from the page
    after it where the first is a title page only."""
    body = frontmatter.load(pages[0].read_text(encoding="utf-8", errors="replace"))[1]
    top = _lines(body)[:12]
    head = " ".join(top[:6])
    m = HEADING.search(head)
    title = next((l.strip() for l in top if HEADING.search(l)), m.group(0) if m else None)
    for k in range(1, len(pages)):  # a title page, then the page that names the governor and the day
        if not _title_only(pages[:k]):
            break
        top = top + _lines(frontmatter.load(pages[k].read_text(encoding="utf-8", errors="replace"))[1])[:12]
    name = None
    for i, line in enumerate(top):
        g = GOVERNOR.search(line.strip())
        if g:
            name = g.group(1)
            break
        if (
            re.fullmatch(r"\s*(?:of|OF)\s*", line)
            and i + 1 < len(top)
            and NAME_LINE.match(top[i + 1])
            and not HEADING.search(top[i + 1])
            and not re.search(r"GOVERNOR|LEGISLATURE|SESSION|STATE", top[i + 1])
        ):
            name = cast(re.Match[str], NAME_LINE.match(top[i + 1])).group(1)  # "MESSAGE / of / ERNEST W. McFARLAND"
            break
    name = re.sub(r"['’]S$", "", name) if name else None  # "JANE DEE HULL'S STATE OF THE STATE"
    if name and re.search(r"\b(?:OF|THE|STATE|AND|TO|LEGISLATURE|SESSION|REGULAR|FIRST|SECOND)\b", name):
        name = None
    year = next((int(x) for x in pages[0].parts if re.fullmatch(r"(?:19|20)\d{2}", x)), None)
    dates = list(DATE.finditer(" ".join(top)))  # a date of the session's year: "January 10 1994" may be last year's
    d = next((x for x in dates if year and int(x.group(3)) == year), dates[0] if dates else None)
    from azlex_tools.people.committees import slug_from_heading

    named = re.search(
        r"(\b[A-Z][a-z]+(?:-[A-Za-z]+)?)\s+Legislature,?\s*\n?\s*([A-Z][a-z]+)\s+(Regular|Special)\s+Session", "\n".join(top)
    )
    named = slug_from_heading(f"{named.group(1)} Legislature - {named.group(2)} {named.group(3)} Session") if named else None
    return {"title": title, "governor": name, "date": " ".join(d.groups()) if d else None, "session_named": named}


def signature(pages: list[Path]) -> str | None:
    """The governor's name signed under the message: a line of capitals above "Governor", or "NAME, Governor." on
    one line; on the last page that carries one."""
    for page in reversed(pages):
        body = frontmatter.load(page.read_text(encoding="utf-8", errors="replace"))[1]
        lines = _lines(body)
        for i in range(len(lines) - 1, 0, -1):
            if re.fullmatch(r"\s*Governor\.?\s*", lines[i], re.I) and NAME_LINE.match(lines[i - 1]):
                return cast(re.Match[str], NAME_LINE.match(lines[i - 1])).group(1)
        if m := list(SIGNED.finditer(body)):
            return m[-1].group(1).strip()
    return None


def governor_of(session_dir: Path) -> str | None:
    """The governor the officials list names, this session's, or else another of the legislature's (the same year's
    first): special sessions seldom print the list."""
    from azlex_tools.people import officials

    leg = session_dir.name.split("-legislature")[0]
    others = sorted(
        session_dir.parent.parent.glob(f"*/{leg}-legislature*"),
        key=lambda d: (d != session_dir, d.parent != session_dir.parent, d.name),
    )
    for d in others:
        off = d / officials.OUT_NAME
        if off.exists():
            name = next((o["name"] for o in officials.load_session(off) if o["office"] == "Governor"), None)
            if name:
                return name
    return None


def render(session_dir: Path, msgs: list[list[Path]], governor_fallback: str | None = None) -> str:
    first = describe(msgs[0])
    signed = None if first["governor"] else signature(msgs[0])
    gov, source = (
        (first["governor"], "heading")
        if first["governor"]
        else (signed, "signature")
        if signed
        else (governor_fallback, "officials")
        if governor_fallback
        else (None, None)
    )
    fm = {
        "kind": "governor-message",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "title": first["title"],
        "governor": gov,
        "governor_from": source,
        "date": first["date"],
        "messages": len(msgs),
        # the session the heading names, where it is not the volume's ("Forty-first Legislature, Second Regular
        # Session" in the 1995 volume): the message was given to that session
        "session_named": first["session_named"] if first["session_named"] not in (None, session_dir.name) else None,
        "source_pages": [f"{p.parent.parent.name}/{p.stem}" for m in msgs for p in m],
    }
    out = [
        frontmatter.dump(fm),
        "The governor's message to the legislature as the session's Session Laws print it, from the pages' OCR "
        "(`azlex_tools.governor.governor_message`). Quote it sparingly and check figures against the page.",
        "",
    ]
    for i, m in enumerate(msgs):
        d = describe(m)
        if len(msgs) > 1:
            out += [f"## {d['title'] or 'Message'}", ""]
        for p in m:
            body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))[1]
            out += [f"<!-- {p.parent.parent.name}/{p.stem} -->", "", _clean(body), ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    args = ap.parse_args(argv)
    for s in sorted(args.root.glob("*/*-session*")):
        if not s.is_dir() or not s.parent.name.isdigit() or (args.year and int(s.parent.name) not in args.year):
            continue
        msgs = [m for vol in sorted(s.glob("session-laws*")) for m in messages(vol)]
        if not msgs:
            from azlex_tools.governor import message_pdf

            # a file an earlier run wrote is stale; one read from the message printed on its own
            # (azlex_tools.governor.message_pdf) is not this module's to remove
            if not message_pdf.written_here(s / OUT_NAME):
                (s / OUT_NAME).unlink(missing_ok=True)
            continue
        fallback = governor_of(s)
        text = render(s, msgs, fallback)
        from azlex_tools.governor import message_pdf

        if message_pdf.written_here(s / OUT_NAME):
            # the volume's message was a stub or none, replaced from Arizona Memory's item (message_pdf.REPLACE_STUB_UNDER),
            # or message_pdf merges the session (message_pdf.MERGE: the item's message with the volume's others): the file
            # stays message_pdf's. The volume read again, however much better, may hold less than the item: 1972's prints
            # the budget message only, the journal's item the opening message; 1935's prints no date, the item's January 14
            continue
        (s / OUT_NAME).write_text(text, encoding="utf-8")
        d = describe(msgs[0])
        print(
            f"{s.parent.name} {s.name}: {len(msgs)} message(s), {sum(map(len, msgs))} pages, "
            f"governor {d['governor'] or signature(msgs[0]) or fallback}, {d['title']!r}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
