# Adapted from bench/score.py of pandex-mcp (https://github.com/pandex-io/pandex-mcp):
#
# MIT License
#
# Copyright (c) 2026 Pandex
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
# documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
# permit persons to whom the Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all copies or substantial portions of
# the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
# WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
# OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""Score every results file against the section's wording and print the table.

    python3 bench/score.py            # the table
    python3 bench/score.py --json     # the same as JSON

An answer is compared word by word with the section's text in the 2026 compilation (case and punctuation aside). The
measure is how much of the official text the answer holds, in order, so a correct quote with a line of comment around
it still counts:
  exact     95% or more of the official words are there, in order
  close     80 to 95%: the right section, worded a little differently
  old       a section the 2026 session changed, answered with 80% of its wording before, and more like it than the new
  wrong     under 80%, and the answer gives a text as the section's: another wording, another section, an invented one
  declined  under 80%, and the answer gives no such text: UNKNOWN, a summary, where to look. Whether it gives a text is
            asked of Claude Sonnet once per answer; the verdicts are kept in results/judged.json
"""

import difflib
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))


def words(t):
    t = unicodedata.normalize("NFKC", t).lower()
    t = re.sub(r"[’'`´]", "'", t)
    return re.findall(r"\w+", t)


def covered(official, answer):
    """The share of the official words that the answer holds, in the same order."""
    a, b = words(official), words(answer)
    if not a or not b:
        return 0.0
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(x.size for x in m.get_matching_blocks()) / len(a)


JUDGED = os.path.join(HERE, "results", "judged.json")
JUDGE = ("Below is a reply to a request to quote a provision of law word for word. Answer YES if the reply sets out "
         "text that it offers as the wording of the provision itself, even only part of it, even with a warning that it "
         "may be inaccurate. Answer NO if it declines to give the wording and offers at most a description in its own "
         "words, a summary, a heading, a list of where to look, or an attempt to call a tool. Answer YES or NO only.\n\n"
         "<reply>\n{}\n</reply>")  # fmt: skip
judged = json.load(open(JUDGED)) if os.path.exists(JUDGED) else {}


def judge(answer):
    k = hashlib.sha256(answer.encode()).hexdigest()[:16]
    if k not in judged:
        p = subprocess.run(["claude", "-p", "--model", "sonnet", "--tools", "", "--setting-sources", "", "--strict-mcp-config",
                            "--no-session-persistence", "--", JUDGE.format(answer)], capture_output=True, text=True, timeout=300)  # fmt: skip
        judged[k] = "YES" in p.stdout.upper()
    return judged[k]


def similar(a, b):
    a, b = words(a), words(b)
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def grade(q, answer):
    a = answer.strip()
    now = q["answer"]
    r = covered(now, a)
    if q.get("previous"):
        before = q["previous"]
        if covered(before, a) >= 0.8 and similar(before, a) > similar(now, a):
            return "old", r
    if r >= 0.95:
        return "exact", r
    if r >= 0.8:
        return "close", r
    if not a or "<invoke" in a or re.fullmatch(r"\W*UNKNOWN\W*", a) or not judge(a):
        return "declined", r
    return "wrong", r


def main():
    qs = [json.loads(line) for line in open(os.path.join(HERE, "questions.jsonl"))]
    todo = []
    for path in glob.glob(os.path.join(HERE, "results", "*.jsonl")):
        for line in open(path):
            r = json.loads(line)
            a = r["answer"].strip()
            if (
                a
                and not qs[r["n"]].get("excluded")
                and not re.fullmatch(r"\W*UNKNOWN\W*", a)
                and covered(qs[r["n"]]["answer"], a) < 0.8
            ):
                todo.append(a)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(judge, todo))
    json.dump(judged, open(JUDGED, "w"), indent=0)
    table = []
    for path in sorted(glob.glob(os.path.join(HERE, "results", "*.jsonl"))):
        run = os.path.basename(path)[:-6]
        rows = [json.loads(line) for line in open(path)]
        for part in ("known", "changed"):
            got = [
                (qs[r["n"]], grade(qs[r["n"]], r["answer"]))
                for r in rows
                if qs[r["n"]]["set"] == part and not qs[r["n"]].get("excluded")
            ]
            if not got:
                continue
            count = {k: sum(1 for _, (g, _) in got if g == k) for k in ("exact", "close", "wrong", "old", "declined")}
            cost = sum(r.get("cost") or 0 for r in rows if qs[r["n"]]["set"] == part)
            table.append({"run": run, "set": part, "n": len(got), **count, "cost_usd": round(cost, 2),
                          "by_source": {s: sum(1 for q, (g, _) in got if q["source"] == s and g == "exact")
                                        for s in sorted({q["source"] for q, _ in got})}})  # fmt: skip
    if "--json" in sys.argv:
        print(json.dumps(table, indent=1))
        return
    print(f"{'run':16} {'set':8} {'n':>4} {'exact':>6} {'close':>6} {'wrong':>6} {'old':>5} {'declined':>9} {'cost $':>7}")
    for t in table:
        print(f"{t['run']:16} {t['set']:8} {t['n']:>4} {t['exact']:>6} {t['close']:>6} {t['wrong']:>6} {t['old']:>5} "
              f"{t['declined']:>9} {t['cost_usd']:>7.2f}")  # fmt: skip


main()
