"""Show what the strikeout pass would drop from given pages, without touching the cache.

    uv run python scripts/ocr/strikeout_probe.py 20911:553 21023:400 [--workers 8] [--all-lines]

Each page is rendered and read exactly as the ingest does it (grayscale 300 dpi,
tessdata_best when data/tessdata exists), then every line holding a struck word is
printed with the struck words in [brackets] and the struck words the second pass
read again (Tesseract had dropped them) in {braces}; ``--all-lines`` prints every line.
Use it to check the detector on a page before trusting a re-OCR, and to find
false positives: a clean dictionary word in brackets on a page with nothing
struck is one.
"""

from __future__ import annotations

import argparse
import os
import sys
from multiprocessing import Pool
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools.ocr import ocr as ocr_mod  # noqa: E402
from azlex_tools.ocr.strikeout import _run_tesseract_hocr, binarise, mark_struck, parse_hocr, recover_struck  # noqa: E402

TESSDATA = Path("data/tessdata")


def probe(spec: tuple[str, int]) -> str:
    import pymupdf

    node, pno = spec
    doc = pymupdf.open(f"data/azmemory/pdf/{node}.pdf")
    pix = doc[pno - 1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    tessdata = TESSDATA if TESSDATA.exists() else None
    _, _, _, hocr = cast(
        tuple[str, float | None, str, str], ocr_mod.run_tesseract(pix.tobytes("png"), "eng", 3, tessdata, hocr=True)
    )
    pars = parse_hocr(hocr)
    dark = binarise(pix.samples)
    n = mark_struck(dark, pix.width, pix.height, pars)
    total = sum(len(line.words) for lines in pars for line in lines)
    first = {id(w) for lines in pars for line in lines for w in line.words}
    got = recover_struck(dark, pix.width, pix.height, pars, lambda png: _run_tesseract_hocr(png, tessdata))
    rec = got.added + got.read
    out = [
        f"### {node} p{pno}: {n} struck of {total} words, {got.added} more read again, "
        f"{got.reread} dash-joined readings read again as {got.read} words"
    ]
    for lines in pars:
        for line in lines:
            if (n or rec) and (any(w.struck for w in line.words) or ALL_LINES):
                out.append(
                    "  "
                    + " ".join((f"[{w.text}]" if id(w) in first else f"{{{w.text}}}") if w.struck else w.text for w in line.words)
                )
    return "\n".join(out)


ALL_LINES = False


def main(argv: list[str] | None = None) -> int:
    global ALL_LINES
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages", nargs="+", help="node:page")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--all-lines", action="store_true")
    args = ap.parse_args(argv)
    ALL_LINES = args.all_lines
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    specs = [(n, int(p)) for n, p in (x.split(":") for x in args.pages)]
    with Pool(min(args.workers, len(specs)), initializer=_init, initargs=(ALL_LINES,)) as pool:
        for report in pool.imap(probe, specs):
            print(report)
    return 0


def _init(all_lines: bool) -> None:
    global ALL_LINES
    ALL_LINES = all_lines


if __name__ == "__main__":
    sys.exit(main())
