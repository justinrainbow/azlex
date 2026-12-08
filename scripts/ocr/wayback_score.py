"""Score the session-law OCR against the compiled statutes: an act that amends a section prints the
whole section as amended, so its kept text (``~~struck~~`` wording left out) should read as a Wayback
capture of that section taken after the act took effect and before anything changed it again: the
latest such capture within ``--max-gap`` years, since azleg.gov posted amendments months late (in
1999-2000 the first capture after the effective date often still holds the old text).

    uv run python scripts/ocr/wayback_score.py [--db dist/azlex.sqlite] [--year 2017 ...] [--jsonl out.jsonl]
                                           [--worst 20] [--workers N]

Pairs are kept only when they can be trusted: the amendment's effective date is certain; no other act
(or other section of the same act) changes the section in the same session; the act section prints
only this section (its text after "is amended to read" opens with the section number); and the
capture holds one version of the section (a capture years later can hold an amendment the index missed,
hence the gap). A capture that still holds most of the wording the act struck (``STALE``) predates the
amendment on the site and is counted as stale, not scored. An act section whose heading names another
section than the index gives (26-306.02 indexed as 26-306) is counted as a parser mismatch, not scored.
Word recall is the share of the statute's words the OCR
has, in order; word precision the share of the OCR's words found in the statute. A ``tail`` is the
end of an act's last section that carries the governor's approval and the next page's running head,
a splitter fault: it is cut before scoring and counted. Prints means per year and per volume, and
the worst pairs.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher

_TS = "substr(v.wayback_timestamp,1,4)||'-'||substr(v.wayback_timestamp,5,2)||'-'||substr(v.wayback_timestamp,7,2)"
PAIRS = f"""
WITH a AS (
  SELECT e.section, e.year, e.session_slug, e.act_id, e.act_section, e.effective FROM events e
   WHERE e.action = 'amend' AND e.effective IS NOT NULL AND NOT e.uncertain AND e.act_section IS NOT NULL),
b AS (
  SELECT a.*, (SELECT MIN(e2.effective) FROM events e2 WHERE e2.section = a.section AND e2.effective > a.effective) AS nx,
         (SELECT COUNT(*) FROM events e3 WHERE e3.section = a.section AND e3.session_slug = a.session_slug) AS same
    FROM a)
SELECT b.section, b.year, b.session_slug, b.act_id, b.act_section, b.effective,
       (SELECT v.id FROM section_versions v WHERE v.section = b.section AND v.wayback_timestamp IS NOT NULL
           AND {_TS} > b.effective AND (b.nx IS NULL OR {_TS} < b.nx)
           AND CAST(substr(v.wayback_timestamp, 1, 4) AS INTEGER) <= CAST(substr(b.effective, 1, 4) AS INTEGER) + :gap
         ORDER BY v.wayback_timestamp DESC LIMIT 1) AS vid
  FROM b WHERE b.same = 1"""
_AMENDED = re.compile(r"is\s+amended\s+to\s+read\s*:?", re.I)
_TAIL = re.compile(r"approved\s+by\s+the\s+governor", re.I)
_WORD = re.compile(r"[a-z0-9]+")
STALE = 0.6  # share of the act's struck words (5 or more) found, in order, in a capture that predates it


def _text(blob: bytes) -> str:
    return zlib.decompress(blob).decode("utf-8", "replace")


def words(text: str) -> list[str]:
    """Lower-case words and numbers, accents taken off ("à prendre" is "a prendre")."""
    plain = unicodedata.normalize("NFKD", text.lower())
    return _WORD.findall("".join(c for c in plain if not unicodedata.combining(c)))


def kept(act: str) -> str:
    """The act section's text as enacted: struck wording out, added wording unmarked."""
    return re.sub(r"~~.*?~~", " ", act, flags=re.S).replace("++", "")


def score(job: tuple) -> dict | None:
    db, section, year, session, act_id, act_section, effective, vid = job
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    unit = con.execute("SELECT body_z, path FROM act_units WHERE act_id = ? AND number = ?", (act_id, act_section)).fetchone()
    cap = con.execute(
        "SELECT body_z, section, compilation_year, version, wayback_timestamp FROM section_versions WHERE id = ?", (vid,)
    ).fetchone()
    versions = con.execute(
        "SELECT COUNT(*) FROM section_versions WHERE section = ? AND compilation_year = ?", (cap[1], cap[2])
    ).fetchone()[0]
    act_path = con.execute("SELECT path FROM acts WHERE id = ?", (act_id,)).fetchone()[0]
    con.close()
    if unit is None or versions != 1:
        return None
    raw = _text(unit[0])
    act = kept(raw)
    m = _AMENDED.search(act)
    if not m or len(_AMENDED.findall(act)) != 1:
        return None
    body = act[m.end() :]
    head = re.match(r"\s*(\d+(?:-\d+[A-Z]?\d*)+(?:\.\d+)?)", body)
    if not head:
        return None  # the act section prints several sections, or no heading was read
    if head.group(1) != section:
        return {
            "mismatch": True,
            "section": section,
            "heading": head.group(1),
            "act": act_path,
            "act_section": act_section,
            "year": year,
        }
    tail = _TAIL.search(body)
    if tail:
        body = body[: tail.start()]
    a, s = words(body), words(_text(cap[0]).replace("#", " "))
    if len(s) < 20:
        return None
    struck = words(" ".join(re.findall(r"~~(.*?)~~", raw, flags=re.S)))
    if len(struck) >= 5:
        found = sum(b.size for b in SequenceMatcher(None, struck, s, autojunk=False).get_matching_blocks())
        if found / len(struck) >= STALE:
            return {"stale": True}
    match = sum(b.size for b in SequenceMatcher(None, a, s, autojunk=False).get_matching_blocks())
    return {
        "year": year,
        "session": session,
        "act": act_path,
        "act_section": act_section,
        "section": section,
        "effective": effective,
        "capture": cap[4],
        "words": len(s),
        "ocr_words": len(a),
        "recall": round(match / len(s), 4),
        "precision": round(match / max(1, len(a)), 4),
        "tail": bool(tail),
    }


def _volume(act_path: str) -> str:
    return act_path.split("/sections/")[0]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--year", type=int, action="append", help="act years to score (default: all)")
    ap.add_argument("--jsonl", help="write one line per scored pair here")
    ap.add_argument("--worst", type=int, default=20, help="list this many lowest-recall pairs")
    ap.add_argument("--max-gap", type=int, default=4, help="years from the effective date to the capture")
    ap.add_argument("--workers", type=int)
    args = ap.parse_args(argv)

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = [r for r in con.execute(PAIRS, {"gap": args.max_gap}) if r[6] is not None and (not args.year or r[1] in args.year)]
    con.close()
    with ProcessPoolExecutor(args.workers) as ex:
        done = [r for r in ex.map(score, [(args.db, *r) for r in rows], chunksize=16) if r]
    scored = [r for r in done if not r.get("mismatch") and not r.get("stale")]
    stale = sum(1 for r in done if r.get("stale"))
    mismatches = [r for r in done if r.get("mismatch")]
    if args.jsonl:
        with open(args.jsonl, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in scored)

    def table(key, label):
        groups = defaultdict(list)
        for r in scored:
            groups[key(r)].append(r)
        print(f"{label:<90} pairs  recall  precision  median r/p     tails")
        for k in sorted(groups):
            g = groups[k]
            rec, prec = sorted(r["recall"] for r in g), sorted(r["precision"] for r in g)
            print(
                f"{str(k):<90} {len(g):5d}  {sum(rec) / len(g):.4f}  {sum(prec) / len(g):.4f}     "
                f"{rec[len(g) // 2]:.4f}/{prec[len(g) // 2]:.4f}  {sum(r['tail'] for r in g):5d}"
            )

    print(
        f"{len(rows)} amendments with a clean capture, {len(scored)} scored, "
        f"{stale} stale captures, {len(mismatches)} act sections headed with another section than the index gives\n"
    )
    table(lambda r: r["year"], "year")
    print()
    table(lambda r: _volume(r["act"]), "volume")
    print("\nworst pairs by recall")
    for r in sorted(scored, key=lambda r: r["recall"])[: args.worst]:
        print(
            f"  {r['recall']:.3f} {r['precision']:.3f}  {r['section']:<12} {r['act']} sec {r['act_section']}  "
            f"capture {r['capture']}  ({r['words']} words)"
        )

    if mismatches:
        print("\nparser mismatches (index section, act heading)")
        for r in mismatches[: args.worst]:
            print(f"  {r['section']:<12} {r['heading']:<14} {r['act']} sec {r['act_section']}")


if __name__ == "__main__":
    sys.exit(main())
