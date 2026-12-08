"""The Secretary of State's initiative and referendum publicity pamphlets (Arizona Memory node 255744), 1912-2024:
one row per pamphlet, one per measure it presents, and the parts of each measure (its official and descriptive
titles, its text, Legislative Council's analysis, the fiscal impact statement, the arguments for and against, the
ballot format) with their pages.

**Inputs.** ``manifest_node255744.tsv`` in the downloads folder (``azlex_tools.downloads``): 78 English pamphlets and
26 Spanish ones (the "Folletos de Publicidad" subcollection, told apart by ``collection_path``), the PDFs at
``files/<node_id>.pdf``, and Tesseract's reading of each page at ``<AZLEX_OCR>/<node_id>/pNNNN.txt``. Each page's
text is the best of three readings: a vision model's (``azlex_tools.ocr.vlm``, ``data/azmemory/vlm/<node>/``, where
the GPU worker has read the page), else the PDF's own text layer or Tesseract's, whichever reads more like words.
The chosen text is cached per pamphlet (``$AZLEX_PAMPHLET_CACHE``, default ``data/research/pamphlet_pages``) and
read again only when the PDF, its OCR or its readings change.

**Rights.** Every pamphlet's rights statement on Arizona Memory reads "IN COPYRIGHT- AZGOVDOC". The measure's own
text (``ENACTED_PARTS``, the English printing's) is kept regardless, and with it the text of each A.R.S. section it
prints: it is the law put to the voters (ADR 0004, 2026-11-29). The rest, Legislative Council's analysis, the fiscal
impact statement, the arguments for and against (Council's and the public's) and the ballot format, is held back as
with the AG opinions: the index keeps their facts (the titles, the pages of each part, the number of arguments),
unless a local build asks for all of it (``AZLEX_PAMPHLET_TEXT=all``). A row whose rights statement says "No
Copyright" keeps all its text. ``release_reason`` says which applies to a part.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from azlex_tools import downloads

MANIFEST = "manifest_node255744.tsv"
AMP_URL = "https://azmemory.azlibrary.gov/nodes/view/{}"
CACHE_ENV = "AZLEX_PAMPHLET_CACHE"
CACHE_ROOT = Path("data/research/pamphlet_pages")  # relative: the build runs from the repository holding --root
TEXT_ENV = "AZLEX_PAMPHLET_TEXT"
NOT_RELEASED = "not released: in copyright"
SPANISH = "Folletos de Publicidad"
CACHE_VERSION = 1


def release_all_text() -> bool:
    """True when ``AZLEX_PAMPHLET_TEXT=all``: a local index that keeps the in-copyright pamphlets' text. Not for a
    release."""
    return os.environ.get(TEXT_ENV, "").strip().lower() == "all"


def in_copyright(rights: str | None) -> bool:
    """A rights statement that does not let the text be passed on: anything but "No Copyright" (an empty one too)."""
    r = (rights or "").strip().lower()
    return not r.startswith("no copyright")


# the parts that are the measure itself, the law put to the voters: kept whatever the pamphlet's rights statement says
# (ADR 0004, 2026-11-29). Only the English printing's: a Spanish pamphlet's text is the Secretary of State's
# translation, not the law.
ENACTED_PARTS = ("text",)
ENACTED = "enacted text"
RIGHTS_ALLOW = "rights allow"
LOCAL_BUILD = "local build"


def release_reason(rights: str | None, part: str, language: str | None, release_all: bool = False) -> str | None:
    """Why a part's text is kept, in words (``pamphlet_parts.released_as``), or None where it is held back: a local
    build's ``AZLEX_PAMPHLET_TEXT=all``, a rights statement that allows it, or the measure's own enacted text."""
    if release_all:
        return LOCAL_BUILD
    if not in_copyright(rights):
        return RIGHTS_ALLOW
    if part in ENACTED_PARTS and (language or "en") == "en":
        return ENACTED
    return None


def manifest() -> Path | None:
    r = downloads.root()
    return r / MANIFEST if r else None


def read_manifest(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def cache_root() -> Path:
    value = os.environ.get(CACHE_ENV, "").strip()
    return Path(value) if value else CACHE_ROOT


# --- the pamphlet's facts ------------------------------------------------------------------------------------------

_YEAR = re.compile(r"^\s*(\d{4})(?:\s*-\s*(\d{4}))?\b")


@dataclass
class Pamphlet:
    node_id: str
    title: str
    year: int | None
    kind: str  # general | special
    language: str  # en | es
    role: str  # pamphlet | large print | sample ballot | index
    url: str
    rights: str | None
    pages: int = 0
    text_from: str | None = None  # pdf text layer | ocr | vision model | mixed (most pages' first)
    page_from: dict[str, int] = field(default_factory=dict)  # pages by source
    # number -> (why, page): a measure the pamphlet says was numbered but not put to the voters (``off_ballot``)
    off_ballot: dict[int, tuple[str, int]] = field(default_factory=dict)


def pamphlet_facts(row: dict) -> Pamphlet:
    """A manifest row's election (year, general or special), language and role. A title naming two years ("1938-1950
    ... index of Constitutional amendments") is an index, not a pamphlet; "Large Print" a second printing; "boleta de
    muestra" a sample ballot."""
    title = " ".join((row.get("title") or "").split())
    m = _YEAR.match(title)
    year = int(m[1]) if m else None
    low = title.lower()
    spanish = SPANISH.lower() in (row.get("collection_path") or "").lower()
    kind = "special" if re.search(r"\bspecial\b|\bespecial\b", low) else "general"
    if m and m[2] or re.search(r"\bindex\b", low):
        role = "index"
    elif re.search(r"large\s*print", low):
        role = "large print"
    elif re.search(r"boleta de muestra|muestra de la boleta", low):
        role = "sample ballot"
    else:
        role = "pamphlet"
    rights = (row.get("rights_info") or "").split(":", 1)[0].strip() or None
    return Pamphlet(
        node_id=str(row["node_id"]), title=title, year=year, kind=kind, language="es" if spanish else "en",
        role=role, url=row.get("url") or AMP_URL.format(row["node_id"]), rights=rights,
    )  # fmt: skip


def election_label(year: int | None, kind: str) -> str | None:
    """The election as ballot_measures spells it, for its year and kind: "1998 General", "1946 Special" (before 1980 a
    general is the bare year, "1914"; the link compares the year and whether it is a special)."""
    if year is None:
        return None
    return f"{year} {'Special' if kind == 'special' else 'General'}"


# a pamphlet's notice that a measure it numbers is not on the ballot: "Proposition 107 - (This proposition was removed
# from the ballot)" and "Proposition 201 (did not qualify for the ballot)" (2000's contents page), "Proposition 210 was
# removed from the General Election Ballot by the Arizona Supreme Court" (2022). Only a notice beside the number: an
# argument's "keep this initiative off the ballot" or a sample ballot's "*LITIGATION PENDING*" is not one.
_OFF_BALLOT = (
    re.compile(
        r"\bProposition\s+(\d{3})\s*(?:[-–—]\s*)?\(?\s*"
        r"((?:This\s+proposition\s+was\s+)?removed\s+from\s+the\s+ballot|did\s+not\s+qualify\s+for\s+the\s+ballot)\b",
        re.I,
    ),
    re.compile(
        r"\bProposition\s+(\d{3})\s+(?:was|has\s+been)\s+(removed\s+from\s+the\s+(?:\d{4}\s+)?General\s+Election\s+Ballot"
        r"(?:\s+by\s+the\s+Arizona\s+Supreme\s+Court)?)",
        re.I,
    ),
)


def off_ballot(pages: list[str]) -> dict[int, tuple[str, int]]:
    """The measures a pamphlet's pages say were not put to the voters: number -> (the notice's words, its first page,
    from 1). Where a number has two notices, the longer is kept ("removed from the General Election Ballot by the
    Arizona Supreme Court" over "removed from the 2022 General Election Ballot")."""
    out: dict[int, tuple[str, int]] = {}
    for i, text in enumerate(pages, 1):
        flat = " ".join(text.split())
        for pattern in _OFF_BALLOT:
            for m in pattern.finditer(flat):
                why = m[2][0].upper() + m[2][1:]
                n = int(m[1])
                if n not in out or len(why) > len(out[n][0]):
                    out[n] = (why, i)
    return out


# --- page text -----------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"\S+")
_EDGE = re.compile(r"^[\W_]+|[\W_]+$")


def wordlike(text: str) -> float:
    """The share of a page's characters in tokens that read as words: letters only (after edge punctuation), two or
    more of them, with a vowel, and not mixed case inside ("aBc"). A clean text layer scores about 0.8, OCR of a
    blotted page under 0.5."""
    good = total = 0
    for t in _TOKEN.findall(text):
        total += len(t)
        w = _EDGE.sub("", t)
        if (
            len(w) >= 2
            and w.isalpha()
            and re.search(r"[aeiouyáéíóúAEIOUYÁÉÍÓÚ]", w)
            and (w.islower() or w.isupper() or w.istitle())
        ):
            good += len(t)
    return good / total if total else 0.0


def _layer_pages(pdf: Path) -> list[str]:
    import pymupdf  # the pipeline's: the server never reads PDFs

    try:
        doc = pymupdf.open(pdf)
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        return []
    return [str(p.get_text()) for p in doc]


def _ocr_page(folder: Path | None, page: int) -> str:
    if folder is None:
        return ""
    f = folder / f"p{page:04d}.txt"
    return f.read_text(errors="replace") if f.is_file() else ""


def _vision_page(node: str, page: int, root: Path | None) -> tuple[str, str] | None:
    """A vision model's whole-page reading (the hook for the GPU worker's readings), as (text, reader)."""
    from azlex_tools.ocr import vlm

    got = vlm.readings(node, page, root=root or vlm.VLM_ROOT)
    for (reader, part), (_fm, text) in sorted(got.items(), key=lambda kv: kv[0][0]):
        if part is None and text.strip():
            return text, reader
    return None


def choose(layer: str, ocr: str) -> tuple[str, str]:
    """(text, source) of one page from its text layer and Tesseract's reading: the layer unless it is empty or the OCR
    reads clearly more like words (by 0.05 of ``wordlike``)."""
    lt, ot = layer.strip(), ocr.strip()
    if len(lt) < 40 and len(ot) >= 40:
        return ot, "ocr"
    if not lt:
        return ot, "ocr" if ot else "none"
    if ot and wordlike(ot) > wordlike(lt) + 0.05:
        return ot, "ocr"
    return lt, "pdf text layer"


def _stamp(pdf: Path, ocr: Path | None, vlm_dir: Path) -> dict:
    def mt(p: Path) -> float | None:
        try:
            return p.stat().st_mtime
        except OSError:
            return None

    return {
        "v": CACHE_VERSION, "pdf_size": pdf.stat().st_size if pdf.is_file() else None, "pdf_mtime": mt(pdf),
        "ocr_mtime": mt(ocr) if ocr else None, "vlm_mtime": mt(vlm_dir),
    }  # fmt: skip


def page_texts(
    node: str, pdf: Path, ocr_folder: Path | None, *, cache: Path | None = None, vlm_root: Path | None = None
) -> list[tuple[str, str]]:
    """Each page's (text, source) for one pamphlet, from the cache when its PDF, OCR folder and readings are unchanged."""
    from azlex_tools.ocr import vlm

    vlm_dir = (vlm_root or vlm.VLM_ROOT) / node
    stamp = _stamp(pdf, ocr_folder, vlm_dir)
    cfile = cache / f"{node}.json.gz" if cache else None
    if cfile and cfile.is_file():
        try:
            got = json.loads(gzip.decompress(cfile.read_bytes()))
            if got.get("stamp") == stamp:
                return [tuple(p) for p in got["pages"]]  # type: ignore[misc]
        except (OSError, ValueError, KeyError):
            pass
    layer = _layer_pages(pdf) if pdf.is_file() else []
    n = len(layer) or (len(list(ocr_folder.glob("p[0-9]*.txt"))) if ocr_folder and ocr_folder.is_dir() else 0)
    pages: list[tuple[str, str]] = []
    for i in range(1, n + 1):
        seen = _vision_page(node, i, vlm_root) if vlm_dir.is_dir() else None
        if seen:
            pages.append((seen[0].strip(), "vision model"))
            continue
        pages.append(choose(layer[i - 1] if i <= len(layer) else "", _ocr_page(ocr_folder, i)))
    if cfile:
        cfile.parent.mkdir(parents=True, exist_ok=True)
        cfile.write_bytes(gzip.compress(json.dumps({"stamp": stamp, "pages": pages}).encode()))
    return pages


# --- the measures and their parts ----------------------------------------------------------------------------------

PARTS = (
    "official_title", "descriptive_title", "text", "analysis", "fiscal_impact", "council_arguments_for",
    "council_arguments_against", "arguments_for", "arguments_against", "ballot_format",
)  # fmt: skip
# a part's heading, at the start of a line of its own (checked in this order: the Council's own arguments before the
# public's). English 1912-2024 and the Spanish pamphlets' (1980 on).
_MARKERS: tuple[tuple[str, re.Pattern], ...] = tuple(
    (part, re.compile(rx, re.I))
    for part, rx in (
        ("ballot_format", r"BALLOT\s+FORMAT\b|FORMATO\s+DE\s+(?:LA\s+)?BOLETA\b"
                          r"|The\s+following\s+is\s+the\s+form\s+and\s+number\s+in\s+which"),
        # ... or "EFICIAL TITLE", "FFICIAL TITLE", "QFFICIAL TITLE", "OFFICIAL TITL" alone on its line: the scans'
        # large first letter misread (not "BENE-/FICIAL TITLE UNDER BONA FIDE CONTRACTS", 1938)
        ("official_title", r"OFFICIAL\s+TITLE\b|(?:[OQ0]?FF|E?F)ICIAL?\s+TITLE?\W{0,4}$|T[IÍ]TULO\s+OFICIAL\b"),
        ("descriptive_title", r"DESCRIPTIVE\s+TITLE\b|T[IÍ]TULO\s+DESCRIPTIVO\b"),
        ("text", r"TEXT\s+OF\s+(?:THE\s+)?(?:PROPOSED\s+)?(?:AMENDMENTS?|MEASURE|LEGISLATION|LAW|ACT|INITIATIVE"
                 r"|REFERENDUM|PROPOSAL)\b|TEXTO\s+DE\s+LA\s+(?:ENMIENDA|MEDIDA|LEY|PROPUESTA)\b"),
        # "ANALYSIS BY LEGISLATIVE NCIL" (2010, 2012): the last word lost to the scan
        ("analysis", r"(?:ANALYSIS\s+BY\s+(?:THE\s+)?(?:ARIZONA\s+)?LEGISLATIVE\b|LEGISLATIVE\s+COUNCIL\s+ANALYSIS"
                     r"|AN[AÁ]LISIS\s+(?:DEL|POR\s+EL)\s+CONSEJO\s+LEGISLATIVO)\b|ANALYSIS(?:\s+BY)?\s*$"),
        ("fiscal_impact", r"FISCAL\s+IMPACT\s+(?:STATEMENT|SUMMARY|ANALYSIS)\b"
                          r"|(?:DECLARACI[OÓ]N|RESUMEN|AN[AÁ]LISIS)\s+DE(?:L)?\s+IMPACTO\s+FISCAL\b"),
        ("council_arguments_for", r"LEGISLATIVE\s+COUNCIL\s+ARGUMENTS?\s+(?:FAVORING|FOR\b|IN\s+FAVOR)"
                                  r"|ARGUMENTOS?\s+DEL\s+CONSEJO\s+LEGISLATIVO\s+A\s+FAVOR"),
        ("council_arguments_against", r"LEGISLATIVE\s+COUNCIL\s+ARGUMENTS?\s+(?:OPPOSING|AGAINST)"
                                      r"|ARGUMENTOS?\s+DEL\s+CONSEJO\s+LEGISLATIVO\s+EN\s+CONTRA"),
        ("arguments_for", r"ARGUMENTS?\s*[\"“”'‘’]*\s*FOR\b|ARGUMENTS?\s+IN\s+FAVOR\b|ARGUMENTOS?\s*[\"“”']*\s*A\s+FAVOR\b"),
        ("arguments_against", r"ARGUMENTS?\s*[\"“”'‘’]*\s*AGAINST\b|ARGUMENTS?\s+IN\s+OPPOSITION\b"
                              r"|ARGUMENTOS?\s*[\"“”']*\s*EN\s+CONTRA\b"),
    )
)  # fmt: skip
_LEAD = re.compile(r"^[\s|(\[{»«*•·—–_=-]*")
# a proposition's number heading a page or a measure: "PROPOSITION 106", "Proposition 200", "311 PROPOSITION" (2024's
# side tab), "PROPOSICIÓN 106", with a few characters of OCR noise after
_PROP_LINE = re.compile(
    r"^(?:PROPOSITION|PROPOSICI[OÓ]N|PROP\.)\s*(?:NO\.?\s*)?([1-8]\d\d)(?![\d,.])\W{0,6}(?:\S{1,6}\W*){0,2}$", re.I
)
_PROP_TAB = re.compile(r"^([1-8]\d\d)\s+(?:PROPOSITION|PROPOSICI[OÓ]N)\b.{0,14}$", re.I)
# before 1980: "(On Official Ballot No. 200)", "(On Official Ballot Nos 100 and 101.)": a measure's first number
_BALLOT_NO = re.compile(r"\(?\s*On\s+(?:the\s+)?Official\s+Ballot\s+Nos?\.?\s*([1-8]\d\d)\b", re.I)
# ... the same note broken over lines by the page's columns: "(On\nOfficial\nBallot, Nos\n312 and\nH3.)"
_BALLOT_SPLIT = re.compile(r"[({]\s*On\s+(?:the\s+)?Official\s+Ballot\b[^)\d]{0,20}?([1-8]\d\d)\b[^)(]{0,30}\)", re.I)
_PROP_IN = re.compile(r"\b(?:PROPOSITION|PROPOSICI[OÓ]N|MEASURE|MEDIDA)\s+(?:NO\.?\s*)?([1-8]\d\d)\b", re.I)
_CONTENTS = re.compile(r"\b(?:TABLE\s+OF\s+CONTENTS|CONTENTS|[IÍ]NDICE|TABLA\s+DE\s+CONTENIDO)\b", re.I)
# ... or "Contenido" alone on its line (2012's Spanish guide); in a sentence it is a word ("el contenido de la boleta")
_CONTENIDO = re.compile(r"^\W*CONTENIDO\W*$", re.I)
# a contents entry: a measure's number, dot leaders and a page ("Arguments "For" Proposition 135 ........ 86", 2024's
# contents printed under the election dates, below where its heading would be looked for)
_LEADER_ENTRY = re.compile(r"\b(?:PROPOSITION|PROPOSICI[OÓ]N)\s+[1-8]\d\d\b.*?\.{4,}.*?\d{1,3}\s*$", re.I)
_SPONSOR = re.compile(r"(?:^|[*(]\s*|\s)(?:Paid\s+for\s+by|Sponsored\s+by|Pagado\s+por|Patrocinado\s+por)\b", re.I)
# "The Secretary of State did not receive arguments against Proposition 100", "No arguments were filed"
_NO_ARGUMENTS = re.compile(
    r"\b(?:did\s+not\s+receive\s+(?:any\s+)?arguments?|no\s+arguments?\s+(?:were|was|have\s+been)\s+(?:filed|received|submitted)"
    r"|no\s+recibi[oó]\s+(?:ning[uú]n\s+)?argumentos?|no\s+se\s+(?:presentaron|recibieron)\s+argumentos)",
    re.I,
)
# the text of a measure begins at its enacting or resolving clause where no heading says so (1998's Prop 200)
_ENACTING = re.compile(r"^(?:Be\s+it\s+(?:enacted|resolved)\b|Sec(?:tion)?\.?\s*1\.\s)", re.I)
_TITLE_END = re.compile(
    r"OFFICIAL\s+TITLE|DESCRIPTIVE\s+TITLE|T[IÍ]TULO\s+(?:OFICIAL|DESCRIPTIVO)"
    r"|\bA\s+[\"“”']+\s*(?:yes|no)\s*[\"“”']+\s+vote|\bUn\s+voto\s+(?:de\s+)?[\"“”']",
    re.I,
)
_SINGULAR_ARG = re.compile(r"^ARGUMENTO?\s", re.I)
# running heads and page numbers, left out of a part's text
# lines every page of a pamphlet prints, wherever the text layer puts them
_BOILERPLATE = re.compile(
    r"^(?:ARIZONA[’']S\s+GENERAL\s+ELECTION\s+GUIDE|Issued\s+by:\s+Secretary\s+of\s+State\b.{0,30}"
    r"|Spelling,\s+grammar,?\s+and\s+punctuation\s+were\s+reproduced\b.*)\s*$",
    re.I,
)
_RUNNING = re.compile(
    r"^(?:\d{1,3}|(?:GENERAL|SPECIAL)\s+ELECTION\s*[^\w\s]?\s*\w+\s+\d{1,2},\s*\d{4}|\w+\s+\d{1,2},\s*\d{4}\s*[^\w\s]?\s*"
    r"(?:GENERAL|SPECIAL)\s+ELECTION|(?:Arizona\s+)?\d{4}\s+Ballot\s+Propositions|General\s+Election|Special\s+Election"
    r"|Arizona|Submitted\s+to\s+the\s+Electors\s+of\s+Arizona.{0,30}|Pamphlet\s+Containing\s+Measures?\s+to\s+Be.{0,10})$",
    re.I,
)


# --- what of a measure's text part is released (ADR 0004): only what is verified to be the measure's own law --------

# a measure's text begins with its document or its enacting words: "Be it enacted by the People", "Be it resolved by
# the House", "AN ACT", "SENATE CONCURRENT RESOLUTION NO. 7", "CHAPTER 30, HOUSE BILL NO. 39", "INITIATIVE PETITION",
# "PROPOSED AMENDMENT TO THE CONSTITUTION", "Whereas", "Section 1.", the salary commission's recommendations
_LAW_HEAD = re.compile(
    r"\b(?:Be\s+it\s+(?:enacted|resolved)|DO\s+ENACT|AN\s+ACT\b|A\s+(?:CONCURRENT|JOINT)\s+RESOLUTION"
    r"|(?:HOUSE|SENATE)\s+(?:CONCURRENT\s+|JOINT\s+)?(?:RESOLUTION|BILL)|CHAPTER\s+(?:NO\.?\s*)?\d"
    r"|INITIATIVE\s+(?:MEASURE|PETITION)|REFERENDUM\s+(?:MEASURE|ORDERED)|AMENDMENTS?\s+(?:TO|OF)\s+THE\s+CONSTITUTION"
    r"|RECOMMENDATIONS?\s+OF\s+THE\s+COMMISSION\s+ON\s+SALARIES|Whereas\b|Sec(?:tion|\.)?\s*1\b)",
    re.I,
)
# where the commentary begins inside a text part whose heading the scan lost: Council's analysis ("ANALYSIS BY
# LEGISLATIVE COUNCIL", "(In compliance with A.R.S. section 19-124)", "Proposition 101 would ..."), the fiscal impact
# statement, an argument's heading ("ARGUMENT", "ARGUMENT IN FAVOR OF ...", "REASONS WHY YOU SHOULD VOTE YES ...",
# 1950s-1960s), the pamphlet's index of measures and arguments at its end
_COMMENTARY_HEAD = re.compile(
    r"^\W{0,4}(?:(?i:ANALYSIS(?:\s+BY\b|\W*$)|ANALY\w{0,4}\s+BY\s+LEGISLATIVE\b|LEGISLATIVE\s+COUNCIL\s+(?:ANALYSIS|ARGUMENT)|(?:ARIZONA\s+)?LEGISLATIVE\s+COUNCIL\W*$|FISCAL\s+IMPACT\b"
    r"|ARGUMENTS?\s*[\"“”'‘’]*\s*(?:FOR|AGAINST|IN\s+FAVOR|IN\s+OPPOSITION|IN\s+SUPPORT)\b"
    r"|(?:This\s+)?Proposition\s+\d{3}\s+(?:would|will|proposes|provides)\b"
    r"|\(In\s+compliance\s+with\s+A\.?\s*R\.?\s*S\.?\s*(?:§|section)?\s*19-124\b)"
    r"|(?:INITIATIVE\s+AND\s+REFERENDUM\s+)?INDEX\b.{0,12}$|ARGUMENTS?\b|REASONS\s+(?:WHY|FOR)\b)"
)
# commentary anywhere: an argument's signature line, plea or heading ("Affirmative Argument in favor of House Bill No.
# 226", 1925), Council's analysis ("(In compliance with A.R.S. section 19-124)"). A text part still carrying one is
# held back whole
_COMMENTARY = re.compile(
    r"^\W{0,4}(?:Paid\s+for\s+by|PAID\s+FOR\s+BY|Sponsored\s+by|SPONSORED\s+BY)\b"
    r"|(?i:\bProposition\s+\d{3}\s+(?:would|will)\b|\b(?:we|I)\s+(?:respectfully\s+)?urge\b"
    r"|\bvot(?:e|ing)\s+[\"“”'‘’]*(?:yes|no)[\"“”'‘’]*\s+on\b|\bARGUMENTS?\s+[\"“”'‘’]*(?:FOR|AGAINST)\s+PROPOSITION\b"
    r"|\bANALYSIS\s+BY\b|\b(?:Affirmative|Negative)\s+Argument\b|\bARGUMENTS?\s+IN\s+(?:FAVOR|SUPPORT|OPPOSITION)\b"
    r"|\bIn\s+compliance\s+with\s+A\.?\s*R\.?\s*S\.?\s*(?:§|section)?\s*19-124\b)",
    re.M,
)
HELD_UNVERIFIED = "held: not verified as the measure's text"
# a document a title names: "HOUSE CONCURRENT RESOLUTION 2019", "SENATE BILL 1007", "[HCR 2014]" (2010's ballot format)
_DOC = re.compile(
    r"\b(?:(HOUSE|SENATE)\s+(CONCURRENT\s+RESOLUTION|JOINT\s+RESOLUTION|BILL)\s+|([HS])(CR|JR|B)\s*)(?:NO\.?\s*)?(\d{1,4})\b",
    re.I,
)


def doc_key(text: str | None) -> tuple[str, str, str] | None:
    """The document a title names, as ("H", "CR", "2019"): "HOUSE CONCURRENT RESOLUTION 2019", "HCR 2019", "SB1007"."""
    m = _DOC.search(text or "")
    if not m:
        return None
    if m[3]:
        return m[3].upper(), m[4].upper(), m[5]
    kind = "".join(w[0] for w in m[2].upper().split())
    return m[1][0].upper(), {"CR": "CR", "JR": "JR", "B": "B"}[kind], m[5]


# the words every referred measure's title shares, left out of the comparison
_TITLE_COMMON = frozenset(
    "HOUSE SENATE CONCURRENT JOINT RESOLUTION BILL PROPOSING PROPOSED AMENDMENT AMENDMENTS CONSTITUTION ARIZONA STATE "
    "AMENDING ARTICLE ARTICLES SECTION SECTIONS ADDING REPEALING RELATING TO THE OF AN AND BY OR IN FOR ON AS TITLE "
    "REVISED STATUTES ENACTING ORDERING SUBMISSION PEOPLE MEASURE INITIATIVE ACT LEGISLATURE".split()
)


def _title_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[A-Z0-9]{2,}", unbreak(text).upper()) if w not in _TITLE_COMMON]


def same_title(a: str | None, b: str | None) -> bool:
    """Whether two printings of a title are the same: the same document named, where both name one, and at least 0.8
    of the shorter one's first 30 words among the other's first 80 (OCR slips apart), the words all such titles
    share (``_TITLE_COMMON``) left out."""
    if not a or not b:
        return False
    da, db = doc_key(a), doc_key(b)
    if da and db and da != db:
        return False
    wa, wb = _title_words(a), _title_words(b)
    short, other = (wa[:30], set(wb[:80])) if len(wa) <= len(wb) else (wb[:30], set(wa[:80]))
    return len(short) >= 3 and sum(w in other for w in short) >= 0.8 * len(short)


@dataclass
class Part:
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    heads: int = 0  # headings of this part seen
    singular_heads: int = 0  # "ARGUMENT FOR PROPOSITION 200": one an argument (the 1910s-1990s)
    sponsors: int = 0  # "Paid for by" / "Sponsored by" lines: one an argument
    none_filed: bool = False  # "The Secretary of State did not receive arguments against ..."
    line_pages: list[int] = field(default_factory=list)  # each line's page
    # a text part's first line came right after the measure's own number was printed (on its page or the one before):
    # the text is the measure's by its number (``Measure.text_basis``)
    after_number: bool = False

    def add(self, line: str, page: int) -> None:
        self.lines.append(line)
        self.line_pages.append(page)

    @property
    def text(self) -> str:
        return re.sub(r"\n{3,}", "\n\n", "\n".join(self.lines)).strip()

    @property
    def page_range(self) -> tuple[int, int] | None:
        return (min(self.pages), max(self.pages)) if self.pages else None


@dataclass
class Measure:
    number: int
    parts: dict[str, Part] = field(default_factory=dict)
    pages: set[int] = field(default_factory=set)
    printed: str | None = None  # how the number was found: "proposition" heading or "official ballot" (before 1980)
    # numbered from the next number printed after its text (2010's guide prints each measure's text under a running
    # head with no number): its text is the measure's only where its title matches its ballot format's
    numbered_after: bool = False

    def part(self, name: str) -> Part:
        return self.parts.setdefault(name, Part())

    def arguments(self, side: str) -> int | None:
        """How many arguments a side has: one per "ARGUMENT FOR ..." heading where each argument has its own (the
        1910s-1990s), else one per "Paid for by" / "Sponsored by" line; None where the side's heading is not found or
        neither is printed under it."""
        p = self.parts.get(f"arguments_{side}")
        if p is None:
            return None
        if p.none_filed and not p.sponsors and p.singular_heads <= 1:
            return 0
        if p.singular_heads and p.singular_heads >= p.sponsors:
            return p.singular_heads
        return p.sponsors or None

    def title(self) -> str | None:
        """The official title, else the measure's own title line ("AN ACT RELATING TO ...", "PROPOSED AMENDMENT TO
        THE CONSTITUTION ...") from the start of its text, ahead of the line saying it was filed with the Secretary
        of State: a title after that is the next measure's, where the text runs on into it (1920's Prop 100, whose own
        "AN ACT" the scan lost)."""
        if t := self.official_title():
            return t
        if p := self.parts.get("text"):
            flat = " ".join(p.text[:3000].split())
            if filed := re.search(r"\bFiled\s+in\s+the\s+[Oo]ffice\s+of\s+the\s+Secretary\s+of\s+State\b", flat):
                flat = flat[: filed.start()]
            m = re.search(r"\b(AN\s+ACT\b.{10,600}?)(?:\.\s|Be\s+it\s+enacted|$)", flat) or re.search(
                r"\b((?:PROPOSED\s+)?AMENDMENT\s+TO\s+THE\s+CONSTITUTION\b.{0,400}?)(?:\.\s|Be\s+it|$)", flat, re.I
            )
            if m:
                return m[1].strip(" ,;")
        return None

    def text_release(
        self, acts: tuple[tuple[tuple[str, str, str] | None, str | None], ...] = (), others: tuple[str, ...] = ()
    ) -> tuple[str | None, str]:
        """(the text part's text to release, why), or (None, why not): only text verified as the measure's own law.
        It must begin as a measure's text (``_LAW_HEAD`` in its first 300 characters) and be the measure's, by its
        number printed just before it (``Part.after_number``), by the official title over it matching the title its
        ballot format prints (``same_title``) and no other measure's (``others``, their ballot formats' titles), or by
        that title naming the measure's act in the index or matching its title (``acts``: (document, title) of the
        measure as the session laws print it and of its referring resolution or bill). Commentary run into it where the scan lost a heading is cut at the
        heading's place (``_COMMENTARY_HEAD``); if any is left (``_COMMENTARY``) the whole text is held back."""
        p = self.parts.get("text")
        if p is None or not p.text:
            return None, "no text"
        lines = list(p.lines)
        cut = next((k for k, x in enumerate(lines) if k and _COMMENTARY_HEAD.match(x.strip())), None)
        if cut is not None:
            lines = lines[:cut]
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        if not _LAW_HEAD.search(" ".join(text[:400].split())[:300]):
            return None, "does not begin as a measure's text"
        if _COMMENTARY.search(text):
            return None, "commentary in the text"
        part = self.parts.get("official_title")
        title = one_para(part.text) if part is not None else None
        named = doc_key(title or " ".join(text[:400].split())[:300])
        known = {doc for doc, _t in acts if doc}
        if named and known and named not in known:
            return None, "names a document other than its act's"
        if p.after_number and not self.numbered_after:
            basis = "its number printed over it"
        elif title and any((doc and doc_key(title) == doc) or same_title(title, t) for doc, t in acts):
            basis = "its official title, as its act in the index names it"
        elif (
            title
            and same_title(title, self.ballot_title("official_title", head=True))
            and not any(same_title(title, o) for o in others)
        ):
            basis = "its official title, as its ballot format prints it"
        else:
            return None, "not verified as the measure's"
        return text, basis + (" (cut where the commentary begins)" if cut is not None else "")

    def descriptive_title(self) -> str | None:
        """The descriptive title: its own part, else as the ballot format prints it (from the 1980s the pamphlet
        prints it only there)."""
        p = self.parts.get("descriptive_title")
        return one_para(p.text) if p else self.ballot_title("descriptive_title")

    def official_title(self) -> str | None:
        p = self.parts.get("official_title")
        return (one_para(p.text) if p else None) or self.ballot_title("official_title")

    def ballot_title(self, name: str, head: bool = False) -> str | None:
        """A title as the ballot format prints it: its heading to the next heading or to the "A 'yes' vote" line.
        With ``head``, a ballot format printing no OFFICIAL TITLE heading (2010's: "[HCR 2014]" and the resolution's
        title under the measure's description) gives its lines from the start instead."""
        p = self.parts.get("ballot_format")
        if p is None:
            return None
        rx = dict(_MARKERS)[name]
        at = next((i for i, x in enumerate(p.lines) if rx.match(_LEAD.sub("", x).strip())), None)
        if at is None and head and name == "official_title":
            at = -1
        if at is None:
            return None
        body = "\n".join(p.lines[at + 1 :])
        stop = _TITLE_END.search(body)
        flat = " ".join(unbreak(body[: stop.start() if stop else 1500]).split())
        return flat[:1200] or None


def unbreak(text: str) -> str:
    """Words the print broke over a line end joined again ("CON-\nSTITUTION")."""
    return re.sub(r"(\w)-[ \t]*\n[ \t]*(?=\w)", r"\1", text)


# OCR slips in title parts, seen on the scans: a printed fraction read as digits and an inch mark (1998 Prop 105).
_TITLE_SLIPS = ((re.compile(r'\b34["\u201d] VOTE\b'), "3/4 VOTE"),)


def one_para(text: str, cap: int = 1200) -> str | None:
    """A title part's text as one line: its paragraphs until some words are read, at most ``cap`` characters."""
    for slip, fix in _TITLE_SLIPS:
        text = slip.sub(fix, text)
    out = ""
    for para in re.split(r"\n\s*\n", unbreak(text)):
        if para.strip():
            out = f"{out} {' '.join(para.split())}".strip()
            if len(out) >= 60:
                break
    return out[:cap] or None


def _marker(line: str) -> tuple[str, bool] | None:
    """(part, singular) of a heading line, None for any other line. A heading is short and starts the line."""
    s = _LEAD.sub("", line).strip()
    if not s or len(s) > 90:
        return None
    for part, rx in _MARKERS:
        if rx.match(s):
            return part, bool(_SINGULAR_ARG.match(s))
    return None


def _prop_line(line: str) -> int | None:
    s = _LEAD.sub("", line).strip()
    m = _PROP_LINE.match(s) or _PROP_TAB.match(s)
    if m and not s.endswith((".", ",", ";", ":")):
        return int(m[1])
    return None


def _merge(into: Measure, other: Measure) -> None:
    """A measure's parts read before its number was known, added to the measure of that number."""
    for name, part in other.parts.items():
        have = into.parts.get(name)
        if have is None:
            into.parts[name] = part
            continue
        have.lines += part.lines
        have.line_pages += part.line_pages
        have.pages += [p for p in part.pages if p not in have.pages]
        have.heads += part.heads
        have.singular_heads += part.singular_heads
        have.sponsors += part.sponsors
        have.none_filed |= part.none_filed
    into.pages |= other.pages


def measures(pages: list[str]) -> dict[int, Measure]:
    """The measures a pamphlet presents, by number, each with its parts' lines and pages (PDF pages, 1 on).

    A measure starts at its number ("PROPOSITION 106" heading a page or its first lines; before 1980 "(On Official
    Ballot No. 200)"), and the parts under it at their headings. A number heading a page that is already the current
    one changes nothing (a running head); a new one starts its text, until a heading says otherwise. A page whose top
    lines print two numbers (1988's "Proposition 100 / Proposition 101" over the end of one measure and the start of
    the next) changes measure only at the number heading inside the page. Under BALLOT FORMAT, the official and
    descriptive titles printed again on the ballot stay in the ballot format; but an OFFICIAL TITLE heading a later
    page with the TEXT OF heading under it, or a TEXT OF heading there, starts the next measure, numbered from the
    next number printed (2010's guide heads each measure's text with no number). A page of contents (three numbers
    or more heading its lines, "TABLE OF CONTENTS", or three entries with dot leaders and a page) is skipped."""
    out: dict[int, Measure] = {}
    cur: Measure | None = None
    part: str | None = None
    since = 0  # lines of text since the last heading
    pending: Measure | None = None  # a measure begun under a heading with no number, numbered by the next one printed
    left: Measure | None = None  # ... and the measure whose ballot format it followed
    last_number: tuple[int, int] | None = None  # (number, page) of the last number printed
    for pno, text in enumerate(pages, 1):
        lines = _BALLOT_SPLIT.sub(lambda m: f"\n(On Official Ballot No. {m[1]})\n", text).split("\n")
        nonblank = [i for i, x in enumerate(lines) if x.strip()]
        top = set(nonblank[:6])
        edge = top | set(nonblank[-3:])
        heads = {n for x in lines if (n := _prop_line(x)) is not None}
        if (
            len(heads) >= 3
            or _CONTENTS.search(" ".join(lines[i] for i in nonblank[:8]))
            or any(_CONTENIDO.match(lines[i]) for i in nonblank[:8])
            or sum(bool(_LEADER_ENTRY.search(x.strip())) for x in lines) >= 3
        ):
            continue
        # the current measure's number and the next one's heading the page ("Proposition 100 / Proposition 101")
        top_numbers = {n for i in top if (n := _prop_line(lines[i])) is not None}
        two_top = len(top_numbers) >= 2 and cur is not None and cur.number in top_numbers
        for i, line in enumerate(lines):
            raw = line.strip()
            if not raw:
                if cur is not None and part:
                    cur.part(part).add("", pno)
                continue
            n = _prop_line(raw)
            if n is not None and not (i in edge or raw.isupper() or _PROP_TAB.match(_LEAD.sub("", raw))):
                n = None  # "Proposition 200" alone on a line of an argument's prose
            if n is not None and two_top and i in top:
                n = None  # "Proposition 100 / Proposition 101" heading a page: the measure changes at its own heading
            if n is not None and n not in out and part and "arguments" in part and i not in top:
                n = None  # "PROPOSITION 207" ending an argument on another measure: a new one heads its page
            ballot = _BALLOT_NO.search(raw) if len(raw) <= 80 else None
            mk = _marker(raw)
            if mk and (m := _PROP_IN.search(raw)):
                n = int(m[1])
            if ballot:
                n = int(ballot[1])
            if (
                n is None
                and mk
                and i in top
                and (cur is None or (part == "ballot_format" and cur.part(part).pages[:1] < [pno]))
                and (mk[0] == "text" or (mk[0] == "official_title" and any(
                    (x := _marker(y)) and x[0] == "text" for y in lines[i + 1 : i + 30])))
            ):  # fmt: skip
                left = cur if pending is None else left
                pending = cur = Measure(0, printed="proposition", numbered_after=True)
                part = None
            if n is not None:
                last_number = (n, pno)
            if n is not None and pending is not None:
                target = left if left is not None and n == left.number else out.get(n)
                if target is None:
                    pending.number = n
                    target = out[n] = pending
                elif target is not pending:
                    _merge(target, pending)
                cur, pending, left = target, None, None
            elif n is not None and (cur is None or n != cur.number):
                first = n not in out
                cur = out.setdefault(n, Measure(n, printed="official ballot" if ballot else "proposition"))
                if mk:
                    pass
                elif part == "ballot_format" and since <= 2:
                    pass  # "BALLOT FORMAT" then "PROPOSITION 105": the new measure's ballot format
                else:
                    part = "text" if ballot or first else None
            if mk and cur is not None:
                name, singular = mk
                if part == "ballot_format" and name in ("official_title", "descriptive_title"):
                    cur.part(part).add(raw, pno)  # the titles as the ballot prints them
                    continue
                again = name == part and since == 0  # the heading twice running (a page's head, then its own)
                part, since = name, 0
                p = cur.part(part)
                p.heads += 1
                p.singular_heads += singular and not again
                p.pages.append(pno)
                cur.pages.add(pno)
                continue
            if n is not None or cur is None or part is None:
                continue
            if (i in edge and _RUNNING.match(_LEAD.sub("", raw))) or _BOILERPLATE.match(raw):
                continue
            if part in ("official_title", "descriptive_title") and _ENACTING.match(raw):
                part, since = "text", 0  # the text, with no heading of its own
            p = cur.part(part)
            if not any(x.strip() for x in p.lines) and raw.strip().isdigit():
                continue  # a page number ahead of a part's first words, where the text layer put it mid-page
            if part == "text" and not any(x.strip() for x in p.lines):
                p.after_number = bool(
                    last_number and cur is not pending and last_number[0] == cur.number and pno - last_number[1] <= 1
                )
            p.add(raw, pno)
            since += 1
            if not p.pages or p.pages[-1] != pno:
                p.pages.append(pno)
            cur.pages.add(pno)
            if _SPONSOR.search(raw):
                p.sponsors += 1
            if _NO_ARGUMENTS.search(raw):
                p.none_filed = True
    return {n: m for n, m in out.items() if m.pages}


# --- the A.R.S. sections a measure's text prints -------------------------------------------------------------------

# a measure's own sections: "Sec. 1.", "Section 1.", "SEC. 3." starting a line
_UNIT = re.compile(r"^(?:Sec(?:tion)?\.?|SEC(?:TION)?\.?)\s*(\d{1,3})\s*[.:]+(?=\s|$)")
# an A.R.S. section's heading as the measure prints it: "16-940. Findings and declarations", "38-1173. STATE ..."
_HEADING = re.compile(r"^(\d{1,2}-\d{3,5}(?:\.\d{1,2})?)\s*\.\s+(\S.{1,160})$")
# ... with its words on the next line, or lost to the OCR: "16-943.", "16-954. C", "13-4295.01.\t"
_HEADING_BARE = re.compile(r"^(\d{1,2}-\d{3,5}(?:\.\d{1,2})?)\s*\.\s*(?:[:\W]{0,2}\s*\w?)$")
_ADDING = re.compile(r"\badd(?:s|ed|ing)?\s+(?:the\s+following\s+|a\s+new\s+)?(?:articles?|chapters?)\b", re.I)
_SUBSECTION = re.compile(r"^(?:[A-Z]|\d{1,2}|\([a-z0-9]{1,3}\))\.\s")


@dataclass
class SectionChange:
    section: str
    action: str  # add | amend | repeal | renumber | printed (a heading under no sentence this reads)
    act_section: str | None  # the measure's own section ("Sec. 2") that does it
    heading: str | None
    page: int | None
    basis: str | None  # the sentence it was read from
    text: str = ""  # the section's text as printed, heading to the next section or unit


def section_changes(text_part: Part) -> list[SectionChange]:
    """The A.R.S. sections a measure's text adds, amends or repeals, read with the act parser
    (``azlex_tools.session_laws.acts``) from each of its own sections ("Sec. 1. Title 16, chapter 6, Arizona Revised
    Statutes, is amended by adding article 2, to read:"), and the section headings it prints under them. A heading
    under a unit adding an article or chapter is a section added; one no sentence names is kept as ``printed``."""
    from azlex_tools.session_laws import acts

    units: list[tuple[str, list[tuple[str, int]]]] = []
    for line, page in zip(text_part.lines, text_part.line_pages, strict=True):
        if m := _UNIT.match(line.strip()):
            units.append((m[1], []))
        if units:
            units[-1][1].append((line, page))
    out: list[SectionChange] = []
    seen: set[tuple[str, str]] = set()
    for number, lines in units:
        body = "\n".join(x for x, _ in lines)
        unit = acts.classify_unit(acts.Unit(number=number, text=body, pages=sorted({p for _, p in lines})))
        try:
            changes = acts.parse_unit_changes(unit)
        except (ValueError, IndexError):  # a sentence OCR broke past reading
            changes = []
        heads: list[tuple[int, str, str | None, int]] = []  # (line index, section, heading, page)
        for i, (line, page) in enumerate(lines):
            if m := _HEADING.match(line.strip()):
                heads.append((i, m[1], " ".join(m[2].split()).rstrip("."), page))
            elif m := _HEADING_BARE.match(line.strip()):
                after = next((x.strip() for x, _ in lines[i + 1 : i + 4] if x.strip()), "")
                words = after if after and len(after) <= 160 and not _SUBSECTION.match(after) else ""
                heads.append((i, m[1], " ".join(words.split()).rstrip(".") or None, page))
        texts: dict[str, str] = {}
        for k, (i, sec, _h, _p) in enumerate(heads):
            end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
            texts.setdefault(sec, "\n".join(x for x, _ in lines[i:end]).strip())
        by_sec = {sec: (h, p) for _i, sec, h, p in heads}
        adds_scope = [c for c in changes if c.action in ("add_article", "add_chapter") and c.scope_title]
        for c in changes:
            if not c.section or c.target_kind != "ars" or c.action not in ("add", "amend", "repeal", "renumber"):
                continue
            if (c.section, c.action) in seen:
                continue
            seen.add((c.section, c.action))
            h, p = by_sec.get(c.section, (None, unit.pages[0] if unit.pages else None))
            out.append(SectionChange(c.section, c.action, f"Sec. {number}", h, p, c.basis, texts.get(c.section, "")))
        named = {c.section for c in changes if c.section}
        for _i, sec, h, p in heads:
            if sec in named or any((sec, a) in seen for a in ("add", "amend", "repeal", "renumber", "printed")):
                continue
            # "is amended by adding article 2", or as 1998's Prop 200 words it, "In title 16, chapter 6, add the
            # following article:"
            inside = any(sec.split("-")[0] == c.scope_title for c in adds_scope) or bool(_ADDING.search(body[:400]))
            action = "add" if inside else "printed"
            seen.add((sec, action))
            out.append(SectionChange(sec, action, f"Sec. {number}", h, p, None, texts.get(sec, "")))
    return out


# --- the whole collection ------------------------------------------------------------------------------------------

_ROLE_RANK = {"pamphlet": 0, "sample ballot": 1, "large print": 2, "index": 3}


def summary(analysis: str | None) -> str | None:
    """Legislative Council's analysis, its first paragraph (at most 1,500 characters)."""
    if not analysis:
        return None
    for para in re.split(r"\n\s*\n", analysis):
        flat = " ".join(para.split())
        if len(flat) >= 40:
            return flat[:1500]
    return None


def load(
    rows: list[dict],
    files: Path | None,
    ocr_root: Path | None,
    *,
    cache: Path | None = None,
    vlm_root: Path | None = None,
    log=print,
) -> list[tuple[Pamphlet, dict[int, Measure]]]:
    """Every manifest row's pamphlet and the measures it presents, its pages read (``page_texts``); a pamphlet
    whose PDF and OCR are both missing is kept with no pages."""
    out = []
    for r in rows:
        p = pamphlet_facts(r)
        pdf = files / f"{p.node_id}.pdf" if files else Path("/nonexistent")
        folder = ocr_root / p.node_id if ocr_root and (ocr_root / p.node_id).is_dir() else None
        pages = page_texts(p.node_id, pdf, folder, cache=cache, vlm_root=vlm_root) if pdf.is_file() or folder else []
        if not pages:
            log(f"pamphlets: {p.node_id} has no PDF or OCR, its facts only")
        p.pages = len(pages)
        for _t, how in pages:
            p.page_from[how] = p.page_from.get(how, 0) + 1
        used = {k: v for k, v in p.page_from.items() if k != "none"}
        if used:
            top = max(used, key=lambda k: used[k])
            p.text_from = top if used[top] >= 0.9 * sum(used.values()) else "mixed"
        ms = measures([t for t, _ in pages]) if p.role != "index" else {}
        p.off_ballot = off_ballot([t for t, _ in pages]) if p.role != "index" else {}
        out.append((p, ms))
    return out


def primaries(loaded: list[tuple[Pamphlet, dict[int, Measure]]]) -> set[tuple[str, int]]:
    """(node_id, number) of each measure's main printing, one per election, language and number: a pamphlet before
    its large-print or sample-ballot printing, then the one that found more of the measure's parts."""
    best: dict[tuple, tuple] = {}
    for p, ms in loaded:
        for n, m in ms.items():
            key = (p.year, p.kind, p.language, n)
            rank = (_ROLE_RANK.get(p.role, 9), -len([k for k in m.parts if m.parts[k].lines]), p.node_id)
            if key not in best or rank < best[key][0]:
                best[key] = (rank, (p.node_id, n))
    return {v[1] for v in best.values()}
