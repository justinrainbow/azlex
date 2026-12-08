---
name: azlex-ocr-experiment
description: How to test a change to the OCR pipeline (tesseract settings, user words and patterns, page preprocessing, dpi, a different model) before trusting it. Use when asked to improve OCR quality, try a tesseract option, or compare OCR engines on the session-law scans.
---

# Testing an OCR change

The archive's text comes from tesseract 5.3.4 (`eng` fast model, 300 dpi,
psm 3) run by `azlex_tools/ocr/ocr.py` and cached per page under
`data/azmemory/ocr/<node>/pNNNN.{txt,json}`. A change is worth applying
only if it measurably improves the things the splitter and parser depend
on: the spelling of "Arizona Revised Statutes" and "is amended to read",
section numbers, and heading lines. Confidence alone is not evidence.

## Procedure

1. Pick pages with known garbles across eras, not one page: the script
   samples pages whose cached text contains garbles ("Anzona", "Ravised",
   "amenaed", "1s amended"). Include a 1980s volume (`20908`, 1986), a
   1990s one (`20958`, 1994, where 3 reads as 8) and a 2020s one (`21038`).
2. Run baseline and variants on the same renders:
   ```
   uv run python scripts/ocr/ocr_experiment.py --sample 20908=12,21038=6,20958=6 --variant words --variant psm6
   uv run python scripts/ocr/ocr_experiment.py --pages 20908:45,20908:196 --variant dpi400
   ```
   Variants: `words` (vocabulary and number patterns from
   `data/tesseract/`), `words_nodawg`, `psm4`, `psm6`, `dpi400`, `best`
   (needs tessdata_best's `eng.traineddata` installed as `eng_best`).
3. Read the table: garbled tokens down, good phrases up, section-number
   tokens up, confidence up. Then read the line-level differences; a
   variant that fixes "Anzona" but drops a section heading is a loss.
4. Only then apply: add the winning flags to `run_tesseract` in
   `azlex_tools/ocr/ocr.py`, bump the `engine`/settings recorded in the cache
   JSON so old and new pages are distinguishable, re-OCR the affected pages
   (`--ocr all --only <ids>` for whole volumes, or a low-confidence
   selection), re-split and rebuild (see the `azlex-resplit-rebuild` skill).

## What is known

- The LSTM engine honours `--user-words` and `--user-patterns` only
  weakly; measure, do not assume.
- Ubuntu's tesseract is built with OpenMP: on a many-core box set
  `OMP_THREAD_LIMIT=1` or throughput collapses (250 pages/hour instead of
  14,000).
- Each cached page has a mean word confidence; re-OCRing only the bottom
  10 to 15 percent with a slower, better setting is far cheaper than the
  whole corpus (139,149 pages).
- Preprocessing candidates not yet tried: Sauvola or Otsu binarisation,
  deskew, border and gutter removal (render grayscale in PyMuPDF, threshold
  with Pillow or OpenCV before handing the image to tesseract).
- From 1978 on the volumes print deleted language struck through
  (`azlex_tools/ocr/strikeout.py` drops it, `scripts/ocr/strikeout_probe.py` shows
  what it drops). Most low-confidence pages that are not indexes, rosters
  or tables are struck text, and no Tesseract setting reads a struck word
  well; measure such pages after the strikeout pass, not before.
- Regression pages for a change to the strikeout test (bump its `VERSION`
  so cached pages are redone): `uv run python scripts/ocr/strikeout_probe.py
  21026:1007 252981:10 20911:553 20907:200 21023:400 21009:1070 20970:100 20926:30`.
  21026:1007 (2000, serif) must not flag parent, in, and, shall, that; its
  struck words are the dash-joined garbage, petition, such, sueh, Uper.
  252981:10 (1991, bold underline-era face) must not flag 40th (running
  head), type (underlined, box cut short) or electors (e crossbars); its
  struck words are any and reverse-side. 20907:1267 and 20908:164 (1985,
  1986) must keep their bold chapter numbers (344, 44) and the "Be" of
  "Be it enacted"; 20908:164 strikes only is (before ARE).
  20911:553 (1988, thin typewriter face, dashed rules) should flag about
  40 words, every em-dash-joined token among them; 20907:200 exactly the
  two distribution—agencies tokens and ;—and; 21023:400 a-, is and the
  footer's strikeout; 21009:1070 whole struck lists but no capitals;
  20970:100 and 20926:30 (pre-1978) nothing.
- For pages Tesseract cannot read well enough (act pages the parser cannot
  classify, rosters, results tables), the better tool is a second reading
  by vision models on the GPU worker, used only where two readers agree:
  see the `azlex-vlm-reread` skill.
- Before trying a model, check its licence: its output must be unrestricted (Apache-2.0 or MIT; no share-alike,
  field-of-use or revenue limits), downloaded only from PyPI, Hugging Face or the project's own GitHub, with any
  hosted-API default turned off. Ruled out on licence: Chandra (OpenRAIL-M share-alike), dots.mocr (field of use),
  Nanonets-OCR2-3B and Qwen2.5-VL-3B (Qwen research licence).
- Models already tried on the GPU worker, so they need not be again: Granite-Docling looped on blank pages and lost
  content; Qwen3.5-4B was launch-bound at 117 ms a token; Qwen2.5-VL-7B AWQ was rejected by the Marlin and
  gemm_triton kernels (out_features 3420) and ran in NF4 instead, as did olmOCR-2-7B. GLM-OCR and DeepSeek-OCR-2
  are the two in use (`azlex-vlm-reread`).
- PP-OCRv5: pin paddlepaddle 3.2.2 with oneDNN on (3.3.1's oneDNN crashes; with it off a page takes 99-282 s), and
  pin the PP-OCRv5_server detection and recognition models (paddleocr 3.7 defaults to v6).
- Post-OCR correction belongs in the parser's citation repair
  (`acts.repair_citation`) and the index's compilation validation, not in
  the page files, which stay raw.
