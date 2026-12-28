"""A dating clause the OCR misreads, as two vision readers print it (``data/review/clause_readings.tsv``), read in its
place by the date pass: "Sections 12, 13 and 14 of this act shall become effective from and after December 31, 1979"
(1979 ch. 195 sec. 28), where the OCR has "12, 18 and 14" and gave sec. 18's repeal of 32-1982 the clause's date.

A reading is used only where both readers' text of the page holds its sentence, the unit's OCR holds a sentence it
matches closely (``RATIO``), and the words that differ are numbers of sections ("13" for "18", "1" for "|"): a reading
that would change a month, a year or a word is refused and listed for a person. Only the date pass reads it: the act's
text as served stays the OCR. A row whose date the reading changes takes it with a note in the form of the other
machine readings ("clause read by machines, not checked by a person: ...")."""

import datetime as dt
import difflib
import re
import sqlite3
import zlib
from pathlib import Path
from typing import NamedTuple

from azlex_tools.ocr import vlm
from azlex_tools.session_laws import acts
from azlex_tools.session_laws.reviewed import BASIS as REVIEWED

PATH = Path("data/review/clause_readings.tsv")
READERS = ("glm-ocr", "deepseek-ocr-2")
RATIO = 0.9
_REVIEW_DATED = re.compile(r"\(review row \d+\)\s*$")
NOTE = "clause read by machines, not checked by a person"
# a token a reading may change: a section number of the act or of the statutes ("13", "13,", "|", "13-4435"), never a
# year (four digits), a month or a word
_NUMBER = re.compile(r"^[(\[]?(?:\d{1,3}|[|Il\]!]{1,2}|\d{1,2}-\d{3,4}(?:\.\d{1,2})?)[,.;:)\]]?$")
_LIST = re.compile(r"^(?:[(\[]?(?:\d{1,3}|[|Il\]!]{1,2}|\d{1,2}-\d{3,4}(?:\.\d{1,2})?)[,.;:)\]]?|and|through|,)$")


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"), strict=True)) for line in lines[1:]]


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _best(ocr: str, reading: str) -> tuple[float, list[str]]:
    """The window of the unit's OCR, as many words long as the reading, that matches it best, and its ratio."""
    words, want = ocr.split(" "), reading.split(" ")
    best: tuple[float, list[str]] = (0.0, [])
    for i in range(max(1, len(words) - len(want) + 1)):
        got = words[i : i + len(want)]
        r = difflib.SequenceMatcher(None, " ".join(got), reading, autojunk=False).ratio()
        if r > best[0]:
            best = (r, got)
    return best


def _span(words: list[str], lo: int, hi: int, lead: bool) -> str:
    """The list of numbers around words[lo:hi], with the word naming it ("Sections") where ``lead``; a paragraph's or
    subsection's number always with its word ("paragraph 3", 1990 ch. 239 sec. 7), and no "and" trailing."""
    while lo > 0 and _LIST.match(words[lo - 1]):
        lo -= 1
    while hi < len(words) and _LIST.match(words[hi]):
        hi += 1
    while hi > lo + 1 and words[hi - 1] in ("and", "through", ","):
        hi -= 1
    if lo > 0 and re.match(r"^(?:Sections?|§§?)$" if lead else r"^$", words[lo - 1]):
        lo -= 1
    elif lo > 0 and re.match(r"^(?:paragraphs?|subsections?)$", words[lo - 1]):
        lo -= 1
    return " ".join(words[lo:hi]).rstrip(",.;:")


def check(reading: str, ocr_unit: str, pages: dict[str, str]) -> tuple[str | None, str, str]:
    """(refusal or None, the OCR's sentence, the note's quoted words "'Sections 12, 13 and 14' ... '12, 18 and 14'")."""
    reading = _flat(reading)
    # a reader's en or em dash between digits is the statutes' hyphen ("42–1310.01", deepseek-ocr-2 on 1990 ch. 239)
    missing = [r for r in READERS if reading not in re.sub(r"(?<=\d)[\u2013\u2014](?=\d)", "-", _flat(pages.get(r, "")))]
    if missing:
        return f"not in the reading of {', '.join(missing)}", "", ""
    ratio, ocr = _best(_flat(ocr_unit), reading)
    if ratio < RATIO:
        return f"no sentence of the unit's OCR matches it (best ratio {ratio:.2f})", " ".join(ocr), ""
    want = reading.split(" ")
    ops = [o for o in difflib.SequenceMatcher(None, ocr, want, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        return "the OCR already reads it so", " ".join(ocr), ""
    changed = [w for _, i1, i2, j1, j2 in ops for w in ocr[i1:i2] + want[j1:j2]]
    if any(not _NUMBER.match(w) for w in changed):
        return f"changes more than section numbers ({' / '.join(changed)})", " ".join(ocr), ""
    i1, i2 = min(o[1] for o in ops), max(o[2] for o in ops)
    j1, j2 = min(o[3] for o in ops), max(o[4] for o in ops)
    return None, " ".join(ocr), f"'{_span(want, j1, j2, True)}' (p. {{page}}) where our OCR reads '{_span(ocr, i1, i2, False)}'"


def _parse(con: sqlite3.Connection, aid: int, swap: tuple[str, str, str]) -> list[acts.Change]:
    """The act's rows as the date code reads them, unit ``swap[0]`` flattened and its words ``swap[1]`` read as
    ``swap[2]`` (the same words for the reading of the OCR, so the two readings differ in those words only)."""
    general, signed = con.execute(
        "SELECT s.general_effective_date, a.signed_date FROM acts a LEFT JOIN sessions s ON s.slug = a.session_slug"
        " WHERE a.id = ?",
        (aid,),
    ).fetchone()
    units = []
    for num, kind, heading, body in con.execute(
        "SELECT number, kind, heading, body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY id", (aid,)
    ):
        text = zlib.decompress(body).decode("utf-8", "replace")
        if num == swap[0]:
            text = _flat(text).replace(swap[1], swap[2])
        units.append(acts.Unit(number=num, kind=kind, heading=heading, text=text))
    changes = [
        acts.Change(act_section=a, action=act, section=s, new_number=nn)
        for a, act, s, nn in con.execute(
            "SELECT act_section, action, section, new_number FROM act_sections WHERE act_id = ? AND target_kind = 'ars'"
            " AND action != 'mention' ORDER BY id",
            (aid,),
        )
    ]
    day = lambda v: dt.date.fromisoformat(v) if v else None  # noqa: E731
    acts.parse_effective(units, day(general), day(signed), changes)
    return changes


class Reading(NamedTuple):
    """A checked reading: in unit ``unit`` of act ``act_id``, the OCR's words ``ocr`` read as ``text``, with ``note``."""

    act_id: int
    unit: str
    ocr: str
    text: str
    note: str


def checked(con: sqlite3.Connection, root: Path, path: Path = PATH) -> tuple[list[Reading], list[str]]:
    """The readings of ``path`` that hold (both readers print the sentence, the unit's OCR matches it closely, only
    section numbers differ), and the refusals, each naming its act and unit."""
    out: list[Reading] = []
    refusals: list[str] = []
    for r in load(root / path):
        where = f"Laws {r['year']}, ch. {r['chapter']} ({r['session_slug']}) sec. {r['unit']}"
        act = con.execute(
            "SELECT id FROM acts WHERE kind = 'act' AND year = ? AND chapter = ? AND session_slug = ?",
            (int(r["year"]), r["chapter"], r["session_slug"]),
        ).fetchone()
        unit = (
            act
            and con.execute(
                "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? AND body_z IS NOT NULL", (act[0], r["unit"])
            ).fetchone()
        )
        if not unit:
            refusals.append(f"{where}: no such act or unit in the index")
            continue
        pages = {
            reader: text
            for (reader, part), (_, text) in vlm.readings(r["node"], int(r["page"]), root=root / vlm.VLM_ROOT).items()
            if part is None and reader in READERS
        }
        refused, ocr, quoted = check(r["text"], zlib.decompress(unit[0]).decode("utf-8", "replace"), pages)
        if refused:
            refusals.append(f"{where}: {refused} | reading: {r['text']} | OCR: {ocr}")
            continue
        note = f"{NOTE}: both vision readers print {quoted.format(page=int(r['page']))}"
        out.append(Reading(act[0], r["unit"], ocr, _flat(r["text"]), note))
    return out, refusals


def read_in(text: str, readings: list[Reading]) -> tuple[str, list[str]]:
    """``text`` (a unit's OCR, or a clause quoted from it) with each reading's words in place of the OCR's, its spacing
    kept elsewhere, and the notes of the readings used."""
    used = []
    for r in readings:
        pattern = r"\s+".join(map(re.escape, r.ocr.split(" ")))
        text, n = re.subn(pattern, lambda _m, r=r: r.text, text)
        if n:
            used.append(r.note)
    return text, used


def apply(con: sqlite3.Connection, root: Path, log=print, path: Path = PATH) -> dict:
    """Each reading of ``path`` checked and, where it holds, the act's dates read again with it: the rows whose date
    differs from a reading of the OCR take the reading's, with the note. A reviewer's row is never moved."""
    readings, refused = checked(con, root, path)
    stats: dict = {"readings": len(load(root / path)), "applied": [], "refused": refused, "rows": 0}
    for reading in readings:
        aid, ocr, note = reading.act_id, reading.ocr, reading.note
        r = {"unit": reading.unit}
        y, ch, slug = con.execute("SELECT year, chapter, session_slug FROM acts WHERE id = ?", (aid,)).fetchone()
        where = f"Laws {y}, ch. {ch} ({slug}) sec. {reading.unit}"
        before = _parse(con, aid, (r["unit"], ocr, ocr))
        after = _parse(con, aid, (r["unit"], ocr, reading.text))
        rows = con.execute(
            "SELECT id, basis, eff_clause FROM act_sections WHERE act_id = ? AND target_kind = 'ars' AND action != 'mention'"
            " ORDER BY id",
            (aid,),
        ).fetchall()
        moved = []
        for (rid, basis, clause), b, a in zip(rows, before, after, strict=True):
            # a row whose date the reading leaves as it was keeps its own clause and basis (1979 ch. 195 sec. 12)
            if (b.eff_kind, b.eff_date, b.eff_uncertain) == (a.eff_kind, a.eff_date, a.eff_uncertain):
                continue
            if basis and REVIEWED in basis:
                stats["refused"].append(f"{where}: row {rid} reviewed against the page; not moved")
                continue
            # a row whose date a review row gives (the review writes its clause "... (review row N)", row 1488's repeal of
            # 28-304) keeps the review's date, clause and basis; a review that settled only the number (row 765's
            # 32-1982) leaves the date to the reading
            if clause and _REVIEW_DATED.search(clause):
                stats["refused"].append(f"{where}: row {rid} dated by a review row; not moved")
                continue
            con.execute(
                "UPDATE act_sections SET eff_kind = ?, eff_date = ?, eff_clause = ?, eff_uncertain = ?, basis = ? WHERE id = ?",
                (
                    a.eff_kind,
                    a.eff_date.isoformat() if a.eff_date else None,
                    a.eff_clause,
                    int(a.eff_uncertain),
                    f"{basis}; {note}" if basis else note,
                    rid,
                ),
            )
            moved.append(
                f"row {rid} sec. {a.act_section} {a.action} {a.section}: {b.eff_kind} {b.eff_date} -> {a.eff_kind} {a.eff_date}"
            )
        stats["rows"] += len(moved)
        stats["applied"].append(f"{where}: {note} | {'; '.join(moved) or 'no row moved'}")
    log(
        f"clause readings: {stats['readings']} read, {len(stats['applied'])} applied ({stats['rows']} rows), {len(stats['refused'])} refused"
    )
    return stats
