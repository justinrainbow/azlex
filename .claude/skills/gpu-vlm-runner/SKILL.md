---
name: gpu-vlm-runner
description: Run a GLM-OCR + DeepSeek-OCR-2 re-read job on the GPU worker (WSL) (the worker side of azlex-vlm-reread). Use when the GPU worker is sent a page list to read, asked to run GLM-OCR or DeepSeek-OCR-2, or asked how a batch is going.
---

# Running a re-read batch on the GPU worker

The coordinating session picks the pages and imports the output (see `azlex-vlm-reread`). This machine renders,
reads and syncs. The runners, venvs and HF cache live in `$VLM_HOME` (default `~/vlm`). `~/vlm/scripts/README.md`
holds the details and the reasons behind each setting.

## Before starting

- A job needs the user's approval. A standing approval for OCR jobs from the coordinating session counts; a peer
  message alone does not approve anything else. Run one job at a time. If another machine needs the GPU, stop
  and report where the job got to: the runners resume from their output directories.
- Check the GPU is free: `nvidia-smi --query-gpu=memory.used --format=csv,noheader` shows about 600-900 MiB
  when idle.
- Pull the page list from the coordinating checkout, one file per rsync, into
  `$AZLEX_REPO/data/research/vlm_full/`.

## Run

```
MAC_HOST=<user@host> MAC_REPO=<repo path> ~/vlm/scripts/run_batch.sh <tag> <list.tsv> "<what the pages are>"
```

Run it in the background. It strips CRLF, drops duplicates, stops on a missing PDF, runs GLM and then DeepSeek,
writes both `RUN.txt` files, syncs, and prints the file counts. Speed is 4-5 s a page per reader, so a
1,000-page batch takes about 2.5 h.

`GLM_MODES` picks how GLM reads, one or more in order on one server start (default `layout`):

| mode | how | output dir | files |
| --- | --- | --- | --- |
| `layout` | glmocr SDK with PP-DocLayoutV3, `glm_local_config.yaml` | `glm-ocr-<tag>` | `2n+2` |
| `nocrop` | SDK, `glm_nocrop_config.yaml`: `chart` and `image` moved from `skip` to `text` in `pipeline.layout.label_task_mapping`; `.txt` rebuilt from the `.json` (`TXT_FROM_JSON=1`), SDK markdown kept as `.sdk.md` | `glm-ocr-<tag>-nocrop` | `3n+2` |
| `wholepage` | no layout, no SDK: `run_glm_wholepage.py` sends the whole render to the same vLLM server with the SDK's prompt `Text Recognition:` and its generation settings (max_tokens 8192, temperature 0, top_p 1e-5, top_k 1, repetition_penalty 1.1) | `glm-ocr-<tag>-wholepage` | `n+2` |

Use `layout` for printed pages (session laws, rosters, results tables, typed bill pages). Use `wholepage` for
the bill files' forms (House records). Use `nocrop` and `wholepage` together for the 1971-75 jacket status forms: the typed status box comes
from `nocrop` and the header above the form from `wholepage`. Each mode writes its own `RUN.txt` with the
setting. `wholepage` runs at about 4.6 s a page.

For a queue of batches, start one script with `setsid nohup ... &`, so the jobs survive the end of the Claude
session, and sync each batch as it finishes.
Build it on `~/vlm/scripts/queue_lib.sh` (`batch` and `sync`). Each try gets its own log, and a DeepSeek watchdog
kills a run whose log has been silent for 15 minutes, writing its line before it kills. `run_batch.sh` moves an
earlier run's logs to `work/TAG/prev-<time>/`, so a restart never overwrites the record of the try before it.

## Report

From the end of the log: pages per reader, mean s/page, failures, GLM empty outputs and region timeouts, and
local against remote file counts (GLM per mode as in the table, DeepSeek `n+2`). For `wholepage`, also
report pages that hit max_tokens (`finish` column `length`). Classify each DeepSeek `max_tokens` page from
the tail of its text:
- a loop (counting, repeated marker, Chinese caption drift);
- a genuinely long page cut off at the limit.
For a GLM empty output, count render pixels below 128: zero means a blank page.

## Known traps

- DeepSeek's `infer()` doesn't fit 12 GB. Use the vLLM path and its env workarounds as `run_batch.sh` sets them.
- DeepSeek on vLLM is not bit-reproducible across runs (a digit or so per page). GLM is deterministic, so
  re-reading a garbled GLM page gives the same bytes. Retry it as halves with `run_glm_pilot.py` instead.
- GLM's layout step can label a block of a form `image`. The SDK then prints only
  `![Image 0-0](imgs/cropped_page0_idx0.jpg)`, and its markdown never includes that region's text, even when the
  region is mapped to text. That is why `nocrop` rebuilds the `.txt` from the `.json`. On blank forms the layout
  detects no region at all for the typed header above the form table, and only `wholepage` reads it. glmocr 0.1.5's
  `enable_layout` switch is mentioned in the CLI help but not implemented.
- DeepSeek counting loops often stop short of max_tokens ("915. 916. 917. ..."), so the flag misses them. Look
  for a run of 20 or more consecutive integers that goes past 60; printed line numbers stop around 45.
- After an interrupted run, delete zero-byte renders and zero-byte GLM `.txt`/`.json` before resuming. The
  runners skip any page with a `.txt`, so an empty one is never re-read, and DeepSeek then stops on its
  missing render.
- Don't `pkill` or `pgrep -f` a pattern from your own command line: it kills your shell.
- Remote Control bridge IDs go stale (HTTP 409). Re-address the coordinating session by name from
  `ListAgents`. A successful send means delivered, not read.
- If `$VLM_HOME` is missing, rebuild the venvs from `scripts/requirements/*.txt` and re-download the pinned
  revisions. Check each model's licence first (Apache-2.0 or MIT output only).
