"""Re-OCR scanned PDF pages with a local Tesseract, caching the result.

Each page is rendered with PyMuPDF at a fixed DPI and handed to the
``tesseract`` binary. Output is cached as plain text plus a small JSON
sidecar (mean word confidence and engine settings) under

    <cache>/<node_id>/pNNNN.txt
    <cache>/<node_id>/pNNNN.json

so re-rendering Markdown never re-runs the OCR. Pages are processed in a
process pool because Tesseract is single-threaded.

A different model (``tessdata_dir``, e.g. the ``tessdata_best`` English
model) can replace cached pages: the previous reading is kept once as
``pNNNN.prev.{txt,json}`` and the word-level TSV of the new reading is kept
gzipped as ``pNNNN.tsv.gz`` for later layout work.

With ``strikeouts`` the words a page prints struck through (deleted statute
language, 1978 on) are found on the page image and left out of the cached
text; what was removed is kept as ``pNNNN.struck.txt``, the page with it marked in
place (``~~deleted~~``) as ``pNNNN.marked.txt``, and the sidecar
records ``strikeouts``, ``struck_words``, ``recovered_words`` (struck
words Tesseract had dropped, read again and shown in the marked page only) and
``reread_words`` and ``vocab_reread_words`` (struck words it had read as dash-joined
runs, or less like statute words than a second reading, read again and replaced in the
marked page).
The hOCR is kept as ``pNNNN.hocr.gz``; a page cached by an older strikeout
version with its hOCR kept (same model) is not read again: the page is only
rendered and the current pass run on that hOCR, which gives the text a fresh
reading with the same hOCR would; a page of strikeout version 7 or later whose
marked page holds no struck run, which is all versions 8 and 9 read again, only has
its sidecar brought up to date. In a volume whose bill form prints
additions underlined (1978-82, 1990-95) the underline pass runs too, fresh or
from the kept hOCR, marking ``++added++`` in the marked page and recording
``underline`` and ``added_words``; there a page without the current
underline pass is stale as well. See ``azlex_tools.ocr.strikeout`` and
``azlex_tools.ocr.underline``.

Some pages are printed or scanned sideways (tax tables, a landscape scan of an act page).
A page read with a mean confidence under ``ROTATE_BELOW`` or fewer than ``ROTATE_FEW``
words (a sideways table can give three confident words) is read again turned a quarter each way,
and straightened by a few degrees each way (``SKEW_ANGLES``: some pages are scanned tilted further than
Tesseract straightens), with the fast model, and read in full turned when one way gives clearly more
confident words (``pick_rotation``). The sidecar records ``rotate`` (degrees, PyMuPDF's ``prerotate``;
0 once checked and kept upright) and ``rotation_check`` (``ROTATION_CHECK``), and every later render of
the page turns it the same way. A cached page not checked by the current trial is checked when an
OCR run next meets it (``check_rotation``; a re-split from the cache leaves it alone unless asked, so a
new trial never turns a re-split into hours of reading). A turned or straightened page is marked as
any other: the 1990 3rd special session's sideways tax tables are struck through, row by row.

Ctrl-C is handled by the parent only: workers ignore SIGINT (and the
tesseract children they spawn inherit that), so pages already being
recognised are finished and cached while the queued ones are dropped.
Each cached page is written atomically: the old JSON sidecar removed
first and the new one written last, so an interrupt can never leave a
half-written page that looks cached (``write_cache``).
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from multiprocessing import Event, Pool
from pathlib import Path
from typing import Any, cast

ROTATE_BELOW = 75.0  # pages read with a lower mean confidence (or none) are tried turned
ROTATE_FEW = 20  # pages read with fewer words are tried turned, whatever their confidence
SKEW_ANGLES = (-6, -3, 3, 6)  # degrees a tilted scan is tried straightened by (2021 vol. 2 p651: 0 words, 614 at 3)
ROTATION_CHECK = 2  # the trial: 1 tried quarter turns only, 2 also small angles
ROTATE_MIN_GOOD = 50  # confident words a turned reading needs, and more than twice the upright reading's
GOOD_CONF = 70.0  # a word's confidence to count as confident

_DOC: Any = None  # per-worker open PDF
_STOP = None  # per-worker shared Event: set by the parent on Ctrl-C


class TesseractMissing(RuntimeError):
    pass


def tesseract_version() -> str:
    exe = shutil.which("tesseract")
    if not exe:
        raise TesseractMissing("tesseract binary not found on PATH")
    out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout
    m = re.search(r"tesseract\s+v?([\d.]+)", out)
    return m.group(1) if m else "unknown"


def mean_confidence(tsv_text: str) -> float | None:
    """Mean confidence of recognised words (level 5 rows with conf >= 0)."""
    confs = []
    for row in csv.DictReader(io.StringIO(tsv_text), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            if int(row["level"]) == 5 and float(row["conf"]) >= 0 and row["text"].strip():
                confs.append(float(row["conf"]))
        except (KeyError, ValueError):
            continue
    return round(sum(confs) / len(confs), 1) if confs else None


def model_label(tessdata_dir: Path | str | None) -> str:
    """'fast' for the system model (Homebrew and Ubuntu ship tessdata_fast). For another directory: the
    content of its MODEL file if present, else 'best' when its eng.traineddata is the large LSTM model
    (tessdata_best is ~15 MB, tessdata_fast ~4 MB), else the directory's name."""
    if not tessdata_dir:
        return "fast"
    d = Path(tessdata_dir)
    marker = d / "MODEL"
    if marker.exists():
        return marker.read_text(encoding="utf-8").strip() or d.name.lower()
    eng = d / "eng.traineddata"
    if eng.exists() and eng.stat().st_size > 10_000_000:
        return "best"
    return d.name.lower()


class PageUnread(RuntimeError):
    """A page read but not usable (its hOCR unread by the strikeout pass): left as cached, for a later run."""


TESSERACT_TIMEOUT = 900  # seconds a page may take: a hung Tesseract fails its page, not the volume


def run_tesseract(
    png: bytes, lang: str, psm: int, tessdata_dir: Path | str | None = None, hocr: bool = False
) -> tuple[str, float | None, str] | tuple[str, float | None, str, str]:
    """Returns (text, mean word confidence, word-level TSV), plus the hOCR when asked for."""
    with tempfile.TemporaryDirectory() as td:
        img = Path(td, "page.png")
        img.write_bytes(png)
        base = Path(td, "out")
        cmd = ["tesseract", str(img), str(base), "-l", lang, "--psm", str(psm)]
        if tessdata_dir:
            cmd += ["--tessdata-dir", str(tessdata_dir)]
        subprocess.run(
            cmd + ["txt", "tsv"] + (["hocr"] if hocr else []), check=True, capture_output=True, timeout=TESSERACT_TIMEOUT
        )
        text = base.with_suffix(".txt").read_text(encoding="utf-8", errors="replace")
        tsv = base.with_suffix(".tsv").read_text(encoding="utf-8", errors="replace")
        if hocr:
            return text, mean_confidence(tsv), tsv, base.with_suffix(".hocr").read_text(encoding="utf-8", errors="replace")
    return text, mean_confidence(tsv), tsv


def good_words(tsv_text: str) -> int:
    """Words read with a confidence of at least ``GOOD_CONF`` on lines wider than tall. Turned a quarter, an
    upright table's columns can still be read, as vertical lines; those words do not count for the turn."""
    lines: dict[tuple, bool] = {}
    n = 0
    for row in csv.DictReader(io.StringIO(tsv_text), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            key = (row["page_num"], row["block_num"], row["par_num"], row["line_num"])
            if int(row["level"]) == 4:
                lines[key] = int(row["width"]) >= int(row["height"])
            elif int(row["level"]) == 5 and lines.get(key, True):
                n += float(row["conf"]) >= GOOD_CONF and bool(row["text"].strip())
        except (KeyError, ValueError):
            continue
    return n


def pick_rotation(upright: int, turned: dict[int, int]) -> int:
    """The turn (degrees) to read a page at, from the confident words of each reading: the best
    turned reading when it has at least ``ROTATE_MIN_GOOD`` and more than twice the upright one's,
    else 0. A table of figures upright scores low but no better turned, so it stays upright."""
    rot, good = max(turned.items(), key=lambda kv: kv[1], default=(0, 0))
    return rot if good >= ROTATE_MIN_GOOD and good > 2 * upright else 0


def wants_rotation_trial(text: str, meta: dict) -> bool:
    """Whether a page read upright as ``text`` (``meta`` its sidecar) might read better turned. Its words
    count those the strikeout pass left out of the text: a page struck through all but a line is upright."""
    conf = meta.get("confidence")
    words = len(text.split()) + (meta.get("struck_words") or 0) + (meta.get("recovered_words") or 0)
    return conf is None or conf < ROTATE_BELOW or words < ROTATE_FEW


def rotation_checked(text: str, meta: dict) -> bool:
    """Whether a cached page needs no rotation trial: it records the current one, or it read well."""
    check = meta.get("rotation_check", 1 if "rotate" in meta else 0)
    return check >= ROTATION_CHECK or not wants_rotation_trial(text, meta)


def render(page, dpi: int, rotate: int = 0):
    """The page as an 8-bit grey pixmap at ``dpi``, turned ``rotate`` degrees."""
    import pymupdf

    if not rotate:
        return page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(rotate), colorspace=pymupdf.csGRAY)


def _try_rotation(page, dpi: int, lang: str, psm: int, upright: int | None = None) -> int:
    """The turn a page reads best at (``pick_rotation``), trying both quarter turns and ``SKEW_ANGLES``
    with the fast model; ``upright`` is the upright reading's confident words, read here when not given."""
    if upright is None:
        upright = good_words(run_tesseract(render(page, dpi).tobytes("png"), lang, psm)[2])
    turned = {
        rot: good_words(run_tesseract(render(page, dpi, rot).tobytes("png"), lang, psm)[2]) for rot in (90, 270, *SKEW_ANGLES)
    }
    return pick_rotation(upright, turned)


def _paths(cache_dir: Path | str, page_no: int) -> tuple[Path, Path]:
    txt_path = Path(cache_dir, f"p{page_no:04d}.txt")
    return txt_path, txt_path.with_suffix(".json")


def read_cached(cache_dir: Path | str, page_no: int) -> tuple[str, dict] | None:
    """The cached (text, meta) for a page, or None if either file is missing or unreadable."""
    txt_path, meta_path = _paths(cache_dir, page_no)
    if not (txt_path.exists() and meta_path.exists()):
        return None
    try:
        return txt_path.read_text(encoding="utf-8"), json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_marked(cache_dir: Path | str, page_no: int) -> str | None:
    """The page with its struck words marked in place (``pNNNN.marked.txt``), or None."""
    path = Path(cache_dir, f"p{page_no:04d}.marked.txt")
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def cached(cache_dir: Path, page_no: int) -> bool:
    return read_cached(cache_dir, page_no) is not None


def _write_atomic(path: Path, data: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


def write_cache(
    cache_dir: Path | str,
    page_no: int,
    text: str,
    meta: dict,
    tsv: str | None = None,
    struck: str = "",
    marked: str = "",
    hocr: str | None = None,
) -> None:
    """Cache one page. The old sidecar is removed first and the new one written last, each file through a
    temporary file and a rename: a run stopped part way leaves a page with no sidecar, read again, never a new
    sidecar over the old text.
    A page already cached by another model is kept once as ``pNNNN.prev.*``. ``struck``
    is the text left out as struck through, kept as ``pNNNN.struck.txt`` when non-empty, and
    ``marked`` the page with it in place as ``~~deleted~~`` (and, in the underline years, the
    added words as ``++added++``), kept as ``pNNNN.marked.txt``.
    ``hocr`` (strikeout pages) is kept as ``pNNNN.hocr.gz`` so a later detector version
    can run without reading the page again."""
    txt_path, meta_path = _paths(cache_dir, page_no)
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    old = read_cached(cache_dir, page_no)
    if old is not None and old[1].get("model", "fast") != meta.get("model", "fast"):
        os.replace(txt_path, txt_path.with_name(f"p{page_no:04d}.prev.txt"))
        os.replace(meta_path, meta_path.with_name(f"p{page_no:04d}.prev.json"))
    if meta_path.exists():
        meta_path.unlink()
    _write_atomic(txt_path, text)
    for kind, data in (("struck", struck), ("marked", marked)):
        path = txt_path.with_name(f"p{page_no:04d}.{kind}.txt")
        if data:
            _write_atomic(path, data)
        elif path.exists():
            path.unlink()
    for ext, data in (("tsv", tsv), ("hocr", hocr)):
        if data is None:
            continue
        gz = txt_path.with_name(f"p{page_no:04d}.{ext}.gz")
        tmp = gz.with_name(gz.name + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, gz)
    _write_atomic(meta_path, json.dumps(meta))


def up_to_date(meta: dict, model: str, strikeouts: bool, year: int | None = None) -> bool:
    """Whether a cached page was read with ``model`` and, when wanted, had the strikeout pass
    (and, in a volume of ``year`` that prints additions underlined, the underline pass)."""
    from azlex_tools.ocr.strikeout import VERSION

    return meta.get("model", "fast") == model and (
        not strikeouts or (meta.get("strikeouts") == VERSION and _underline_current(meta, year))
    )


def _underline_current(meta: dict, year: int | None) -> bool:
    """False for a page of an underline year (``underline.wants_underline``) without the current underline pass."""
    from azlex_tools.ocr import underline

    return year is None or not underline.wants_underline(year) or meta.get("underline") == underline.VERSION


def low_confidence_pages(cache_dir: Path | str, n_pages: int, below: float, model: str) -> list[int]:
    """Cached pages whose mean confidence is missing or under ``below`` and that were not
    already read with ``model``: the candidates for a second pass with a better model."""
    out = []
    for page_no in range(1, n_pages + 1):
        hit = read_cached(cache_dir, page_no)
        if hit is None:
            continue
        meta = hit[1]
        if meta.get("model", "fast") == model:
            continue
        conf = meta.get("confidence")
        if conf is None and not hit[0].strip():
            continue  # a blank page: no words to be more confident about
        if conf is None or conf < below:
            out.append(page_no)
    return out


def pages_without_strikeouts(cache_dir: Path | str, n_pages: int, year: int | None = None) -> dict[str, list[int]]:
    """Cached pages that predate the strikeout pass (or its current version), or in an underline
    year the underline pass, by the model that read them."""
    from azlex_tools.ocr.strikeout import VERSION

    out: dict[str, list[int]] = {}
    for page_no in range(1, n_pages + 1):
        hit = read_cached(cache_dir, page_no)
        if hit is not None and (hit[1].get("strikeouts") != VERSION or not _underline_current(hit[1], year)):
            out.setdefault(hit[1].get("model", "fast"), []).append(page_no)
    return out


def _init_worker(pdf: str, stop) -> None:
    global _DOC, _STOP
    import pymupdf

    # Leave Ctrl-C to the parent. Ignored signals survive exec, so the
    # tesseract children finish their page too instead of dying mid-write.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    _STOP = stop
    _DOC = pymupdf.open(pdf)


def continuous_tone(page) -> bool:
    """Whether the page's scan is a grey (8-bit) image rather than a 1-bit one: the image with the most
    pixels has 8 bits per component (2017 vol. 2 and 2019 on; 2020's 1-bit mask over a colour
    background counts as 1-bit, and so do pages of vector glyphs)."""
    images = page.get_images(full=True)
    return bool(images) and max(images, key=lambda im: im[2] * im[3])[4] >= 8


def _hocr_size(hocr: str) -> tuple[int, int] | None:
    m = re.search(r"class='ocr_page'[^>]*bbox 0 0 (\d+) (\d+)", hocr)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _strikeouts_again(
    cache_dir: Path | str, page_no: int, meta: dict, tessdata_dir, year: int | None = None, text: str = ""
) -> tuple[str, dict] | None:
    """Run the current strikeout pass on a cached page from its kept hOCR (``pNNNN.hocr.gz``), so only
    the page image is rendered again (at the cached dpi, the hOCR's coordinates) and only the strips of a
    second pass are read, with the page's model. The text comes out as a fresh reading gives it from the
    same hOCR: the strikeout pass always builds the page text from the hOCR. In a volume of ``year``
    that prints additions underlined the underline pass runs too, as on a fresh reading. None when
    there is no hOCR, it does not fit the page, or it reads short of the cached ``text`` (``HocrUnread``): then the
    page is read again in full."""
    from azlex_tools.ocr import underline
    from azlex_tools.ocr.strikeout import VERSION, HocrUnread, mark_page

    gz = Path(cache_dir, f"p{page_no:04d}.hocr.gz")
    if not gz.exists():
        return None
    try:
        with gzip.open(gz, "rt", encoding="utf-8") as f:
            hocr = f.read()
    except (OSError, EOFError):
        return None
    page = _DOC[page_no - 1]
    pix = render(page, meta.get("dpi", 300), meta.get("rotate", 0))
    if _hocr_size(hocr) != (pix.width, pix.height):
        return None
    lang = meta.get("lang", "eng")
    gated = year is not None and underline.wants_underline(year)
    try:
        m = mark_page(
            pix.samples,
            pix.width,
            pix.height,
            hocr,
            text,
            underline=gated,
            tessdata_dir=tessdata_dir,
            lang=lang,
            gray8=continuous_tone(page),
        )
    except HocrUnread:
        return None
    meta = {k: v for k, v in meta.items() if k not in ("underline", "added_words")}
    meta.update(
        strikeouts=VERSION, struck_words=m.struck, recovered_words=m.recovered, reread_words=m.reread, vocab_reread_words=m.vocab
    )
    if gated:
        meta.update(underline=underline.VERSION, added_words=m.added)
    write_cache(cache_dir, page_no, m.text, meta, None, m.struck_text, m.marked)
    return m.text, meta


def _nothing_to_reread(cache_dir: Path | str, page_no: int, text: str, meta: dict, year: int | None) -> tuple[str, dict] | None:
    """A page cached by strikeout version REREAD_FREE (7) or later, its underline pass current, whose marked
    page holds no struck run: the current version gives it as it is, so only its sidecar is brought up to
    date (no rendering, no reading). None for any other page."""
    from azlex_tools.ocr.strikeout import REREAD_FREE, VERSION, needs_reread

    if not REREAD_FREE <= (meta.get("strikeouts") or 0) < VERSION or not _underline_current(meta, year):
        return None
    if needs_reread(read_marked(cache_dir, page_no) or ""):
        return None
    meta = {**meta, "strikeouts": VERSION, "reread_words": 0, "vocab_reread_words": 0}
    _write_atomic(_paths(cache_dir, page_no)[1], json.dumps(meta))
    return text, meta


def _ocr_one(job: tuple) -> tuple[int, str | None, dict | None]:
    """OCR one page; text is None for a job dropped after an interrupt, and for a page Tesseract failed or timed
    out on (its meta then ``{"failed": why}``): that page is left uncached, to be read by a later run, and the
    volume's other pages go on."""
    try:
        return _ocr_one_page(job)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        why = f"tesseract timed out after {e.timeout:.0f} s" if isinstance(e, subprocess.TimeoutExpired) else (
            f"tesseract exited {e.returncode}: {(e.stderr or b'').decode(errors='replace').strip()[-200:]}")  # fmt: skip
        return _kept(job, why)
    except PageUnread as e:  # the hOCR in a form the strikeout pass does not read
        return _kept(job, str(e))


def _kept(job: tuple, why: str) -> tuple[int, str | None, dict | None]:
    """A page this run could not read again: its cached reading where there is one (a run with --ocr all left the
    page out of the volume's split, its text gone, though the cache held it), marked ``failed``; else no text."""
    hit = read_cached(job[4], job[0])
    if hit is not None:
        return job[0], hit[0], {**hit[1], "failed": why, "kept": "the cached reading"}
    return job[0], None, {"failed": why}


def _ocr_one_page(job: tuple) -> tuple[int, str | None, dict | None]:
    page_no, dpi, lang, psm, cache_dir, tessdata_dir, replace, strikeouts, year, *rest = job
    check_rotation = rest[0] if rest else True
    model = model_label(tessdata_dir)
    hit = read_cached(cache_dir, page_no)
    known = hit[1].get("rotate") if hit is not None else None  # the turn the page is read at, once checked
    if hit is not None and check_rotation and not rotation_checked(*hit):
        if _STOP is not None and _STOP.is_set():
            return page_no, None, None
        turn = _try_rotation(_DOC[page_no - 1], hit[1].get("dpi", dpi), lang, psm)
        if turn != (known or 0):
            hit = None  # read it again at the new turn
        else:
            meta = {**hit[1], "rotate": turn, "rotation_check": ROTATION_CHECK}
            _write_atomic(_paths(cache_dir, page_no)[1], json.dumps(meta))
            hit = (hit[0], meta)
        known = turn
    if hit is not None and (not replace or up_to_date(hit[1], model, strikeouts, year)):
        return page_no, hit[0], hit[1]
    if _STOP is not None and _STOP.is_set():
        return page_no, None, None

    if strikeouts and hit is not None and hit[1].get("model", "fast") == model:
        again = _nothing_to_reread(cache_dir, page_no, hit[0], hit[1], year) or _strikeouts_again(
            cache_dir, page_no, hit[1], tessdata_dir, year, hit[0]
        )
        if again is not None:
            return page_no, again[0], again[1]
    page = _DOC[page_no - 1]
    rot = known or 0
    text, meta, tsv, struck, marked, hocr = _read(page, dpi, rot, lang, psm, model, tessdata_dir, strikeouts, year)
    if known is None and wants_rotation_trial(text, meta):
        known = rot = _try_rotation(page, dpi, lang, psm, good_words(tsv) if model == "fast" else None)
        if rot:
            text, meta, tsv, struck, marked, hocr = _read(page, dpi, rot, lang, psm, model, tessdata_dir, strikeouts, year)
    if known is not None:  # checked: a later run need not try again
        meta.update(rotate=rot, rotation_check=ROTATION_CHECK)
    write_cache(cache_dir, page_no, text, meta, tsv if model != "fast" else None, struck, marked, hocr)
    return page_no, text, meta


def _read(
    page, dpi: int, rot: int, lang: str, psm: int, model: str, tessdata_dir, strikeouts: bool, year: int | None
) -> tuple[str, dict, str, str, str, str | None]:
    """Read one page turned ``rot`` degrees: (text, meta, tsv, struck, marked, hocr)."""
    pix = render(page, dpi, rot)
    png = pix.tobytes("png")
    meta = {"engine": f"tesseract {tesseract_version()}", "lang": lang, "dpi": dpi, "psm": psm, "model": model}
    if rot:
        meta["rotate"] = rot
    struck = marked = ""
    hocr = None
    if strikeouts:
        from azlex_tools.ocr import underline
        from azlex_tools.ocr.strikeout import VERSION, HocrUnread, mark_page

        text, conf, tsv, hocr = cast(tuple[str, float | None, str, str], run_tesseract(png, lang, psm, tessdata_dir, hocr=True))
        gated = year is not None and underline.wants_underline(year)
        try:
            m = mark_page(
                pix.samples,
                pix.width,
                pix.height,
                hocr,
                text,
                underline=gated,
                tessdata_dir=tessdata_dir,
                lang=lang,
                gray8=continuous_tone(page),
            )
        except HocrUnread as e:
            # nothing cached and nothing removed: the page's earlier reading (its marked and struck files) stays, and a
            # later run reads it again; Tesseract's own text would carry the struck words inline
            raise PageUnread(f"page {page.number + 1}: {e}") from e
        text, struck, marked = m.text, m.struck_text, m.marked
        meta.update(
            strikeouts=VERSION,
            struck_words=m.struck,
            recovered_words=m.recovered,
            reread_words=m.reread,
            vocab_reread_words=m.vocab,
        )
        if gated:
            meta.update(underline=underline.VERSION, added_words=m.added)
    else:
        text, conf, tsv = cast(tuple[str, float | None, str], run_tesseract(png, lang, psm, tessdata_dir))
    meta["confidence"] = conf
    return text, meta, tsv, struck, marked, hocr


def ocr_pdf(
    pdf: Path,
    cache_dir: Path,
    pages: list[int],
    *,
    dpi: int = 300,
    lang: str = "eng",
    psm: int = 3,
    workers: int | None = None,
    tessdata_dir: Path | str | None = None,
    replace: bool = False,
    strikeouts: bool = False,
    year: int | None = None,
    check_rotation: bool = True,
) -> dict[int, tuple[str, dict]]:
    """OCR the given 1-based page numbers; returns {page_no: (text, meta)}.

    ``tessdata_dir`` selects another model; with ``replace`` pages cached by a
    different model (or without the strikeout pass when ``strikeouts`` asks for
    it) are read again (the ``low-confidence`` ingest mode). ``strikeouts``
    leaves struck-through words out of the text (``azlex_tools.ocr.strikeout``); with it, a volume
    of ``year`` whose bill form underlines additions also gets them marked (``azlex_tools.ocr.underline``).
    ``check_rotation`` gives cached pages not checked by the current rotation trial that trial (pages read
    here are always checked); without it they are used as cached.

    On KeyboardInterrupt the pages in flight are allowed to finish (they land
    in the cache), the queued ones are dropped, and the interrupt is re-raised.
    """
    if not pages:
        return {}
    tesseract_version()  # fail early if missing
    jobs = [
        (
            p,
            dpi,
            lang,
            psm,
            str(cache_dir),
            str(tessdata_dir) if tessdata_dir else None,
            replace,
            strikeouts,
            year,
            check_rotation,
        )
        for p in pages
    ]
    workers = workers or max(1, (os.cpu_count() or 2) - 2)
    results: dict[int, tuple[str, dict]] = {}
    stop = Event()
    failed: dict[int, str] = {}
    pool = Pool(min(workers, len(jobs)), initializer=_init_worker, initargs=(str(pdf), stop))
    try:
        for page_no, text, meta in pool.imap_unordered(_ocr_one, jobs, chunksize=4):
            if text is not None:
                assert meta is not None  # a page with text has its meta (_ocr_one_page, _kept)
                results[page_no] = (text, meta)
                if meta and meta.get("kept"):  # not read again: its cached reading stands, said
                    print(f"{pdf.name} p{page_no}: {meta['failed']}; the cached reading kept", file=sys.stderr, flush=True)
            elif meta and meta.get("failed"):
                failed[page_no] = meta["failed"]
                print(f"{pdf.name} p{page_no}: {meta['failed']}; left for a later run", file=sys.stderr, flush=True)
        pool.close()
    except KeyboardInterrupt:
        stop.set()
        print(
            f"\ninterrupted: {len(results)} of {len(jobs)} pages of {pdf.name} done, "
            f"letting workers finish the pages in progress",
            file=sys.stderr,
            flush=True,
        )
        pool.close()
        try:
            pool.join()
        except KeyboardInterrupt:  # second Ctrl-C: stop waiting
            pool.terminate()
        raise
    except BaseException:
        pool.terminate()
        raise
    pool.join()
    if failed:
        print(f"{pdf.name}: {len(failed)} pages failed: {sorted(failed)}", file=sys.stderr, flush=True)
    return results


def describe(meta: dict) -> str:
    model = meta.get("model", "fast")
    extra = ", strikeouts removed" if meta.get("strikeouts") else ""
    return f"{meta['engine']} ({meta['lang']} {model}, {meta['dpi']} dpi, psm {meta['psm']}{extra})"
