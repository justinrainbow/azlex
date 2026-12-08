"""The journals' pages that print as scanned images with no text layer, read by Tesseract.

The chambers' journals are typeset PDFs, but a few pages in most years are scans with no text (the Senate's 2015
journal, pages 167-176: the night the budget passed). The parsers (``azlex_tools.journals.journal_votes``,
``bill_histories``, ``journal_sponsors``, ``journal_committees``) read ``<chamber>-<year>.pdf`` and see nothing
there. For each journal ``journals.jsonl`` records with fewer text pages than pages, the download is kept as
``<chamber>-<year>-original.pdf`` and ``<chamber>-<year>.pdf`` becomes a copy whose text-less pages carry
Tesseract's reading of them (300 dpi grayscale, ``--psm 6``) as invisible text, a line of the page to a line of
text; every page is otherwise the download's own.
A page with no pixel darker than 128 is blank and left alone. ``ocr_pages.jsonl`` records, per journal, the pages
read and the blank ones. The Wayback captures (2009's House, a scan throughout) are ``scripts/ocr/ocr_journal_pdf.py``'s.

    OMP_THREAD_LIMIT=1 uv run python scripts/ocr/ocr_journal_blank_pages.py data/research/journals
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast

import pymupdf


def ocr_page(original: Path, i: int, work: Path) -> list[tuple[float, float, float, str]] | None:
    """Tesseract's lines of page ``i`` (0-based) as (left, baseline, height, text) in PDF points, in its reading
    order; None where the page is blank."""
    page = pymupdf.open(original)[i]
    pix = page.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    if min(pix.samples) >= 128:
        return None
    png = work / f"p{i:04d}.png"
    pix.save(png)
    tsv = subprocess.run(
        ["tesseract", str(png), "stdout", "--psm", "6", "-l", "eng", "tsv"], capture_output=True, check=True, text=True
    ).stdout
    png.unlink()
    scale = page.rect.width / pix.width
    lines: dict[tuple, list] = {}
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) == 12 and f[0] == "5" and f[11].strip():
            left, top, width, height = (int(x) for x in f[6:10])
            lines.setdefault((int(f[2]), int(f[3]), int(f[4])), []).append((left, top, top + height, f[11].strip()))
    out = []
    for words in lines.values():
        bottom = max(w[2] for w in words)
        out.append(
            (words[0][0] * scale, bottom * scale, (bottom - min(w[1] for w in words)) * scale, " ".join(w[3] for w in words))
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    out_log = args.folder / "ocr_pages.jsonl"
    done = {}
    if out_log.exists():
        for line in out_log.read_text().splitlines():
            r = json.loads(line)
            done[r["pdf"]] = r
    for line in (args.folder / "journals.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("wayback_url") or r.get("text_pages") is None or r["text_pages"] >= r["pages"]:
            continue
        pdf = Path(r["pdf"])
        original = pdf.with_name(pdf.stem + "-original.pdf")
        if str(pdf) in done:
            continue
        if not original.exists():
            shutil.copy2(pdf, original)
        src = pymupdf.open(original)
        if hashlib.sha256(original.read_bytes()).hexdigest() != r["sha256"]:
            raise SystemExit(f"{original}: not the download journals.jsonl records")
        empty = [i for i, p in enumerate(cast(Iterable[pymupdf.Page], src)) if not cast(str, p.get_text()).strip()]
        work = Path(tempfile.mkdtemp(prefix=f"ocr-{pdf.stem}-"))
        with ThreadPoolExecutor(args.workers) as ex:
            read = dict(zip(empty, ex.map(lambda i: ocr_page(original, i, work), empty)))
        shutil.rmtree(work)
        out = pymupdf.open(original)
        for i, got in read.items():
            # the page as printed, with Tesseract's lines laid over it as invisible text, one text line each (the
            # PDF Tesseract writes holds a word to a line for a text extractor)
            for left, base, height, text in got or []:
                out[i].insert_text((left, base), text, fontsize=max(4.0, height * 0.8), render_mode=3)
        out.save(pdf, garbage=3, deflate=True)
        rec = {
            "pdf": str(pdf),
            "original": str(original),
            "sha256_original": r["sha256"],
            "reader": "tesseract --psm 6, 300 dpi grayscale",
            "ocr_pages": [i + 1 for i in empty if read.get(i)],
            "blank_pages": [i + 1 for i in empty if not read.get(i)],
        }
        with out_log.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        done[str(pdf)] = rec
        print(f"{pdf.name}: {len(rec['ocr_pages'])} pages read, {len(rec['blank_pages'])} blank")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
