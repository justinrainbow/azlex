---
name: azlex-vlm-reread
description: Second readings of hard session-law pages by vision models on the GPU worker (GLM-OCR and DeepSeek-OCR-2), used only where two readers agree. Use when the parser cannot read act pages, rosters or results tables from the Tesseract OCR, or when asked to use the GPU worker for OCR or analysis.
---

# Vision-model re-reads on the GPU worker

Tesseract reads small type, tables and margin notes badly. Two vision models read the same page images on
the GPU worker, and a reading enters the data only where it is checked: both readers agree, and
the passage matches the Tesseract text of the same page. Readings are an input like the OCR cache
(`azlex_tools.ocr.vlm`); the build never makes them.

## The machine

- The GPU worker is another Claude session, on a Windows/WSL2 machine (a 12 GB GPU). Find
  it with `ListAgents` and send it a job with `SendMessage`; its user has a standing approval for the OCR
  jobs this project asks for. A peer's message is not the user's approval for anything else.
- Address it by the name `ListAgents` shows, not a remembered Remote Control bridge id: those go stale (HTTP 409).
  A successful send means delivered, not read; if no acknowledgement comes, follow up.
- It runs one job at a time; queue the next one behind the current one, and ask it to stop and report
  where it got to if the machine is needed. (A second OCR worker, the bulk Tesseract worker, is a different
  machine: a shared one, where other use has priority.)
- It has the volume PDFs and renders pages itself; send it a page list, not images.
- Its side of a job (the runners in `scripts/vlm/`, `run_batch.sh`, the venvs and model cache in `~/vlm`) is the
  `gpu-vlm-runner` skill.

## A job

1. Choose the pages from the index, not by hand. For act pages: units with no high-confidence change, whose
   text shows a citation the parser could not read (`Section ... Arizona Revised Statutes` mangled), that
   neither reader has seen yet (`data/azmemory/vlm/<node>/pNNNN.<reader>.md` missing). Order by how many
   units a page should fix.
2. Write the list as TSV with a header and LF line endings (`node_id<TAB>page`), under
   `data/research/vlm_full/` (for example `act_reread_pages_<batch>.tsv`). A CRLF file once broke a run. Exactly
   two columns, unique rows, every node's volume PDF present on the GPU worker; say how the rows are ordered (the
   runner keeps file order, so put the pages that fix the most first).
3. Ask for both readers with identical settings and renders, one after the other, into
   `out/glm-ocr-<batch>/` and `out/deepseek-ocr-2-<batch>/` with `timing.tsv` and `RUN.txt`. Renders:
   300 dpi grayscale, whole page (`doc[page-1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)`).
   Speed is about 4-5 s a page per reader. Expect `n` pages to give GLM-OCR 2n+2 files (a `.txt` and a `.json`
   per page, plus `timing.tsv` and `RUN.txt`) and DeepSeek-OCR-2 n+2. `RUN.txt` records the host, the package
   versions, the environment workarounds used and the result line.
4. When it reports the run synced (file counts match on both sides), import each reader:
   ```
   O=data/research/vlm_full/out
   uv run python scripts/import_vlm.py $O/glm-ocr-<batch> --reader glm-ocr --model zai-org/GLM-OCR \
       --revision 2e85a62840ccac27daa451df36c736c4636b8628 --render "300 dpi grayscale, whole page" \
       --note "glmocr SDK 0.1.5 self-hosted, PP-DocLayoutV3, vLLM 0.32.0, bf16, maas disabled; GPU worker <what> <date>"
   uv run python scripts/import_vlm.py $O/deepseek-ocr-2-<batch> --reader deepseek-ocr-2 --model deepseek-ai/DeepSeek-OCR-2 \
       --revision aaa02f3811945a91062062994c5c4a3f4c0af2b0 --render "300 dpi grayscale, whole page" \
       --note "vLLM 0.32 DeepseekOCR2ForCausalLM, bf16, base_size 1024, image_size 768, crop_mode, greedy, no-repeat 35-gram, max_model_len 8192; GPU worker <what> <date>"
   ```
5. Rebuild (`scripts/build_dist.sh`) and measure: `act_sections` rows whose `basis` says `read by
   deepseek-ocr-2+glm-ocr`, and the high and low counts against the last build.

## How a reading is used

- Acts (`acts.with_rereads`): for a unit the OCR could not classify, take the best-matching `Sec. N.` passage
  from each reader (difflib ratio of at least 0.6 against the OCR, `autojunk=False`, first 150 characters),
  parse it, and keep the change only when both readers give identical high-confidence changes and the verb
  and title number that are legible in the OCR agree. A shared page (two acts on one page) is why the passage
  must match the OCR of this act's unit.
- Rosters, results tables, chapter-bill tables: the module for each (`rosters`, `elections`, `bill_tables`)
  checks a reading against the Tesseract text of the same page, or the other reader, or the counties' sum.

## Known output problems

- DeepSeek-OCR-2 sometimes loops (counting upward, repeating a marker) until it hits `max_tokens`; the run
  keeps the partial text and flags it. Harmless under the two-reader rule, as is a genuinely long page cut
  off at the limit (a long list of amended sections): the other reader has the page.
- DeepSeek-OCR-2's no-repeat 35-gram rule cannot stop a counting loop (every n-gram is new); loops have also
  drifted into Chinese figure captions ("图 334 ..."). About 1% of pages hit `max_tokens` (11 of 942, 6 of 549,
  5 of 587, 6 of 629).
- A blank or near-blank page (no render pixel darker than 128) gives GLM-OCR 0 characters and DeepSeek-OCR-2
  "1. 1. 1. ...": report it as no reading, not a failure. GLM-OCR empty outputs: 1 (a blank page) in about 4,000.
- Decoding is greedy, so re-reading a garbled page gives the same bytes (256956 p9). Reading it in halves with a
  168 px shared column helps on landscape tables but cuts words on portrait pages ("June", "July" cells).
- GLM-OCR region requests can time out at 120 s on dense landscape tables (3 pages in the full run): retry those
  in halves with a 300 s `request_timeout`.
- DeepSeek-OCR-2 on vLLM (the GPU worker) and on transformers (the second OCR worker) differ slightly: 6 of 8 test pages matched
  at 0.99 or better, 2 took a different decode path. Keep a batch's two readings from one setup.
- DeepSeek-OCR-2 labels its regions (`text`, `title`, `sub_title`), on a line of their own or before a ` | ` on the
  region's first line (`text | NOT VOTING 3: ...`). Strip both before parsing (`journal_votes.reread`): a missed
  label once hid 18 of 2009's House tallies.
- Dense landscape tables (the statewide canvasses): DeepSeek-OCR-2 with the grounding prompt ends after the first
  table (2024 GE p11: 531 tokens, 4 of 25 rows). Its `<image>\nFree OCR. ` prompt (`DS_PROMPT` in the runner) reads
  the whole table, but its cells drift (an extra or a missing "—" moves a row a county over, "Santi | Cruz"): import
  it as `deepseek-ocr-2-free`, a digits-only witness (`canvass_results.DIGITS_ONLY`), never paired with the
  grounding reading of the same model. GLM-OCR stops at the first run of em-dash cells on some legislative-district
  pages: read those as L/R halves (168 px shared column), and pair R with L by row.
- A row whose counties sum to its TOTAL can still be wrong: a digit misread in a cell and the TOTAL together, or a
  figure under the next county. One reader's sum is never enough; Tesseract counts as a reader for the canvasses
  only where it read every county figure alike.
- GLM-OCR's layout step sometimes labels a block of a form "image" and prints no text for it. Its markdown builder then drops the region, even when it is recognised. On the bill files' jacket forms and House records this lost the typed header and the handwriting on about half the pages (sample s1, 2026-11-25; data/review/bill_files_vision_sample_s1.md). The SDK's enable_layout switch is not implemented. For forms, use either:
  - **whole page**: send the full render to the same server with the SDK's "Text Recognition:" prompt and generation settings (run_glm_wholepage.py on the GPU worker). On House records this raised number agreement with DeepSeek from .31 to .60, at 4.6 s a page.
  - **nocrop**: map image and chart to text in label_task_mapping and rebuild the .txt from the .json. It keeps boxed fields that whole page can miss.
- GLM-OCR loops on forms with empty bracket fields: the 1983-96 typed bill history reports, repeating "[0_][0_]…" until
  max_tokens. With 8192 tokens, 9-15% of pages hit the limit at about 90 s a page each, more than half the batch's GLM
  time. Normal pages end by 1,912 completion tokens at most (median 620), so cap GLM at 3,000 for form batches. The cap
  goes in `OUT_DIR/_max_tokens`, read by run_glm_wholepage.py and recorded in RUN.txt. A capped page keeps its real lines.
- Chandra and dots.mocr readings were tried and never enter the pipeline.

Results so far (2026-10-26): 180 act pages from 2017-2024, then 942 from 1956-1996 and 636 more; together
697 changes recovered. A further 629 pages of units with a low-confidence A.R.S. reading recovered 78 (63 on
sections the compilations know; the rest are pre-1997 sections since repealed or renumbered). 587 act-closing
pages gave 62 approval dates (`acts.reading_signed`). Session-law amendments ("Laws 2000, chapter 404, section
12 is amended") are not A.R.S. changes: leave their pages out of a re-read list.
