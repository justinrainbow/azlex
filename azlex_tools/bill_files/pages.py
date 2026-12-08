"""Where the bill files' page readings are, and a page's text as rows.

The inputs live outside git, each found through an environment variable (else ``azlex_tools.downloads``):

* ``AZLEX_BILL_FILES_MANIFESTS``: the collection's manifests, ``manifest_node73_<year>.tsv`` (default
  ``<AZLEX_DOWNLOADS>/manifests_node73``);
* ``AZLEX_BILL_FILES_OCR``: the 300 dpi Tesseract readings, ``<dir>[/ocr]/<node>/pNNNN.txt`` with the word boxes
  beside them (``pNNNN.tsv.gz``);
* ``AZLEX_BILL_FILES_VLM``: the vision readings the GPU worker makes, ``<dir>/<reader>-<batch>/<node>_pNNNN.txt``
  (default ``data/research/vlm_full/out``), GLM-OCR's and DeepSeek-OCR-2's;
* ``AZLEX_BILL_FILES_READER``: ``azlex_tools.bill_files.reader``'s output for 1969-75 (default
  ``data/research/bill_files``).

Tesseract reads a typed form's columns apart (the labels, then the values: "SPONSOR: / TITLE: / ... / DOUGHERTY
ALSTON"), so a form is read from its word boxes: words whose heights overlap make a row, left to right (``rows``).
"""

from __future__ import annotations

import csv
import gzip
import os
import re
import statistics
from collections.abc import Iterable
from pathlib import Path

from azlex_tools import downloads

MANIFESTS_ENV = "AZLEX_BILL_FILES_MANIFESTS"
OCR_ENV = "AZLEX_BILL_FILES_OCR"
VLM_ENV = "AZLEX_BILL_FILES_VLM"
READER_ENV = "AZLEX_BILL_FILES_READER"
VLM_DEFAULT = Path("data/research/vlm_full/out")
READER_DEFAULT = Path("data/research/bill_files")
# the two vision readers, by the prefix of their batch folders
VLM_READERS = (("glm", "glm-ocr"), ("deepseek", "deepseek-ocr-2"))


def _env(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    return Path(v) if v else None


def manifests_dir() -> Path | None:
    if p := _env(MANIFESTS_ENV):
        return p
    r = downloads.root()
    return r / "manifests_node73" if r else None


def ocr_dir() -> Path | None:
    p = _env(OCR_ENV)
    if p is None:
        return None
    return p / "ocr" if (p / "ocr").is_dir() else p


def vlm_dir() -> Path:
    return _env(VLM_ENV) or VLM_DEFAULT


def reader_dir() -> Path:
    return _env(READER_ENV) or READER_DEFAULT


def manifest(year: int, folder: Path | None = None) -> list[dict]:
    """The year's manifest rows that downloaded ("status" ok)."""
    folder = folder or manifests_dir()
    if folder is None:
        return []
    path = folder / f"manifest_node73_{year}.tsv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r.get("status", "ok") == "ok"]


def page_count(node: str, root: Path) -> int:
    return len(list((root / node).glob("p*.txt")))


def page_text(node: str, page: int, root: Path) -> str | None:
    f = root / node / f"p{page:04d}.txt"
    return f.read_text(encoding="utf-8", errors="replace") if f.exists() else None


def page_rows(node: str, page: int, root: Path) -> list[str]:
    """The page's rows from its word boxes, else its text's lines."""
    f = root / node / f"p{page:04d}.tsv.gz"
    if f.exists():
        with gzip.open(f, "rt", encoding="utf-8", errors="replace") as fh:
            got = rows(fh)
        if got:
            return got
    text = page_text(node, page, root)
    return [x for x in (re.sub(r"\s+", " ", ln).strip() for ln in (text or "").splitlines()) if x]


def rows(tsv: Iterable[str]) -> list[str]:
    """Tesseract's TSV (level 5 rows: the words, with left, top, width, height) as the page's rows: a word joins the
    row whose middle its own height spans, the rows top to bottom, each row's words left to right; a gap wider than
    three times the row's height is kept as two spaces (a column's edge)."""
    words = []
    for k, line in enumerate(tsv):
        cells = line.rstrip("\n").split("\t")
        if k == 0 or len(cells) < 12 or cells[0] != "5" or not cells[11].strip():
            continue
        try:
            left, top, width, height = (int(c) for c in cells[6:10])
        except ValueError:
            continue
        if height <= 0 or height > 200:
            continue
        words.append((top + height / 2, left, width, height, cells[11].strip()))
    if not words:
        return []
    med = statistics.median(w[3] for w in words)
    words.sort()
    lines: list[list[tuple]] = []
    centers: list[float] = []
    for w in words:
        mid = w[0]
        for i in range(len(lines) - 1, max(-1, len(lines) - 4), -1):
            if abs(centers[i] - mid) <= 0.55 * med:
                lines[i].append(w)
                centers[i] = sum(x[0] for x in lines[i]) / len(lines[i])
                break
        else:
            lines.append([w])
            centers.append(mid)
    out = []
    for ln in sorted(zip(centers, lines), key=lambda cl: cl[0]):
        ws = sorted(ln[1], key=lambda w: w[1])
        text = ws[0][4]
        for a, b in zip(ws, ws[1:]):
            gap = b[1] - (a[1] + a[2])
            text += ("  " if gap > 3 * med else " ") + b[4]
        out.append(text)
    return out


def vision_index(root: Path | None = None) -> dict[tuple[str, int], dict[str, list[Path]]]:
    """Every vision reading on disk: (node, page) -> reader -> its files (a reader may have read a page in several
    batches or modes)."""
    root = root or vlm_dir()
    out: dict[tuple[str, int], dict[str, list[Path]]] = {}
    if not root.is_dir():
        return out
    for key, prefix in VLM_READERS:
        for d in sorted(root.glob(f"{prefix}-*")):
            if not d.is_dir():
                continue
            for f in d.glob("*_p[0-9][0-9][0-9][0-9].txt"):
                m = re.fullmatch(r"(\d+)_p(\d{4})\.txt", f.name)
                if m:
                    out.setdefault((m.group(1), int(m.group(2))), {}).setdefault(key, []).append(f)
    return out


def _mode_rank(path: Path) -> tuple[int, str]:
    """A reader's batch folders: the default layout first, nocrop next, whole page last (the last read is used: the
    whole page keeps the typed header and the hand, vision sample s1)."""
    name = path.parent.name
    return (2 if name.endswith("-wholepage") else 1 if name.endswith("-nocrop") else 0, name)


def vision_texts(found: dict[str, list[Path]]) -> dict[str, str]:
    """reader -> the text of its preferred reading of the page."""
    out = {}
    for key, files in found.items():
        best = sorted(files, key=_mode_rank)[-1]
        out[key] = best.read_text(encoding="utf-8", errors="replace")
    return out
