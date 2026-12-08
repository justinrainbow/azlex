"""The bill files the reader wrote, set against what the index already knows of the same session: the acts (chaptered
bills), the journals' floor votes, and the journals' histories of bills. Read-only on dist/azlex.sqlite; writes a
review report (counts and facts, short quotes).

    uv run python -m azlex_tools.bill_files.check --year 1969 --out data/research/bill_files \\
        --db dist/azlex.sqlite --report data/review/bill_files_1969.md

The report's generated sections end at the "Spot check" heading; text from that heading on is kept when the report
is written again (it is checked by hand against the page images).
"""

from __future__ import annotations

import argparse
import collections
import re
import sqlite3
from pathlib import Path

from azlex_tools import frontmatter, sessions_data
from azlex_tools.journals import journal_chapters as jc

SPOT_HEAD = "## Spot check"
JOURNAL_MANIFEST = Path("data/research/azmemory_manifest/manifest_2026-11-19.tsv")


def load_files(out: Path, year: int) -> list[dict]:
    """Each bill.md of ``year``: its front matter, plus its documents' front matter under ``_docs``."""
    rows = []
    for f in sorted((out / str(year)).glob("*/*/bill.md")):
        fm, _ = frontmatter.load(f.read_text(encoding="utf-8"))
        fm["_dir"] = f.parent
        rows.append(fm)
    return rows


def _key(bill: str) -> tuple:
    m = re.match(r"([A-Z]+)(\d+)", bill)
    return (m.group(1), int(m.group(2))) if m else (bill, 0)


def words(text: str | None) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-z]{4,}", (text or "").lower())
        if w not in {"arizona", "revised", "statutes", "section", "sections", "relating", "amending"}
    }


def similarity(a: str | None, b: str | None) -> float | None:
    """The share of the act title's words (four letters or more, the stock words left out) the file's title has."""
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return None
    return round(len(wa & wb) / len(wb), 2)


def doc_title(bill_dir: Path, doc: dict) -> str | None:
    """The title under AN ACT on a bill document's first page."""
    from azlex_tools.bill_files import reader

    path = bill_dir / doc["file"]
    if not path.exists():
        return None
    _, body = frontmatter.load(path.read_text(encoding="utf-8"))
    first = body.split("<!-- page ", 2)
    text = first[1] if len(first) > 1 else body
    return reader.title(reader.lines_of(text)).get("value")


def amended_title(bill_dir: Path, doc: dict) -> str | None:
    """The title an amendment gives the bill, from its document's front matter."""
    path = bill_dir / doc["file"]
    if not path.exists():
        return None
    fm, _ = frontmatter.load(path.read_text(encoding="utf-8"))
    return fm.get("title_amended")


def journal_measures(manifest: Path, year: int) -> dict[str, set[str]]:
    """chamber -> the measures its journal's history of bills has an entry for."""
    out: dict[str, set[str]] = {}
    if not manifest.exists():
        return out
    for j in jc.journal_journals(manifest, (year, year)):
        pages = jc.journal_pages(j["node"])
        if pages:
            out[j["chamber"]] = out.get(j["chamber"], set()) | jc.history_bills(pages, year, j["chamber"])
    return out


# a chaptered or signed version's marks: "CHAPTER 95", "Approved April 16, 1969", "Filed in the office of the Secretary
# of State"
ENACTED = re.compile(
    r"^\s*CHAPTER\s+\d{1,3}\s*$|\bApproved\s+(?:by\s+the\s+Governor\s+)?\w+\s+\d{1,2},?\s+19\d\d"
    r"|Filed\s+in\s+the\s+office\s+of\s+the\s+Secretary",
    re.I | re.M,
)


def enacted_marks(files: list[dict]) -> list[str]:
    """The documents whose text prints a chapter heading, an approval date or a filing line: "<bill> <file>"."""
    out = []
    for f in files:
        for d in f["documents"]:
            path = f["_dir"] / d["file"]
            if path.exists() and ENACTED.search(frontmatter.load(path.read_text(encoding="utf-8"))[1]):
                out.append(f"{f['bill']} {d['file']}")
    return out


def build(
    files: list[dict], con: sqlite3.Connection, session: sessions_data.Session, histories: dict[str, set[str]]
) -> list[str]:
    slug, year = session.slug, session.year
    con.row_factory = sqlite3.Row
    acts = {r["bill"]: dict(r) for r in con.execute("SELECT * FROM acts WHERE session_slug = ? AND bill IS NOT NULL", (slug,))}
    votes = [dict(r) for r in con.execute("SELECT * FROM floor_votes WHERE session_slug = ?", (slug,))]
    vetoes = {r["bill"] for r in con.execute("SELECT bill FROM vetoes WHERE session_slug = ? AND bill IS NOT NULL", (slug,))}
    sponsors_n = con.execute("SELECT count(*) FROM sponsors WHERE session_slug = ?", (slug,)).fetchone()[0]
    by_bill = {f["bill"]: f for f in files}
    # an item whose jacket prints another session is that session's measure; a second jacket inside an item is its
    # measure's file too (S.B. 33's inside S.B. 32's)
    elsewhere = {
        f["bill"] for f in files if ((f.get("jacket") or {}).get("session") or {}).get("note") == "not the item's session"
    }
    inner = {
        d["measure"]: f["bill"]
        for f in files
        for d in f["documents"]
        if d["kind"] == "bill" and d.get("measure") and d["measure"] != f["bill"] and d["pages"][0] > 1
    }
    have = (set(by_bill) - elsewhere) | set(inner)
    vote_measures = collections.defaultdict(set)
    for v in votes:
        if v["measure"]:
            vote_measures[v["chamber"]].add(v["measure"])
    out: list[str] = []
    w = out.append

    # --- what the files hold --------------------------------------------------------------------------------
    pages = sum(f["pages"] for f in files)
    kinds: collections.Counter[str] = collections.Counter()
    sources: collections.Counter[str] = collections.Counter()
    doc_kinds: collections.Counter[str] = collections.Counter()
    per_bill: collections.Counter[int] = collections.Counter()
    versions: collections.Counter[str] = collections.Counter()
    amend: collections.Counter[str] = collections.Counter()
    vision: collections.Counter[str] = collections.Counter()
    for f in files:
        kinds.update(f["page_kinds"])
        sources.update(f["page_sources"])
        per_bill[len(f["documents"])] += 1
        for d in f["documents"]:
            doc_kinds[d["kind"]] += 1
            if d["kind"] == "bill":
                versions[d.get("version") or "not printed"] += 1
            if d["kind"] == "amendment":
                amend[f"{d.get('chamber') or 'chamber not read'}{', marked adopted' if d.get('adopted') else ''}"] += 1
        for v in f["vision"]:
            vision[v["what"].split(":")[0]] += 1
    w(f"## What the {year} files hold")
    w("")
    n_items = sum(len(f.get("files") or [f]) for f in files)
    w(
        f"{n_items} items, {pages} pages ({', '.join(f'{n} {s}' for s, n in sources.most_common())} text)"
        + (f", {len(files)} bills." if n_items != len(files) else ".")
    )
    w("")
    w("Page kinds: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()) + ".")
    w("")
    w("Documents: " + ", ".join(f"{k} {n}" for k, n in doc_kinds.most_common()) + ".")
    w("Bill versions as printed: " + ", ".join(f"{k} {n}" for k, n in versions.most_common()) + ".")
    w("Amendments: " + ", ".join(f"{k} {n}" for k, n in amend.most_common()) + ".")
    w("")
    w("Documents per bill: " + ", ".join(f"{k}: {n}" for k, n in sorted(per_bill.items())) + ".")
    w("")
    w(
        "For a vision-model reading (listed per bill under `vision`, not guessed): "
        + ", ".join(f"{k} {n}" for k, n in vision.most_common())
        + "."
    )
    w("")
    inside = [
        f"{f['bill']} pp. {d['pages'][0]}-{d['pages'][-1]} ({d['measure']})"
        for f in files
        for d in f["documents"]
        if d["kind"] == "bill" and d.get("measure") and d["measure"] != f["bill"]
    ]
    if inside:
        w("Another measure's jacket inside a file (or the number misread): " + ", ".join(inside) + ".")
        w("")

    # --- jacket facts ---------------------------------------------------------------------------------------
    st: collections.Counter[str] = collections.Counter()
    names: collections.Counter[str] = collections.Counter()
    forms: collections.Counter[str] = collections.Counter()
    ink = []
    other_session: list[str] = []
    for f in files:
        j = f.get("jacket")
        if not j:
            st["no jacket read"] += 1
            continue
        if (j.get("session") or {}).get("note") == "not the item's session":
            other_session.append(f"{f['bill']} ({j['session'].get('read')})")
        for k in ("session", "chamber", "bill", "introduced"):
            st[f"{k}: {j[k]['status']}"] += 1
        sp = j["sponsors"]
        st[f"sponsors: {sp['status']}{' (a committee)' if sp.get('committee') else ''}"] += 1
        for n in sp.get("names", []):
            names[n["status"]] += 1
        forms[j.get("form") or "?"] += 1
        if j.get("form_ink") is not None:
            ink.append(j["form_ink"])
    w("## Jacket facts")
    w("")
    w(
        "A fact is clean when it passes a stated test: the chamber and number equal the item's title; the introduced date "
        f"parses, falls within the session ({session.convened} to {session.sine_die}) and is in order with the dates of "
        "the measures numbered around it (a chamber numbers its bills as they are introduced); a sponsor's surname is on "
        "the chamber's roster (members.md) once, or once in the district the jacket gives. Everything else is uncertain."
    )
    w("")
    for k, n in sorted(st.items()):
        w(f"- {k}: {n}")
    w(f"- sponsor names: {names['clean']} clean, {names['uncertain']} uncertain (the index has {sponsors_n} sponsors for {year})")
    w("")
    if other_session:
        w(
            "Jackets of another session filed among this year's (the item's title gives this session; the jacket prints "
            "another): " + ", ".join(other_session) + "."
        )
        w("")
    if ink:
        w(
            f"The status form (Referred to, Committee of Whole, 3rd Reading Aye/No/Absent, the other chamber's action, Sent "
            f"to Governor, Action): {forms.get('blank', 0)} blank by the ink test, {forms.get('inked', 0)} with entries, "
            f"{forms.get('not measured', 0)} not measured (anchors not found). Dark share of the form's area, ruled lines "
            f"left out: median {sorted(ink)[len(ink) // 2]}, maximum {max(ink)}."
            + (
                " No jacket shows entries: these jackets carry no committee referrals, readings, votes or final action."
                if not forms.get("inked")
                else ""
            )
        )
        w("")

    # --- coverage -------------------------------------------------------------------------------------------
    w("## Coverage against the index")
    w("")
    hs, ss = histories.get("house", set()), histories.get("senate", set())
    w(
        f"The items: {sum(1 for b in by_bill if b.startswith('S'))} Senate measures, "
        f"{sum(1 for b in by_bill if b.startswith('H'))} House measures, in the collection's "
        f"{', '.join(sorted({str(x.get('collection')) for f in files for x in f.get('files') or [f]}))} series. Counted below as this session's files: "
        f"the items less those whose jacket prints another session ({', '.join(sorted(elsewhere, key=_key)) or 'none'}), "
        f"plus the measures whose jacket is filed inside another's item "
        f"({', '.join(f'{m} in {b}' for m, b in sorted(inner.items())) or 'none'})."
    )
    w("")
    for label, s in (("Senate journal's history of bills", ss), ("House journal's history of bills", hs)):
        if not s:
            continue
        for ch in ("S", "H"):
            mine = {b for b in s if b.startswith(ch)}
            w(
                f"- {label}, {'Senate' if ch == 'S' else 'House'} measures: {len(mine)}; in the files {len(mine & have)}; "
                f"not in the files {len(mine - have)}{_list(mine - have)}"
            )
    files_not_hist = {b for b in have if b not in ss and b not in hs}
    w(f"- in the files, in neither journal's history: {len(files_not_hist)}{_list(files_not_hist)}")
    sen_votes_h = {m for m in vote_measures["senate"] if m.startswith("H")}
    w(
        f"- House measures with a Senate floor vote in the index: {len(sen_votes_h)}; in the files {len(sen_votes_h & have)}; "
        f"not in the files {len(sen_votes_h - have)}{_list(sen_votes_h - have)}"
    )
    hb_files = {b for b in have if b.startswith("H")}
    w(
        f"- House measures in the files with no Senate floor vote in the index: {len(hb_files - vote_measures['senate'])}"
        f"{_list(hb_files - vote_measures['senate'])}"
    )
    act_bills = set(acts)
    w(
        f"- acts and resolutions of {year} with a bill number: {len(act_bills)}; in the files {len(act_bills & have)}; not in "
        f"the files {len(act_bills - have)}{_list(act_bills - have)}"
    )
    w(
        f"- vetoed (index): {', '.join(sorted(vetoes, key=_key)) or 'none'}; in the files: {', '.join(sorted(vetoes & have, key=_key)) or 'none'}"
    )
    w("")

    collections_ = sorted({str(x.get("collection")) for f in files for x in f.get("files") or [f]})
    if len(collections_) > 1:
        coverage_by_collection(w, files, collections_, elsewhere, hs, ss, act_bills)
        both_collections(w, files)

    records = house_records(files)
    if records:
        house_record_section(w, records, acts, votes, vetoes)

    # --- acts -----------------------------------------------------------------------------------------------
    marks = enacted_marks(files)
    w("## Bills that became law: the file against the act")
    w("")
    w(
        f"Documents whose text matches a chapter heading, an approval date or a filing line: {len(marks)}{_list(marks)} "
        "(each to be read: a bill's own text can cite an approval or carry a chapter heading). Where no file marks the "
        "enactment and the jackets' Sent to Governor and Action lines are blank, the act can be checked only by "
        "title: the title under AN ACT on the file's "
        "last bill document (a typed reprint where there is one), against the act's title in the index, as the share of "
        "the act title's words the file's title has."
    )
    w("")
    buckets: collections.Counter[str] = collections.Counter()
    rows = []
    for b in sorted(act_bills & have, key=_key):
        f = by_bill[b]
        bills = [d for d in f["documents"] if d["kind"] == "bill"]
        last = bills[-1] if bills else None
        t_last = doc_title(f["_dir"], last) if last else None
        t_intro = ((f.get("jacket") or {}).get("title") or {}).get("value")
        amended = [t for d in f["documents"] if d["kind"] == "amendment" and (t := amended_title(f["_dir"], d))]
        act_title = acts[b]["title_text"]
        s_last, s_intro = similarity(t_last, act_title), similarity(t_intro, act_title)
        s_amend = similarity(amended[-1], act_title) if amended else None
        kind = "introduced only" if last is None or last.get("version") == "introduced" else "reprint"
        best = max((x for x in (s_last, s_amend) if x is not None), default=None)
        if best is None:
            bucket = f"{kind}: title not read"
        elif best >= 0.7:
            bucket = f"{kind}: matches (>= 0.7)"
        elif best >= 0.4:
            bucket = f"{kind}: partly (0.4-0.7)"
        else:
            bucket = f"{kind}: differs or unread (< 0.4)"
        buckets[bucket] += 1
        rows.append((b, acts[b]["chapter"], acts[b]["signed_date"], kind, s_intro, s_last, s_amend))
    w(
        "Each act's bill by its file's last version, and the better of two readings: the last version's title, and the "
        'title the last amendment gives ("Amend title to read: ...").'
    )
    w("")
    for k, n in sorted(buckets.items()):
        w(f"- {k}: {n}")
    w("")
    w("| bill | chapter | signed (index) | last version | introduced title | last version's title | last amended title |")
    w("|---|---:|---|---|---:|---:|---:|")
    for b, ch, sd, kind, si, sl, sa in rows:
        cells = ["" if x is None else str(x) for x in (si, sl, sa)]
        w(f"| {b} | {ch} | {sd or ''} | {kind} | {' | '.join(cells)} |")
    w("")

    # --- tallies --------------------------------------------------------------------------------------------
    w("## Jacket tallies against the floor votes")
    w("")
    w(
        f"Jackets with entries on the form (3rd Reading Aye/No/Absent among them): {forms.get('inked', 0)}; those go to "
        "the vision queue, and there is no jacket tally read from the text to set against floor_votes. What the files carry of the floor: the conference committee reports, by bill and typed date, "
        "against the index's conference-report votes; and the Senate's floor amendment sheets, whose results are "
        "handwritten (vision queue)."
    )
    w("")
    conf_votes = collections.defaultdict(list)
    for v in votes:
        if v["motion"] == "conference report" and v["measure"]:
            conf_votes[v["measure"]].append(v)
    w("| bill | report (file) | typed date | committee | conference-report votes (index) |")
    w("|---|---|---|---|---|")
    n_conf = 0
    for f in sorted(files, key=lambda f: _key(f["bill"])):
        for d in f["documents"]:
            if d["kind"] != "conference_report":
                continue
            n_conf += 1
            vs = (
                "; ".join(
                    f"{v['chamber']} {v['date']} {v['yes']}-{'?' if v['no'] is None else v['no']}"
                    for v in conf_votes.get(f["bill"], [])
                )
                or "none"
            )
            w(f"| {f['bill']} | p. {d['pages'][0]} | {d.get('date') or ''} | {d.get('committee') or ''} | {vs} |")
    w("")
    conf_bills_files = {f["bill"] for f in files if any(d["kind"] == "conference_report" for d in f["documents"])}
    conf_amend = {
        f["bill"] for f in files if any(d["kind"] == "amendment" and d.get("chamber") == "conference" for d in f["documents"])
    }
    w(
        f"{n_conf} reports in {len(conf_bills_files)} files; conference amendments in {len(conf_amend)} more files "
        f"({_list(conf_amend - conf_bills_files, cap=40).lstrip(': ') or 'none'}). Measures with a conference-report vote "
        f"in the index: {len(conf_votes)}; with neither a report nor a conference amendment in the file: "
        f"{_list(set(conf_votes) - conf_bills_files - conf_amend, cap=40).lstrip(': ') or 'none'}."
    )
    w("")
    return out


def coverage_by_collection(w, files: list[dict], colls: list[str], elsewhere: set[str], hs: set, ss: set, acts: set) -> None:
    """Each collection's files against the journals' histories and the acts (1971 on, both chambers' collections)."""
    w("### Coverage per collection")
    w("")
    w(
        "| collection | files | Senate measures | House measures | Senate history's measures in it | House history's measures in it | acts in it |"
    )
    w("|---|---:|---:|---:|---:|---:|---:|")
    for c in colls:
        held = {f["bill"] for f in files for x in f.get("files") or [f] if x.get("collection") == c} - elsewhere
        n = sum(1 for f in files for x in f.get("files") or [f] if x.get("collection") == c)
        cells = [
            str(n),
            str(sum(1 for b in held if b.startswith("S"))),
            str(sum(1 for b in held if b.startswith("H"))),
            f"{len(ss & held)} of {len(ss)}" if ss else "",
            f"{len(hs & held)} of {len(hs)}" if hs else "",
            f"{len(acts & held)} of {len(acts)}",
        ]
        w(f"| {c} | " + " | ".join(cells) + " |")
    w("")
    for c in colls:
        own = "H" if c == "house" else "S"
        held = {f["bill"] for f in files for x in f.get("files") or [f] if x.get("collection") == c}
        other = {b for b in held if not b.startswith(own)}
        w(f"- {c} collection: the other chamber's measures in it {len(other)}{_list(other, cap=15)}")
    w("")


def both_collections(w, files: list[dict]) -> None:
    """How a bill's two copies (the House's and the Senate's collection) differ: documents, versions, amendments by
    chamber, pages."""
    two = [f for f in files if len({x["collection"] for x in f.get("files") or []}) > 1]
    w("### Bills in both chambers' collections")
    w("")
    w(f"{len(two)} bills have a file in each collection.")
    w("")
    tally: collections.Counter[str] = collections.Counter()
    examples: dict[str, list[str]] = collections.defaultdict(list)
    for f in two:
        per: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
        pages = {x["collection"]: x["pages"] for x in f["files"]}
        for d in f["documents"]:
            c = d["collection"]
            per[c]["documents"] += 1
            if d["kind"] == "bill":
                per[c]["bill versions"] += 1
            if d["kind"] == "amendment":
                per[c][f"{d.get('chamber') or 'unread'} amendments"] += 1
            if d["kind"] in ("conference_report", "floor_amendment"):
                per[c][d["kind"]] += 1
        h, s_ = per.get("house", collections.Counter()), per.get("senate", collections.Counter())
        keys = set(h) | set(s_)
        if all(h[k] == s_[k] for k in keys) and pages.get("house") == pages.get("senate"):
            tally["same documents and pages"] += 1
            continue
        for k in sorted(keys):
            if h[k] > s_[k]:
                tally[f"house copy has more {k}"] += 1
                examples[f"house copy has more {k}"].append(f["bill"])
            elif s_[k] > h[k]:
                tally[f"senate copy has more {k}"] += 1
                examples[f"senate copy has more {k}"].append(f["bill"])
    w("| difference | bills | e.g. |")
    w("|---|---:|---|")
    for k, n in sorted(tally.items(), key=lambda kv: -kv[1]):
        w(f"| {k} | {n} | {', '.join(sorted(examples.get(k, []), key=_key)[:6])} |")
    w("")
    st: collections.Counter[str] = collections.Counter()
    for f in two:
        j = f.get("jacket") or {}
        for k in ("bill", "introduced", "chamber", "session"):
            x = j.get(k) or {}
            st[f"{k}: {'the files differ' if 'files differ' in str(x.get('note')) else x.get('status')}"] += 1
    w(
        "Their jackets merged (a fact the same in both files clean; different values uncertain, both quoted): "
        + ", ".join(f"{k} {n}" for k, n in sorted(st.items()))
        + "."
    )
    w("")


RECORD_FIELDS = (
    "first_reading",
    "second_reading",
    "rules_report",
    "committee_of_whole",
    "engrossing",
    "third_reading",
    "third_reading_tally",
    "senate_action",
    "senate_tally",
    "senate_amended",
    "final_passage_tally",
    "governor_action",
    "governor_date",
    "governor_signed",
    "chapter",
)


def house_records(files: list[dict]) -> dict[str, dict]:
    """bill -> the House record's settled facts (``jacket.house_record`` of the bill's House-collection file)."""
    out = {}
    for f in files:
        for j in [x.get("jacket") for x in f.get("files") or []] + [f.get("jacket")]:
            if j and j.get("house_record"):
                out[f["bill"]] = j["house_record"]
                break
    return out


def house_record_section(w, records: dict[str, dict], acts: dict, votes: list[dict], vetoes: set) -> None:
    """The House's records as the two vision readers read them: per field, how each fact was settled; where a
    settled fact and the index differ; what the records add to the index."""
    w("### The House's records, read by two vision models")
    w("")
    w(
        f"{len(records)} records. A fact is accepted where both readers give the same value (glm+deepseek), or where one "
        "reader's value is the index's (the chapter and signed date in acts, a tally or date in floor_votes); anything "
        "else stays uncertain, both readings quoted. The Governor's line gives two dates, the day the House was told and, in "
        'parentheses, the day he acted ("4/19 Signed (4/16)"): only the second is checked against acts.signed_date, '
        "and where both readers differ from it the volume's printed date stands and the record's stays uncertain. The "
        "Senate's action is likewise the day the House was told, often the sitting day after the Senate's vote, so it is "
        'settled by the readers alone. A date written with its slash read as a digit ("5710" for 5/10) or '
        'dropped ("513") is read as every month/day it can be, and settled the same way.'
    )
    w("")
    cats: dict[str, collections.Counter[str]] = {k: collections.Counter() for k in RECORD_FIELDS}
    slash = 0
    for rec in records.values():
        for k in RECORD_FIELDS:
            v = rec.get(k)
            if not v:
                cats[k]["not on the form or not read"] += 1
            elif v["status"] == "clean":
                cats[k]["both readers" if v["source"] == "glm+deepseek" else "one reader + the index"] += 1
                slash += bool(v.get("read_as"))
            else:
                cats[k]["uncertain"] += 1
    cols = ["both readers", "one reader + the index", "uncertain", "not on the form or not read"]
    w("| field | " + " | ".join(cols) + " |")
    w("|---|" + "---:|" * len(cols))
    for k in RECORD_FIELDS:
        w(f"| {k} | " + " | ".join(str(cats[k][c]) for c in cols) + " |")
    crow = collections.Counter(r["status"] for rec in records.values() for r in (rec.get("committees") or {}).get("rows", []))
    w(f"| committee rows (name and date) | {crow['clean']} |  | {crow['uncertain']} |  |")
    w("")
    w(f"Facts settled through a slash read as a digit or dropped: {slash}.")
    w("")
    diffs = []
    for b, rec in sorted(records.items(), key=lambda kv: _key(kv[0])):
        for k in RECORD_FIELDS:
            v = rec.get(k) or {}
            if v.get("index_differs"):
                diffs.append(f"| {b} | {k} | {v.get('agreed', v['value'])} | {v['index_differs']} | {v.get('readings')} |")
    w(f"Where both readers agree and the index differs ({len(diffs)}): a misread both made, or an index error.")
    w("")
    if diffs:
        w("| bill | field | the record (both readers) | the index | readings |")
        w("|---|---|---|---|---|")
        for row in diffs[:40]:
            w(row)
        w("")
    house3 = {v["measure"] for v in votes if v["chamber"] == "house" and v["motion"] == "third reading"}
    gain_tally = sorted(
        (b for b, r in records.items() if (r.get("third_reading_tally") or {}).get("status") == "clean" and b not in house3),
        key=_key,
    )
    gain_signed = sorted(
        (
            b
            for b, r in records.items()
            if (r.get("governor_signed") or {}).get("status") == "clean" and not (acts.get(b) or {}).get("signed_date")
        ),
        key=_key,
    )
    gain_veto = sorted(
        (b for b, r in records.items() if (r.get("governor_action") or {}).get("value") == "vetoed" and b not in vetoes), key=_key
    )
    gain_comm = sorted(
        (b for b, r in records.items() if any(x["status"] == "clean" for x in (r.get("committees") or {}).get("rows", []))),
        key=_key,
    )
    w("What the records add to the index:")
    w(f"- a House third-reading tally the index lacks: {len(gain_tally)}{_list(gain_tally, cap=20)}")
    w(f"- a signed date the index lacks: {len(gain_signed)}{_list(gain_signed, cap=20)}")
    w(f"- a veto the index lacks: {len(gain_veto)}{_list(gain_veto, cap=20)}")
    w(
        f"- a House committee history (at least one committee with its report date settled; the index has none for "
        f"these years): {len(gain_comm)}"
    )
    w("")


def _list(items, cap: int = 30) -> str:
    items = sorted(items, key=_key)
    if not items:
        return ""
    more = f" and {len(items) - cap} more" if len(items) > cap else ""
    return ": " + ", ".join(items[:cap]) + more


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--out", type=Path, default=Path("data/research/bill_files"))
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--journal-manifest", type=Path, default=JOURNAL_MANIFEST)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args(argv)
    files = load_files(args.out, args.year)
    slugs = sorted({f["session_slug"] for f in files})
    if not slugs:
        raise SystemExit(f"no bill files read for {args.year}")
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    histories = journal_measures(args.journal_manifest, args.year)
    # a year can hold more than one session (1970: the 2nd regular and the 1st special): each gets its own part
    body: list[str] = []
    for slug in slugs:
        session = sessions_data.load()[slug]
        part = build([f for f in files if f["session_slug"] == slug], con, session, histories)
        body += ([f"## Session {slug}", ""] if len(slugs) > 1 else []) + part
    slug = ", ".join(slugs)
    kept = ""
    if args.report.exists():
        old = args.report.read_text(encoding="utf-8")
        if SPOT_HEAD in old:
            kept = old[old.index(SPOT_HEAD) :]
    head = [
        f"# Bill files {args.year} (Arizona Memory collection 73): the reader's output against the index",
        "",
        f"Generated by `azlex_tools.bill_files.check` from `data/research/bill_files/{args.year}` (written by "
        "`azlex_tools.bill_files.reader`) and `dist/azlex.sqlite` (read only). Research output: nothing here is in the "
        f"index. Session `{slug}`. The bills are public domain; short quotes are the files' own text.",
        "",
    ]
    args.report.write_text("\n".join(head + body) + "\n" + (kept or f"{SPOT_HEAD}\n\n(not yet done)\n"), encoding="utf-8")
    print(f"wrote {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
