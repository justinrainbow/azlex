"""Bill facts from Arizona Memory's Legislative Bill Files (collection 73, 1969-1996), one session file each.

Every measure a chamber kept a file of: its title, sponsors as printed (prime first), final outcome (signed with its
chapter, vetoed, held, failed, filed or unknown) and the events its forms print (referred, committee reports, floor
votes with tallies, transmitted, the Governor's action), each fact with where it was read and how far it is trusted.
The forms are read by ``forms`` (the typed history reports, Senate records, cover memos and the House forms' typed
heads) from the Tesseract readings, and for 1969-75 the settled readings ``reader`` and ``house_record`` wrote.

Confidence, per fact:

* ``high``: two independent readings agree: the two vision readers (GLM-OCR and DeepSeek-OCR-2) on the same page, or
  the House's and the Senate's files of the bill, each read by Tesseract;
* ``medium``: one Tesseract reading of typed text that passed its test (a date within the session, a tally whose
  counts fill the chamber's seats, a chapter number, a title of words);
* ``low``: one reading that did not pass its test, or could not be tested (a tally short of the seats, a garbled title).

The vision readings of the 1979-96 outcome pages, House and Senate records and jacket forms land over the coming days
(``pages.vision_index``): a page both readers read is parsed by the same reader as its Tesseract text, and a fact the
two give alike is ``high``. Nothing here is compared with the index: the act, the journals' floor votes and the
rosters are joined when the index is built (``azlex_tools.index.index_bill_files``), so a disagreement is a finding,
not an overwrite.

    AZLEX_DOWNLOADS=... AZLEX_BILL_FILES_OCR=... uv run python -m azlex_tools.bill_files.facts --out ars [--year 1996]

Writes ``<out>/<year>/<session_slug>/bill-files.md``, each session from all its files, whichever years' manifests
list them (a session convened in November keeps files in two).
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from azlex_tools import frontmatter, sessions_data
from azlex_tools.bill_files import forms, house_record, pages
from azlex_tools.bill_files import reader as R

OUT_NAME = "bill-files.md"
YEARS = range(1969, 1997)
SOURCE = "Arizona Memory's Legislative Bill Files (collection 73)"
COLLECTION_URL = "https://azmemory.azlibrary.gov/nodes/view/73"
SCAN_PAGES = 6  # the forms are at a file's front
OUTCOMES = ("signed", "law without signature", "veto overridden", "vetoed", "filed", "failed", "held", "unknown")


FACTS_ENV = "AZLEX_BILL_FILE_FACTS"


def facts_root(root: Path) -> Path:
    """Where the index reads the session files: the archive (``root``), else the folder ``AZLEX_BILL_FILE_FACTS``
    names (laid out alike: ``<dir>/<year>/<slug>/bill-files.md``), for a bench build of files not yet in it."""
    import os

    v = os.environ.get(FACTS_ENV, "").strip()
    return Path(v) if v else root


def node_url(node: str) -> str:
    return f"https://azmemory.azlibrary.gov/nodes/view/{node}"


# --- one file --------------------------------------------------------------------------------------------------------


def _years(session: sessions_data.Session) -> tuple[int, ...]:
    # a session not adjourned: the year it convened and the next, as for one that ends in its own year
    return forms.Years(range(session.convened.year, (session.sine_die or session.convened).year + 2), session.convened)


def read_file(row: dict, session: sessions_data.Session, ocr: Path, vision: dict | None = None) -> dict:
    """One file's forms: each form found in its first pages, read from its Tesseract rows and, where both vision
    readers read the page, from each of theirs."""
    info = R.parse_title(row["title"])
    node = row["node_id"]
    years = _years(session)
    n = pages.page_count(node, ocr)
    out: dict = {
        "node_id": node,
        "collection": info["collection"],
        "bill": info["bill"],
        "pages": n,
        "forms": [],
    }
    used: set[int] = set()
    p = 1
    while p <= min(n, SCAN_PAGES):
        if p in used:
            p += 1
            continue
        rows = pages.page_rows(node, p, ocr)
        span = [p]
        if forms.is_report(rows):
            k = p + 1
            while k <= n and k <= p + 3:
                nxt = pages.page_rows(node, k, ocr)
                if not forms.is_report_continuation(nxt):
                    break
                rows = rows + nxt
                span.append(k)
                k += 1
        form = detect(rows, years)
        if form is not None:
            form["pages"] = span
            form["quality"] = round(R.quality("\n".join(rows)), 2)
            if vision is not None:
                form["vision"] = _vision(form, node, span, years, vision, session)
            out["forms"].append(form)
            used.update(span)
            p = span[-1] + 1
            continue
        p += 1
    # a page Tesseract found no form on (left blank, or the typed head lost) that both vision readers read: the form
    # their reading shows, its facts high only where the two agree
    for p in range(1, min(n, SCAN_PAGES) + 1):
        if p in used or vision is None or len(vision.get((node, p)) or {}) != 2:
            continue
        texts = pages.vision_texts(vision[(node, p)])
        glm = _vision_rows(texts.get("glm", ""))
        form = detect(glm, years)
        if form is None or form["form"] == "house form" and not form.get("sponsors"):
            continue
        form.update(pages=[p], reading="vision", quality=round(R.quality("\n".join(glm)), 2))
        form["vision"] = _vision(form, node, [p], years, vision, session)
        out["forms"].append(form)
        used.add(p)
    return out


def detect(rows, years: tuple[int, ...]) -> dict | None:
    """The form a page's rows show, read: a history report, a Senate record, a cover memo or a House form's head."""
    if forms.is_report(rows):
        return forms.history_report(rows, years)
    if forms.is_senate_record(rows):
        return forms.senate_record(rows, years)
    if (c := forms.cover_memo(rows)) is not None:
        return c
    return forms.house_form(rows)


def _vision_rows(text: str) -> list[str]:
    return [x for x in (re.sub(r"\s+", " ", ln).strip() for ln in house_record.clean(text)[0].splitlines()) if x]


def _vision(form: dict, node: str, span: list[int], years, vision: dict, session) -> dict | None:
    """Both vision readers' parses of the form's pages, where both read every page of it."""
    found = [vision.get((node, p)) for p in span]
    if not all(f and len(f) == 2 for f in found):
        return None
    texts: dict[str, list[str]] = {"glm": [], "deepseek": []}
    for f in found:
        assert f
        for k, t in pages.vision_texts(f).items():
            texts[k] += [x for x in (re.sub(r"\s+", " ", ln).strip() for ln in house_record.clean(t)[0].splitlines()) if x]
    out = {}
    for k, rows in texts.items():
        if form["form"] == "history report":
            out[k] = forms.history_report(rows, years)
        elif form["form"] == "senate record":
            out[k] = forms.senate_record(rows, years)
        elif form["form"] == "cover memo":
            out[k] = forms.cover_memo(rows)
        elif form["form"] == "house form":
            # the hand on the House's status form: the House record's reader (1971-75), settled below
            window = (session.convened, session.last_day)
            out[k] = house_record.parse("\n".join(rows), session.convened.year, window)
    if form["form"] == "house form":
        rec = house_record.settle_record(out.get("glm"), out.get("deepseek"), "", None)
        return {"house_record": _plain(rec)}
    return out


def _plain(x):
    """A settled record as JSON values (its dates are ``house_record.Date``)."""
    if isinstance(x, house_record.Date):
        return x.raw
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


# --- 1969-75: the reader's settled files -----------------------------------------------------------------------------


def reader_bill(path: Path) -> dict:
    """What ``reader`` wrote for one bill (``bill.md``'s front matter): its jacket and the House record's settled
    facts."""
    fm, _ = frontmatter.read(path)
    return fm


# --- a bill from its files -------------------------------------------------------------------------------------------


def fact(value, confidence: str, source: str, **kw) -> dict:
    return {"value": value, "confidence": confidence, "source": source, **{k: v for k, v in kw.items() if v is not None}}


def _src(form: dict, f: dict, reading: str = "Tesseract") -> str:
    pp = form.get("pages") or []
    pr = f"p. {pp[0]}" if len(pp) == 1 else f"pp. {pp[0]}-{pp[-1]}" if pp else ""
    whose = f.get("collection", "")
    name = form["form"]
    if name == "history report" and form.get("report_chamber"):
        name = f"{form['report_chamber'].title()} history report"
    return f"{whose} file {f['node_id']} {pr}, {name} ({reading})".strip()


def _window(session: sessions_data.Session) -> tuple[dt.date, dt.date]:
    # a session not adjourned has no upper bound (``Session.last_day``)
    return session.convened - dt.timedelta(days=3), (
        session.sine_die + dt.timedelta(days=15) if session.sine_die else session.last_day
    )


def _in_window(date: str | None, session: sessions_data.Session) -> bool:
    if not date:
        return False
    a, b = _window(session)
    return a <= dt.date.fromisoformat(date) <= b


def _key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def tally_check(counts: list[int | None] | None, chamber: str | None) -> tuple[list[int] | None, str]:
    """A floor tally's counts and what they pass: 'seats' where they fill the chamber's seats (30 senators, 60
    representatives), 'short' where fewer (a vacancy, or a count misread), 'misread' (dropped) where any count or their
    sum is more."""
    seats = forms.SEATS.get(chamber or "")
    got = [c for c in counts or [] if c is not None]  # a House record's count left blank
    if not got or len(got) < 2 or not seats:
        return None, "none"
    if any(c > seats for c in got) or sum(got) > seats:
        return None, "misread"
    return got, "seats" if sum(got) == seats else "short"


def settle_bill(
    slug: str,
    year: int,
    bill: str,
    files: list[dict],
    session: sessions_data.Session,
    extra: dict | None,
) -> dict:
    """One measure's facts from all its files' forms (and, 1969-75, the reader's settled jacket and House record).
    A bill with an act is never given "failed": the index sets that aside (``index.index_bill_files``)."""
    chamber = "house" if bill.startswith("H") else "senate"
    out: dict = {
        "bill": bill,
        "chamber": chamber,
        "files": [{"node_id": f["node_id"], "collection": f["collection"], "pages": f["pages"]} for f in files],
        "title": None,
        "title_now": None,
        "sponsors": None,
        "outcome": None,
        "chapter": None,
        "signed": None,
        "events": [],
        "notes": [],
    }
    titles: list[tuple[int, dict]] = []
    sponsor_lists: list[tuple[int, dict]] = []
    outcomes: list[tuple[int, dict]] = []
    chapters: list[tuple[int, dict]] = []
    signed: list[tuple[int, dict]] = []
    events: list[dict] = []
    failed: list[tuple[dict, dict]] = []  # each form's "failed" with its form, looked at again once all are read
    for f in files:
        for form in f["forms"]:
            src = _src(form, f)
            kind = form["form"]
            number = form.get("number")
            if number is not None and kind in ("cover memo", "house form", "senate record"):
                want = int(re.sub(r"\D", "", bill))
                if number != want:
                    out["notes"].append(f"{src} names measure {number}, not {bill}")
                    continue
            if kind == "history report" and form.get("bill") and form["bill"] != bill:
                out["notes"].append(f"{src} names {form['bill']}")
                continue
            vis = form.get("vision") or {}
            marks = (len(titles), len(sponsor_lists), len(outcomes), len(chapters), len(signed), len(events))
            if form.get("reading") == "vision":  # a form only the vision readers found: GLM's reading, DeepSeek's beside it
                src = src.replace("(Tesseract)", "(GLM-OCR)")
            # title: the report's and the record's typed titles, then the House form's short title
            rank = {"history report": 0, "senate record": 1, "house form": 2}.get(kind)
            if rank is not None and form.get("title"):
                ok = R.quality(form["title"]) >= 0.5
                agreed = _vision_agrees(vis, "title", form["title"])
                conf = "high" if agreed else "medium" if ok else "low"
                titles.append((rank, fact(form["title"], conf, src + (" + glm+deepseek" if agreed else ""))))
            if kind == "history report" and form.get("title_now"):
                out["title_now"] = fact(form["title_now"], "medium" if R.quality(form["title_now"]) >= 0.5 else "low", src)
            # sponsors
            if form.get("sponsors"):
                names = form["sponsors"]
                marked = any(n["role"] == "prime" for n in names)
                srank = {"history report": 0 if marked else 1, "house form": 2, "senate record": 3}.get(kind, 4)
                if kind == "senate record" and form.get("measure_word") and not bill.startswith("S"):
                    pass  # a House measure's Senate record names its Senate sponsors only where it does
                good = sum(1 for n in names if re.fullmatch(r"[A-Za-z][A-Za-z'. -]{2,}", n["name"]))
                conf = "medium" if good == len(names) else "low"
                sponsor_lists.append((srank, {"names": names, "confidence": conf, "source": src, "marked": marked}))
            # outcome, chapter, signed
            o = _form_outcome(form)
            vis_action = None if o else _vision_action(vis)
            o_src = src
            if vis_action:
                # the Governor's action Tesseract left unreadable that both vision readers read alike (1984 HB2182's
                # "SIGNED"): theirs, as high as their agreement made it
                o, o_src = vis_action["value"], src.replace("(Tesseract)", "(glm+deepseek)")
            if o:
                agreed = bool(vis_action) or _vision_agrees(vis, "outcome", o)
                outcomes.append(
                    (
                        {"history report": 0, "senate record": 1, "cover memo": 1}.get(kind, 3),
                        fact(o, "high" if agreed else "medium", o_src + (" + glm+deepseek" if agreed and not vis_action else ""),
                             printed=_outcome_printed(form)),
                    )
                )  # fmt: skip
                if o == "failed":
                    failed.append((outcomes[-1][1], form))
            if form.get("chapter"):
                c = form["chapter"]["value"]
                agreed = _vision_agrees(vis, "chapter", c)
                chapters.append(
                    (
                        0,
                        fact(
                            c,
                            "high" if agreed else "medium" if 1 <= c <= 400 and kind != "senate record" else "low",
                            src,
                            printed=form["chapter"]["printed"],
                        ),
                    )
                )
            a = form.get("action") or vis_action or {}
            if a.get("value") in ("signed", "law without signature", "vetoed") and a.get("date"):
                ok = _in_window(a["date"], session)
                signed.append(
                    (
                        0,
                        fact(
                            a["date"],
                            "medium" if ok else "low",
                            o_src if a is vis_action else src,
                            printed=a.get("printed"),
                            action=a["value"],
                        ),
                    )
                )
            for e in form.get("events") or []:
                events.append({**e, "source": src, "_form": kind, "_file": f["node_id"], "_vision": vis})
            if form.get("reading") == "vision":
                # one reader's facts are low; a fact both read alike was made high above
                for lst, k in zip((titles, sponsor_lists, outcomes, chapters, signed), marks[:5]):
                    for _, x in lst[k:]:
                        if x["confidence"] != "high":
                            x["confidence"] = "low"
                for e in events[marks[5] :]:
                    e["_conf"] = "low"
            if hr := (vis.get("house_record") if isinstance(vis, dict) else None):
                _house_record_facts(hr, src.replace("(Tesseract)", "(glm+deepseek)"), outcomes, chapters, signed, events, session)
    if extra:  # 1969-75: the reader's jacket and the House record the two vision readers settled
        _reader_facts(extra, out, titles, sponsor_lists, outcomes, chapters, signed, events, session)
    # "failed" stands only where no form of the bill shows it went on after the failed vote (an act: the index's)
    for _, x in outcomes:
        if x["value"] == "failed" and any(x is y and not _still_failed(form, events) for y, form in failed):
            out["notes"].append(f"{x['source']} reads failed; a later event in the bill's forms shows it went on")
            x["value"] = None
    outcomes = [o for o in outcomes if o[1]["value"] is not None]
    out["title"] = _pick(titles, "title")
    if sponsor_lists:
        sponsor_lists.sort(key=lambda x: x[0])
        best = sponsor_lists[0][1]
        # two files' reports naming the same sponsors in the same order: both readings agree
        same = [
            s for _, s in sponsor_lists[1:] if [_key(n["name"]) for n in s["names"]] == [_key(n["name"]) for n in best["names"]]
        ]
        conf = "high" if same else best["confidence"]
        out["sponsors"] = {
            "names": best["names"],
            "confidence": conf,
            "source": best["source"] + (" and another file" if same else ""),
        }
    out["outcome"] = _pick(outcomes, "outcome")
    out["chapter"] = _pick(chapters, "chapter")
    out["signed"] = _pick(signed, "signed")
    # a report's outcome where it states none: the stage it stopped at (not where an act shows the "failed" wrong:
    # unknown, for the index's act check)
    if out["outcome"] is None:
        held = next((form for f in files for form in f["forms"] if form.get("held")), None)
        if held:
            out["outcome"] = fact(
                "held", "medium", _src(held, next(f for f in files if held in f["forms"])), printed=held["held"]
            )
    if out["outcome"] is None and out["chapter"] is not None and bill[1:2] == "B":
        out["notes"].append("a chapter is printed but no action")
    out["events"] = _settle_events(events, session)
    if out["outcome"] is None:
        last = next((e for e in reversed(out["events"]) if e["event"] != "governor"), None)
        out["outcome"] = fact("unknown", "low", "no form read gives the outcome", printed=None)
        if last:
            out["outcome"]["last_event"] = f"{last['date'] or ''} {last['chamber'] or ''} {last['event']}".strip()
    return out


def _outcome_printed(form: dict) -> str | None:
    if form["form"] == "cover memo":
        return form.get("phrase")
    a = form.get("action") or {}
    return a.get("printed")


def _form_outcome(form: dict) -> str | None:
    if form["form"] == "cover memo":
        o = form.get("outcome")
        return o if o and o != "unknown" else None
    a = form.get("action") or {}
    if a.get("value") in ("signed", "vetoed", "law without signature"):
        return a["value"]
    for e in form.get("events") or []:
        if e["event"] == "transmitted" and e.get("to") == "secretary of state":
            return "filed"
    # failed: the form's last floor vote failed and nothing in the form shows the bill went on (``_failed_vote``);
    # ``settle_bill`` looks again across all the bill's forms
    evs = form.get("events") or []
    if (i := _failed_vote(evs)) is not None and not any(_goes_on(e, evs[i]) for e in evs[i + 1 :]):
        return "failed"
    return None


_FLOOR_VOTES = ("third reading", "final reading")


def _failed_vote(evs: list[dict]) -> int | None:
    """Where the form's last floor vote is, if it failed."""
    votes = [i for i, e in enumerate(evs) if e["event"] in _FLOOR_VOTES]
    return votes[-1] if votes and evs[votes[-1]].get("result") == "failed" else None


def _goes_on(e: dict, failed: dict) -> bool:
    """An event that shows a failed floor vote was not the bill's end: a passing floor vote, a reconsideration, a
    transmittal, or anything in the other chamber (1996 HB2314: the House's third reading read as failed 30-23 on
    2/23, reconsidered and passed 2/28, then the Senate's committees). A row of zeros is the form's blank line, no
    event (1995 HB2131: the Senate's third reading failed 12-18 on 4/05, a "concurrence 0 0 0 0" row after it)."""
    if e.get("counts") and not any(e["counts"]):
        return False
    if e["event"] in _FLOOR_VOTES and e.get("result") in ("passed", "adopted"):
        return True
    if "reconsider" in e["event"] or re.search(r"(?i)\breconsid", e.get("printed") or ""):
        return True
    if e["event"] == "transmitted":
        return True
    ch, was = e.get("chamber"), failed.get("chamber")
    return ch in ("house", "senate") and was in ("house", "senate") and ch != was


def _still_failed(form: dict, events: list[dict]) -> bool:
    """A form's "failed" (its last floor vote failed) stands only where no event of any of the bill's forms dated after
    that vote shows the bill went on (``_goes_on``)."""
    evs = form.get("events") or []
    i = _failed_vote(evs)
    if i is None:
        return True  # a cover memo's printed "failed": no vote to date it by
    d = evs[i].get("date")
    return not (d and any(e.get("date") and e["date"] > d and _goes_on(e, evs[i]) for e in events))


def _vision_action(vis: dict) -> dict | None:
    """The Governor's action (signed, vetoed, law without signature) both vision readers' parses give alike, with its
    date where they give the same one; None where either gives none or they differ."""
    if not vis or not isinstance(vis, dict) or not vis.get("glm") or not vis.get("deepseek"):
        return None
    g, d = ((vis[k].get("action") or {}) for k in ("glm", "deepseek"))
    if g.get("value") not in ("signed", "vetoed", "law without signature") or g.get("value") != d.get("value"):
        return None
    return {"value": g["value"], "date": g.get("date") if g.get("date") == d.get("date") else None, "printed": g.get("printed")}


def _vision_agrees(vis: dict, field: str, value) -> bool:
    """Both vision readers' parses give ``value`` for ``field``."""
    if not vis or not isinstance(vis, dict) or "glm" not in vis or "deepseek" not in vis:
        return False
    got = []
    for k in ("glm", "deepseek"):
        p = vis.get(k) or {}
        if field == "outcome":
            got.append(_form_outcome(p) if p else None)
        elif field == "chapter":
            got.append((p.get("chapter") or {}).get("value") if p else None)
        else:
            got.append(_key(p.get(field)) if p else None)
    want = _key(value) if field == "title" else value
    return got[0] == got[1] == want


def _pick(cands: list[tuple[int, dict]], name: str) -> dict | None:
    """The best-ranked reading; ``high`` where another reading (another file or form) gives the same value, and the
    readings that differ noted."""
    if not cands:
        return None
    cands = sorted(cands, key=lambda c: (c[0], {"high": 0, "medium": 1, "low": 2}[c[1]["confidence"]]))
    best = dict(cands[0][1])
    key = _key(str(best["value"]))
    same = [c for _, c in cands[1:] if _key(str(c["value"])) == key]
    other = [c for _, c in cands[1:] if _key(str(c["value"])) != key and c["confidence"] != "low"]
    if same and best["confidence"] != "high":
        best["confidence"] = "high"
        best["source"] += " and " + same[0]["source"]
    if other:
        best["differs"] = "; ".join(f"{c['value']} ({c['source']})" for c in other[:3])
        if best["confidence"] == "high" and not same:
            pass
        elif not same:
            best["confidence"] = "low"
    return best


def _house_record_facts(rec: dict, src: str, outcomes, chapters, signed, events, session) -> None:
    """The House record's settled facts (two vision readers, ``house_record.settle_record``) as the bill's."""

    def clean(k):
        v = rec.get(k) or {}
        return v.get("value") if v.get("status") == "clean" else None

    def how(k):
        return (rec.get(k) or {}).get("source") or "glm+deepseek"

    src_of = lambda k: src.replace("(glm+deepseek)", f"({how(k)})")  # noqa: E731
    # a fact settled by one reader and the index ("glm+acts") is the index's word, not a second reading
    conf_of = lambda k: "high" if how(k) == "glm+deepseek" else "medium"  # noqa: E731
    if (g := clean("governor_action")) in ("signed", "vetoed", "without signature"):
        outcomes.append((2, fact("law without signature" if g == "without signature" else g, conf_of("governor_action"),
                                 src_of("governor_action"))))  # fmt: skip
    if (c := clean("chapter")) is not None:
        chapters.append((1, fact(int(c), conf_of("chapter"), src_of("chapter"))))
    if (d := clean("governor_signed")) is not None:
        signed.append((1, fact(d, conf_of("governor_signed"), src_of("governor_signed"))))
    for k, ev, ch in (
        ("first_reading", "first reading", "house"),
        ("second_reading", "second reading", "house"),
        ("rules_report", "committee report", "house"),
        ("committee_of_whole", "committee of the whole", "house"),
        ("third_reading", "third reading", "house"),
        ("senate_action", "senate action", "senate"),
    ):
        if (d := clean(k)) is not None:
            e = {"event": ev, "chamber": ch, "date": d, "source": src_of(k), "_conf": conf_of(k)}
            if k == "rules_report":
                e["committee"] = "Rules"
            tk = {"third_reading": "third_reading_tally", "senate_action": "senate_tally"}.get(k)
            if tk and (t := clean(tk)):
                e["counts"] = list(t)
                e["_tally_conf"] = conf_of(tk)
                if how(tk) != "glm+deepseek":
                    e["source"] += f", the tally {how(tk)}"
            events.append(e)
    for row in (rec.get("committees") or {}).get("rows") or []:
        if row.get("status") == "clean" and row.get("date"):
            events.append({"event": "committee report", "chamber": "house", "date": row["date"], "committee": row["name"],
                           "action": row.get("recommendation"), "source": src, "_conf": "high"})  # fmt: skip


def _reader_facts(fm: dict, out, titles, sponsor_lists, outcomes, chapters, signed, events, session) -> None:
    j = fm.get("jacket") or {}
    node = fm.get("node_id")
    page = j.get("page")
    src = f"{fm.get('collection', '')} file {node}" + (f" p. {page}" if page else "") + ", jacket (Tesseract)"
    t = (j.get("title") or {}).get("value")
    if t:
        titles.append((3, fact(t, "medium" if R.quality(t) >= 0.75 else "low", src)))
    sp = j.get("sponsors") or {}
    if sp.get("committee"):
        sponsor_lists.append((5, {"names": [{"name": "Committee on " + sp["committee"], "role": "committee", "position": 1}],
                                  "confidence": "medium" if sp.get("status") == "clean" else "low", "source": src,
                                  "marked": False}))  # fmt: skip
    elif sp.get("names"):
        names = []
        for i, n in enumerate(sp["names"], 1):
            read = re.sub(r"\s+of\s+\S+$", "", n.get("read") or "").strip(" .")
            if n.get("status") == "clean":
                names.append({"name": read, "role": "sponsor", "position": len(names) + 1, "member": n.get("member")})
        if names:
            conf = "medium" if sp.get("status") == "clean" else "low"
            sponsor_lists.append((5, {"names": names, "confidence": conf, "source": src + ", names on the roster only",
                                      "marked": False}))  # fmt: skip
    rec = j.get("house_record")
    if rec:
        _house_record_facts(rec, f"house file {node} p. {page}, House record (glm+deepseek)", outcomes, chapters, signed, events,
                            session)  # fmt: skip
    for f in fm.get("files") or []:
        if f.get("node_id") not in {x["node_id"] for x in out["files"]}:
            out["files"].append({"node_id": f["node_id"], "collection": f.get("collection"), "pages": f.get("pages")})


_EVENT_ORDER = {
    "first reading": 0,
    "second reading": 1,
    "referred": 2,
    "committee report": 3,
    "committee of the whole": 4,
    "third reading": 5,
    "senate action": 5,
    "transmitted": 6,
    "concurrence": 7,
    "final reading": 8,
    "governor": 9,
}


def _settle_events(events: list[dict], session: sessions_data.Session) -> list[dict]:
    """The events of all forms, one row each: the same event (kind, chamber, committee, date) from two files is
    ``high``; one reading's is ``medium`` where its date is within the session (and a tally fills the seats), else
    ``low``."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for e in events:
        if e.get("date") is None and e["event"] not in ("second reading", "first reading"):
            continue
        k = (e["event"], e.get("chamber"), _key(e.get("committee")), e.get("date"), e.get("to"))
        groups[k].append(e)
    out = []
    for (kind, chamber, _, date, to), es in groups.items():
        e0 = es[0]
        files = {e.get("_file") for e in es if e.get("_file")}
        conf = e0.get("_conf")
        if conf is None:
            conf = "high" if len(files) >= 2 else "medium" if _in_window(date, session) or date is None else "low"
            if date is None:
                conf = "medium"
        row: dict = {
            "date": date,
            "chamber": chamber,
            "event": kind,
            "committee": e0.get("committee"),
            "action": e0.get("action") or e0.get("result") or (f"to {to}" if to else None),
            "counts": None,
            "confidence": conf,
            "source": e0["source"]
            + (f" and {len(files) - 1} other file" + ("s" if len(files) > 2 else "") if len(files) > 1 else ""),
            "printed": e0.get("printed"),
        }
        counts = next((e.get("counts") for e in es if e.get("counts")), None)
        if counts and kind in ("third reading", "final reading", "concurrence", "senate action"):
            c, check = tally_check(counts, chamber)
            if c is not None:
                row["counts"] = c
                same = sum(1 for e in es if e.get("counts") and e["counts"][: len(c)] == c)
                tconf = e0.get("_tally_conf") or ("high" if same >= 2 else "medium" if check == "seats" else "low")
                row["counts_confidence"] = tconf
                row["counts_check"] = check
        elif counts:  # a committee's vote, as printed
            row["counts"] = counts
            row["counts_confidence"] = conf
        out.append(row)
    out.sort(key=lambda r: (r["date"] or "", _EVENT_ORDER.get(r["event"], 5)))
    return out


# --- the session file ------------------------------------------------------------------------------------------------


def _cell(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).replace("|", "/").replace(" · ", " - ").strip()


def _fact_line(name: str, f: dict | None) -> str | None:
    if not f:
        return None
    extra = {k: v for k, v in f.items() if k not in ("value", "confidence", "source")}
    tail = " · " + json.dumps(extra, ensure_ascii=False) if extra else ""
    return f"- {name}: {_cell(f['value'])} · {f['confidence']} · {_cell(f['source'])}{tail}"


EVENT_COLUMNS = ("date", "chamber", "event", "committee", "action", "counts", "confidence", "source")


def render(session: sessions_data.Session, bills: list[dict], stats: dict) -> str:
    fm = {
        "kind": "bill-files",
        "session": session.slug,
        "year": session.year,
        "version": 1,
        "source": SOURCE,
        "source_url": COLLECTION_URL,
        "files": stats.get("files", 0),
        "bills": len(bills),
        "outcomes": dict(sorted(Counter(b["outcome"]["value"] for b in bills).items())),
        "vision_pages": stats.get("vision_pages", 0),
    }
    head = "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fm.items()) + "---\n\n"
    body = [
        f"Each measure a chamber kept a file of in {SOURCE} for the session (`azlex_tools.bill_files.facts`): its title,"
        " sponsors as printed (prime first), outcome, chapter and signed date, and the events its forms print. Each fact"
        " gives its confidence (high: two readings agree; medium: one Tesseract reading of typed text that passed its"
        " test; low: one that did not) and the file, page and form it was read from. Nothing here is checked against"
        " the acts or the journals: the index does that.",
        "",
    ]
    for b in bills:
        body.append(f"## {b['bill']}")
        body.append("")
        files = "; ".join(f"{f['node_id']} {f['collection']} ({f['pages']} pages)" for f in b["files"])
        body.append(f"- files: {files}")
        for name in ("title", "title_now", "outcome", "chapter", "signed"):
            if line := _fact_line(name, b.get(name)):
                body.append(line)
        sp = b.get("sponsors")
        if sp:
            names = "; ".join(f"{_cell(n['name']).replace(';', ',')} ({n['role']})" for n in sp["names"])
            body.append(f"- sponsors: {names} · {sp['confidence']} · {_cell(sp['source'])}")
        for n in b.get("notes") or []:
            body.append(f"- note: {_cell(n)}")
        if b["events"]:
            body.append("")
            body.append("| " + " | ".join(EVENT_COLUMNS) + " |")
            body.append("|" + "---|" * len(EVENT_COLUMNS))
            for e in b["events"]:
                counts = "-".join(str(c) for c in e["counts"]) if e.get("counts") else ""
                if counts and e.get("counts_confidence") and e["counts_confidence"] != e["confidence"]:
                    counts += f" ({e['counts_confidence']})"
                body.append(
                    "| "
                    + " | ".join(
                        _cell(x)
                        for x in (
                            e["date"],
                            e["chamber"],
                            e["event"],
                            e["committee"],
                            e["action"],
                            counts,
                            e["confidence"],
                            e["source"],
                        )
                    )  # fmt: skip
                    + " |"
                )
        body.append("")
    return head + "\n".join(body)


_FACT = re.compile(r"^- (title|title_now|outcome|chapter|signed): (.*?) · (high|medium|low) · (.*?)(?: · (\{.*\}))?$")
_SPONSORS = re.compile(r"^- sponsors: (.*) · (high|medium|low) · (.*)$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """A session file back as (front matter, bills): each bill's facts, sponsors and events."""
    fm, body = frontmatter.read(path)
    bills: list[dict] = []
    cur: dict | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            cur = {"bill": line[3:].strip(), "facts": {}, "sponsors": [], "events": [], "files": [], "notes": []}
            bills.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith("- files: "):
            for part in line[9:].split("; "):
                if m := re.match(r"(\d+) (\w+) \((\d*|None) pages\)", part):
                    cur["files"].append({"node_id": m.group(1), "collection": m.group(2)})
        elif m := _FACT.match(line):
            extra = json.loads(m.group(5)) if m.group(5) else {}
            cur["facts"][m.group(1)] = {"value": m.group(2), "confidence": m.group(3), "source": m.group(4), **extra}
        elif m := _SPONSORS.match(line):
            for i, part in enumerate(m.group(1).split("; "), 1):
                nm = re.match(r"(.*) \((\w+)\)$", part)
                if nm:
                    cur["sponsors"].append(
                        {"name": nm.group(1), "role": nm.group(2), "position": i, "confidence": m.group(2), "source": m.group(3)}
                    )
        elif line.startswith("- note: "):
            cur["notes"].append(line[8:])
        elif line.startswith("| ") and not line.startswith("| date |"):
            cells = [c.strip() for c in line.strip()[1:-1].split(" | ")]
            if len(cells) != len(EVENT_COLUMNS):
                continue
            e: dict = dict(zip(EVENT_COLUMNS, cells))
            counts = e.pop("counts")
            cm = re.match(r"^([\d-]+)(?: \((high|medium|low)\))?$", counts)
            e["counts"] = [int(x) for x in cm.group(1).split("-")] if cm else None
            e["counts_confidence"] = (cm.group(2) or e["confidence"]) if cm else None
            for k in ("date", "chamber", "committee", "action"):
                e[k] = e[k] or None
            cur["events"].append(e)
    return fm, bills


# --- a year ----------------------------------------------------------------------------------------------------------


@functools.cache
def _sessions() -> dict[str, sessions_data.Session]:
    return sessions_data.load()


def _read_job(job: tuple[dict, str, str, dict | None]) -> dict | None:
    row, slug, ocr, vision = job
    sessions = _sessions()
    try:
        return read_file(row, sessions[slug], Path(ocr), vision)
    except Exception as e:  # noqa: BLE001 (one file's failure is listed, the year goes on)
        print(f"{row['node_id']}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _session_rows(year: int, sessions: dict, skipped: Counter) -> list[tuple[dict, str]]:
    """The year's manifest rows that are bill files, each with its session, and every other row of those sessions in the
    neighbouring years' manifests: a session's files can sit in two (the 34th Legislature's 2nd Special Session,
    convened 11/12/79: S.B. 1001's Senate file in 1979's, its other 113 files in 1980's), and each run writes the whole
    session. A file both list (the 31st's 1st Special Session, all 113 in 1973's and 1974's) is read once."""

    def bills(y: int, count: bool):
        for row in pages.manifest(y):
            try:
                yield row, R.session_for(R.parse_title(row["title"]), sessions).slug
            except R.NotABill as e:
                if count:
                    skipped[type(e).__name__] += 1

    out = list(bills(year, True))
    slugs = {slug for _, slug in out}
    seen = {row["node_id"] for row, _ in out}
    for y in (year - 1, year + 1):
        for row, slug in bills(y, False):
            if slug in slugs and row["node_id"] not in seen:
                seen.add(row["node_id"])
                out.append((row, slug))
    return out


def build_year(
    year: int,
    out_root: Path,
    ocr: Path,
    sessions: dict,
    workers: int = 4,
    vision: dict | None = None,
    log=print,
) -> dict:
    """Read every file of a year's manifest, and the files of the same sessions other years' manifests list, and write
    each session's ``bill-files.md``."""
    by_node: dict[str, dict] = defaultdict(dict)
    for (node, page), v in (vision or {}).items():
        by_node[node][(node, page)] = v
    jobs = []
    skipped = Counter()
    for row, slug in _session_rows(year, sessions, skipped):
        vis = by_node.get(row["node_id"], {}) if vision is not None else None
        jobs.append((row, slug, str(ocr), vis))
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(_read_job, jobs, chunksize=8))
    else:
        results = [_read_job(j) for j in jobs]
    by_session: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for (row, slug, _, _), res in zip(jobs, results):
        if res is not None:
            by_session[slug][res["bill"]].append(res)
    stats = {"year": year, "files": len(jobs), "skipped": dict(skipped), "sessions": {}}
    for slug, bills in by_session.items():
        session = sessions[slug]
        extras = _reader_extras(session)
        settled = []
        for bill in sorted(bills, key=_bill_order):
            files = sorted(bills[bill], key=lambda f: (f["collection"][0].upper() != bill[0], f["node_id"]))
            settled.append(settle_bill(slug, session.year, bill, files, session, extras.get(bill)))
        n_files = sum(len(v) for v in bills.values())
        vp = sum(1 for v in bills.values() for f in v for form in f["forms"] if form.get("vision"))
        path = out_root / str(session.year) / slug / OUT_NAME
        frontmatter.write_if_changed(path, render(session, settled, {"files": n_files, "vision_pages": vp}))
        stats["sessions"][slug] = {
            "bills": len(settled),
            "files": n_files,
            "outcomes": dict(Counter(b["outcome"]["value"] for b in settled)),
        }
        log(f"{slug}: {stats['sessions'][slug]}")
    return stats


def _reader_extras(session: sessions_data.Session) -> dict[str, dict]:
    """The reader's bill.md front matter by bill (1969-75), where its output is on disk."""
    d = pages.reader_dir() / str(session.year) / session.slug
    out = {}
    if d.is_dir():
        for p in sorted(d.glob("*/bill.md")):
            out[p.parent.name] = reader_bill(p)
    return out


def _bill_order(bill: str) -> tuple:
    m = re.match(r"([HS])([A-Z]+?)(\d+)$", bill)
    order = {"B": 0, "CR": 1, "JR": 2, "R": 3, "CM": 4, "JM": 5, "M": 6}
    return (m.group(1), order.get(m.group(2), 9), int(m.group(3))) if m else ("Z", 9, 0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=Path("ars"), help="the archive root: <out>/<year>/<slug>/bill-files.md")
    ap.add_argument("--year", type=int, action="append", help="only these years (default 1969-1996)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-vision", action="store_true", help="Tesseract only")
    args = ap.parse_args(argv)
    ocr = pages.ocr_dir()
    if ocr is None or pages.manifests_dir() is None:
        print(f"set {pages.OCR_ENV} and {pages.MANIFESTS_ENV} (or AZLEX_DOWNLOADS)", file=sys.stderr)
        return 2
    sessions = sessions_data.load()
    vision = None if args.no_vision else pages.vision_index()
    out = []
    for year in args.year or YEARS:
        out.append(build_year(year, args.out, ocr, sessions, args.workers, vision))
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
