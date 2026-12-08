"""An act's approval date read against the other records of its signing (``settle``, run on the acts as indexed).

The Session Laws' OCR reads a printed "3" as "8" in the approval line far more often than any other digit pair: "Approved
by the Governor, April 18, 1983" over "Filed in the Office of the Secretary of State April 13, 1983" (Laws 1983, ch.
112, whose House and Senate bill files both report the signing on 04/13). Against the bill files of 1969-1996, 107 of
the index's approval days ended in 8 where the file's ended in 3 on the same day otherwise, and none the other way.

So a day ending in 8 is read as the day ending in 3 five days earlier where the act's own filing line, or its bill file,
gives that day; the date as printed is kept in ``signed_date_printed`` and ``signed_source`` names the record. Nothing
else is guessed: an approval printed after the act's filing, or after the last day the Governor could act on a bill
(ten days after the session's adjournment, Sundays excepted: Ariz. Const. art. V, sec. 7), with no record giving
another day, keeps its date with ``signed_note`` saying why it may be misread.

An emergency measure takes effect on its approval: its effective date moves with a corrected day, and is marked
uncertain where the approval is.
"""

from __future__ import annotations

import collections
import datetime as dt
import sqlite3
from pathlib import Path

from azlex_tools.session_laws import acts
from azlex_tools.textkeys import unz


def governor_deadline(sine_die: dt.date) -> dt.date:
    """The last day the Governor may act on a bill left with him at adjournment: ten days after it, Sundays excepted."""
    d, n = sine_die, 0
    while n < 10:
        d += dt.timedelta(days=1)
        if d.weekday() != 6:
            n += 1
    return d


def filed_date(text: str) -> dt.date | None:
    """The date of the act's last "Filed in the Office of the Secretary of State" line, as printed."""
    found = list(acts._FILED.finditer(text or ""))
    if not found:
        return None
    m = found[-1]
    return acts.parse_date(f"{m.group(1)} {m.group(2)}, {m.group(3)}")


def _day(d: dt.date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def corrected_day(signed: dt.date, filed: dt.date | None, others: dict[str, str]) -> tuple[dt.date, list[str]] | None:
    """The approval day ending in 3 that ``signed`` (ending in 8) was misread from, and the records giving it: the act's
    filing line (only where its year is the approval's: a filing line with a misread year, "March 3, 1958" for 1953,
    is no witness) and ``others`` (ISO date -> the record's words). None where no record gives it."""
    if signed.day % 10 != 8:
        return None
    day = signed - dt.timedelta(days=5)
    why = []
    if filed and filed == day:
        why.append(f"the act's filing with the Secretary of State on {_day(day)}")
    why += [f"{name} ({_day(day)})" for iso, name in others.items() if iso == day.isoformat()]
    return (day, why) if why else None


def uncertain_note(signed: dt.date, filed: dt.date | None, sine_die: dt.date | None) -> str | None:
    """Why an approval date that no other record corrects may be misread, or None."""
    late = []
    if filed and filed.year == signed.year and signed > filed:
        late.append(f"after the act's filing with the Secretary of State on {_day(filed)}")
    if sine_die and signed > (last := governor_deadline(sine_die)):
        late.append(
            f"after the last day the Governor could act on it ({_day(last)}: ten days, Sundays excepted, after the "
            f"session adjourned on {_day(sine_die)} as the index dates the adjournment)"
        )
    if not late:
        return None
    return (
        f"The Governor's approval is printed as {_day(signed)}, {' and '.join(late)}, and no other record held gives "
        "the day: the printed date may be misread."
    )


def _bill_file_dates(root: Path) -> dict[tuple[str, str], dict[str, str]]:
    """(session, bill) -> {the signing date the bill file reads: its record}, from the bill files (``bill-files.md``,
    with a human reviewer's settled facts applied, as the index applies them); a veto's date is no signing."""
    from azlex_tools.bill_files import facts as bill_facts
    from azlex_tools.bill_files import reviewed as bill_reviewed

    base = bill_facts.facts_root(root)
    if not base.is_dir():
        return {}
    loaded = {
        path.parent.name: bill_facts.load_session(path)[1]
        for ydir in sorted(p for p in base.iterdir() if p.is_dir() and p.name.isdigit())
        for path in ydir.glob(f"*/{bill_facts.OUT_NAME}")
    }
    bill_reviewed.apply(bill_reviewed.load(), loaded)
    out: dict[tuple[str, str], dict[str, str]] = {}
    for slug, bills in loaded.items():
        for b in bills:
            s = b["facts"].get("signed") or {}
            if s.get("value") and s.get("action") != "vetoed":
                out[(slug, b["bill"])] = {s["value"]: f"the bill file's record of the signing ({s.get('source')})"}
    return out


def settle(con: sqlite3.Connection, root: Path, log=print) -> dict:
    """Correct the approval days misread 3 as 8 and note the dates that cannot be right as printed (module doc)."""
    counts: collections.Counter = collections.Counter()
    filed_by_act = {
        aid: filed_date(unz(b))
        for aid, b in con.execute(
            "SELECT act_id, body_z FROM act_units WHERE id IN (SELECT MAX(id) FROM act_units GROUP BY act_id)"
        )
    }
    bill_files = _bill_file_dates(root)
    sine_die = {
        slug: dt.date.fromisoformat(d)
        for slug, d in con.execute("SELECT slug, sine_die FROM sessions WHERE sine_die IS NOT NULL")
    }
    rows = con.execute(
        "SELECT id, session_slug, bill, signed_date, signed_date_printed, signed_source, effective_kind, effective_date"
        " FROM acts WHERE kind = 'act' AND signed_date IS NOT NULL AND COALESCE(without_signature, 0) = 0"
        " AND reprint_of IS NULL"
    ).fetchall()
    for aid, slug, bill, signed_iso, printed, source, ekind, edate in rows:
        signed = dt.date.fromisoformat(signed_iso)
        filed = filed_by_act.get(aid)
        if filed and filed.year != signed.year:
            filed = None  # a filing line whose year is misread witnesses nothing
        fixed = corrected_day(signed, filed, bill_files.get((slug, bill), {}) if bill else {})
        if fixed:
            day, why = fixed
            reads = dt.date.fromisoformat(printed) if printed else signed  # "March 8, 1958" for 1953 (ch. 10)
            src = (
                f"the print's approval day read against other records: the print reads {_day(reads)}, a 3 read as 8 "
                f"where {' and '.join(why)} give{'s' if len(why) == 1 else ''} the day"
            )
            if source and source != "ocr":
                src += f"; the printed date from {source}"
            con.execute(
                "UPDATE acts SET signed_date = ?, signed_date_printed = COALESCE(signed_date_printed, ?), signed_source = ?"
                " WHERE id = ?",
                (day.isoformat(), signed_iso, src, aid),
            )
            if ekind == "emergency" and edate == signed_iso:  # effective on approval: moves with it
                con.execute("UPDATE acts SET effective_date = ? WHERE id = ?", (day.isoformat(), aid))
                counts["emergency dates moved"] += 1
            con.execute(
                "UPDATE act_sections SET eff_date = ? WHERE act_id = ? AND eff_kind = 'emergency' AND eff_date = ?",
                (day.isoformat(), aid, signed_iso),
            )
            counts["corrected"] += 1
            counts["corrected by the filing line" if filed == day else "corrected by the bill file"] += 1
            continue
        note = uncertain_note(signed, filed, sine_die.get(slug))
        if note:
            con.execute("UPDATE acts SET signed_note = ? WHERE id = ?", (note, aid))
            if ekind == "emergency" and edate == signed_iso:
                con.execute("UPDATE acts SET effective_uncertain = 1 WHERE id = ?", (aid,))
            counts["noted uncertain"] += 1
    # an approval line the OCR could not read ("June 2&7", "July 1&"): the bill file's day of the signing, where it falls
    # on or up to ten days before the act's filing (Laws 1988, ch. 335: the file's 07/13, filed July 14)
    for aid, slug, bill, ekind, edate in con.execute(
        "SELECT id, session_slug, bill, effective_kind, effective_date FROM acts WHERE kind = 'act' AND signed_date IS NULL"
        " AND COALESCE(without_signature, 0) = 0 AND COALESCE(over_veto, 0) = 0 AND bill IS NOT NULL"
    ).fetchall():
        filed = filed_by_act.get(aid)
        found = [
            (dt.date.fromisoformat(iso), name)
            for iso, name in bill_files.get((slug, bill), {}).items()
            if filed and 0 <= (filed - dt.date.fromisoformat(iso)).days <= 10
        ]
        if not (filed and found):
            continue
        day, name = found[0]
        con.execute(
            "UPDATE acts SET signed_date = ?, signed_source = ? WHERE id = ?",
            (day.isoformat(), f"{name}, the print's approval line unread; the act was filed on {_day(filed)}", aid),
        )
        if ekind == "emergency" and edate is None:
            con.execute("UPDATE acts SET effective_date = ?, effective_uncertain = 0 WHERE id = ?", (day.isoformat(), aid))
        counts["unread approval filled from the bill file"] += 1
    log(f"signed dates: {dict(counts)}")
    return dict(counts)
