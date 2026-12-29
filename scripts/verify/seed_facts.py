"""Seed the verified-facts register (``data/verify/facts.tsv``) from the facts the repository already records as
checked against a cited page, then add the targeted facts listed below (ADR 0016).

    uv run python scripts/verify/seed_facts.py            # add rows whose id is new; never changes a row already there
    uv run python scripts/verify/seed_facts.py --dry-run  # print what would be added

Every expected value and citation comes from the evidence record, never from the index it is checked against:

- ``data/review/reviewed.md``: act-section changes a human reviewer read on the page (``reviewed.basis_of`` says "by a
  human reviewer"); the simple ARS changes only (add, repeal, amend, renumber with its new number), keyed to the act
  by the volume's session (``data/sessions.yaml``);
- ``data/review/act_bills.tsv``: acts' bill numbers, rows of basis ``human``;
- ``data/review/bill_file_facts.tsv``: bill files' outcome, chapter and signed date (not sponsor lists or file moves,
  which are not one field);
- ``data/review/name_slips.tsv``: roster names as the page prints them;
- ``data/review/session-dates.md``: sessions' convening and sine die dates a human reviewer took from p. 1;
- ``TARGETED``: single facts settled on a cited page (journals, a publicity pamphlet, azleg.gov).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import register  # noqa: E402

ROOT = register.ROOT
AZMEMORY = "https://azmemory.azlibrary.gov/nodes/view/{}"

# single facts, each settled on the page it cites. checked_by "journal": the journal's own page settles it (the
# validator's comparison with apps.azleg.gov raised the question); "validator-official-site": seen on the official site
TARGETED: list[dict] = [
    *[
        {
            "id": f"fv-2006-house-HB2661-0202-{f}",
            "table": "floor_votes",
            "key": {"year": 2006, "chamber": "house", "date": "2006-02-02", "measure": "HB2661"},
            "field": f,
            "expected": v,
            "source_url": AZMEMORY.format(38798),
            "source_page": "p. 119",
            "source_quote": "Carried by the following roll call vote",
            "checked_by": "journal",
            "checked_on": "",
            "sample": "targeted",
            "note": "Mr. Tully's motion declines an override and joins the Senate's legal challenge: a majority motion, "
            "not a failed override (validator round 92; tests/test_journal_votes.py)",
        }
        for f, v in (("motion", "miscellaneous motion"), ("outcome", "passed"), ("yes", "37"), ("no", "18"))
    ],
    *[
        {
            "id": f"fv-2021-senate-SB1635-override-{f}",
            "table": "floor_votes",
            "key": {"year": 2021, "chamber": "senate", "date": "2021-06-24", "measure": "SB1635", "motion": "veto override"},
            "field": f,
            "expected": v,
            "source_url": "https://www.azsenate.gov/SenateJournals/2021%20Senate%20Journal.pdf",
            "source_page": "p. 474 (PDF p. 482)",
            "source_quote": "The motion carried by the following vote",
            "checked_by": "journal",
            "checked_on": "2026-12-02",
            "sample": "targeted",
            "note": "the override's roll call follows a failed substitute motion to adjourn (validator round 92)",
        }
        for f, v in (("outcome", "passed"), ("yes", "25"), ("no", "5"))
    ],
    *[
        {
            "id": f"fv-2003-senate-HB2378-override-{f}",
            "table": "floor_votes",
            "key": {"year": 2003, "chamber": "senate", "date": "2003-06-19", "measure": "HB2378", "motion": "veto override"},
            "field": f,
            "expected": v,
            "source_url": AZMEMORY.format(45577),
            "source_page": "p. 428",
            "source_quote": "The motion failed to pass by the following roll call vote",
            "checked_by": "journal",
            "checked_on": "",
            "sample": "targeted",
            "note": "overridden in the House 40-19 on May 15; failed in the Senate (validator round 92)",
        }
        for f, v in (("outcome", "failed"), ("yes", "14"), ("no", "15"))
    ],
    {
        "id": "act-1913-2s-SB59-chapter",
        "table": "acts",
        "key": {"session_slug": "1st-legislature-2nd-special-session", "bill": "SB59"},
        "field": "chapter",
        "expected": "51",
        "source_url": AZMEMORY.format(20954),
        "source_page": "p. 35",
        "source_quote": "CHAPTER 51. (S. B. No. 59.)",
        "checked_by": "journal",
        "checked_on": "2026-12-02",
        "sample": "targeted",
        "note": "the scan prints the 1 of 51 so the OCR reads it as a pound sign; the book's chapter numbers jump from "
        "23 to 51 (tests/test_azmemory_ingest.py). checked_by journal: the session-law volume's page",
    },
    {
        "id": "act-1913-2s-SB59-signed",
        "table": "acts",
        "key": {"session_slug": "1st-legislature-2nd-special-session", "bill": "SB59"},
        "field": "signed_date",
        "expected": "1913-04-03",
        "source_url": AZMEMORY.format(20954),
        "source_page": "p. 36",
        "source_quote": "Approved April 3, 1913.",
        "checked_by": "journal",
        "checked_on": "2026-12-02",
        "sample": "targeted",
        "note": "checked_by journal: the session-law volume's page",
    },
    {
        "id": "bm-2022-general-210-not-on-ballot",
        "table": "ballot_measures",
        "key": {"election": "2022 General", "number": 210},
        "field": "not_on_ballot",
        "expected": "Removed from the General Election Ballot by the Arizona Supreme Court",
        "source_url": AZMEMORY.format(255614),
        "source_page": "p. 134",
        "source_quote": "Proposition 210 was removed from the General Election Ballot",
        "checked_by": "journal",
        "checked_on": "2026-12-02",
        "sample": "targeted",
        "note": "the Secretary of State's 2022 publicity pamphlet's notice; the page number is that of the pamphlet "
        "reading the index used, its text confirmed on the same page. checked_by journal: the printed source",
    },
    {
        "id": "amd-2024-SB1162-H1162COMMERCE",
        "table": "bill_amendments",
        "key": {"year": 2024, "bill": "SB1162", "file": "H.1162COMMERCE.DOCX.htm"},
        "field": "status",
        "expected": "adopted",
        "source_url": "https://www.azleg.gov/legtext/56leg/2R/adopted/H.1162COMMERCE.DOCX.htm",
        "source_page": "",
        "source_quote": "",
        "checked_by": "validator-official-site",
        "checked_on": "",
        "sample": "targeted",
        "note": "apps.azleg.gov lists the House Commerce amendment as adopted (validator round 91); the file was never "
        "captured by the Wayback Machine, so an index built before it is fetched does not hold it",
    },
]


def _volumes() -> dict[str, list[dict]]:
    """Volume node -> the sessions bound in it (data/sessions.yaml)."""
    out: dict[str, list[dict]] = {}
    for s in yaml.safe_load((ROOT / "data" / "sessions.yaml").read_text())["sessions"]:
        for v in s.get("volumes") or []:
            out.setdefault(str(v), []).append(s)
    return out


def _session_for(row: dict, volumes: dict[str, list[dict]]) -> str | None:
    """The session of a reviewed row's act: the one its volume binds, told apart by the queue's session and year."""
    cands = [s for s in volumes.get(str(row.get("node")), []) if s["year"] == row["year"]]
    if row.get("session") == "regular":
        cands = [s for s in cands if s["slug"].endswith("-regular-session")]
    elif row.get("session"):
        cands = [s for s in cands if re.search(rf"-{row['session']}(?:st|nd|rd|th)-special-session$", s["slug"])]
    elif len(cands) > 1:  # no session named: the queue means the regular session where the volume binds one
        reg = [s for s in cands if s["slug"].endswith("-regular-session")]
        cands = reg if len(reg) == 1 else cands
    return cands[0]["slug"] if len(cands) == 1 else None


def _restates(slug: str, chapter: str, act_section: str, page_says: Sequence[str] = ()) -> bool:
    """An act section that amends an earlier session law's transfer section and gives its renumberings no new day
    (1998 ch. 276 sec. 6): the act parser reads no renumbering from it. ``page_says``: the section's text as the review
    file quotes it, read where the act files are not on disk (a clone of the code without ``ars/``)."""
    from azlex_tools.session_laws import acts

    texts = [
        p.read_text(encoding="utf-8")
        for p in ROOT.glob(f"ars/*/{slug}/session-laws*/sections/chapter-{chapter}/section-{act_section}.md")
    ]
    texts = [t.split("---", 2)[2] if t.startswith("---") else t for t in texts[:1]] or [
        q.replace("\\n", "\n") for q in page_says if re.match(rf"Sec(?:tion|\.)\s+{re.escape(act_section)}\.", q)
    ][:1]
    for text in texts:
        unit = acts.Unit(number=act_section, kind="", text=text)
        return bool(acts._AMENDS_SESSION_LAW.match(acts.strip_unit_prefix(unit.text)[0][:400])) and not acts._restated_from(unit)
    return False


def _page_says() -> dict[tuple[int, str, str], list[str]]:
    """The review file's "page says" quotes by (year, chapter, act section): the third cell from a row's end."""
    from azlex_tools.session_laws import reviewed

    out: dict[tuple[int, str, str], list[str]] = {}
    for line in (ROOT / "data" / "review" / "reviewed.md").read_text(encoding="utf-8").splitlines():
        if not reviewed._ROW.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 12 and cells[-3]:
            out.setdefault((int(cells[1]), cells[2], cells[3]), []).append(cells[-3])
    return out


def from_reviewed() -> list[dict]:
    from azlex_tools.session_laws import reviewed

    volumes = _volumes()
    quotes = _page_says()
    out: dict[str, dict] = {}  # by key: a later row on the same change (a second reading of the page) replaces it
    rows = reviewed.load(ROOT / "data" / "review" / "reviewed.md")
    withdrawn = reviewed.withdrawn_rows(rows)  # a reading the reviewer's later reading of the page replaced
    for row in rows:
        if row["n"] in withdrawn:
            continue
        if not reviewed.basis_of(row["settled_by"], row["n"]).startswith(f"{reviewed.BASIS} by a human reviewer"):
            continue
        if not row.get("act_section") or row.get("only") or not row.get("changes"):
            continue
        slug = _session_for(row, volumes)
        if not slug:
            continue
        restates = _restates(
            slug, row["chapter"], row["act_section"], quotes.get((row["year"], row["chapter"], row["act_section"]), [])
        )
        for c in row["changes"]:
            if c["kind"] != "ars" or not c.get("section") or c["action"] not in ("add", "repeal", "amend", "renumber"):
                continue
            if restates and c["action"] == "renumber":
                continue  # the page is read right, but the renumbering is the earlier law's: the index holds no row here
            if c.get("eff_date") or c.get("scope_title"):
                continue
            if c["action"] == "renumber" and not c.get("new_number"):
                continue
            key = {"session_slug": slug, "chapter": row["chapter"], "act_section": row["act_section"],
                   "action": c["action"], "section": c["section"]}  # fmt: skip
            if row["action"] == "missing":
                # an act section the parser read nothing from: its number is the queue's guess, not the page's
                del key["act_section"]
            field, expected = ("new_number", c["new_number"]) if c["action"] == "renumber" else ("confidence", "high")
            out[json.dumps(key, sort_keys=True)] = {
                "id": f"rv-{row['n']}-{c['action']}-{c['section']}", "table": "act_sections", "key": key,
                "field": field, "expected": expected, "source_url": AZMEMORY.format(row["node"]),
                "source_page": f"p. {row['page']}" if row.get("page") else "", "source_quote": "",
                "checked_by": "human-reviewer", "checked_on": "", "sample": "reviewed",
                "note": f"data/review/reviewed.md row {row['n']}: a human reviewer read the page"
                + ("; confidence high is how the index marks a change read off the page" if field == "confidence" else ""),
            }  # fmt: skip
    return list(out.values())


_NODE_PAGE = re.compile(r"(?:node|file)\s+(\d+)\s+p\.\s*(\d+)")


def from_act_bills() -> list[dict]:
    from azlex_tools.session_laws import act_bills

    out = []
    for (session, chapter), r in act_bills.load(ROOT / "data" / "review" / "act_bills.tsv").items():
        m = _NODE_PAGE.search(r["evidence"])
        if r["basis"] != "human" or not m:
            continue
        out.append({"id": f"ab-{session}-{chapter}", "table": "acts", "key": {"session_slug": session, "chapter": chapter},
                    "field": "bill", "expected": r["bill"], "source_url": AZMEMORY.format(m.group(1)),
                    "source_page": f"p. {m.group(2)}", "source_quote": "", "checked_by": "human-reviewer",
                    "checked_on": "2026-11-30", "sample": "reviewed",
                    "note": f"data/review/act_bills.tsv: {r['evidence']}"})  # fmt: skip
    return out


def from_bill_file_facts() -> list[dict]:
    from azlex_tools.bill_files import reviewed

    fields = {"outcome": "outcome", "chapter": "chapter", "signed": "signed_date"}
    out = []
    for r in reviewed.load(ROOT / "data" / "review" / "bill_file_facts.tsv"):
        m = _NODE_PAGE.search(r["evidence"])
        if r["field"] not in fields or not m or "human" not in r["read_by"]:
            continue
        item = re.search(r"bill-files/(\w+)\.md", r["evidence"])
        out.append({"id": f"bf-{r['session']}-{r['bill']}-{r['field']}", "table": "bill_files",
                    "key": {"session_slug": r["session"], "bill": r["bill"]}, "field": fields[r["field"]],
                    "expected": r["value"], "source_url": AZMEMORY.format(m.group(1)), "source_page": f"p. {m.group(2)}",
                    "source_quote": "", "checked_by": "human-reviewer", "checked_on": "", "sample": "reviewed",
                    "note": "data/review/bill_file_facts.tsv" + (f" (data/review/bill-files/{item.group(1)}.md)" if item else "")})  # fmt: skip
    return out


def from_name_slips() -> list[dict]:
    from azlex_tools.people import rosters

    out = []
    for (session, chamber, as_read), (printed, note) in rosters.reviewed_slips(
        ROOT / "data" / "review" / "name_slips.tsv"
    ).items():
        m = re.search(r"\((\d+) p\. (\d+)\)", note)
        if not m or "human reviewer" not in note:
            continue
        day = re.search(r"\d{4}-\d{2}-\d{2}", note)
        out.append({"id": f"ns-{session}-{chamber}-{re.sub(r'[^A-Za-z]+', '', printed)}", "table": "members",
                    "key": {"session_slug": session, "chamber": chamber, "name": printed}, "field": register.ROW,
                    "expected": "", "source_url": AZMEMORY.format(m.group(1)), "source_page": f"p. {m.group(2)}",
                    "source_quote": "", "checked_by": "human-reviewer", "checked_on": day.group(0) if day else "",
                    "sample": "reviewed",
                    "note": f"the roster prints {printed} (OCR read {as_read}); data/review/name_slips.tsv"})  # fmt: skip
    return out


_DATE_ROW = re.compile(
    r"^\| (D\d+) \| (\d{4}) \| (\S+) \| ([^|]*) \|.*\[p\. (\d+)\]\((https://[^)]+)\) \| (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}) \(taken (\d{4}-\d{2}-\d{2})\)"
)


def from_session_dates() -> list[dict]:
    out, seen = [], set()
    for line in (ROOT / "data" / "review" / "session-dates.md").read_text().splitlines():
        m = _DATE_ROW.match(line)
        if not m:
            continue
        item, _year, slug, needed, page, url, convened, sine_die, taken = m.groups()
        for field, value in (("convened", convened), ("sine_die", sine_die)):
            word = "sine die" if field == "sine_die" else "convened"
            if word not in needed or (slug, field) in seen:
                continue
            seen.add((slug, field))
            out.append({"id": f"sd-{slug}-{field}", "table": "sessions", "key": {"slug": slug}, "field": field,
                        "expected": value, "source_url": url, "source_page": f"p. {page}", "source_quote": "",
                        "checked_by": "human-reviewer", "checked_on": taken, "sample": "reviewed",
                        "note": f"data/review/session-dates.md {item}"})  # fmt: skip
    return out


def seeds() -> list[dict]:
    rows = [*from_reviewed(), *from_act_bills(), *from_bill_file_facts(), *from_name_slips(), *from_session_dates(), *TARGETED]
    return [{**r, "key": json.dumps(r["key"], ensure_ascii=False)} for r in rows]


HEADER = """The verified-facts register (ADR 0016; docs/adr/0016-verifying-the-index.md). One fact a row: in `table`, the one
row `key` names (natural-key columns as JSON, never a row id) has `expected` in `field`; field "(row)" asks only that
exactly one row match. Checked against every build by scripts/verify/check_facts.py. A fact belongs here only with
its source cited (`source_url`, `source_page`): a primary or reputable source, never a model's memory; apps.azleg.gov
seen in a browser verifies a fact but is never imported as data. checked_by: human-reviewer, validator-official-site,
audit-web, journal. sample: "reviewed" (the review files), "targeted", or "audit-<date>-<seed>" (a sampled audit,
read by scripts/verify/accuracy_report.py). Seeded by scripts/verify/seed_facts.py; audits load through
scripts/verify/import_audit.py."""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--facts", type=Path, default=register.FACTS)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    have = register.read(a.facts)
    ids = {r["id"] for r in have}
    new, dup = [], set()
    for r in seeds():
        if r["id"] in ids or r["id"] in dup:
            continue
        dup.add(r["id"])
        bad = register.validate(r)
        if bad:
            raise ValueError(f"seed {r['id']}: {bad}")
        new.append(r)
    for r in new if a.dry_run else []:
        print("\t".join(str(r.get(c, "")) for c in register.COLUMNS))
    if not a.dry_run:
        register.write(have + new, a.facts, header=HEADER)
    print(f"{a.facts}: {len(have)} rows kept, {len(new)} added", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
