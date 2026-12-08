"""The roll calls' counts as the journals' histories of bills print them, a check on the floor votes read from the day
pages (``journal_votes``, ``floor-votes.md``).

Each entry of a history of bills (``journal_chapters``) lists the bill's roll calls with their counts, and often the
page they stand on, in one of three forms::

    1-30 Third Reading, passed, 58 ayes, 1 nay, 1 not voting ............ 128       (House, 1957-80)
    2/8 Third reading, passed, ayes 24, noes 1, not voting 3 ..............         (Senate, 1957-96)
    Third Reading--passed amended, 45- 10- 5                                        (House, 1981-96)

and the other chamber's votes on it ("Received from Senate, passed 27 ayes, 1 not voting", "Passed by House on
final reading, ayes 42, noes 2, not voting 6", "Senate passed amended, 29-0-1"). Each line is read as the chamber
that voted, the counts (yes, no, and not voting with the excused and absent), and the page where printed.

A history line is matched to the floor votes of that chamber, session and bill: one with the same counts confirms
it; else the one on its page (or the facing page), or the only one of the bill, differs. The votes no line matched
and the lines no vote matched are counted. No vote is changed: each session's confirmed and differing votes are
written beside it as ``floor-vote-history.md`` with a note, which the index sets as ``floor_votes.history_check``.

    uv run python -m azlex_tools.journals.journal_tallies data/research/azmemory_manifest/manifest_2026-11-19.tsv --root ars \\
        --report data/review/journal_tallies_<date>.md
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.journals import journal_chapters as jc

OUT_NAME = "floor-vote-history.md"

# "58 ayes, 1 nay, 1 not voting", "27 ayes", "ayes 24, noes 1, not voting 3", "45- 10- 5", "'59- -0- 1"
_HOUSE_FORM = re.compile(
    r"(\d{1,2})\s*ayes?\b(?:,?\s*(\d{1,2})\s*(?:nays?|noes)\b)?((?:,?\s*\d{1,2}\s*(?:not\s*vot\w*|absent|excused))*)", re.I
)
_SENATE_FORM = re.compile(
    r"\bayes,?\s*(\d{1,2})\b(?:,?\s*(?:noes|nays?),?\s*(\d{1,2})\b)?((?:,?\s*(?:not\s*vot\w*|absent|excused),?\s*\d{1,2}\b)*)",
    re.I,
)
_TRIPLE = re.compile(r"(?<![\d/-])(\d{1,2})\s*-\s*-?\s*(\d{1,2})\s*-\s*-?\s*(\d{1,2})(?![\d/-])")
# the last number after the dot leaders: the page ("... 128", "... 550, 551", "....... 304")
_PAGE = re.compile(r"(?:[.·…_\s]{3,}|\s)(\d{1,4})(?:\s*[,-]\s*\d{1,4})?\s*$")
_DATE = re.compile(r"^\s*\d{1,2}[/-]\d{1,2}\s+")
_VOTE_WORDS = re.compile(r"(?i)reading|passage|passed|adopted|concurred|failed|vote|received from")
# the chamber that voted, where the line says (else the journal's own)
_OTHER = re.compile(
    r"(?i)\b(?:(senate|house),?\s+(?:passed|concurred|adopted|failed|refused)|(?:passed|adopted|failed)\s+(?:by|in)\s+(?:the\s+)?(senate|house)"
    r"|received\s+from\s+(?:the\s+)?(senate|house)|(senate|house)\s+final)"
)


def tallies(line: str, year: int | None = None) -> list[tuple[int, int, int, int, int]]:
    """Each (yes, no, not voting with the excused and absent, start, end) a history line prints, in order: a line
    the columns ran together holds two ("Third Reading, passed, 42 ayes, ... Senate passed, 27 ayes, 1 nay"). Given the
    session's year, a date shaped m-d-yy in its year is none ("Passed by House 2-3-63", the 1963 Senate's history)."""
    found = []
    for rx in (_HOUSE_FORM, _SENATE_FORM, _TRIPLE):  # "64 ayes, 15 nays" before "ayes 15"
        for m in rx.finditer(line):
            if any(m.start() < e and s < m.end() for *_, s, e in found):
                continue
            if rx is _TRIPLE:
                y, n, nv = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if year is not None and nv == year % 100 and 1 <= y <= 12 and 1 <= n <= 31 and "-" in m.group(0)[-4:]:
                    continue  # the day: month, day, the session's two-digit year
            else:
                y, n = int(m.group(1)), int(m.group(2) or 0)
                nv = sum(int(x) for x in re.findall(r"\d{1,2}", m.group(3) or ""))
            found.append((y, n, nv, m.start(), m.end()))
    return sorted(found, key=lambda t: t[3])


def tally(line: str) -> tuple[int, int, int] | None:
    """(yes, no, not voting) of the first roll call a history line prints, or None."""
    t = tallies(line)
    return t[0][:3] if t else None


# "House Action: 2/28 received from Senate; ... 3/17 Third reading, passed 60 ayes, ...": the other chamber's
# actions as one paragraph in an entry (the Senate's journals, about 1957-1970), its votes the other chamber's
_ACTION_BLOCK = re.compile(r"^(House|Senate)\s+Action\s*:", re.I)


def voter(line: str, journal: str, block: str | None = None) -> str:
    """The chamber a tally is of: the one the words before it name ("Senate passed", "Passed by House", "Received from
    Senate"), else the "House Action:" paragraph it stands in, else the journal's own."""
    m = _OTHER.search(line)
    who = next((g for g in m.groups() if g), None) if m else None
    return who.lower() if who else block or journal


def seats(chamber: str, year: int) -> int:
    """The chamber's seats: 28 and 80 until the 1966 redistricting, then 30 and 60."""
    if year < 1967:
        return 28 if chamber == "senate" else 80
    return 30 if chamber == "senate" else 60


def placed(chamber: str, total: int, year: int) -> str | None:
    """The chamber a tally of ``total`` members is of: the one named, unless its total fits only the other's seats, or
    is the other's full seats while it is short of the named one's (a Senate tally of 28 the House's history prints as
    its own, 1963 HB73); None where it fits neither, or where a total short of both is nearer the other's (a House
    tally whose counts the OCR lost, "passed, 22- -" in 1962: the total alone does not make it the Senate's)."""
    other = "house" if chamber == "senate" else "senate"
    fits = {c: total <= seats(c, year) for c in (chamber, other)}
    if not fits[chamber]:
        return other if fits[other] else None
    if fits[other] and abs(seats(other, year) - total) < abs(seats(chamber, year) - total):
        return other if total == seats(other, year) else None
    return chamber


# a vote on a motion, an amendment or a reconsideration, which the day-page reader keeps apart from the bill's roll
# calls ("House reconsideration motion passed, 32-20-8", "the Rules amendment to the bill passed on roll call vote")
_OTHER_MOTION = re.compile(r"(?i)reconsider|amendment|\bmotion\b|committee of (?:the )?whole|\bcow\b|conference report|substitut")


def motion(line: str) -> str:
    low = line.lower()
    if _OTHER_MOTION.search(line):
        return "motion"
    if "concur" in low:
        return "concur"
    if "final" in low:
        return "final"
    if "third" in low:
        return "third reading"
    return "other"


def history_tallies(pages: list[tuple[int, str]], year: int, journal: str) -> list[dict]:
    """Each roll call a journal's history of bills prints: bill, the chamber that voted, motion, counts, the page
    printed (None where the column is lost), and the history's page. A tally run over two lines ("..., 4 not" /
    "voting") is joined."""
    out: list[dict] = []
    section, cur, loose, held, block, read = journal.upper(), None, None, None, None, False
    keep = jc.history_pages(pages)
    for page, text in pages:
        if page not in keep:
            cur = held = None
            continue
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if not line:
                continue
            if (s := jc._SECTION.search(line)) and ("HISTORY" in line.upper() or (line.upper() == line and len(line) < 40)):
                section = s.group(1)
            if m := jc._CHAMBER_ALONE.match(line):
                loose = m.group(1)
                continue
            if (m := jc._HEAD.match(line)) or (m := jc._LOOSE_HEAD.match(line)):
                chamber = (m.group(1) if m.re is jc._HEAD else "") or loose or section
                name = jc.bill_name(chamber.upper(), int(m.group(m.re.groups if m.re is jc._LOOSE_HEAD else 2)), year)
                cur, loose, held, block, read = name, None, None, None, False
                continue
            if cur is not None and jc._FIRST_READING.match(line):
                if read:  # a second first reading: the next entry's, its head lost to the OCR
                    cur = held = None
                    continue
                read = True
            if m := jc._OTHER_HEAD.match(line):  # a resolution's or memorial's entry, its votes its own
                cur, loose, held, block, read = jc.other_measure(m), None, None, None, False
                continue
            if not jc._COLUMN.match(line):
                loose = None
            if cur is None:
                continue
            if a := _ACTION_BLOCK.match(line):
                block = a.group(1).lower()
            if held is not None:
                line, held = held + " " + line, None
            if (
                _VOTE_WORDS.search(line)
                and re.search(r"\d", line)
                and re.search(r"(?i)\bnot\s*(?:vot\w*-?)?$|\bnays?,?$|\bnoes,?$", line)
            ):
                held = line  # the tally runs on
                continue
            body = _DATE.sub("", line)
            if not _VOTE_WORDS.search(body) or re.search(r"(?i)standing\s+vote|voice\s+vote", body):
                continue  # a standing vote is no roll call
            found = tallies(body, year)
            for k, (y, n, nv, start, end) in enumerate(found):
                seg = body[(found[k - 1][4] if k else 0) : end]  # the words before these counts, after the last ones
                tail = body[end : found[k + 1][3] if k + 1 < len(found) else len(body)]
                p = _PAGE.search(tail)  # the page after the counts, past the leaders
                chamber = placed(voter(seg, journal, block), y + n + nv, year)
                out.append(
                    {
                        "bill": cur,
                        "chamber": chamber,
                        "motion": motion(seg),
                        "yes": y,
                        "no": n,
                        "nv": nv,
                        "page": int(p.group(1)) if p else None,
                        "year": year,
                        "history_page": page,
                        "line": line,
                    }
                )
    return out


# --- the floor votes ---------------------------------------------------------------


def load_votes(path: Path) -> list[dict]:
    """The roll calls of a ``floor-votes.md`` as the index reads them (``journal_votes.load_session``): chamber, date,
    bill, motion, outcome, page, counts (a tally's printed count, else its names', as ``index_floor_votes`` takes it;
    not voting with the excused and absent) and notes."""
    from azlex_tools.journals import journal_votes

    out = []
    for v in journal_votes.load_session(path)[1]:
        n = collections.Counter()
        for b in v["tallies"]:
            n[b["kind"]] += b["count"] if b["count"] is not None else len(b["names"])
        out.append(
            {
                "chamber": v["chamber"],
                "date": v["date"],
                "bill": re.sub(r"\s", "", v["measure"] or "").upper(),
                "motion": v["motion"],
                "outcome": v["outcome"],
                "page": v.get("page"),
                "yes": n["yes"],
                "no": n["no"],
                "nv": n["not voting"] + n["excused"] + n["absent"],
                "notes": list(v.get("notes") or []) + list(v.get("checks") or []),
            }
        )
    return out


def count_read(vote: dict) -> bool:
    """A vote whose count the reader took from its names where the printed count was garbled ("count read")."""
    return any("count read" in n for n in vote["notes"])


# the floor votes' motions a history line's can be ("final" covers a final reading and a concurrence's final passage)
_MOTIONS = {
    "third reading": {"third reading"},
    "final": {"final reading", "concur", "conference report", "veto override"},
    "concur": {"final reading", "concur", "conference report"},
}


def _same_motion(h: dict, v: dict) -> bool:
    allowed = _MOTIONS.get(h["motion"])
    return allowed is None or v.get("motion") is None or v["motion"] in allowed


def match(lines: list[dict], votes: list[dict]) -> dict:
    """Each history line against the floor votes of its chamber and bill: confirmed (the same counts), differs (the
    vote on its page or facing page, or the bill's only vote there), or no vote; and the votes no line matched."""
    by = collections.defaultdict(list)
    for v in votes:
        by[(v["chamber"], v["bill"])].append(v)
    used: set[int] = set()
    res = []
    for h in lines:
        if h["chamber"] is None:  # more members than either chamber seats: a misread tally, no one's to note
            res.append({**h, "kind": "chamber uncertain", "vote": None})
            continue
        cands = [v for v in by.get((h["chamber"], h["bill"]), []) if id(v) not in used]
        same = [v for v in cands if (v["yes"], v["no"], v["nv"]) == (h["yes"], h["no"], h["nv"])]
        # a tally the history's OCR read in part ("ayes 47, noes 7 NOL VOUNE 6"): what it read agrees, the rest is lost
        part = [v for v in cands if v["yes"] == h["yes"] and h["no"] in (0, v["no"]) and h["nv"] in (0, v["nv"])]
        on_page = [v for v in cands if h["page"] and v["page"] and abs(v["page"] - h["page"]) <= 1]
        if same:
            v = next((x for x in same if x in on_page), same[0])
            kind = "confirmed"
        elif part:
            v, kind = next((x for x in part if x in on_page), part[0]), "partly read"
        elif "year" in h and h["yes"] + h["no"] + h["nv"] < 0.75 * seats(h["chamber"], h["year"]):
            v, kind = None, "chamber uncertain"  # too few members for the chamber: a count lost, or another chamber's
        elif len(on_page) == 1 and _same_motion(h, on_page[0]):
            v, kind = on_page[0], "differs"
        elif len(cands) == 1 and not h["page"] and _same_motion(h, cands[0]):
            v, kind = cands[0], "differs"
        else:
            v, kind = None, "a motion's vote" if h["motion"] == "motion" else "no vote"
        if v is not None:
            used.add(id(v))
        res.append({**h, "kind": kind, "vote": v})
    return {"lines": res, "unmatched": [v for v in votes if id(v) not in used]}


def note(r: dict) -> str | None:
    """The check note a vote would carry: "confirmed by the House journal's history of bills (p. 1083)", or
    "the House journal's history prints ayes 21, noes 8, not voting 1; the day page 20-8-1"."""
    v = r["vote"]
    if v is None:
        return None
    where = f"the {r['journal'].title()} journal's history of bills (p. {r['history_page']})"
    if r["kind"] == "confirmed":
        return f"confirmed by {where}"
    return f"{where} prints {r['yes']}-{r['no']}-{r['nv']}; the day page {v['yes']}-{v['no']}-{v['nv']}"


def session_checks(results: list[dict]) -> dict[Path, list[dict]]:
    """Per session folder, the votes a history line confirmed or found to differ, with the note (``note``): a vote
    both journals' histories print keeps a confirming note before a differing one."""
    out: dict[Path, dict[int, tuple[dict, dict]]] = collections.defaultdict(dict)
    for r in results:
        for x in r.get("lines", []):
            v = x["vote"]
            if v is None or x["kind"] not in ("confirmed", "differs"):
                continue
            have = out[r["sdir"]].get(id(v))
            if have is None or (have[1]["kind"] != "confirmed" and x["kind"] == "confirmed"):
                out[r["sdir"]][id(v)] = (v, x)
    return {d: [{**v, "kind": x["kind"], "note": note(x)} for v, x in got.values()] for d, got in out.items()}


def render_session(sdir: Path, checks: list[dict]) -> str:
    fm = {
        "kind": "floor-vote-history",
        "session": sdir.name,
        "year": int(sdir.parent.name),
        "confirmed": sum(1 for c in checks if c["kind"] == "confirmed"),
        "differs": sum(1 for c in checks if c["kind"] == "differs"),
    }
    lines = [
        frontmatter.dump(fm),
        "The floor votes (`floor-votes.md`) set against the tallies the journals' histories of bills print "
        "(`azlex_tools.journals.journal_tallies`): each vote a history line confirms (the same yes, no and not-voting counts) or "
        "finds other counts for, keyed by chamber, date, bill, page and the day page's counts.",
        "",
        "| chamber | date | bill | page | yes | no | not voting | check | note |",
        "|---|---|---|---:|---:|---:|---:|---|---|",
    ]
    for c in sorted(checks, key=lambda c: (c["chamber"], c["date"], c["bill"], c["page"] or 0)):
        lines.append(
            f"| {c['chamber']} | {c['date']} | {c['bill']} | {c['page'] or ''} | {c['yes']} | {c['no']} | {c['nv']} | "
            f"{c['kind']} | {c['note']} |"
        )
    return "\n".join(lines) + "\n"


_ROW = re.compile(
    r"^\| (house|senate) \| (\d{4}-\d\d-\d\d) \| (\S+) \| (\d*) \| (\d+) \| (\d+) \| (\d+) \| (confirmed|differs) \| (.+) \|$"
)


def load_session(path: Path) -> list[dict]:
    """The rows of a ``floor-vote-history.md``: chamber, date, bill, page, yes, no, nv, kind, note."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := _ROW.match(line):
            out.append(
                {
                    "chamber": m[1], "date": m[2], "bill": m[3], "page": int(m[4]) if m[4] else None,
                    "yes": int(m[5]), "no": int(m[6]), "nv": int(m[7]), "kind": m[8], "note": m[9],
                }
            )  # fmt: skip
    return out


def run(manifest: Path, root: Path, ocr_dir: Path = jc.OCR_DIR, years: tuple[int, int] = (1962, 1996)) -> list[dict]:
    """Per journal: its history lines matched against its session's floor votes."""
    out, loaded = [], {}
    for j in jc.journal_journals(manifest, years):
        sdir = root / str(j["year"]) / j["slug"]
        fv = sdir / "floor-votes.md"
        pages = jc.journal_pages(j["node"], ocr_dir)
        if not fv.exists() or not pages:
            out.append({**j, "sdir": sdir, "missing": "no floor votes" if pages else "no OCR"})
            continue
        votes = loaded.setdefault(fv, load_votes(fv))  # one session's votes, shared by its two journals
        lines = history_tallies(pages, j["year"], j["chamber"])
        m = match(lines, votes)
        for r in m["lines"]:
            r["journal"] = j["chamber"]
        out.append({**j, "sdir": sdir, "votes": votes, **m})
    return out


_RANK = {"confirmed": 0, "partly read": 1, "differs": 2}


# the floor votes a history of bills lists: a measure's readings and passage (not its amendments, Committee of the
# Whole or a procedural motion's)
_PASSAGE = {"third reading", "final reading", "concur", "conference report", "veto override"}


def unique_roll_calls(results: list[dict]) -> dict[tuple[str, str], collections.Counter]:
    """Per session and voting chamber, the roll calls its journals' histories print, each once, against the day-page
    votes: for each bill, the histories list as many of that chamber's roll calls as the journal listing the most
    (the Senate's history prints the House's votes on a bill too, so lines counted over both journals count a roll call
    twice, the "no vote" lines' double count); the day pages hold that chamber's passage votes on it. ``unique`` the
    roll calls the histories list, ``matched`` as many of them as the day pages hold, ``skipped`` the rest where the
    session holds that chamber's votes, ``outside`` where it holds none. A count, not a pairing: a roll call whose
    counts one history misreads is no extra roll call. Motions' votes and tallies no chamber's seats fit are left out."""
    out: dict[tuple[str, str], collections.Counter] = collections.defaultdict(collections.Counter)
    per: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)  # (slug, chamber, bill) -> journal
    day: dict[tuple, int] = collections.Counter()
    held: dict[str, set] = collections.defaultdict(set)
    seen_votes: set[str] = set()
    for r in results:
        if "lines" not in r:
            continue
        slug = r["slug"]
        if slug not in seen_votes:
            seen_votes.add(slug)
            for v in r["votes"]:
                held[slug].add(v["chamber"])
                if v["bill"]:
                    day[(slug, v["chamber"], v["bill"])] += 1
        for x in r["lines"]:
            if x["kind"] in ("a motion's vote", "chamber uncertain") or x["chamber"] is None or x["motion"] == "motion":
                continue
            per[(slug, x["chamber"], x["bill"])][x["journal"]] += 1
    for (slug, chamber, bill), journals in per.items():
        n = max(journals.values())
        m = min(n, day[(slug, chamber, bill)])
        c = out[(slug, chamber)]
        c["unique"] += n
        c["matched"] += m
        c["skipped" if chamber in held[slug] else "outside"] += n - m
    return dict(out)


def report(results: list[dict]) -> str:
    rows, cr = [], []
    # every history line matched to a vote, by session: a vote either journal's history matched
    session_lines: dict[str, list[dict]] = collections.defaultdict(list)
    for r in results:
        session_lines[r["slug"]] += [x for x in r.get("lines", []) if x["vote"] is not None]
    tot = collections.Counter()
    unique = unique_roll_calls(results)
    for r in results:
        if "missing" in r:
            rows.append(f"| {r['year']} | {r['slug']} | {r['chamber']} | {r['node']} | {r['missing']} |  |  |  |  |  |  |")
            continue
        k = collections.Counter(x["kind"] for x in r["lines"])
        # the votes of the journal's own chamber no history line matched
        own_unmatched = sum(1 for v in r["unmatched"] if v["chamber"] == r["chamber"])
        tot.update(k)
        tot["unmatched own"] += own_unmatched
        rows.append(
            f"| {r['year']} | {r['slug']} | {r['chamber']} | {r['node']} | {len(r['lines'])} | {k['confirmed']} | "
            f"{k['partly read']} | {k['differs']} | {k['no vote']} | "
            f"{unique.get((r['slug'], r['chamber']), collections.Counter())['skipped']} | {own_unmatched} |"
        )
        # the journal's own chamber's votes whose count was read from the names: what either journal's history found
        n_cr = sum(1 for v in r["votes"] if v["chamber"] == r["chamber"] and count_read(v))
        if n_cr:
            best: dict[int, str] = {}
            for x in session_lines.get(r["slug"], []):
                if x["vote"]["chamber"] == r["chamber"] and count_read(x["vote"]):
                    k0 = best.get(id(x["vote"]))
                    if k0 is None or _RANK[x["kind"]] < _RANK[k0]:
                        best[id(x["vote"])] = x["kind"]
            c = collections.Counter(best.values())
            cr.append(
                f"| {r['year']} | {r['slug']} | {r['chamber']} | {n_cr} | {len(best)} | {c['confirmed']} | "
                f"{c['partly read']} | {c['differs']} |"
            )
    lines = [
        "# Floor votes against the journals' histories of bills, 1962-96",
        "",
        "Each roll call a journal's history of bills prints (`azlex_tools.journals.journal_tallies`), matched to the floor "
        "votes read from the day pages (`floor-votes.md`) of the chamber that voted, the session and the bill. "
        "**confirmed**: a vote with the same yes, no and not-voting counts (excused and absent counted with not "
        "voting). **partly read**: the history's OCR lost a count, and the counts it read agree. **differs**: the vote on the page the history prints (or the facing page), or the bill's only one, "
        "with other counts. **a motion's vote**: on an amendment, a reconsideration or another motion, which the floor votes keep apart (not matched). **chamber uncertain**: the tally's total fits neither chamber's seats (not matched). **no vote**: no floor vote of that chamber and bill is left to match (the day-page reader "
        "missed it, or the history line is misread). **skipped (each once)**: the journal's chamber's roll calls the "
        "session's histories list that its day-page votes do not hold, each roll call counted once over both journals "
        '(`unique_roll_calls`: the "no vote" lines count a roll call the other chamber\'s history prints too twice). '
        "**own votes unmatched**: the journal's own chamber's votes no history line matched.",
        "",
        f"Totals: {tot['confirmed']} confirmed, {tot['partly read']} partly read, {tot['differs']} differ, {tot['no vote']} history lines with no vote, "
        f"{tot['unmatched own']} own-chamber votes with no history line.",
        "",
        "| year | session | journal | node | history lines | confirmed | partly read | differs | no vote | skipped (each once) | own votes unmatched |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        *rows,
        "",
        "## Roll calls the histories list, each once, by session and chamber",
        "",
        "| year | session | chamber | roll calls | on the day pages | skipped | share skipped | chamber not held |",
        "|---|---|---|---:|---:|---:|---:|---:|",
        *(
            f"| {y} | {slug} | {ch} | {c['unique']} | {c['matched']} | {c['skipped']} | "
            f"{c['skipped'] / (c['unique'] - c['outside']):.1%} | {c['outside']} |"
            if c["unique"] > c["outside"]
            else f"| {y} | {slug} | {ch} | {c['unique']} | {c['matched']} | {c['skipped']} |  | {c['outside']} |"
            for (slug, ch), c, y in sorted(
                ((k, c, next(r["year"] for r in results if r["slug"] == k[0])) for k, c in unique.items()),
                key=lambda t: (t[2], t[0]),
            )
        ),
        "",
        '## Votes whose count was read from their names ("count read")',
        "",
        "Votes of the journal's own chamber whose notes say a count was read from the names (`count read`): how many, "
        "how many a history line matched (by either journal), and what it found.",
        "",
        "| year | session | journal | count-read votes | matched | confirmed | partly read | differs |",
        "|---|---|---|---:|---:|---:|---:|---:|",
        *cr,
    ]
    diffs = [x for r in results if "lines" in r for x in r["lines"] if x["kind"] == "differs"]
    lines += [
        "",
        f"## Counts that differ ({len(diffs)})",
        "",
        "| year | chamber | bill | day page | floor vote | history (page) | history line |",
        "|---|---|---|---:|---|---|---|",
    ]
    for r in results:
        for x in r.get("lines", []):
            if x["kind"] == "differs":
                v = x["vote"]
                lines.append(
                    f"| {r['year']} | {x['chamber']} | {x['bill']} | {v['page']} | {v['yes']}-{v['no']}-{v['nv']}"
                    f"{' (count read)' if count_read(v) else ''} | {x['yes']}-{x['no']}-{x['nv']} ({r['node']} p{x['history_page']}) | "
                    f"{x['line'][:90].replace('|', '/')} |"
                )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--ocr-dir", type=Path, default=jc.OCR_DIR)
    ap.add_argument("--report", type=Path, help="write the report here")
    args = ap.parse_args(argv)
    res = run(args.manifest, args.root, args.ocr_dir)
    by_session = session_checks(res)
    for sdir, checks in by_session.items():
        (sdir / OUT_NAME).write_text(render_session(sdir, checks), encoding="utf-8")
    for sdir in {r["sdir"] for r in res} - set(by_session):  # a session whose votes no history line now notes
        (sdir / OUT_NAME).unlink(missing_ok=True)
    if args.report:
        args.report.write_text(report(res), encoding="utf-8")
    k = collections.Counter(x["kind"] for r in res for x in r.get("lines", []))
    print(dict(k), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
