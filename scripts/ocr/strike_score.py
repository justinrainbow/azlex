"""Score the strikeout pass against the compiled statutes: where Wayback holds the section both before an
amendment (the latest capture after any earlier change) and after it (as ``wayback_score.py`` pairs it),
the words the act deleted are the old text's words the new text lacks. Against those:

- recall: deleted words the act marks ``~~struck~~`` (in order); ``char recall`` the same by letters, so a
  struck word read garbled ("heensure" for "licensure") still counts as marked;
- leaked: deleted words left unmarked in the act's kept text, which readers would quote as law;
- false strikes: marked words that are not deleted (or that the OCR garbled past matching, or that a rewrite
  struck and put back, which the before and after texts cannot tell from kept words).

    uv run python scripts/ocr/strike_score.py [--db dist/azlex.sqlite] [--year 2001 ...] [--jsonl out.jsonl] [--worst 20]

Pairs follow ``wayback_score.py``'s filters, and the act's kept text must hold at least ``MIN_RECALL`` of the
new text (else the pair is wrong, not the strikes: leaked words lower precision, never recall); pairs whose
amendment deleted fewer than three words are left out. Subdivision labels ("x", "aaa", "iv") and numbers up to
three digits are left out of every count: inserting an item into a long list renames every label after it.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wayback_score import _AMENDED, _TAIL, _TS, PAIRS, _text, _volume, kept, score, words  # noqa: E402

MIN_RECALL = 0.9
_LABEL = re.compile(r"^(?:([a-z])\1{0,3}|[ivxl]{1,6}|\d{1,3})$")


def _text_words(text: str) -> list[str]:
    return [w for w in words(text) if not _LABEL.match(w)]


BEFORE = f"""
SELECT v.id FROM section_versions v WHERE v.section = :section AND v.wayback_timestamp IS NOT NULL AND {_TS} < :effective
   AND {_TS} > COALESCE((SELECT MAX(e.effective) FROM events e WHERE e.section = :section AND e.effective < :effective), '')
 ORDER BY v.wayback_timestamp DESC LIMIT 1"""


def _matched(a: list[str], b: list[str]) -> list[bool]:
    """For each word of ``a``, whether it lines up with a word of ``b``."""
    hit = [False] * len(a)
    for blk in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for i in range(blk.a, blk.a + blk.size):
            hit[i] = True
    return hit


def strike(job: tuple) -> dict | None:
    db, section, year, _session, act_id, act_section, effective, vid = job
    base = score(job)
    if not base or base.get("mismatch") or base.get("stale") or base["recall"] < MIN_RECALL:
        return None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    before = con.execute(BEFORE, {"section": section, "effective": effective}).fetchone()
    if before is None:
        con.close()
        return None
    old = _text_words(_text(con.execute("SELECT body_z FROM section_versions WHERE id = ?", (before[0],)).fetchone()[0]))
    new = _text_words(_text(con.execute("SELECT body_z FROM section_versions WHERE id = ?", (vid,)).fetchone()[0]))
    raw = _text(con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, act_section)).fetchone()[0])
    con.close()
    m = _AMENDED.search(kept(raw))
    body = raw[raw.find(m.group(0)) + len(m.group(0)) :] if m and m.group(0) in raw else raw
    if t := _TAIL.search(body):
        body = body[: t.start()]
    deleted = [w for w, hit in zip(old, _matched(old, new)) if not hit]
    if len(deleted) < 3:
        return None
    struck = _text_words(" ".join(re.findall(r"~~(.*?)~~", body, flags=re.S)))
    keep = _text_words(kept(body))
    hits = _matched(deleted, struck)
    extra = [w for w, hit in zip(keep, _matched(keep, new)) if not hit]  # kept words the new text lacks
    leaked = sum(_matched([w for w, hit in zip(deleted, hits) if not hit], extra))  # deleted, unmarked, yet kept
    marked = sum(hits)
    dchars, schars = " ".join(deleted), " ".join(struck)
    marked_chars = sum(b.size for b in SequenceMatcher(None, dchars, schars, autojunk=False).get_matching_blocks())
    false = sum(1 for hit in _matched(struck, deleted) if not hit)
    return {
        "year": year,
        "act": base["act"],
        "act_section": act_section,
        "section": section,
        "deleted": len(deleted),
        "struck": len(struck),
        "marked": marked,
        "leaked": leaked,
        "false": false,
        "deleted_chars": len(dchars),
        "marked_chars": marked_chars,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--year", type=int, action="append")
    ap.add_argument("--max-gap", type=int, default=4)
    ap.add_argument("--jsonl")
    ap.add_argument("--worst", type=int, default=20, help="list this many pairs with the most leaked words")
    ap.add_argument("--workers", type=int)
    args = ap.parse_args(argv)
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = [r for r in con.execute(PAIRS, {"gap": args.max_gap}) if r[6] is not None and (not args.year or r[1] in args.year)]
    con.close()
    with ProcessPoolExecutor(args.workers) as ex:
        scored = [r for r in ex.map(strike, [(args.db, *r) for r in rows], chunksize=16) if r]
    if args.jsonl:
        with open(args.jsonl, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in scored)

    def table(key, label):
        groups = defaultdict(list)
        for r in scored:
            groups[key(r)].append(r)
        print(f"{label:<90} pairs  deleted  recall  char recall  leaked  false/struck")
        for k in sorted(groups):
            g = groups[k]
            d, s = sum(r["deleted"] for r in g), sum(r["struck"] for r in g)
            print(
                f"{str(k):<90} {len(g):5d}  {d:7d}  {sum(r['marked'] for r in g) / d:.3f}   "
                f"{sum(r['marked_chars'] for r in g) / max(1, sum(r['deleted_chars'] for r in g)):.3f}        "
                f"{sum(r['leaked'] for r in g) / d:.3f}   {sum(r['false'] for r in g) / max(1, s):.3f}"
            )

    print(f"{len(scored)} amendments scored against captures before and after\n")
    table(lambda r: r["year"], "year")
    print()
    table(lambda r: _volume(r["act"]), "volume")
    print("\nmost leaked words")
    for r in sorted(scored, key=lambda r: -r["leaked"])[: args.worst]:
        print(
            f"  leaked {r['leaked']:4d} of {r['deleted']:4d} deleted, marked {r['marked']:4d}  {r['section']:<12} "
            f"{r['act']} sec {r['act_section']}"
        )


if __name__ == "__main__":
    sys.exit(main())
