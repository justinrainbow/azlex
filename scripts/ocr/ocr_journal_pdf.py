"""A searchable copy of a scanned journal: each page rendered at 300 dpi grayscale and read by Tesseract into a PDF
page with a text layer, the pages joined in order.

The 2009 House journal survives only as the Wayback Machine's capture of a scan with no text
(``scripts/spiders/journals_wayback.py``, saved as ``house-2009-scan.pdf``); the parsers (``azlex_tools.journals.journal_votes``,
``azlex_tools.journals.bill_histories``) read ``house-2009.pdf``, this copy. Pages already read are kept between runs.

    OMP_THREAD_LIMIT=1 uv run python scripts/ocr/ocr_journal_pdf.py data/research/journals/house-2009-scan.pdf \\
        data/research/journals/house-2009.pdf --work data/research/journals/ocr-house-2009
"""

from __future__ import annotations

import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("scan", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--work", type=Path, required=True, help="a folder for the page PDFs")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    n = len(pymupdf.open(args.scan))

    def one(i: int) -> None:
        pdf = args.work / f"p{i:04d}.pdf"
        if pdf.exists():
            return
        png = args.work / f"p{i:04d}.png"
        pymupdf.open(args.scan)[i].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY).save(png)
        subprocess.run(["tesseract", str(png), str(pdf)[:-4], "--psm", "6", "-l", "eng", "pdf"], capture_output=True, check=True)
        png.unlink()

    with ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(one, range(n)))
    merged = pymupdf.open()
    for i in range(n):
        merged.insert_pdf(pymupdf.open(args.work / f"p{i:04d}.pdf"))
    merged.save(args.out, garbage=3, deflate=True)
    print(f"{args.out}: {n} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
