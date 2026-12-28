"""The consistency rules (ADR 0016): named SQL queries over a built index, each returning the rows that break it.

    uv run python scripts/verify/invariants.py                          # dist/azlex.sqlite, report beside it
    uv run python scripts/verify/invariants.py --db other.sqlite --report /tmp/inv.json --examples 5

A rule's ``threshold`` is the number of violations it may have: 0 unless the rows it finds now are explained, in
which case the count and the explanation are recorded beside it (``known``). A rule over its threshold is a
regression; a rule under it should have its threshold lowered. Exits 1 when any rule is over its threshold.

``seats(chamber, year)`` in the SQL is the project's own count of a chamber's seats
(``azlex_tools.journals.journal_votes.seats``: NULL before 1947, where the rosters are incomplete).
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Rule:
    name: str
    area: str
    description: str
    sql: str
    threshold: int = 0
    known: str = ""  # why the threshold is not 0
    tables: tuple[str, ...] = field(default_factory=tuple)  # the tables it needs; skipped where any is missing


# chapter numbers a session's volume does not print, each checked on the page: (session, chapter) -> why
KNOWN_GAPS: dict[tuple[str, int], str] = {
    ("33rd-legislature-1st-regular-session", 25): "1977 ch. 25: lost from the scan (a blank or missing page, checked 2026-10-28)",
    ("46th-legislature-2nd-regular-session", 13): "2004 ch. 13: lost from the scan (a blank or missing page, checked 2026-10-28)",
    # 1913 2nd and 3rd special sessions: each volume is the "Laws of a Local or Special Nature, Resolutions and
    # Memorials" of its session (title page, p. 1), so it prints only the local and special acts, under the session's
    # own chapter numbers; its order of acts lists exactly those chapters, their pages running on without a break
    # (checked on the page images, 2026-12-02)
    **{
        ("1st-legislature-2nd-special-session", n): "1913 2nd special session: the volume of local and special laws"
        " prints only its chapters 1, 3, 5, 7, 8, 10, 11, 13, 16, 19, 22, 23, 51-54, 59, 70-72, 79-81 (node 20954,"
        " title p. 1; order of acts pp. 5-8)"
        for n in range(1, 82)
        if n not in {1, 3, 5, 7, 8, 10, 11, 13, 16, 19, 22, 23, 51, 52, 53, 54, 59, 70, 71, 72, 79, 80, 81}
    },
    **{
        ("1st-legislature-3rd-special-session", n): "1913 3rd special session: the volume of local and special laws"
        " prints only its chapters 1-3, 39, 40, 50, 59, 62, 64, 73, 75, 78, 82, 86, 87 (node 252872, title p. 1;"
        " order of acts pp. 5-7)"
        for n in range(1, 88)
        if n not in {1, 2, 3, 39, 40, 50, 59, 62, 64, 73, 75, 78, 82, 86, 87}
    },
}

# one bill enacted as two chapters of its session, each checked on the page: (session, bill) -> why
KNOWN_DOUBLES: dict[tuple[str, str], str] = {
    ("20th-legislature-2nd-regular-session", "HB12"): "1952 ch. 3 (House Bill No. 12, p. 44) and ch. 55 (Substitute"
    " House Bill No. 12, p. 143): the substitute re-enacts the white-cane act and repeals ch. 3 (node 20924)",
    ("21st-legislature-2nd-regular-session", "HB24"): "1954 ch. 2 (House Bill No. 24, p. 66) and ch. 24 (Substitute"
    " House Bill No. 24, p. 88): the substitute re-enacts the Ashurst Auditorium act and repeals ch. 2 (node 252937)",
}

DATE = "'[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]'"

RULES: list[Rule] = [
    Rule(
        "election_counties_sum",
        "elections",
        "a candidate's county figures add up to the votes, unless the reading's checks say why not",
        """SELECT r.id, r.year, r.election, r.office, r.district, r.candidate, r.votes, SUM(j.value) AS counties_sum
           FROM election_results r, json_each(r.counties) j
           WHERE r.counties LIKE '{%' AND r.votes IS NOT NULL AND COALESCE(r.checks, '') = ''
           GROUP BY r.id HAVING SUM(j.value) <> r.votes""",
        tables=("election_results",),
    ),
    Rule(
        "election_winners_over_seats",
        "elections",
        "no more winners in a race than its seats: two for a House district (1966 on), one for any other one-seat race; a"
        " primary's winners counted within each party",
        """SELECT election, office, district, CASE WHEN election LIKE '%Primary' THEN party END AS party,
                  COUNT(*) AS winners, GROUP_CONCAT(candidate, '; ') AS candidates
           FROM election_results
           WHERE winner = 1 AND status IS NULL
             AND office IN ('State Senator', 'State Representative', 'U.S. Senator', 'U.S. Representative in Congress',
                            'Governor', 'Governor and Lieutenant Governor', 'Secretary of State', 'Attorney General',
                            'State Treasurer', 'Superintendent of Public Instruction', 'State Mine Inspector')
             AND (office NOT IN ('State Senator', 'State Representative') OR election_year >= 1966)
           GROUP BY election, office, district, CASE WHEN election LIKE '%Primary' THEN party END
           HAVING COUNT(*) > CASE WHEN office = 'State Representative' THEN 2 ELSE 1 END""",
        tables=("election_results",),
    ),
    Rule(
        "floor_vote_over_seats",
        "floor votes",
        "yes + no + not voting + excused + absent + vacant is at most the chamber's seats that year",
        """SELECT id, year, chamber, date, measure, motion, yes, no, not_voting, excused, absent, vacant,
                  seats(chamber, year) AS seats
           FROM floor_votes
           WHERE seats(chamber, year) IS NOT NULL
             AND COALESCE(yes,0)+COALESCE(no,0)+COALESCE(not_voting,0)+COALESCE(excused,0)+COALESCE(absent,0)
                 +COALESCE(vacant,0) > seats(chamber, year)""",
        threshold=25,
        known="2026-12-06: 25, after the 1947-1996 journals were read again (a summary count line read as a tally,"
        " running heads and misread counts read as names, a misread count the seats settle). Each is flagged by the"
        " row's own checks and shown with the vote. 14 name one more member than the seats: a member printed in two"
        " lists (1947 House SB96: four members among the ayes and the excused), a stray number or mark read as a name"
        ' (1955 House HB241: "2"), or a name the print repeats. 11 keep a printed count their names do not bear out,'
        " where the names do not fill the seats either: names run together without commas (1951 House HB26:"
        ' "Evans Ewing", "Smith Stone Sutherland"), a list the page cut short, or two counts misread at once (1949 House'
        " HB95). Before: 81 (2026-12-05), 94, 89; those not settled then were OCR misreadings of a printed count.",
        tables=("floor_votes",),
    ),
    Rule(
        "override_passed_two_thirds",
        "floor votes",
        "a veto override that passed has yes of at least two-thirds of the chamber's seats (Ariz. Const. art. 5 § 7)",
        """SELECT id, year, chamber, date, measure, yes, no, seats(chamber, year) AS seats
           FROM floor_votes
           WHERE motion = 'veto override' AND outcome = 'passed' AND seats(chamber, year) IS NOT NULL
             AND yes * 3 < seats(chamber, year) * 2""",
        tables=("floor_votes",),
    ),
    Rule(
        "emergency_override_three_fourths",
        "acts",
        "an act in force as an emergency measure that passed over a veto had yes of at least three-fourths of each"
        " chamber's seats (Ariz. Const. art. 5 § 7); short of it the act takes the general effective date",
        """SELECT v.id, v.year, v.chamber, v.date, v.measure, v.yes, v.no, seats(v.chamber, v.year) AS seats,
                  a.session_slug, a.chapter
           FROM floor_votes v JOIN acts a ON a.id = v.act_id
           WHERE v.motion = 'veto override' AND v.outcome = 'passed' AND a.effective_kind = 'emergency'
             AND seats(v.chamber, v.year) IS NOT NULL AND v.yes * 4 < seats(v.chamber, v.year) * 3""",
        tables=("floor_votes", "acts"),
    ),
    Rule(
        "floor_vote_passed_with_fewer_yes",
        "floor votes",
        "a roll call that passed has more yes than no votes",
        """SELECT id, year, chamber, date, measure, motion, outcome, yes, no FROM floor_votes
           WHERE outcome = 'passed' AND yes IS NOT NULL AND no IS NOT NULL AND yes <= no""",
        tables=("floor_votes",),
    ),
    Rule(
        "act_signed_before_session",
        "acts",
        "an act's signed date is on or after its session convened (acts only: a referred measure keeps its bill's"
        " approval, and a resolution printed in the next session's volume its filing, from an earlier session)",
        f"""SELECT a.id, a.session_slug, a.chapter, a.bill, a.signed_date, s.convened FROM acts a
            JOIN sessions s ON s.slug = a.session_slug
            WHERE a.kind = 'act' AND a.signed_date GLOB {DATE} AND s.convened GLOB {DATE} AND a.signed_date < s.convened""",
        tables=("acts", "sessions"),
    ),
    Rule(
        "act_signed_after_effective",
        "acts",
        "an act's signed date is on or before its effective date (unless the act states a retroactive date)",
        f"""SELECT id, session_slug, chapter, bill, signed_date, effective_date, effective_kind FROM acts
            WHERE kind = 'act' AND COALESCE(effective_kind, '') <> 'stated' AND signed_date GLOB {DATE} AND effective_date GLOB {DATE} AND signed_date > effective_date""",
        tables=("acts",),
    ),
    Rule(
        "act_chapter_unique",
        "acts",
        "each act's chapter is unique within its session (reprints aside)",
        """SELECT session_slug, chapter, COUNT(*) AS acts, GROUP_CONCAT(bill, ', ') AS bills FROM acts
           WHERE kind = 'act' AND reprint_of IS NULL AND chapter IS NOT NULL AND chapter <> ''
           GROUP BY session_slug, chapter HAVING COUNT(*) > 1""",
        tables=("acts",),
    ),
    Rule(
        "act_bill_unique",
        "acts",
        "a bill is enacted as one chapter of its session (reprints, a volume's appendix copies and the doubles each"
        " checked on the page, KNOWN_DOUBLES, aside)",
        """SELECT session_slug, bill, COUNT(*) AS acts, GROUP_CONCAT(chapter, ', ') AS chapters FROM acts
           WHERE kind = 'act' AND reprint_of IS NULL AND bill IS NOT NULL AND bill <> ''
             AND chapter NOT LIKE 'appendix%' AND NOT known_double(session_slug, bill)
           GROUP BY session_slug, bill HAVING COUNT(*) > 1""",
        tables=("acts",),
    ),
    Rule(
        "chapter_gaps",
        "acts",
        "a session's act chapters run 1 to its last without a gap, except the gaps each checked on the page (KNOWN_GAPS)",
        """WITH RECURSIVE ch AS (
             SELECT session_slug, CAST(chapter AS INTEGER) AS n FROM acts
             WHERE kind = 'act' AND reprint_of IS NULL AND chapter GLOB '[0-9]*' AND chapter NOT GLOB '*[^0-9]*'),
           top AS (SELECT session_slug, MAX(n) AS hi FROM ch GROUP BY session_slug),
           seq(session_slug, n, hi) AS (SELECT session_slug, 1, hi FROM top
                                        UNION ALL SELECT session_slug, n + 1, hi FROM seq WHERE n < hi)
           SELECT seq.session_slug, seq.n AS missing_chapter FROM seq
           WHERE NOT EXISTS (SELECT 1 FROM ch WHERE ch.session_slug = seq.session_slug AND ch.n = seq.n)
             AND NOT known_gap(seq.session_slug, seq.n)
           ORDER BY seq.session_slug, seq.n""",
        tables=("acts",),
    ),
    Rule(
        "amendment_committee_and_floor",
        "amendments",
        "an amendment is a committee's or a member's floor amendment, not both",
        """SELECT id, year, bill, chamber, committee, floor_sponsor, file FROM bill_amendments
           WHERE NULLIF(committee, '') IS NOT NULL AND NULLIF(floor_sponsor, '') IS NOT NULL""",
        tables=("bill_amendments",),
    ),
    Rule(
        "member_two_districts",
        "people",
        "one person does not sit for two districts in one session and chamber, unless a member change explains it",
        """SELECT m1.session_slug, m1.chamber, pm1.person_id, m1.name, m1.district AS d1, m2.district AS d2
           FROM members m1 JOIN person_members pm1 ON pm1.member_id = m1.id
           JOIN person_members pm2 ON pm2.person_id = pm1.person_id AND pm2.member_id > m1.id
           JOIN members m2 ON m2.id = pm2.member_id AND m2.session_slug = m1.session_slug AND m2.chamber = m1.chamber
           WHERE NULLIF(m1.district, '') IS NOT NULL AND NULLIF(m2.district, '') IS NOT NULL AND m1.district <> m2.district
             AND NOT EXISTS (SELECT 1 FROM member_changes c WHERE c.session_slug = m1.session_slug
                             AND c.chamber = m1.chamber
                             AND (c.left_member_id IN (m1.id, m2.id) OR c.successor_member_id IN (m1.id, m2.id)))""",
        tables=("members", "person_members", "member_changes"),
    ),
    Rule(
        "district_seats",
        "people",
        "from 1971 each district elects two House members and one Senator: a regular session's roster holds no more"
        " members still seated for a district (a row noting a resignation, appointment or swearing-in, or a member"
        " change, is a seat's second holder) and no fewer rows",
        """WITH m AS (SELECT id, session_slug, chamber, district, name, LOWER(COALESCE(note, '')) AS note FROM members
                      WHERE year >= 1971 AND session_slug GLOB '*-regular-session' AND district IS NOT NULL),
                want AS (SELECT 'house' AS chamber, 2 AS seats UNION ALL SELECT 'senate', 1),
                seated AS (SELECT * FROM m WHERE note NOT GLOB '*resign*' AND note NOT GLOB '*appoint*'
                             AND note NOT GLOB '*sworn in*' AND note NOT GLOB '*succeed*' AND note NOT GLOB '*took the seat*'
                             AND note NOT GLOB '*died*' AND note NOT GLOB '*recall*'
                             AND NOT EXISTS (SELECT 1 FROM member_changes c WHERE c.session_slug = m.session_slug
                                             AND c.chamber = m.chamber AND m.id IN (c.left_member_id, c.successor_member_id)))
           SELECT 'more than its seats' AS what, s.session_slug, s.chamber, s.district, COUNT(*) AS members,
                  GROUP_CONCAT(s.name, '; ') AS names
             FROM seated s JOIN want w ON w.chamber = s.chamber
             GROUP BY s.session_slug, s.chamber, s.district HAVING COUNT(*) > MAX(w.seats)
           UNION ALL
           SELECT 'fewer than its seats', m.session_slug, m.chamber, m.district, COUNT(*), GROUP_CONCAT(m.name, '; ')
             FROM m JOIN want w ON w.chamber = m.chamber
             GROUP BY m.session_slug, m.chamber, m.district HAVING COUNT(*) < MAX(w.seats)""",
        threshold=1,
        known='1971 House District 10: E. S. "Bud" Walker, who sat for it with Bernardo Cajero (the 1972 roster), is'
        " not on the index's 1971 roster (59 House rows of 60)",
        tables=("members", "member_changes"),
    ),
    Rule(
        "ballot_passed_majority",
        "ballot measures",
        "a measure passed exactly when yes > no (no measure in the index carries another threshold)",
        """SELECT id, year, number, election, yes, no, passed FROM ballot_measures
           WHERE passed IS NOT NULL AND yes IS NOT NULL AND no IS NOT NULL AND (passed = 1) <> (yes > no)""",
        tables=("ballot_measures",),
    ),
    Rule(
        "summary_bill_type",
        "summaries",
        "a staff summary's bill has a type and thousand the session's bills use (no SB2xxx where Senate bills are 1xxx)",
        """WITH t AS (SELECT session_slug, bill, RTRIM(bill, '0123456789') || SUBSTR(LTRIM(bill, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 1, LENGTH(LTRIM(bill, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) - 3) AS kind FROM bill_summaries WHERE bill GLOB '[A-Z]*[0-9][0-9][0-9][0-9]'),
           known AS (SELECT DISTINCT session_slug, RTRIM(bill, '0123456789') || SUBSTR(LTRIM(bill, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 1, LENGTH(LTRIM(bill, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) - 3) AS kind
                     FROM bill_versions WHERE bill GLOB '[A-Z]*[0-9][0-9][0-9][0-9]'
                     UNION SELECT DISTINCT session_slug, RTRIM(measure, '0123456789') || SUBSTR(LTRIM(measure, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 1, LENGTH(LTRIM(measure, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) - 3)
                     FROM sponsors WHERE measure GLOB '[A-Z]*[0-9][0-9][0-9][0-9]')
           SELECT t.session_slug, t.bill, t.kind FROM t
           WHERE t.session_slug IN (SELECT session_slug FROM known)
             AND NOT EXISTS (SELECT 1 FROM known k WHERE k.session_slug = t.session_slug AND k.kind = t.kind)""",
        tables=("bill_summaries", "bill_versions", "sponsors"),
    ),
    Rule(
        "calendar_dates",
        "dates",
        "every date column of acts, sessions and floor votes that looks like a date is a real calendar day",
        f"""SELECT 'acts' AS tbl, id AS row, 'signed_date' AS col, signed_date AS value FROM acts
              WHERE signed_date GLOB {DATE} AND date(signed_date) IS NOT signed_date
            UNION ALL SELECT 'acts', id, 'effective_date', effective_date FROM acts
              WHERE effective_date GLOB {DATE} AND date(effective_date) IS NOT effective_date
            UNION ALL SELECT 'floor_votes', id, 'date', date FROM floor_votes
              WHERE date GLOB {DATE} AND date(date) IS NOT date
            UNION ALL SELECT 'sessions', rowid, 'convened', convened FROM sessions
              WHERE convened GLOB {DATE} AND date(convened) IS NOT convened
            UNION ALL SELECT 'sessions', rowid, 'sine_die', sine_die FROM sessions
              WHERE sine_die GLOB {DATE} AND date(sine_die) IS NOT sine_die""",
        tables=("acts", "floor_votes", "sessions"),
    ),
    Rule(
        "conditional_misread_is_no_statute",
        "acts",
        "a change made conditional through a misread number (its clause names the section with one digit too many) is"
        " read so only where that number is no statute: no act row and no compilation holds it (1986 ch. 415: 35-4650)",
        """WITH m AS (SELECT s.id, s.act_id, s.act_section, s.section, misread_of(s.eff_clause, s.section) AS named
                      FROM act_sections s WHERE s.eff_kind = 'conditional' AND s.eff_clause IS NOT NULL)
           SELECT m.id, m.act_id, m.act_section, m.section, m.named FROM m
           WHERE m.named IS NOT NULL
             AND (m.named IN (SELECT section FROM act_sections WHERE section IS NOT NULL)
                  OR m.named IN (SELECT section FROM section_versions))""",
        tables=("act_sections", "section_versions"),
    ),
    Rule(
        "session_dates_order",
        "sessions",
        "a session convenes on or before its sine die",
        f"""SELECT slug, convened, sine_die FROM sessions
            WHERE convened GLOB {DATE} AND sine_die GLOB {DATE} AND convened > sine_die""",
        tables=("sessions",),
    ),
    Rule(
        "floor_vote_outside_session",
        "floor votes",
        "a roll call's date falls between its session's convening and sine die",
        f"""SELECT f.id, f.session_slug, f.chamber, f.date, f.measure, s.convened, s.sine_die FROM floor_votes f
            JOIN sessions s ON s.slug = f.session_slug
            WHERE f.date GLOB {DATE} AND s.convened GLOB {DATE} AND (s.sine_die GLOB {DATE} OR s.sine_die IS NULL)
              AND (f.date < s.convened OR f.date > COALESCE(s.sine_die, '9999-12-31'))""",
        tables=("floor_votes", "sessions"),
    ),
]

# provenance: every row of a table that carries a source_url has one; one rule per table, built from the schema
# a table whose rows name their source in words but hold no URL for it: (count, why), as of the date given
PROVENANCE_KNOWN: dict[str, tuple[int, str]] = {}


def provenance_rules(con: sqlite3.Connection) -> list[Rule]:
    tables = [
        n
        for (n,) in con.execute(
            "SELECT m.name FROM sqlite_master m WHERE m.type = 'table' AND m.name NOT LIKE 'fts_%'"
            " AND EXISTS (SELECT 1 FROM pragma_table_info(m.name) WHERE name = 'source_url') ORDER BY m.name"
        )
    ]
    out = []
    for t in tables:
        threshold, known = PROVENANCE_KNOWN.get(t, (0, ""))
        out.append(Rule(f"provenance_{t}", "provenance", f"every {t} row cites its source (source_url)",
                        f'SELECT rowid AS row FROM "{t}" WHERE NULLIF(TRIM(source_url), \'\') IS NULL',
                        threshold, known, (t,)))  # fmt: skip
    return out


# JSON lists of cited pages, each entry a string the store reads as a page ("<volume folder>/pNNNN", "<item> pN", a URL)
PAGE_LISTS = (("ballot_measures", "pages"), ("vetoes", "pages"), ("governor_signatures", "pages"),
              ("governor_messages", "source_pages"), ("officials", "source_pages"))  # fmt: skip


def page_list_rules() -> list[Rule]:
    return [
        Rule(
            f"page_refs_{t}",
            "provenance",
            f"every entry of {t}.{c} is a string (a page the store can cite)",
            f"""SELECT x.rowid AS row, j.value FROM "{t}" x, json_each(CASE WHEN json_valid(x."{c}") THEN x."{c}" END) j
                 WHERE j.type != 'text'""",
            tables=(t,),
        )  # fmt: skip
        for t, c in PAGE_LISTS
    ]


def misread_of(clause: str | None, section: str | None) -> str | None:
    """The number a row's conditional clause names for it with one digit too many (acts._misread_change's reading):
    "35-4650" for a row of 35-460 whose clause names no 35-460. None where the clause names the section itself."""
    if not clause or not section or section in clause:
        return None
    title, _, num = section.partition("-")
    for named in re.findall(r"\b(\d{1,2})-(\d{3,6}(?:\.\d{1,2})?)\b", clause):
        if named[0] == title and any(
            named[1][i].isdigit() and named[1][:i] + named[1][i + 1 :] == num for i in range(len(named[1]))
        ):
            return f"{named[0]}-{named[1]}"
    return None


def connect(db: Path) -> sqlite3.Connection:
    """The index read-only, with the rules' helper functions."""
    from azlex_tools.journals.journal_votes import seats

    con = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    con.create_function("seats", 2, lambda c, y: seats(c, int(y)) if c in ("house", "senate") and y else None,
                        deterministic=True)  # fmt: skip
    con.create_function("known_gap", 2, lambda s, n: (s, int(n)) in KNOWN_GAPS, deterministic=True)
    con.create_function("known_double", 2, lambda s, b: (s, b) in KNOWN_DOUBLES, deterministic=True)
    con.create_function("misread_of", 2, misread_of, deterministic=True)
    return con


def run(con: sqlite3.Connection, examples: int = 5) -> list[dict]:
    have = {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    out = []
    for r in [*RULES, *provenance_rules(con), *page_list_rules()]:
        res = {"name": r.name, "area": r.area, "description": r.description, "threshold": r.threshold, "known": r.known}
        missing = [t for t in r.tables if t not in have]
        if missing:
            out.append({**res, "count": None, "status": "skipped", "skipped": f"no table {', '.join(missing)}", "examples": []})
            continue
        cur = con.execute(r.sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        status = "over" if len(rows) > r.threshold else ("under" if len(rows) < r.threshold else "ok")
        out.append({**res, "count": len(rows), "status": status, "examples": [dict(zip(cols, x)) for x in rows[:examples]]})
    return out


def summary(results: list[dict]) -> dict:
    """What MANIFEST.json records: each rule's count and threshold, and the rules over it."""
    return {
        "rules": len(results),
        "over_threshold": [r["name"] for r in results if r["status"] == "over"],
        "counts": {r["name"]: {"count": r["count"], "threshold": r["threshold"]} for r in results},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=ROOT / "dist" / "azlex.sqlite")
    ap.add_argument("--report", type=Path, help="the JSON report (default: verify_invariants.json beside the database)")
    ap.add_argument("--examples", type=int, default=5)
    a = ap.parse_args(argv)
    if not a.db.exists():
        print(f"{a.db}: no index to check", file=sys.stderr)
        return 2
    con = connect(a.db)
    try:
        results = run(con, a.examples)
    finally:
        con.close()
    report = a.report or a.db.parent / "verify_invariants.json"
    report.write_text(json.dumps({"db": str(a.db), **summary(results), "rules": results}, indent=1, default=str) + "\n")
    for r in results:
        count = "-" if r["count"] is None else r["count"]
        print(f"{r['status']:7} {r['name']:36} {count:>6} / {r['threshold']:<5} {r['description']}")
    over = [r["name"] for r in results if r["status"] == "over"]
    print(f"invariants: {len(results)} rules, {len(over)} over threshold ({report})")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
