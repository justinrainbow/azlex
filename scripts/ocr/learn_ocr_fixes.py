"""Learn word corrections for the session-law OCR from Wayback pairs (``scripts/ocr/wayback_score.py``) and write
``azlex_tools/ocr/ocr_fixes.json`` (``azlex_tools.ocr.ocrfix``).

    uv run python scripts/ocr/wayback_score.py --jsonl pairs.jsonl
    uv run python scripts/ocr/learn_ocr_fixes.py pairs.jsonl [--db dist/azlex.sqlite] [--test odd|old2new|new2old]

Each act section's kept text is lined up word by word with the statute as captured after the act took
effect. A one-for-one replacement ("attomey" for "attorney"), a merge ("ifthe" for "if the") or a split
("sec tion") seen at least ``MIN_SEEN`` times, in at least ``PURITY`` of that reading's occurrences, becomes a
correction, unless the reading is a statute word (changing it would need context), either side holds a
digit (section numbers and sums live there), is a single word shorter than ``MIN_LETTERS``, or a subdivision label ("ec" for "e", "vil" for "vii": a label
read wrong must not become another label). With ``--test`` the table is learned on one half (odd and even
act ids, or acts to 2010 against acts from 2011, either way round) and checked on the other, and nothing is
written: the share of corrected words that line up with the statute, and the words gained.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import hashlib
import json
import re
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import wayback_score as ws  # noqa: E402

from azlex_tools.ocr import ocrfix  # noqa: E402

MIN_SEEN = 3
PURITY = 0.9
_LABEL = re.compile(r"^(?:([a-z])\1{0,3}|[ivxl]{1,8})$")
MIN_LETTERS = 3  # a shorter reading ("ts", "lf") is too often a real token: "ts" was "is" in only 38% of older acts
with gzip.open(Path(__file__).resolve().parents[2] / "azlex_tools" / "ocr" / "statute_words.txt.gz", "rt") as _f:
    VOCAB = set(_f.read().split())


def _load(job: tuple) -> tuple | None:
    db, r = job
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    act = con.execute("SELECT id FROM acts WHERE path = ?", (r["act"],)).fetchone()
    unit = (
        act and con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act[0], r["act_section"])).fetchone()
    )
    cap = con.execute(
        "SELECT body_z FROM section_versions WHERE section = ? AND wayback_timestamp = ?", (r["section"], r["capture"])
    ).fetchone()
    con.close()
    if not unit or not cap:
        return None
    body = ws.kept(ws._text(unit[0]))
    m = ws._AMENDED.search(body)
    body = body[m.end() :] if m else body
    if t := ws._TAIL.search(body):
        body = body[: t.start()]
    return act[0], r["year"], ws.words(body), ws.words(ws._text(cap[0]).replace("#", " "))


def _edits(a: list[str], s: list[str]) -> list[tuple[str, str]]:
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, s, autojunk=False).get_opcodes():
        if op != "replace":
            continue
        ocr, true = a[i1:i2], s[j1:j2]
        if (
            len(ocr) == 1
            and len(true) == 1
            or len(ocr) == 1
            and len(true) == 2
            and ocr[0] == "".join(true)
            or len(ocr) == 2
            and len(true) == 1
            and "".join(ocr) == true[0]
        ):
            out.append((" ".join(ocr), " ".join(true)))
    return out


def learn(data: list[tuple]) -> dict[str, str]:
    pairs: collections.Counter = collections.Counter()
    seen: collections.Counter = collections.Counter()
    for _, _, a, s in data:
        pairs.update(_edits(a, s))
        seen.update(a)
        seen.update(" ".join(a[i : i + 2]) for i in range(len(a) - 1))
    table: dict[str, str] = {}
    for (ocr, true), n in pairs.most_common():
        if ocr in table or n < MIN_SEEN or n / seen[ocr] < PURITY:
            continue
        if " " not in ocr and (ocr in VOCAB or len(ocr) < MIN_LETTERS):
            continue
        if any(_LABEL.match(w) for w in f"{ocr} {true}".split()) or re.search(r"\d", ocr + true):
            continue
        table[ocr] = true
    return table


def check(table: dict[str, str], data: list[tuple]) -> None:
    used = good = before = after = 0
    for _, _, a, s in data:
        fixed = ocrfix.correct_tokens(a, table)
        hit = [False] * len(fixed)
        for b in SequenceMatcher(None, [w for w, _ in fixed], s, autojunk=False).get_matching_blocks():
            for k in range(b.a, b.a + b.size):
                hit[k] = True
        used += sum(1 for _, src in fixed if src)
        good += sum(1 for (_, src), h in zip(fixed, hit) if src and h)
        before += sum(b.size for b in SequenceMatcher(None, a, s, autojunk=False).get_matching_blocks())
        after += sum(hit)
    print(
        f"{len(table)} corrections; on the held-out half {used} words corrected, {good} line up with the statute "
        f"({good / max(1, used):.3f}); statute words matched {before} -> {after}"
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pairs", help="scripts/ocr/wayback_score.py --jsonl output")
    ap.add_argument("--db", default="dist/azlex.sqlite")
    ap.add_argument("--test", choices=["odd", "old2new", "new2old"])
    args = ap.parse_args(argv)
    rows = [json.loads(line) for line in Path(args.pairs).read_text().splitlines()]
    rows = [r for r in rows if not r.get("mismatch") and not r.get("stale") and r["recall"] >= 0.9]
    with ProcessPoolExecutor() as ex:
        data = [d for d in ex.map(_load, [(args.db, r) for r in rows], chunksize=16) if d]
    if args.test:
        train = {"odd": lambda d: d[0] % 2 == 0, "old2new": lambda d: d[1] <= 2010, "new2old": lambda d: d[1] > 2010}[args.test]
        check(learn([d for d in data if train(d)]), [d for d in data if not train(d)])
        return
    table = learn(data)
    db_hash = hashlib.sha256(Path(args.db).read_bytes()).hexdigest()[:12]
    doc = {
        "learned": dt.date.today().isoformat(),
        "from": f"{len(data)} Wayback pairs, index {db_hash}",
        "filters": f"seen {MIN_SEEN}+, purity {PURITY}+, not a statute word, no digits, no labels",
        "fixes": dict(sorted(table.items())),
    }
    ocrfix.TABLE.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{len(table)} corrections from {len(data)} pairs written to {ocrfix.TABLE}")


if __name__ == "__main__":
    sys.exit(main())
