"""OCR the adopted-amendment PDFs that carry no text layer (scans, 2025-26), with Tesseract at 300 dpi, into a cache
beside them (``<file>.ocr.txt``) that ``azlex_tools.bill_status.bill_status_amendments`` reads in place of the missing text layer
(the writer reads any it finds uncached itself; this reads a batch ahead, in parallel).
Resumes from the cache; Ctrl-C is safe.

    uv run python scripts/ocr/ocr_adopted.py data/research/legtext/files --workers 4
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools.bill_status.bill_status_amendments import OCR_SUFFIX, ocr_pdf


def needs(p: Path) -> bool:
    if p.suffix.lower() != ".pdf" or p.with_name(p.name + OCR_SUFFIX).exists():
        return False
    try:
        return sum(len(cast(str, page.get_text()).strip()) for page in pymupdf.open(p)) < 60
    except Exception:  # noqa: BLE001 - a damaged capture is left alone
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("files", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)
    todo = [p for p in sorted(args.files.glob("*/adopted/*")) if needs(p)]
    print(f"{len(todo)} PDFs to read", flush=True)
    with ThreadPoolExecutor(args.workers) as pool:
        for p, text in zip(todo, pool.map(ocr_pdf, todo)):
            print(f"{p.parent.parent.name}/{p.name}: {len(text)} chars", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
