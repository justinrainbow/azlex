"""A legislator's party changing from one roster to the next, checked against a second source.

A roster can print the wrong party letter (Laws 2000, 21026 p. 7: "Mitchell, Harry E. (R)", a Democrat; p. 8:
"Hatch-Miller, Jeff (D)", a Republican), and every reading of the page then agrees on it. Real switches happen too
(Cheryl Chase, D to R in 2005), so a change alone corrects nothing. Each change between a person's consecutive member
rows (by year) that no recorded seat change explains is checked against the State Library's page of the legislator
(``data/azlibrary/people/<library_id>.html``, a source the user approved on 2026-11-25): a row whose party the page
contradicts for that session and chamber, the page giving one party there, takes the page's, its note saying so. A
change the page does not settle is listed for a human reviewer (``data/review/party_flips.tsv``).

    uv run python -m azlex_tools.people.party_flips [--db dist/azlex.sqlite] [--out data/review/party_flips.tsv]
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

NOTE = "party as the State Library's page gives it for this session; the roster prints {printed}"
OUT = Path("data/review/party_flips.tsv")
COLUMNS = ("person", "name", "chamber", "session_a", "party_a", "session_b", "party_b", "library_id", "notes")


def _library_parties(pages_dir: Path | None, lid: int | None, cache: dict) -> dict[tuple[str, str], set]:
    """(session slug, chamber) -> the party codes the library page's service rows give there."""
    if lid is None or pages_dir is None:
        return {}
    if lid not in cache:
        from azlex_tools.people import azlibrary_import, azlibrary_page

        path = pages_dir / f"{lid}.html"
        got: dict[tuple[str, str], set] = {}
        if path.is_file():
            slugs = cache.setdefault("_slugs", azlibrary_import.Slugs())
            page = azlibrary_page.parse(path.read_text(encoding="utf-8", errors="replace"))
            for s in page.service:
                slug = slugs(s.legislature, s.session, s.number)
                if slug:
                    got.setdefault((slug, azlibrary_import.chamber_of(s)), set()).add(s.party_code)
        cache[lid] = got
    return cache[lid]


def changes(con: sqlite3.Connection) -> list[tuple[dict, dict]]:
    """Each pair of a person's consecutive member rows (by year, then id) whose parties are both given and differ,
    and that no recorded seat change (``member_changes``) of either row accounts for."""
    lid = "p.library_id" if "library_id" in {r[1] for r in con.execute("PRAGMA table_info(persons)")} else "NULL"
    rows = con.execute(
        f"SELECT m.id, pm.person_id, p.key, m.name, m.chamber, m.session_slug, m.year, m.party,"
        f" COALESCE(pm.library_id, {lid}) FROM members m JOIN person_members pm ON pm.member_id = m.id"
        " JOIN persons p ON p.id = pm.person_id WHERE m.party IN ('D', 'R', 'I', 'L') ORDER BY pm.person_id, m.year, m.id"
    ).fetchall()
    moved = set()
    try:
        for a, b in con.execute("SELECT left_member_id, successor_member_id FROM member_changes"):
            moved.update(x for x in (a, b) if x is not None)
    except sqlite3.OperationalError:
        pass
    keys = ("id", "person_id", "person", "name", "chamber", "session", "year", "party", "library_id")
    out = []
    prev = None
    for r in rows:
        r = dict(zip(keys, r))
        if prev and prev["person_id"] == r["person_id"] and prev["party"] != r["party"]:
            if prev["id"] not in moved and r["id"] not in moved:
                out.append((prev, r))
        prev = r
    return out


def _corrections(con: sqlite3.Connection, pages_dir: Path | None, cache: dict) -> dict[int, str]:
    """member id -> the party the library page gives, for a row that is a one-session change: its party is neither
    neighbour row's, every neighbour (one at either end of the person's rows) has the same other party, and the page
    gives that party, alone, for the row's session and chamber (Mitchell's R between D and D, 2000; Hatch-Miller's D
    after R, 2000 and 2002). A change that lasts two sessions or more (Cheryl Chase, R from 2005) is never corrected."""
    lid = "p.library_id" if "library_id" in {r[1] for r in con.execute("PRAGMA table_info(persons)")} else "NULL"
    rows = con.execute(
        f"SELECT m.id, pm.person_id, m.chamber, m.session_slug, m.party, COALESCE(pm.library_id, {lid}) FROM members m"
        " JOIN person_members pm ON pm.member_id = m.id JOIN persons p ON p.id = pm.person_id"
        " WHERE m.party IN ('D', 'R', 'I', 'L') ORDER BY pm.person_id, m.year, m.id"
    ).fetchall()
    by_person: dict[int, list] = {}
    for r in rows:
        by_person.setdefault(r[1], []).append(r)
    out = {}
    for seq in by_person.values():
        for i, (mid, _, chamber, slug, party, lib) in enumerate(seq):
            near = [seq[j][4] for j in (i - 1, i + 1) if 0 <= j < len(seq)]
            if not near or len(set(near)) != 1 or near[0] == party:
                continue
            codes = _library_parties(pages_dir, lib, cache).get((slug, chamber), set())
            if codes == {near[0]}:
                out[mid] = near[0]
    return out


def settle(con: sqlite3.Connection, pages_dir: Path | None, log=print, dry: bool = False) -> tuple[dict, list[tuple[dict, dict]]]:
    """Correct the one-session changes the library page contradicts (``_corrections``); then each change left is a
    real switch where the page gives each row's party as printed, else unsettled. Returns the counts and the changes
    left unsettled. ``dry``: nothing is written (a built index, settled once already)."""
    cache: dict = {}
    counts = {"changes": len(changes(con)), "rows_corrected": 0, "real_switches": 0, "unsettled": 0}
    fixes = _corrections(con, pages_dir, cache)
    for mid, code in fixes.items():
        (printed,) = con.execute("SELECT party FROM members WHERE id = ?", (mid,)).fetchone()
        note = NOTE.format(printed=printed)
        if not dry:
            con.execute(
                "UPDATE members SET party = ?, note = CASE WHEN note IS NULL OR note = '' THEN ? ELSE note || '; ' || ? END"
                " WHERE id = ?",
                (code, note, note, mid),
            )
    counts["rows_corrected"] = len(fixes)
    left = []
    for a, b in changes(con):
        if dry and (a["id"] in fixes or b["id"] in fixes):
            a, b = {**a, "party": fixes.get(a["id"], a["party"])}, {**b, "party": fixes.get(b["id"], b["party"])}
            if a["party"] == b["party"]:
                continue
        both = [_library_parties(pages_dir, r["library_id"], cache).get((r["session"], r["chamber"]), set()) for r in (a, b)]
        if both[0] == {a["party"]} and both[1] == {b["party"]}:
            counts["real_switches"] += 1
        else:
            counts["unsettled"] += 1
            left.append((a, b))
    log(f"party changes: {counts}")
    return counts, left


def _notes(path: Path) -> dict[tuple[str, str, str], str]:
    """The file's notes (evidence a maintainer added for the human reviewer), by person and the two sessions: kept
    when the file is written again."""
    if not path.exists():
        return {}
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    return {
        (r["person"], r["session_a"], r["session_b"]): r["notes"]
        for r in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
        if r.get("notes")
    }


def write(left: list[tuple[dict, dict]], out: Path = OUT) -> None:
    notes = _notes(out)
    with out.open("w", encoding="utf-8", newline="") as f:
        f.write(
            "# A legislator's party changing between consecutive rosters with no recorded seat change, which the State\n"
            "# Library's page does not settle (azlex_tools.people.party_flips): for a human reviewer to check against\n"
            "# the pages. A real switch is kept as printed. notes: evidence from the held sources, kept on rewrite; the\n"
            "# human reviewer decides.\n"
        )
        w = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, quotechar=None, escapechar="\\")
        w.writerow(COLUMNS)
        for a, b in left:
            w.writerow(
                [a["person"], b["name"], b["chamber"], a["session"], a["party"], b["session"], b["party"], b["library_id"] or "",
                 notes.get((a["person"], a["session"], b["session"]), "")]
            )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    from azlex_tools.people import persons

    _, left = settle(con, persons.PAGES, log=lambda *_: None, dry=True)  # what the build's own settling left
    write(left, args.out)
    print(f"{args.out}: {len(left)} changes", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
