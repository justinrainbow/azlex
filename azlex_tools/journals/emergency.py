"""The journal's record that a bill passed without its emergency clause: shared by the index build
(``index.fix_failed_emergencies``) and the server's caveat (``azlex_mcp.store``), so it imports nothing heavy."""

from __future__ import annotations

import json
import re
import sqlite3

# the journal's sentence of the vote, the bill's own passing without the clause: "and passed without the emergency
# clause, on roll call", "and passed, without the emergency,", "and passed on roll call, without the emergency, which
# resulted" (a motion to reconsider "whereby it passed ... without the emergency" names an earlier vote, and is not read)
_PASSED_WITHOUT = re.compile(r"\band\s+passed,?\s+(?:on\s+roll\s+call,?\s+)?without\s+(?:the\s+)?emergency", re.I)


def passed_without_emergency(con: sqlite3.Connection, act_id: int) -> str | None:
    """The journal's record that the act's bill passed a chamber without its emergency clause: that chamber's last
    passage vote says so ("House Bill 2156 passed without the emergency.", "Without Emergency"), in its notes or in the
    journal's own sentence ("was read the third and final time, and passed without the emergency, on roll call", the
    Senate journals of 1947-1953), or its count gave a majority short of two-thirds; or it passed over the Governor's
    veto short of three-fourths (``overridden_short_of_three_fourths``). A later passage vote of the chamber that does
    not say so governs (1948 HB32's final reading after its reconsideration). None where neither chamber's last vote
    does, or with no floor votes."""
    try:
        have = {r[1] for r in con.execute("PRAGMA table_info(floor_votes)")}
        text_cols = ", ".join(c if c in have else "NULL" for c in ("context", "title"))
        rows = con.execute(
            f"SELECT chamber, date, page, yes, no, notes, outcome_basis, {text_cols} FROM floor_votes WHERE act_id = ?"
            " AND motion IN ('third reading', 'final reading', 'conference report', 'reconsider', 'concur')"
            " ORDER BY chamber, date, id",
            (act_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    last = {r[0]: r for r in rows}
    for chamber, (_, date, page, yes, no, notes, basis, context, title) in sorted(last.items()):
        text = " ".join(json.loads(notes or "[]"))
        said = " ".join(x for x in (context, title) if x)
        if (
            re.search(r"without (?:the )?emergency", text, re.I)
            or (basis or "").endswith("passed without it")
            or _PASSED_WITHOUT.search(said)
        ):
            title = "Senate" if chamber == "senate" else "House"
            return (
                f"the {title} journal records its vote of {date} ({yes}-{no or 0}, page {page}) as passing without the emergency"
            )
    if (short := short_of_two_thirds(con, act_id)) and short[1]:
        return short[0]
    return overridden_short_of_three_fourths(con, act_id)


def short_of_two_thirds(con: sqlite3.Connection, act_id: int) -> tuple[str, bool] | None:
    """(why, sure) where a chamber's last vote passing the act's bill gave it fewer ayes than two-thirds of the members
    elected, 40 of the House's 60 and 20 of the Senate's 30 (Ariz. Const. art. IV, pt. 1, sec. 1(3)): no later vote of
    that chamber reached the bar, so the bill passed without its emergency clause (the user's ruling, 2026-12-05), as
    2007 SB1265 (chapter 289, the Senate's final reading at 19-9; the Senate index prints "W/0 E") and 2017 HB2226
    (chapter 121, 33-25 in the House, 17-12 in the Senate). A vote concurring in the other chamber's amendments is a
    passing vote, the chamber's last (Laws 1948, 5th s.s., ch. 34: the House concurred 32-14 of its 58 seats). Not sure (``sure`` False) where that vote's printed counts
    and names disagree, where an undated vote of the chamber reached the bar (which came last is not known), or before
    1997 (the journals read from their scans, where a later vote may not have been read). None
    where every chamber's last passing vote reached it, the seats are unknown, or no vote is filed."""
    from azlex_tools.journals.journal_votes import seats

    try:
        rows = con.execute(
            "SELECT chamber, year, date, page, yes, no, checks FROM floor_votes WHERE act_id = ? AND outcome = 'passed'"
            " AND motion IN ('third reading', 'final reading', 'conference report', 'reconsider', 'concur')"
            " ORDER BY chamber, date, id",
            (act_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    for chamber in ("house", "senate"):
        mine = [r for r in rows if r[0] == chamber]
        dated = [r for r in mine if r[2]]
        if not dated:
            continue
        _, year, date, page, yes, no, checks = dated[-1]
        n = seats(chamber, int(year)) if year else None
        if n is None or yes is None:
            continue
        bar = -(-2 * n // 3)
        if yes >= bar:
            continue
        undated = [r for r in mine if not r[2] and r[4] is not None and r[4] >= bar]
        title = "Senate" if chamber == "senate" else "House"
        why = (
            f"the {title}'s last vote passing it, on {date} ({yes}-{no or 0}{f', page {page}' if page else ''}), was short "
            f"of the {bar} of its {n} seats, two-thirds, that an emergency clause needs"
        )
        if undated:
            return f"{why}; an undated vote of the {title} reached {undated[-1][4]}, and which came last is not known", False
        if checks:
            return f"{why}; that vote's printed counts and names disagree", False
        if int(year) < 1997:
            return f"{why}; the journals before 1997 are read from their scans, and a later vote may not have been read", False
        return why, True
    return None


def overridden_short_of_three_fourths(con: sqlite3.Connection, act_id: int) -> str | None:
    """An emergency measure passed over the Governor's veto needs three-fourths of each chamber (Ariz. Const. art. V,
    sec. 7); two-thirds or more but short of three-fourths makes it law without the emergency clause, as a majority short
    of two-thirds passes a bill without it (decided 2026-12-03). The first chamber, by its last override
    that passed, whose ayes fall short; None where none does, the seats are unknown, or no override is filed."""
    from azlex_tools.journals.journal_votes import seats

    try:
        rows = con.execute(
            "SELECT chamber, year, date, page, yes, no FROM floor_votes WHERE act_id = ? AND motion = 'veto override'"
            " AND outcome = 'passed' ORDER BY chamber, date, id",
            (act_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    last = {r[0]: r for r in rows}
    for chamber, (_, year, date, page, yes, no) in sorted(last.items()):
        n = seats(chamber, int(year)) if year and chamber in ("house", "senate") else None
        if n is None or yes is None:
            continue
        need = -(-3 * n // 4)
        if yes < need:
            title = "Senate" if chamber == "senate" else "House"
            return (
                f"the {title} passed it over the Governor's veto on {date} by {yes}-{no or 0} (page {page}), short of the "
                f"{need} of its {n} seats, three-fourths, that an emergency measure needs over a veto (Ariz. Const. art. V, "
                "sec. 7)"
            )
    return None
