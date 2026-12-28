"""A retroactive clause that names only part of a section ("Section 42-1310.01, subsection A, paragraph 42, Arizona
Revised Statutes, as amended by this act, applies retroactively to July 17, 1994", Laws 1995, ch. 200, sec. 21): the row
of the section's amendment keeps the retroactive day (ruled 2026-12-12), and its basis says in words that the day reaches
only the part the clause names. The history serves the note as a caveat (store, ``retroactive_in_part``).

Where the act has two or more such clauses for the same section, each naming its own part with its own day (Laws 1998,
ch. 286, secs. 14 and 15: subsection B, paragraph 10 from January 1, 1990, paragraph 9 from January 1, 1998), the note
lists every part with its day and says which the row's day is (ruled 2026-12-12: the row keeps its day). A row one of
whose clauses gives no day the reader can take gets no note, and is listed."""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import zlib
from collections.abc import Sequence

from azlex_tools.session_laws import acts, clause_readings

# the words that open the note, which the store looks for
NOTE_START = "the retroactive day reaches only the part of "
_PART = r"(?:subsections?|paragraphs?|subdivisions?)\b"
_QUOTE_MAX = 200
# the words that open the note where the act names two or more parts of the section
NOTES_START = "the retroactive days reach only the parts of "
_QUOTE_MAX_MANY = 150
_RETRO = re.compile(r"retroactiv", re.I)
# a sentence that names a part but dates nothing from it: "applies prospectively only" (Laws 1994, ch. 305), "Any claim
# for refund ... based on the retroactive application of section 42-1310.01, subsection B, paragraph 19" (1998 ch. 286)
_NOT_A_DAY = re.compile(r"prospectiv|^\W*Any\s+claim\b", re.I)
# an act section that amends a statute: its text is the statute's, not a clause of the act
_AMENDING = re.compile(r"\s*Sec\.\s*\d+\.\s*(?:Section|Title)\s+\d.{0,300}?\bis\s+amended", re.I | re.S)


def part_named(section: str, clause: str) -> str | None:
    """The part of ``section`` a clause names right after the number ("subsection A, paragraph 18, subdivision (b)";
    "subsections E and G" after "15-1724, Arizona Revised Statutes,"), or None where it names the whole section."""
    m = re.search(
        re.escape(section)
        + r"(?:,?\s*Arizona\s+Revised\s+Statutes)?\s*,\s*(?P<part>"
        + _PART
        + r".*?)(?=\s*,?\s*(?:Arizona\s+Revised|as\s+(?:amended|added)|and\s+(?:section\s+)?\d{1,2}-|(?:section\s+)?\d{1,2}-\d"
        r"|appl(?:y|ies)\b|is\s|are\s)|$)",
        clause,
        re.I,
    )
    if not m:
        return None
    part = re.sub(r"\s+", " ", m.group("part")).strip(" ,")
    return part if 0 < len(part) <= 80 else None


def quote(clause: str, most: int = _QUOTE_MAX) -> str:
    """The clause as quoted in the note: whole where it is short, else cut at a word with an ellipsis (the stored clause
    is itself cut at 300 characters, possibly within a word)."""
    text = re.sub(r"\s+", " ", clause).strip()
    if len(text) <= most:
        return text
    cut = text[: most + 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + " ..."


def quote_around(clause: str, section: str, most: int = _QUOTE_MAX_MANY) -> str:
    """The clause as quoted in a note listing several parts: whole where it is short; else from its start where the
    section's own mention (and its part) falls within the length, or else from that mention, led by "...", so the quote
    shows what the note says the clause names. Cut at a word, with an ellipsis."""
    text = re.sub(r"\s+", " ", clause).strip()
    i = text.find(section)
    if len(text) <= most or i < 0 or i + len(section) + 80 <= most:
        return quote(text, most)
    lead = re.search(r"(?:\band\s+)?(?:\bsections?\s+)?$", text[:i], re.I)
    start = lead.start() if lead else i
    return "... " + quote(text[start:], most)


# a part named of the section as another law made it ("Section 42-1310.01, subsection A, paragraph 41, Arizona Revised
# Statutes, as added by Laws 1994, chapter 240, section 1, applies retroactively to ...", Laws 1995, ch. 200): the clause
# dates that law's paragraph, not this act's change
_OTHER_LAW = re.compile(r"^[^;]*?\bas\s+(?:added|amended)\s+by\s+Laws\b", re.I)


def _of_this_act(section: str, sentence: str) -> bool:
    """Whether the sentence names the section as this act changes it, not as another law made it: the words after the
    section's mention, up to the next statute named, say "as added (amended) by Laws ..." and not "by this act"."""
    i = sentence.find(section)
    rest = sentence[i + len(section) :]
    nxt = re.search(r"\b\d{1,2}-\d{3,5}", rest)
    seg = rest[: nxt.start()] if nxt else rest
    return not (_OTHER_LAW.search(seg) and not re.search(r"\bthis\s+act\b", seg, re.I))


_NAMED = re.compile(r"\b(\d{1,2}-\d{3,5}(?:\.\d{1,2})?)\b")
_NAMED_PART = re.compile(r"\b(\d{1,2}-\d{3,5}(?:\.\d{1,2})?)\s*,\s*(?:Arizona\s+Revised\s+Statutes\s*,\s*)?" + _PART, re.I)


def misread_neighbours(texts: list[str], changed: set[str], known: set[str]) -> dict[str, str]:
    """The act's changed sections a part clause may name under a misread number: where a retroactive sentence names a
    part of a statute no source knows (not a section of any act or compilation: "42-1810.18", Laws 1990, ch. 239, sec.
    7 B), the act's own sections that the act's other retroactive sentences name and that one leaves out, each with the
    unknown number. Their rows keep out of the note: the unknown clause may be theirs."""
    sentences = [s for text in texts if not _AMENDING.match(text) for s in _sentences(text) if _RETRO.search(s)]
    out: dict[str, str] = {}
    for s in sentences:
        unknown = [n for n in _NAMED_PART.findall(s) if n not in changed and n not in known]
        if not unknown or not set(_NAMED.findall(s)) & changed:  # only a list that otherwise names the act's sections
            continue
        others = {n for o in sentences if o is not s for n in _NAMED.findall(o)} & changed
        for sec in sorted(others - set(_NAMED.findall(s))):
            out.setdefault(sec, unknown[0])
    return out


def _sentences(text: str) -> list[str]:
    """An act unit's sentences and lettered subsections, each on one line (a paragraph break ends one: the heading
    printed above a section's text is not part of its first sentence)."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s+", " ", para)
        out += [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z])|\s(?=[A-H]\.\s+[A-Z])", para) if s.strip()]
    return out


def read_clause(clause: str, ocr: list[str], read: list[str]) -> str:
    """A row's clause as the readers print it: the sentence of the read units in the place of the OCR's sentence the
    clause begins with. The clause unchanged where no sentence of the OCR begins as it does."""
    head = re.sub(r"\s+", " ", clause).strip()[:120]
    for o, r in zip(ocr, read, strict=True):
        os_, rs = _sentences(o), _sentences(r)
        if len(os_) != len(rs):
            continue
        for a, b in zip(os_, rs, strict=True):
            if a != b and (head in a or (len(a) >= 80 and a[:80] in head)):
                return b
    return clause


def part_clauses(section: str, texts: list[str]) -> dict[str, tuple[dt.date | None, str]]:
    """Each part of ``section`` that a retroactive clause of the act names, with the clause's day (None where the reader
    takes none) and the clause: the act's units' text, leaving out the units that amend a statute."""
    out: dict[str, tuple[dt.date | None, str]] = {}
    for text in texts:
        if _AMENDING.match(text):
            continue
        for s in _sentences(text):
            if section not in s or not _RETRO.search(s) or _NOT_A_DAY.search(s) or not _of_this_act(section, s):
                continue
            if (part := part_named(section, s)) and part not in out:
                out[part] = (acts.retro_day(s), s)
    return out


def day_words(d: dt.date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def note_many(section: str, own: str, parts: dict[str, tuple[dt.date, str]]) -> str:
    """The note where the act names two or more parts: every part with its day, the part whose day the row shows, the
    clauses."""
    order = sorted(parts, key=lambda p: (parts[p][0], p))
    days = "; ".join(f"{p} from {day_words(parts[p][0])}" for p in order)
    clauses = " / ".join(f'"{quote_around(parts[p][1], section)}"' for p in order)
    return (
        f"{NOTES_START}{section} the clauses name, each from its own day: {days}. The day shown is that of {own}. "
        f"The clauses: {clauses}"
    )


def note(section: str, part: str, clause: str) -> str:
    return f'{NOTE_START}{section} the clause names ({part}), not the whole amendment: "{quote(clause)}"'


def apply(con: sqlite3.Connection, log, readings: Sequence[clause_readings.Reading] = ()) -> list[str]:
    """Add the note to each retroactive row that carries its day and whose clause names only part of its section; where
    the act names two or more parts of it, the note lists them all with their days. A clause the OCR misreads is read as
    both vision readers print it (``clause_readings``), in the act's units and in the row's own clause, and the note
    says so."""
    done: list[str] = []
    held: list[str] = []
    texts: dict[int, list[str]] = {}
    raw: dict[int, list[str]] = {}  # the units' OCR, where a reading changes them
    read: dict[int, list[str]] = {}  # the notes of the readings an act's units are read with

    def units(act_id: int) -> list[str]:
        if act_id not in texts:
            texts[act_id], raw[act_id], read[act_id] = [], [], []
            for number, b in con.execute(
                "SELECT number, body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY id", (act_id,)
            ):
                ocr = zlib.decompress(b).decode("utf-8", "replace")
                text, used = clause_readings.read_in(ocr, [r for r in readings if r.act_id == act_id and r.unit == number])
                texts[act_id].append(text)
                raw[act_id].append(ocr)
                read[act_id] += [n for n in used if n not in read[act_id]]
        return texts[act_id]

    known = {r[0] for r in con.execute("SELECT DISTINCT section FROM act_sections WHERE section IS NOT NULL")}
    try:
        known |= {r[0] for r in con.execute("SELECT DISTINCT section FROM section_versions")}
    except sqlite3.OperationalError:  # a build without compilations
        pass
    neighbours: dict[int, dict[str, str]] = {}

    def misread(act_id: int) -> dict[str, str]:
        if act_id not in neighbours:
            changed = {
                r[0] for r in con.execute("SELECT section FROM act_sections WHERE act_id = ? AND section IS NOT NULL", (act_id,))
            }
            neighbours[act_id] = misread_neighbours(units(act_id), changed, known)
        return neighbours[act_id]

    rows = con.execute(
        "SELECT s.id, s.section, s.eff_clause, s.basis, a.year, a.chapter, s.act_section, s.act_id,"
        " COALESCE(s.applies_from, s.eff_date) FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id WHERE s.eff_kind = 'retroactive'"
        # the day is in eff_date here; separate_retroactive moves it to applies_from later in the build
        " AND COALESCE(s.applies_from, s.eff_date) IS NOT NULL"
        " AND s.section IS NOT NULL AND s.eff_clause IS NOT NULL AND s.target_kind = 'ars'"
    ).fetchall()
    for sid, section, clause, basis, year, chapter, unit, act_id, day in rows:
        if NOTE_START in (basis or "") or NOTES_START in (basis or ""):
            continue
        if read.get(act_id) is None and readings:
            units(act_id)
        if read.get(act_id):  # the row's clause (cut at 300 characters) as the sentence of the read unit it begins
            clause = read_clause(clause, raw[act_id], texts[act_id])
        if not re.search(r"retroactiv|appl(?:y|ies)", clause, re.I) or not (part := part_named(section, clause)):
            continue
        cite = f"Laws {year}, ch. {chapter}, sec. {unit} {section}"
        if unknown := misread(act_id).get(section):
            held.append(
                f"{cite}: a part clause of the act names {unknown}, which no source knows, where its other clauses name {section}"
            )
            continue
        parts = part_clauses(section, units(act_id))
        if len(parts.keys() | {part}) > 1:
            own = part if part in parts else None
            own_day = parts[own][0] if own else None
            if own is None or own_day is None or any(d is None for d, _ in parts.values()) or own_day.isoformat() != day:
                held.append(f"{cite}: a part's day not read: {', '.join(sorted(parts.keys() | {part}))}")
                continue
            text = note_many(section, own, {p: (d, s) for p, (d, s) in parts.items() if d is not None})
            done.append(f"{cite}: {len(parts)} parts, the row's day that of {own}")
        else:
            text = note(section, part, clause)
            done.append(f"{cite}: {part}")
        if read.get(act_id):  # the note quotes the clauses as the readers print them
            text += "; " + "; ".join(read[act_id])
        con.execute("UPDATE act_sections SET basis = ? WHERE id = ?", (f"{basis}; {text}" if basis else text, sid))
    log(f"retroactive days that reach only part of a section, noted: {len(done)}; held: {len(held)}")
    return done + [f"held: {h}" for h in held]
