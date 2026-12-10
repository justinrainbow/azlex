"""Check every repeal or transfer of a whole chapter or article that get_section_history places on a section no
compilation holds, by where the act that added the section put it ("(where Laws Y, ch. C, § N places ...)").

Usage: uv run python scripts/diagnostics/check_placed_removals.py [dist/azlex.sqlite] [sections.txt]

For each placed removal it checks, independently of the placement code:
  a. the chapter (or the article) was not enacted anew by a later session, nor the whole title repealed, between the
     placing add and the removal; and the removal does not name a later act as the one that added what it removes
     ("as added by Laws 1995, chapter 132");
  h. the removing unit does not repeal only the chapter's or article's heading;
  b. the history has no amendment after the removal before any add (the section went on);
  c. a removal whose unit states its own date ("is repealed on January 1, 1994", "from and after ...") is shown at it.
Prints the counts and the sections failing each; exits 1 when any fails. Without a sections file it reads every section
with an add event that no compilation holds.
"""

import datetime as dt
import re
import sqlite3
import sys
import zlib
from collections import Counter, defaultdict

from azlex_mcp import store

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else "dist/azlex.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    if len(sys.argv) > 2:
        with open(sys.argv[2]) as f:
            sections = f.read().split()
    else:
        sections = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT section FROM events WHERE action = 'add' AND section IS NOT NULL"
                " AND section NOT IN (SELECT section FROM section_versions) ORDER BY section"
            )
        ]
    count: Counter = Counter()
    failing: defaultdict[str, list[str]] = defaultdict(list)
    for sec in sections:
        events = [e for e in store.get_section_history(con, sec)["result"]["events"] if e["action"] != "mention"]
        for i, e in enumerate(events):
            m = re.search(r"\(where Laws (\d{4}), ch\. [^,]+, § \S+ places", e.get("basis") or "")
            if not m:
                continue
            count["placed"] += 1
            placed_year, title = int(m[1]), sec.split("-")[0]
            chapter = re.search(r"chapter (\S+?)(?:,|\s|\))", e["basis"])
            article = re.search(r"article (\S+?)(?:,|\s|\))", e["basis"].split("(where")[0] + " ")
            if not chapter:
                continue
            chap = chapter[1]
            shown_at = e["effective"] or f"{e['year']}-99"
            renewed = con.execute(
                "SELECT a.year, COALESCE(s.eff_date, a.effective_date), s.action, s.scope_article FROM act_sections s"
                " JOIN acts a ON a.id = s.act_id WHERE s.section IS NULL AND s.action IN ('add_chapter', 'add_article')"
                " AND s.scope_title = ? AND s.scope_chapter = ? AND a.year > ? AND a.id != ?",
                (title, chap, placed_year, e["act_id"]),
            ).fetchall()
            titles = [
                r
                for r in con.execute(
                    "SELECT a.year, COALESCE(s.eff_date, a.effective_date), s.basis, a.title_text FROM act_sections s"
                    " JOIN acts a ON a.id = s.act_id WHERE s.section IS NULL AND s.action = 'repeal'"
                    " AND s.scope_title = ? AND s.scope_chapter IS NULL AND a.year > ? AND a.id != ?",
                    (title, placed_year, e["act_id"]),
                )
                if (r[2] or "").startswith("Titles ") or re.search(rf"repealing\s+tit\S\S\s+{title}\b", r[3] or "", re.I)
            ]
            if any(
                (d or f"{y}-99") < shown_at
                for y, d, action, art in renewed
                if action == "add_chapter" or (article and str(art) == article[1])
            ) or any((d or f"{y}-99") < shown_at for y, d, *_ in titles):
                failing["a: enacted anew or title repealed between"].append(sec)
            body = con.execute(
                "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1",
                (e["act_id"], str(e["act_section"])),
            ).fetchone()
            text = re.sub(r"\s+", " ", zlib.decompress(body[0]).decode() if body and body[0] else "")
            if (named := re.search(r"as added by Laws (\d{4})", text)) and int(named[1]) > placed_year:
                failing["a: names a later adding act"].append(sec)
            if re.search(rf"heading of title {title}, chapter {re.escape(chap)}\b", text, re.I):
                failing["h: heading only"].append(sec)
            following = [x["action"] for x in events[i + 1 :] if x["action"] in ("add", "amend")]
            if following and following[0] == "amend":
                failing["b: amended after"].append(sec)
            stated = re.search(
                rf"chapter {re.escape(chap)}\b[^.]*?\b(?:is|are) (?:repealed|transferred) (on|from and after) "
                rf"({'|'.join(MONTHS)}) (\d{{1,2}}), (\d{{4}})",
                text,
                re.I,
            )
            if stated:
                want = dt.date(int(stated[4]), [m.lower() for m in MONTHS].index(str(stated[2]).lower()) + 1, int(stated[3]))
                want += dt.timedelta(days=0 if stated[1].lower() == "on" else 1)
                if e["effective"] != want.isoformat():
                    failing["c: not at its own date"].append(f"{sec} ({e['effective']}, not {want})")
    print(f"placed removals: {count['placed']}")
    for check, secs in sorted(failing.items()):
        print(f"{check}: {len(secs)}: {', '.join(secs[:20])}{' ...' if len(secs) > 20 else ''}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
