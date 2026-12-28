"""The exception sweep: the per-item tools over every item, or a fixed-seed sample, of a built index, and every tool with
arguments of a wrong but plausible kind. A gate before a candidate is called final (it found 0.1.0's crash on 1970's
Proposition 102 and the three-second bill-file calls).

    uv run python scripts/verify/sweep_exceptions.py --db <build>/azlex.sqlite --out <scratch>/sweep.jsonl
    uv run python scripts/verify/sweep_exceptions.py --db <build>/azlex.sqlite --scale 0.1     # a quick pass
    uv run python scripts/verify/sweep_exceptions.py --db <build>/azlex.sqlite --server "uvx azlex-mcp==0.2.0"

The calls go over stdio to ``--server`` (``--db`` is added; by default this checkout's code under this Python), as a
client sends them. At ``--scale 1`` (the default) the bulk part is about 160,000 calls: every act by id and every
section number, plus fixed-seed samples (``--seed``, default 1210) of acts by year and chapter, sections at dates and
compilations, section diffs, bills across the years and every bill of the latest session, every session's listings,
people, offices by year, districts by year, citations, opinions, pamphlets, governors' messages and searches.
``--scale 0.1`` samples a tenth and skips the every-item groups: on v2026.12.10's index, 10,884 calls in 226 s with 8
servers on the build machine.

A tool's own refusal (not found, an argument it cannot use) and a validation error are answers. Exits 1 on any
exception inside a tool, a non-envelope answer or a protocol error, and lists each; prints the calls slower than
``--slow`` seconds (default 1) by tool, which do not fail the sweep. Reads the index only.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_stdio import FINDINGS, Server  # noqa: E402

DEFAULT_SERVER = [sys.executable, "-m", "azlex_mcp.server"]


def bulk(con: sqlite3.Connection, seed: int, scale: float) -> list[tuple[str, str, dict]]:
    """(group, tool, arguments) for the per-item tools."""
    rnd = random.Random(seed)
    q = lambda sql, *a: con.execute(sql, a).fetchall()  # noqa: E731

    def n(k: int, pool: list) -> int:
        return min(len(pool), max(1, int(k * scale)))

    J: list[tuple[str, str, dict]] = []
    acts = q("SELECT id, year, chapter, session_slug FROM acts ORDER BY id")
    if scale >= 1:
        J += [("act_id", "get_act", {"act_id": i}) for i, *_ in acts]
    for i, y, ch, slug in rnd.sample(acts, n(2000, acts)):
        J.append(("act_year_chapter", "get_act", {"year_or_slug": y, "chapter": ch}))
        J.append(("act_slug_chapter", "get_act", {"year_or_slug": slug, "chapter": ch}))
    secs = q("SELECT section, snapshot_years FROM sections ORDER BY section")
    if scale >= 1:
        J += [("section", "get_section", {"section": s}) for s, _ in secs]
    for s, years in rnd.sample(secs, n(3000, secs)):
        ys = json.loads(years or "[]")
        for d in ("1960-01-01", "1999-06-30", "2026-12-01"):
            J.append(("section_dated", "get_section", {"section": s, "as_of": d}))
        y = rnd.choice(ys) if ys else rnd.randrange(1956, 2027)
        J.append(("section_year", "get_section", {"section": s, "as_of": y}))
        J.append(("section_compilation", "get_section", {"section": s, "compilation_year": y}))
        J.append(("section_history_dated", "get_section_history", {"section": s, "year_from": y}))
    multi = [(s, json.loads(y)) for s, y in secs if y and len(json.loads(y)) >= 2]
    for s, ys in rnd.sample(multi, n(2000, multi)):
        J.append(("diff_first_last", "diff_section", {"section": s, "year_a": ys[0], "year_b": ys[-1]}))
        k = rnd.randrange(len(ys) - 1)
        J.append(("diff_adjacent", "diff_section", {"section": s, "year_a": ys[k], "year_b": ys[k + 1]}))
    bills = {
        b
        for b in q(
            "SELECT session_slug, bill FROM acts WHERE bill IS NOT NULL UNION SELECT session_slug, measure FROM sponsors"
            " UNION SELECT session_slug, measure FROM floor_votes UNION SELECT session_slug, bill FROM bill_versions"
            " UNION SELECT session_slug, bill FROM bill_files UNION SELECT session_slug, bill FROM bill_summaries"
            " UNION SELECT session_slug, bill FROM fiscal_notes UNION SELECT session_slug, bill FROM bill_amendments"
            " UNION SELECT session_slug, bill FROM committee_votes"
        )
        if b[0] and b[1]
    }
    ordered = sorted(bills)
    # the newest legislature's sessions ("57th-legislature-2nd-regular-session"): every bill of them is called
    num = lambda s: int(m[1]) if (m := re.match(r"(\d+)", s)) else 0  # noqa: E731
    top = max((num(s) for s, _ in ordered), default=0)
    latest = {s for s, _ in ordered if num(s) == top}
    pick = set(rnd.sample(ordered, n(3000, ordered))) | {b for b in ordered if b[0] in latest}
    for slug, bill in sorted(pick):
        for name in ("get_sponsors", "get_floor_votes", "get_committee_votes", "get_amendments", "get_bill_versions",
                     "get_bill_summaries", "get_fiscal_notes", "get_bill_file", "get_act"):  # fmt: skip
            J.append(("bill", name, {"year_or_slug": slug, "bill": bill}))
    for (slug,) in q("SELECT slug FROM sessions ORDER BY slug"):
        for name in ("get_bills", "get_committees", "get_governor_message", "get_legislature", "get_vetoes"):
            J.append(("session", name, {"year_or_slug": slug}))
    names = q("SELECT DISTINCT name FROM persons ORDER BY name")
    surnames = sorted({nm.split()[-1].strip(",.") for (nm,) in names if nm and nm.split()})
    pick_names = surnames if scale >= 1 else rnd.sample(surnames, n(len(surnames), surnames))
    J += [("find_person", "find_person", {"name": s}) for s in pick_names]
    J += [("find_person_near", "find_person", {"name": s, "near": True}) for s in rnd.sample(surnames, n(200, surnames))]
    offices = [o for (o,) in q("SELECT DISTINCT office FROM officials WHERE office IS NOT NULL ORDER BY office")]
    years = list(range(1912, 2028))
    for o in offices:
        J.append(("officeholders", "get_officeholders", {"office": o}))
        for y in years if scale >= 1 else rnd.sample(years, n(len(years), years)):
            J.append(("officeholders_year", "get_officeholders", {"office": o, "year_from": y, "year_to": y}))
    for d, kind, a, b in q("SELECT district, kind, first_year, last_year FROM districts ORDER BY id"):
        span = list(range(a or 1912, (b or 2026) + 1))
        for y in span if scale >= 1 else rnd.sample(span, n(len(span), span)):
            J.append(("district", "get_district", {"district": d, "kind": kind, "year": y}))
    for s, _ in rnd.sample(secs, n(3000, secs)):
        J.append(("citations", "get_citations", {"section": s}))
    opinions = [o for (o,) in q("SELECT DISTINCT number FROM opinions ORDER BY 1")]
    J += [
        ("opinion", "get_opinions", {"number": o})
        for o in (opinions if scale >= 1 else rnd.sample(opinions, n(len(opinions), opinions)))
    ]
    for (y,) in q("SELECT DISTINCT year FROM pamphlets ORDER BY 1"):
        J.append(("pamphlet", "get_pamphlet", {"year": y}))
        J.append(("pamphlet", "get_pamphlet", {"year": y, "language": "es"}))
    J += [("governor_year", "get_governor_message", {"year_or_slug": y}) for y in years]
    J += [("search", "search", {"query": s}) for s in queries(rnd, [s for s, _ in secs])]
    J += [("search_acts", "search", {"query": s, "kind": "acts"}) for s in queries(random.Random(seed + 1), [])[:100]]
    return J


def queries(rnd: random.Random, secs: list[str]) -> list[str]:
    """300 search strings: citations, phrases, the full-text syntax and its mistakes, injections, odd characters."""
    q = ["13-1105", "§ 13-1105", "A.R.S. § 36-2850", "13-3601(A)", "1-101", "49-201.01", "groundwater", "water",
         '"open meeting"', '"open meeting', 'meeting"', "open AND meeting", "open OR meeting", "open NOT meeting",
         "NEAR(open meeting)", "open NEAR meeting", "open*", "*", "**", "^open", "^", '"', '""', ":", "title:water",
         "-water", "water -well", "a", "the", "of", "", " ", "   ", "\t", "\n", "?", "!", ".", ",", ";", "'", "''",
         "' OR 1=1 --", "'; DROP TABLE acts; --", "1=1", "%", "_", "\\", "/", "()", "(", ")", "[]", "{}", "<>",
         "AND", "OR", "NOT", "NEAR", "and", "or", "x" * 5000, "water " * 400, "é", "Peña", "niño", "Ñ", "日本",
         "🙂", "​", "\x00", "café ☕", "HB 2022", "hb2022", "SB1106", "S.B. 1106", "Laws 2021, ch. 294",
         "chapter 294", "ch. 294", "sec. 2", "Proposition 207", "Prop 207", "Prop. 207", "1970", "2026", "-1",
         "0", "99999999999999999999", "1e10", "NaN", "null", "None", "true", '{"a":1}', "<script>", "&amp;",
         "water AND", "AND water", "OR OR", "NEAR/3", "water NEAR/3 rights", "water*rights", "w*r", "col:val",
         '"unterminated phrase', 'a"b', "a'b", "it's", "O'Connor", "McCain", "Hull, Jane Dee", "Kolodin, Alexander",
         "domestic violence", "first degree murder", "marijuana", "Arizona Revised Statutes", "repealed",
         "effective date", "emergency clause", "voter protected", "line item veto", "appropriation"]  # fmt: skip
    q += rnd.sample(secs, min(60, len(secs))) if secs else []
    words = ["water", "school", "tax", "county", "vehicle", "court", "health", "election", "land", "fund"]
    while len(q) < 300:
        q.append(rnd.choice(['"', "", "", "*", " OR ", " AND "]).join(rnd.sample(words, rnd.randrange(1, 4))))
    return q[:300]


# a value that answers, for each argument name the tools use (the base of the wrong-kind variants)
GOOD = {
    "section": "13-1105", "year_or_slug": 2024, "chapter": 12, "bill": "HB2001", "act_id": 25641, "act_section": "1",
    "year": 2024, "year_a": 2003, "year_b": 2026, "year_from": 2000, "year_to": 2010, "as_of": "2010-06-30",
    "compilation_year": 2010, "version": 1, "version_a": 1, "version_b": 1, "title": 13, "query": "groundwater",
    "name": "Petersen", "person_id": "kolodin-alexander-56-house", "office": "Governor", "district": 1,
    "number": 207, "measure_year": 2020, "measure_number": 207, "fiscal_year": 2025, "agency": "Education",
    "date_from": "2027-01-01", "date_to": "2027-12-31", "committee": "Rules", "election": "General",
    "chamber": "house", "kind": None, "session": None, "limit": 5, "offset": 0, "max_chars": 2000,
    "amended_since": 2010, "election_year": 2024, "candidate": "Finchem", "party": "REP", "place": "Flagstaff",
}  # fmt: skip
SECTION_SPELLINGS = ["13 1105", "§ 13-1105", "§13-1105", "A.R.S. § 13-1105", "13-1105 ", " 13-1105", "13–1105",
                     "ARS 13-1105", "13-1105(A)", "13-1105.", "13 - 1105"]  # fmt: skip
BILL_SPELLINGS = ["hb2001", "HB 2001", "hb 2001", "H.B. 2001", "HB-2001", "2001", " HB2001"]


def kinds(tools: list[dict]) -> list[tuple[str, str, dict]]:
    """(group, tool, arguments): each tool's required arguments with a value that answers, then each argument in turn
    given a wrong but plausible kind or spelling."""
    J: list[tuple[str, str, dict]] = []
    for t in sorted(tools, key=lambda t: t["name"]):
        schema = t.get("inputSchema") or {}
        props, req = schema.get("properties") or {}, set(schema.get("required") or [])
        base = {k: GOOD[k] for k in props if k in req and GOOD.get(k) is not None}
        if any(k not in base for k in req):
            continue
        J.append(("kinds", t["name"], dict(base)))
        for k, p in props.items():
            types = {x.get("type") for x in p.get("anyOf", [p])}
            g = GOOD.get(k)
            cand: list = []
            if "integer" in types:
                v = g if isinstance(g, int) else 2024
                cand += [str(v), f" {v} ", f"{v}.0", float(v), str(v) + "x", -1, 0, 10**12]
            if "string" in types and "integer" not in types:
                cand += [int(g)] if isinstance(g, str) and g.lstrip("-").isdigit() else ([12345] if g is not None else [])
            if "boolean" in types:
                cand += ["true", "false", 1, 0, "yes"]
            if "null" in types or k not in req:
                cand.append(None)
            cand += {"section": SECTION_SPELLINGS, "bill": BILL_SPELLINGS}.get(k, [])
            if k == "year_or_slug":
                cand += ["2024", " 2024", "56th-legislature-2nd-regular-session", "56TH-LEGISLATURE-2ND-REGULAR-SESSION"]
            if k == "chapter":
                cand += ["12", "012", "ch. 12"]
            J += [("kinds", t["name"], {**base, k: v}) for v in cand]
    return J


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", required=True, help="the built index")
    ap.add_argument("--server", default=None, help="the command that starts the server (default: this checkout's)")
    ap.add_argument("--scale", type=float, default=1.0, help="the samples' share; under 1 also skips the every-item groups")
    ap.add_argument("--seed", type=int, default=1210)
    ap.add_argument("--processes", type=int, default=8, help="servers run at once (default 8)")
    ap.add_argument("--slow", type=float, default=1.0, help="report calls slower than this many seconds (default 1)")
    ap.add_argument("--out", type=Path, default=None, help="every call's row, as JSON lines")
    a = ap.parse_args(argv)
    cmd = a.server or DEFAULT_SERVER
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    servers = [Server(cmd, a.db) for _ in range(max(1, a.processes))]
    todo = bulk(con, a.seed, a.scale) + kinds(servers[0].tools())
    print(f"{len(todo)} calls over {len(servers)} servers", flush=True)
    chunks = [todo[i :: len(servers)] for i in range(len(servers))]
    t0 = time.time()

    def run(k: int) -> list[dict]:
        rows = []
        for group, name, args in chunks[k]:
            kind, text, dt = servers[k].call(name, args)
            rows.append({"g": group, "tool": name, "args": args, "kind": kind, "dt": round(dt, 4),
                         "text": text[:600] if kind != "answer" else ""})  # fmt: skip
        return rows

    with ThreadPoolExecutor(len(servers)) as ex:
        rows = [r for part in ex.map(run, range(len(servers))) for r in part]
    errs = [s.close() for s in servers]
    if a.out:
        with open(a.out, "w") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
    by_group: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_group[r["g"]][r["kind"]] += 1
    print(f"{len(rows)} calls in {time.time() - t0:.0f} s")
    for g, c in sorted(by_group.items()):
        print(f"  {g:24} {sum(c.values()):7} {dict(sorted(c.items()))}")
    slow: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r["dt"] > a.slow:
            slow[r["tool"]].append(r["dt"])
    for tool, ds in sorted(slow.items(), key=lambda x: -len(x[1])):
        print(f"slow  {tool:24} {len(ds)} calls over {a.slow:g} s, slowest {max(ds):.2f} s")
    bad = [r for r in rows if r["kind"] in FINDINGS]
    for r in bad[:60]:
        print(f"FAIL {r['tool']} {json.dumps(r['args'], ensure_ascii=False)[:200]}: {r['kind']} {r['text'][:300]}")
    tb = [e for e in errs if "Traceback" in e]
    for e in tb:
        print("FAIL a server left a traceback on stderr:", e[-1500:])
    print(f"{len(bad)} findings" + (f", {len(tb)} server tracebacks" if tb else ""))
    return 1 if bad or tb else 0


if __name__ == "__main__":
    sys.exit(main())
