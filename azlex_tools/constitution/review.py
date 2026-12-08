"""Checks on the Constitution editions read by ``editions.py``, written as a review report (facts and counts only).

    uv run python -I -m azlex_tools.constitution.review --root ars --db dist/azlex.sqlite \
        --pdf-dir data/research/council_pdf --ocr-dir data/research/council_ocr \
        --out data/review/constitution_editions_2026-11-23.md

1. sections per edition, with sudden drops flagged;
2. for each pair of consecutive editions, the sections whose text changed, were added or were repealed;
3. those changes against the constitutional amendments in ``ballot_measures``: changes no approved amendment
   explains, and approved amendments that show no section change;
4. the 1912 text against the 1910 proposed constitution;
5. ten sections spot-checked against the page text they were read from.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.constitution import editions as ed

KINDS = ("constitutional amendment, referred by the Legislature", "constitutional amendment, initiated by petition")
CHANGE_THRESHOLD = 0.03  # share of 5-grams that differ before a section counts as changed
MIN_GRAMS = 12  # and at least this many (about three misread letters)
DROP_SHARE = 0.9  # an edition with fewer than this share of the previous edition's sections is flagged


Key = tuple[str, str | None, str]


@dataclass
class Sec:
    key: Key
    text: str
    status: str
    dates: list[str]
    propositions: list[int]
    printing: int
    source: str


@dataclass
class EditionData:
    year: int
    node: str
    sections: dict[Key, Sec]
    repeats: int
    summary: dict
    repeated: list[Key] = field(default_factory=list)


def load_editions(root: Path) -> list[EditionData]:
    import json

    out: list[EditionData] = []
    base = root / "constitution"
    for d in sorted((p for p in base.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name)):
        secs: dict[Key, Sec] = {}
        repeats = 0
        repeated: list[Key] = []
        for f in sorted(d.rglob("*.md")):
            fields, body = frontmatter.load(f.read_text(encoding="utf-8"))
            key: Key = (str(fields["article"]), fields.get("part"), str(fields["section"]))
            printing = int(fields.get("printing") or 1)
            if printing > 1:
                repeats += 1
                repeated.append(key)
                continue
            dates = sorted(set(fields.get("added", []) + fields.get("amended", []) + fields.get("repealed", [])))
            src = fields.get("source")
            secs[key] = Sec(
                key, body.strip(), fields.get("status", "in force"), dates, list(fields.get("propositions", [])),
                printing, src if isinstance(src, str) else "mixed",
            )  # fmt: skip
        summary = json.loads((d / "edition.json").read_text(encoding="utf-8"))
        out.append(EditionData(int(d.name), summary["node_id"], secs, repeats, summary, sorted(set(repeated), key=_sort_key)))
    return out


# ---------------------------------------------------------------------------------------------------------------
# text comparison


def squeeze(text: str) -> str:
    """Letters and digits only, casefolded: spacing, hyphenation, capitals and punctuation do not count."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def grams(text: str, n: int = 5) -> Counter[str]:
    s = squeeze(text)
    return Counter(s[i : i + n] for i in range(max(0, len(s) - n + 1)))


def difference(a: str, b: str) -> tuple[float, int]:
    """(share of 5-grams not shared, count not shared) between two texts."""
    ga, gb = grams(a), grams(b)
    na, nb = sum(ga.values()), sum(gb.values())
    if na + nb == 0:
        return 0.0, 0
    shared = sum((ga & gb).values())
    return 1 - 2 * shared / (na + nb), na + nb - 2 * shared


def changed(a: str, b: str) -> bool:
    share, count = difference(a, b)
    return share >= CHANGE_THRESHOLD and count >= MIN_GRAMS


def label(key: Key) -> str:
    art, part, sec = key
    if art == "preamble":
        return "Preamble"
    a = "VI.I" if art == "6.1" else ed.int_to_roman(int(art))
    return f"art. {a}" + (f" pt. {part}" if part else "") + f" sec. {sec}"


# ---------------------------------------------------------------------------------------------------------------
# ballot measures


@dataclass
class Measure:
    id: int
    election_year: int
    number: int
    description: str
    passed: bool
    kind: str
    articles: list[tuple[str, str | None, list[str]]] = field(default_factory=list)  # (article, part, sections)

    @property
    def name(self) -> str:
        return f"{self.election_year} no. {self.number}"


_ART_REF = re.compile(
    r"Article\s+(?P<art>[IVXL]+(?:\.\s?[I1])?|\d{1,2}(?:\.1)?)\b(?:\s*,?\s*Part\s+(?P<part>\d))?"
    r"(?P<secs>(?:\s*,?\s*(?:by\s+(?:adding|amending|repealing)\s+)?(?:Sections?|Section)\s+[\d.]+"
    r"(?:\s*(?:,|and)\s*[\d.]+)*)*)",
    re.IGNORECASE,
)


def measure_articles(description: str) -> list[tuple[str, str | None, list[str]]]:
    out = []
    for m in _ART_REF.finditer(description or ""):
        parsed = ed.parse_article_number(m.group("art"))
        if parsed is None:
            continue
        secs = re.findall(r"\d+(?:\.\d+)?", m.group("secs") or "")
        out.append((parsed[0], m.group("part"), secs))
    return out


def load_measures(db: Path) -> list[Measure]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT id, election, number, description, passed, kind FROM ballot_measures"
        f" WHERE kind IN ({','.join('?' * len(KINDS))}) AND same_as IS NULL",
        KINDS,
    ).fetchall()
    con.close()
    out = []
    for id_, election, number, description, passed, kind in rows:
        m = re.match(r"(\d{4})", election or "")
        if not m:
            continue
        out.append(Measure(id_, int(m.group(1)), number, description or "", bool(passed), kind))
        out[-1].articles = measure_articles(description or "")
    return sorted(out, key=lambda m: (m.election_year, m.number))


def names_section(m: Measure, key: Key) -> bool | None:
    """True when the measure names the section (or its whole article), False when it names other articles only,
    None when it names no article."""
    if not m.articles:
        return None
    art, part, sec = key
    for a, p, secs in m.articles:
        if a != art or (p and part and p != part):
            continue
        if not secs or sec in secs:
            return True
    return False


# ---------------------------------------------------------------------------------------------------------------
# the checks


@dataclass
class Change:
    pair: tuple[int, int]
    key: Key
    kind: str  # changed | added | repealed
    share: float
    explained_by: list[str]
    how: str


def pair_changes(a: EditionData, b: EditionData) -> list[Change]:
    out: list[Change] = []
    for key in sorted(set(a.sections) | set(b.sections), key=_sort_key):
        sa, sb = a.sections.get(key), b.sections.get(key)
        live_a = sa is not None and sa.status == "in force" and sa.text
        live_b = sb is not None and sb.status == "in force" and sb.text
        if live_a and live_b:
            assert sa is not None and sb is not None
            share, count = difference(sa.text, sb.text)
            if share >= CHANGE_THRESHOLD and count >= MIN_GRAMS:
                out.append(Change((a.year, b.year), key, "changed", share, [], ""))
        elif live_b and not live_a:
            out.append(Change((a.year, b.year), key, "added", 1.0, [], ""))
        elif live_a and not live_b:
            out.append(Change((a.year, b.year), key, "repealed", 1.0, [], ""))
    return out


def _sort_key(key: Key) -> tuple:
    art, part, sec = key
    return (-1.0 if art == "preamble" else float(art), part or "", float(re.sub(r"[^\d.]", "", sec) or 0))


def explain(changes: list[Change], eds: dict[int, EditionData], measures: list[Measure]) -> None:
    """Fill each change's explaining measures: a printed amendment date at an election in the window with an
    approved measure, or an approved measure in the window that names the section or its article."""
    for c in changes:
        ya, yb = c.pair
        window = [m for m in measures if m.passed and ya <= m.election_year <= yb]
        sb = eds[yb].sections.get(c.key)
        sa = eds[ya].sections.get(c.key)
        dates = (sb.dates if sb else []) + (sa.dates if sa and c.kind == "repealed" else [])
        years = {int(d[:4]) for d in dates if ya <= int(d[:4]) <= yb}
        props = set(sb.propositions if sb else [])
        by_date = [m for m in window if m.election_year in years and names_section(m, c.key) is not False]
        by_prop = [m for m in window if m.number in props]
        by_name = [m for m in window if names_section(m, c.key)]
        hits = {m.id: m for m in by_prop + by_name + by_date}
        c.explained_by = [m.name for m in sorted(hits.values(), key=lambda m: (m.election_year, m.number))]
        c.how = "proposition" if by_prop else ("named" if by_name else ("printed date" if by_date else ""))


def measures_without_change(
    changes: list[Change], eds: list[EditionData], measures: list[Measure]
) -> tuple[list[Measure], list[Measure]]:
    """(approved measures some change is put down to, approved measures between two editions that none is)."""
    years = [e.year for e in eds]
    shown: dict[int, Measure] = {}
    for c in changes:
        for m in measures:
            if m.name in c.explained_by:
                shown[m.id] = m
    missing = [m for m in measures if m.passed and years[0] <= m.election_year <= years[-1] and m.id not in shown]
    return list(shown.values()), missing


@dataclass
class Match1910:
    key: Key  # the 1912 section
    number_share: float | None  # difference from the 1910 section of the same number (None: no such section)
    best_key: Key | None  # the 1910 section in the same article that reads closest
    best_share: float


def compare_1910(
    pdf_dir: Path, ocr_dir: Path | None, cache_dir: Path | None, vlm_dir: Path | None = None
) -> tuple[list[Match1910], list[Key], dict[int, bool]]:
    """Each 1912 section against the 1910 proposed constitution: by number, and against the closest-reading 1910
    section of the same article (the typescript's numerals are often misread). Also the 1910 sections no 1912
    section reads closest to."""
    both = ed.read_all(pdf_dir, ocr_dir, {ed.PROPOSED_1910, "135956"}, include_1910=True, cache_dir=cache_dir, vlm_dir=vlm_dir)
    by_year = {e.year: {s.key: s for s in e.sections if s.repeat == 1 and s.text} for e in both}
    p, f = by_year.get(1910, {}), by_year.get(1912, {})
    out: list[Match1910] = []
    used: set[Key] = set()
    for key in sorted(f, key=_sort_key):
        num = difference(p[key].text, f[key].text)[0] if key in p else None
        cands = [k for k in p if k[0] == key[0]]
        best = min(cands, key=lambda k: difference(p[k].text, f[key].text)[0]) if cands else None
        share = difference(p[best].text, f[key].text)[0] if best else 1.0
        if best:
            used.add(best)
        out.append(Match1910(key, num, best, share))
    unmatched = [k for k in sorted(p, key=_sort_key) if k not in used]
    # the December 1911 amendment took judges out of the recall (art. VIII pt. 1 sec. 1): does each print it?
    recall = ("8", "1", "1")
    judiciary = {y: recall in d and "judiciary" in squeeze(d[recall].text) for y, d in ((1910, p), (1912, f))}
    return out, unmatched, judiciary


SPOT_CHECKS: list[tuple[int, Key]] = [
    (1912, ("2", None, "8")),
    (1929, ("4", "1", "1")),
    (1939, ("2", None, "34")),
    (1956, ("7", None, "2")),
    (1975, ("4", "2", "3")),
    (1984, ("6.1", None, "1")),
    (1990, ("6", None, "3")),
    (2000, ("28", None, "1")),
    (2011, ("2", None, "2.1")),
    (2015, ("30", None, "1")),
]


def spot_check(
    eds: dict[int, EditionData], root: Path, pdf_dir: Path, ocr_dir: Path | None, cache_dir: Path | None
) -> list[tuple[int, Key, list[int], str, float, int]]:
    """(edition, key, pages, source, share of the section's 5-grams found in the *other* reading of its pages, length).

    The other reading (the text layer where the section came from the OCR, the OCR where it came from the text
    layer) is an independent witness: a section cut at the wrong place, or carrying matter from elsewhere, finds
    less of itself there; misreadings in either reading lower the figure too."""
    out = []
    for year, key in SPOT_CHECKS:
        e = eds.get(year)
        if e is None or key not in e.sections:
            out.append((year, key, [], "missing", 0.0, 0))
            continue
        s = e.sections[key]
        f = root / "constitution" / str(year) / _relpath(key)
        fields, _ = frontmatter.load(f.read_text(encoding="utf-8"))
        pages = list(fields["pages"])
        layer = ed.read_text_layer(e.node, pdf_dir, cache_dir)
        other_src = "text layer" if s.source == "ocr" else "ocr"
        if other_src == "ocr" and ocr_dir is not None:
            other = [
                (ocr_dir / e.node / f"p{p:04d}.txt").read_text(encoding="utf-8", errors="replace")
                for p in pages
                if (ocr_dir / e.node / f"p{p:04d}.txt").exists()
            ]
        else:
            other = ["\n".join(layer.get(p, [])) for p in pages]
        gs, gp = grams(s.text), grams("\n".join(other))
        if not gp:
            out.append((year, key, pages, f"{s.source} (no other reading of the pages)", -1.0, len(s.text)))
            continue
        found = sum((gs & gp).values()) / max(1, sum(gs.values()))
        out.append((year, key, pages, f"{s.source}, checked against the {other_src}", found, len(s.text)))
    return out


# the 1912 and 1956 figures from the Tesseract-only reading of 2026-11-23, before the vision-model readings landed
# the figures before the vision-model readings were used (2026-11-23): sections per edition as the Tesseract (or
# text layer) reading gave them, and each pair's (changes, explained)
BEFORE_VLM: dict[int, int] = {
    1912: 207, 1917: 252, 1925: 224, 1928: 254, 1929: 244, 1939: 259, 1947: 262, 1951: 249, 1956: 254,
}  # fmt: skip
BEFORE_PAIRS: dict[tuple[int, int], tuple[int, int]] = {
    (1912, 1917): (253, 0), (1917, 1925): (181, 0), (1925, 1928): (143, 1), (1928, 1929): (79, 1),
    (1929, 1939): (86, 6), (1939, 1947): (97, 5), (1947, 1951): (98, 7), (1951, 1956): (92, 2), (1956, 1962): (62, 4),
}  # fmt: skip
BEFORE_VLM_NOTE = (
    "1912 against 1910, 207 sections: 148 closest to the same number; differences under 0.10 33, 0.10-0.20 64, "
    "0.20-0.40 62, 0.40 or more 48. Approved amendments matched 111 of 124 with Tesseract only, 112 with the 1912 "
    "and 1956 model readings, before the 1917-1951 ones."
)


# what a reader saw comparing each spot-checked section with its page images' readings, 2026-11-23
SPOT_NOTES: dict[tuple[int, Key], str] = {
    (1912, ("2", None, "8")): "GLM's reading, which Tesseract confirms; starts and ends at the section",
    (1929, ("4", "1", "1")): "all of subsections (1)-(15) across three pages; no running heads",
    (1939, ("2", None, "34")): "the Newsletter's case annotations (small type) gone; the 1912 note kept as a date",
    (1956, ("7", None, "2")): "the two models agree (no text layer); whole section, note dropped",
    (1975, ("4", "2", "3")): "Council's parenthesized note dropped, its 1950 election date kept",
    (1984, ("6.1", None, "1")): "art. VI.I read from a misprinted numeral by its title; history dates kept",
    (1990, ("6", None, "3")): "text right; the catchline reads only its last word, Tesseract having set the rest after the text",
    (2000, ("28", None, "1")): "the struck-down 1988 article as printed, with its catchline",
    (2011, ("2", None, "2.1")): "subsections A-E, list items 1-12 kept as paragraphs",
    (2015, ("30", None, "1")): "the one sentence; the state symbols page that followed it is cut off by its marker",
}


def _relpath(key: Key) -> str:
    art, part, sec = key
    if art == "preamble":
        return "preamble.md"
    return f"article-{art}/" + (f"part-{part}/" if part else "") + f"section-{sec}.md"


# ---------------------------------------------------------------------------------------------------------------
# the report


def render(
    eds: list[EditionData],
    changes: list[Change],
    measures: list[Measure],
    shown: list[Measure],
    missing: list[Measure],
    cmp1910: tuple[list[Match1910], list[Key], dict[int, bool]],
    spots: list[tuple[int, Key, list[int], str, float, int]],
) -> str:
    out: list[str] = []
    w = out.append
    w("# Constitution editions 1912-2015: checks (2026-11-23)\n")
    w(
        "The 31 printed editions of the Constitution of the State of Arizona (Arizona Memory scans of Legislative "
        "Council's and the Secretary of State's pamphlets) read into per-section text under `ars/constitution/` by "
        "`azlex_tools/constitution/editions.py`. Each edition is read twice, choosing each page's reading two ways (the "
        "fresh 300 dpi Tesseract reading unless the text layer's page reads clearly better; the text layer unless the "
        "OCR's reads better), and the pass that parses into clearly more sections is kept, the OCR-first pass on a "
        "near tie. This report holds facts and counts only. Section ids follow the "
        "printed numbering (art. IV and art. VIII have parts; art. VI.I is `6.1`).\n"
    )
    w(
        f"Text compared as letters and digits only, casefolded; a section counts as changed when at least "
        f"{CHANGE_THRESHOLD:.0%} of its 5-letter sequences (and at least {MIN_GRAMS}) differ. OCR noise above that "
        "shows as a change, so the older and noisier editions overstate change.\n"
    )
    # 1
    w("## 1. Sections per edition\n")
    w("| edition | node | sections | repealed stubs | articles | repeated printings | pages: text layer / OCR | flag |")
    w("|---|---|---:|---:|---:|---:|---|---|")
    prev = None
    for e in eds:
        live = sum(1 for s in e.sections.values() if s.status == "in force" and s.text)
        stubs = sum(1 for s in e.sections.values() if s.status == "repealed")
        src = Counter(e.summary["page_source"].values())  # "ocr+glm-ocr+deepseek-ocr-2" where models read it too
        flag = ""
        if prev is not None and live < DROP_SHARE * prev:
            flag = f"drop from {prev}"
        w(
            f"| {e.year} | {e.node} | {live} | {stubs} | {len(e.summary['articles'])} | {e.repeats} | "
            f"{sum(v for k, v in src.items() if k.startswith('text layer'))} / "
            f"{sum(v for k, v in src.items() if k.startswith('ocr'))} | {flag} |"
        )
        prev = live
    w("")
    # 2
    w("## 2. Changes between consecutive editions\n")
    w("| editions | changed | added | repealed | explained by an approved amendment | unexplained |")
    w("|---|---:|---:|---:|---:|---:|")
    pairs = sorted({c.pair for c in changes})
    for pair in pairs:
        cs = [c for c in changes if c.pair == pair]
        k = Counter(c.kind for c in cs)
        ex = sum(1 for c in cs if c.explained_by)
        w(f"| {pair[0]}-{pair[1]} | {k['changed']} | {k['added']} | {k['repealed']} | {ex} | {len(cs) - ex} |")
    total = len(changes)
    ex_total = sum(1 for c in changes if c.explained_by)
    w("")
    w(f"All pairs: {total} section changes, {ex_total} ({ex_total / max(1, total):.0%}) explained by an approved "
      "amendment at an election in the window (the two editions' years, inclusive).\n")  # fmt: skip
    # 3
    w("## 3. Against the constitutional amendments in ballot_measures\n")
    approved = [m for m in measures if m.passed]
    years = [e.year for e in eds]
    in_range = [m for m in approved if years[0] <= m.election_year <= years[-1]]
    have = {m.election_year for m in measures}
    gaps = [y for y in range(years[0], years[-1] + 1, 2) if y not in have]
    w(
        f"`ballot_measures`: {len(measures)} constitutional amendments (rows with `same_as` set left out), "
        f"{len(approved)} approved, {len(in_range)} approved at elections {years[0]}-{years[-1]}. Election years "
        f"present: {', '.join(str(y) for y in sorted({m.election_year for m in measures}))}. General elections "
        f"{years[0]}-{years[-1]} with no rows: {', '.join(str(y) for y in gaps) or 'none'}; changes that fall to "
        "those elections have nothing to match.\n"
    )
    w("How a change is matched, strongest first: a proposition number printed in the section's history; an approved "
      "measure whose description names the article (and section, where named); a printed election date in the "
      "window with an approved measure at that election.\n")  # fmt: skip
    hows = Counter(c.how for c in changes if c.explained_by)
    w("Changes matched by: " + ", ".join(f"{k} {v}" for k, v in hows.most_common()) + ".\n")
    w(f"Approved amendments in range that some section change is put down to: {len(shown)} of {len(in_range)} "
      f"({len(shown) / max(1, len(in_range)):.0%}).\n")  # fmt: skip
    w("### Changes no amendment explains\n")
    w("OCR noise, Council's editorial changes (capitalization, catchlines moving into the text, renumbering), a "
      "parse miss, or an amendment the table lacks. Difference is the share of 5-letter sequences not shared.\n")  # fmt: skip
    w("| editions | changed (difference) | added | repealed |")
    w("|---|---|---|---|")
    for pair in pairs:
        cs = [c for c in changes if c.pair == pair and not c.explained_by]
        if not cs:
            continue
        ch = ", ".join(f"{label(c.key)} ({c.share:.2f})" for c in cs if c.kind == "changed")
        ad = ", ".join(label(c.key) for c in cs if c.kind == "added")
        rp = ", ".join(label(c.key) for c in cs if c.kind == "repealed")
        w(f"| {pair[0]}-{pair[1]} | {ch or '-'} | {ad or '-'} | {rp or '-'} |")
    w("")
    w("### Approved amendments with no section change\n")
    w("A missed edition (no edition between the election and the next printing caught it), a parse problem, or an "
      "amendment whose change falls under the threshold.\n")  # fmt: skip
    w("| election | number | kind | description | articles named |")
    w("|---|---:|---|---|---|")
    for m in missing:
        named = "; ".join(
            f"{'VI.I' if a == '6.1' else ed.int_to_roman(int(a))}" + (f" pt. {p}" if p else "")
            + (f" sec. {', '.join(s)}" if s else "") for a, p, s in m.articles
        ) or "-"  # fmt: skip
        kind = "initiative" if "initiated" in m.kind else "referred"
        desc = re.sub(r"\s+", " ", m.description)[:110].replace("|", "/")
        w(f"| {m.election_year} | {m.number} | {kind} | {desc} | {named} |")
    w("")
    # 4
    w("## 4. The 1912 edition against the 1910 proposed constitution\n")
    matches, unmatched, judiciary = cmp1910
    bands = Counter(
        "under 0.10" if m.best_share < 0.10 else "0.10-0.20" if m.best_share < 0.20
        else "0.20-0.40" if m.best_share < 0.40 else "0.40 or more" for m in matches
    )  # fmt: skip
    same_no = sum(1 for m in matches if m.best_key == m.key)
    w(
        f"The 1912 edition (135956) is a typescript (mimeograph) copy, read here with the two vision models where they "
        f"agree (section 6) and Tesseract elsewhere, so some differences are still misreadings. Each of its {len(matches)} sections is compared with "
        f"the closest-reading section of the same article in the 1910 printing (135957); for {same_no} the closest "
        f"is the section of the same number. Difference (share of 5-letter sequences not shared): "
        + ", ".join(f"{k} {bands[k]}" for k in ("under 0.10", "0.10-0.20", "0.20-0.40", "0.40 or more"))
        + ".\n"
    )
    w("Sections whose closest 1910 section differs by 0.40 or more (a parse problem on one side, a section the other "
      "lost, or a real difference):\n")  # fmt: skip
    w("| 1912 section | closest 1910 section | difference | same number's difference |")
    w("|---|---|---:|---:|")
    for m in sorted(matches, key=lambda m: -m.best_share):
        if m.best_share < 0.40:
            break
        num = "-" if m.number_share is None else f"{m.number_share:.2f}"
        w(f"| {label(m.key)} | {label(m.best_key) if m.best_key else '-'} | {m.best_share:.2f} | {num} |")
    w("")
    w(
        "The expected difference, the December 12, 1911 amendment that took judicial officers out of the recall "
        '(art. VIII pt. 1 sec. 1, "except members of the judiciary"): '
        + ("present in the 1912 edition" if judiciary.get(1912) else "absent from the 1912 edition")
        + (", present in 1910 (unexpected)" if judiciary.get(1910) else ", absent from 1910 as expected")
        + ". The 1912 typescript prints the section as the convention adopted it, so it reads like the 1910 text "
        "there rather than like the Constitution in force at statehood.\n"
        if not judiciary.get(1912)
        else "."
    )
    w(f"1910 sections no 1912 section reads closest to ({len(unmatched)}): "
      + (", ".join(label(k) for k in unmatched) or "none") + ".\n")  # fmt: skip
    # 5
    w("## 5. Spot checks\n")
    w("Ten sections, one per era, read against the page images' text by eye, and their 5-letter sequences looked up "
      "in the other reading of the same pages (the text layer for a section read from the OCR, and the other way "
      "round). The figure falls with misreadings in either reading as well as with a wrong cut, so the 1912 "
      "typescript and the text layers that run words together score low without being wrong.\n")  # fmt: skip
    w("| edition | section | pages | source | characters | found in the other reading | seen by eye |")
    w("|---|---|---|---|---:|---:|---|")
    for year, key, pages, src, found, n in spots:
        note = SPOT_NOTES.get((year, key), "-")
        pct = "-" if found < 0 else f"{found:.0%}"
        w(f"| {year} | {label(key)} | {', '.join(map(str, pages)) or '-'} | {src} | {n} | {pct} | {note} |")
    w("")
    w("## 6. The vision-model readings, 1912-1956\n")
    w("Two vision models (GLM-OCR and DeepSeek-OCR-2) read every page of the 1912-1956 editions (runs c1: 1912 and "
      "1956; c2: 1917-1951). Their readings are used only where checked: where the two agree on a section's text "
      "(letters only, similarity 0.97 or more) their text is used; else a model that the base reading (Tesseract, "
      "or the text layer where the edition was read from it) confirms at 0.97; where a page has one model only "
      "(1956 p. 5, where DeepSeek looped; 1929 p. 50 is blank), GLM if it agrees with the base at 0.90; otherwise "
      "the base text stays. The sections keep the base reading's structure, with sections the models both read "
      "under the same id added where the base lost the heading. In 1939 the models also read the small-type case "
      "annotations the text layer leaves out, so there a model's text is used only where the text layer confirms "
      "it, never with a case citation in it, and no sections are added. The frontmatter `source` names the "
      "readings that agreed.\n")  # fmt: skip
    w("| edition | sections before | sections after | sections by source | repaired numbers settled | added |")
    w("|---|---:|---:|---|---|---|")
    for e in eds:
        rc = e.summary.get("readings_combined")
        if not rc:
            continue
        live = sum(1 for x in e.sections.values() if x.status == "in force" and x.text)
        by = ", ".join(f"{k} {v}" for k, v in rc["sections_by_source"].items())
        settled = len(rc["repaired_numbers_settled"])
        tried = settled + len(rc["repaired_numbers_unsettled"])
        w(f"| {e.year} | {BEFORE_VLM.get(e.year, '-')} | {live} | {by} | {settled} of {tried} | "
          f"{len(rc['sections_added_from_the_models'])} |")  # fmt: skip
    w("")
    w("| editions | changes before | explained before | changes after | explained after |")
    w("|---|---:|---:|---:|---:|")
    for pair, (n0, x0) in BEFORE_PAIRS.items():
        cs = [c for c in changes if c.pair == pair]
        w(f"| {pair[0]}-{pair[1]} | {n0} | {x0} | {len(cs)} | {sum(1 for c in cs if c.explained_by)} |")
    w("")
    w("Before: " + BEFORE_VLM_NOTE + "\n")
    w("## 7. Repeated printings\n")
    w("A section number printed twice in one article is kept as printed (`section-N-printing-2.md`, frontmatter "
      "`printing: 2`) and left out of the comparison above. Most are the reader's, not the printer's: a heading "
      "read twice, or a numeral misread as one already used.\n")  # fmt: skip
    w("| edition | repeated sections |")
    w("|---|---|")
    for e in eds:
        if e.repeated:
            w(f"| {e.year} | {', '.join(label(k) for k in e.repeated)} |")
    w("")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--pdf-dir", type=Path, default=ed.default_pdf_dir())
    ap.add_argument("--ocr-dir", type=Path, default=None)
    ap.add_argument("--cache-dir", type=Path, default=None)
    ap.add_argument("--vlm-dir", type=Path, default=None, help="as for editions.py: the 1912 text for check 4")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    eds = load_editions(args.root)
    by_year = {e.year: e for e in eds}
    measures = load_measures(args.db)
    changes: list[Change] = []
    for a, b in zip(eds, eds[1:]):
        changes += pair_changes(a, b)
    explain(changes, by_year, measures)
    shown, missing = measures_without_change(changes, eds, measures)
    cmp1910 = compare_1910(args.pdf_dir, args.ocr_dir, args.cache_dir, args.vlm_dir)
    spots = spot_check(by_year, args.root, args.pdf_dir, args.ocr_dir, args.cache_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(eds, changes, measures, shown, missing, cmp1910, spots), encoding="utf-8")
    ex = sum(1 for c in changes if c.explained_by)
    print(f"{len(changes)} changes, {ex} explained; {len(shown)} amendments shown, {len(missing)} not -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
