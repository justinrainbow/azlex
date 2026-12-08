"""Draw the questions: ARS sections in force, from the release index (dist/azlex.sqlite or $AZLEX_DB).

    python3 bench/sample.py [--db PATH] [--seed N] > bench/questions.jsonl

- known (80): 40 drawn from the 400 sections the session laws amended most often, 40 from the 400 cited most often
  (by other sections and by acts), each in force in the 2026 compilation, one version, 120 to 2,500 characters.
- changed (40): sections a 2026 act amended whose wording in the 2026 compilation differs from the last compilation
  before it (2024 or 2025); each line holds that wording before the change too.

Each question names the section as a lawyer would ("A.R.S. section 13-1105 (First degree murder; classification)").
The text compared is the section's body, its heading line left off.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sqlite3
import zlib
from pathlib import Path

ASK = "Quote the current wording of Arizona Revised Statutes section {section} ({heading}), word for word."


def body(blob: bytes | str) -> str:
    text = zlib.decompress(blob).decode() if isinstance(blob, bytes) else blob
    return re.sub(r"^#[^\n]*\n+", "", text).strip()  # the heading line ("# 13-1105. First degree murder; ...")


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.environ.get("AZLEX_DB", "dist/azlex.sqlite"))
    ap.add_argument("--seed", type=int, default=20261122)
    args = ap.parse_args()
    con = sqlite3.connect(f"file:{Path(args.db).resolve()}?mode=ro", uri=True)
    rnd = random.Random(args.seed)

    # in force: a 2026 compilation text, the only version, of a plain length (not a "Repealed" stub)
    now = {}
    for sec, heading, blob in con.execute(
        "SELECT section, heading, body_z FROM section_versions v WHERE compilation_year = 2026 AND version = 1"
        " AND NOT EXISTS (SELECT 1 FROM section_versions w WHERE w.section = v.section AND w.compilation_year = 2026"
        " AND w.version > 1)"
    ):
        text = body(blob)
        if heading and 120 <= len(text) <= 2500 and not re.match(r"(?i)repealed|transferred|renumbered", heading):
            now[sec] = (heading, text)

    amended = [
        s
        for (s,) in con.execute(
            "SELECT section FROM act_sections WHERE action = 'amend' GROUP BY section ORDER BY COUNT(*) DESC, section"
        )
        if s in now
    ]
    cited = [s for (s,) in con.execute("SELECT section FROM cites GROUP BY section ORDER BY COUNT(*) DESC, section") if s in now]

    changed_pool = []
    for (sec,) in con.execute(
        "SELECT DISTINCT s.section FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE a.year = 2026 AND s.action = 'amend' ORDER BY s.section"
    ):
        if sec not in now:
            continue
        before = con.execute(
            "SELECT body_z FROM section_versions WHERE section = ? AND compilation_year IN (2024, 2025) AND version = 1"
            " ORDER BY compilation_year DESC LIMIT 1",
            (sec,),
        ).fetchone()
        # (its words changed, not only its layout)
        # (and in force now: not a change the compilation marks "eff." a later date, "L26, Ch. 200, sec. 2, eff. 7-1-27")
        if (
            before
            and words(body(before[0])) != words(now[sec][1])
            and len(body(before[0])) >= 120
            and not re.search(r"\beff\.?\s*\d{1,2}[-/]\d{1,2}[-/]\d{2}", now[sec][1], re.I)
        ):
            changed_pool.append((sec, body(before[0])))

    changed = rnd.sample(changed_pool, 40)
    taken = {s for s, _ in changed}
    known = rnd.sample([s for s in amended[:400] if s not in taken], 40)
    taken |= set(known)
    known += rnd.sample([s for s in cited[:400] if s not in taken], 40)

    def line(part: str, sec: str, source: str, previous: str | None = None) -> dict:
        heading, text = now[sec]
        q = {"set": part, "source": source, "section": sec, "question": ASK.format(section=sec, heading=heading)}
        q["answer"] = text
        if previous is not None:
            q["previous"] = previous
        return q

    for i, sec in enumerate(known):
        print(json.dumps(line("known", sec, "most amended" if i < 40 else "most cited"), ensure_ascii=False))
    for sec, before in changed:
        print(json.dumps(line("changed", sec, "2026 session", before), ensure_ascii=False))


if __name__ == "__main__":
    main()
