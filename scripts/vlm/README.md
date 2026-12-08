# GPU-worker vision-model runners

These scripts produce the GLM-OCR and DeepSeek-OCR-2 second readings of session-law pages on the WSL2 box
(a 12 GB GPU). The coordinating checkout imports their output with `scripts/import_vlm.py`; nothing
here writes to `data/azmemory/`, `ars/` or `dist/`.

## Layout (`VLM_HOME`, default `~/vlm`)

| path | what |
|---|---|
| `scripts/` | this directory |
| `venvs/glm` | vLLM 0.32.0 + glmocr 0.1.5 (torch 2.13 cu130). Serves GLM-OCR and runs DeepSeek-OCR-2 |
| `venvs/deepseek-hf` | transformers 4.46.3 + torch 2.6 cu124, for DeepSeek's own `infer()`. Too big for 12 GB; unused here |
| `venvs/paddle32` | paddlepaddle 3.2.2 + paddleocr 3.7.0, for PP-OCRv5 (`run_ppocr_v5.py`) |
| `hf/` | HF cache (`HF_HOME`), offline. Pinned revisions are in the scripts |
| `renders/<tag>/` | 300 dpi grayscale whole-page PNGs, `<node>_pNNNN.png` |
| `work/<tag>/` | row files and logs for one batch |

`requirements/*.txt` hold `uv pip freeze` output for each venv, so a lost venv can be rebuilt with
`uv venv venvs/X && uv pip install --python venvs/X/bin/python -r requirements/X.txt`. Use the same torch
index (cu130 for glm, cu124 for deepseek-hf). A moved venv only needs the `#!` lines in its `bin/` rewritten.

## Settings (`env.sh`)

`VLM_HOME`, `AZLEX_REPO` (this machine's checkout, default `~/azlex`), and `MAC_HOST` / `MAC_REPO` (the
coordinating checkout, as `user@host` and its repo path). Set MAC_HOST and MAC_REPO to sync; with either one
unset, nothing is synced. `HF_HOME` defaults to `$VLM_HOME/hf`.

## A batch

```
MAC_HOST=... MAC_REPO=... ~/vlm/scripts/run_batch.sh <tag> <page_list.tsv> "<what the pages are>" [both|glm|deepseek]
```

- The page list is `node_id<TAB>page` with a header line. Pull it from the coordinating checkout one file per
  rsync: a brace list in a remote rsync path is not expanded. CRLF is stripped, duplicates are dropped, and
  file order is kept. The script stops if a PDF is missing.
- GLM-OCR runs first: `serve_glm.sh` starts the vLLM server, `run_glm_full.py` reads the pages, and the server
  restarts once after 3 consecutive failures. DeepSeek-OCR-2 (`run_deepseek_vllm.py`) runs next on the same
  renders. The two never share the GPU.
- Output goes to `$AZLEX_REPO/data/research/vlm_full/out/glm-ocr-<tag>/` (`.txt` + `.json` per page,
  `timing.tsv`, `RUN.txt`) and `.../deepseek-ocr-2-<tag>/` (`.txt` per page, `timing.tsv`, `RUN.txt`).
  These are synced every 300 (GLM) or 100 (DeepSeek) pages and at the end.
- The end of the log has the summary: means, failures, GLM empty outputs and region timeouts, each DeepSeek
  `max_tokens` / `time_cap` page with the tail of its text, and local and remote file counts. Expect
  `2n+2` files for GLM and `n+2` for DeepSeek.

Retries of single pages as halves use `run_glm_pilot.py RENDER_DIR OUT_DIR CONFIG`. It reads every PNG in a
directory as given. Cut L = x 0..W/2+84 and R = x W/2-84..W (a 168 px shared column). For dense landscape
tables, use `glm_local_config_retry.yaml` (300 s region timeout).

## GLM-OCR

- zai-org/GLM-OCR @ 2e85a62840ccac27daa451df36c736c4636b8628, bf16, through the glmocr SDK with PP-DocLayoutV3
  layout on CPU.
- `maas.enabled: false`, and its `api_url` points at a dead local port, so nothing can leave the box.
- vLLM flags: `--enforce-eager`, MTP speculative 3, `--gpu-memory-utilization 0.72`, `--max-model-len 16384`.
- Greedy decoding is deterministic: re-reading a garbled page gives the same bytes, so retry it as halves.
  Re-runs after moving to `~/vlm` were byte-identical (`.txt` and `.json`).

## DeepSeek-OCR-2 on 12 GB

- deepseek-ai/DeepSeek-OCR-2 @ aaa02f3811945a91062062994c5c4a3f4c0af2b0.
- The model's own `infer()` (`run_deepseek_hf.py`) needs 15.1 GiB reserved. On this card it spills into
  system RAM and takes 620 s a page. Use vLLM 0.32's `DeepseekOCR2ForCausalLM` instead.
- vLLM's processor constants match `infer()`: base 1024, tiles 768, crop mode on.
- Decoding: greedy, a no-repeat 35-gram over the output (`NGramPerReqLogitsProcessor`, window 8192), and
  special tokens kept with the trailing EOS stripped.
- `max_model_len` is 8192, the model's `max_position_embeddings`, so prompt plus output is capped there.
- Each page is aborted at 300 s, and partial text is kept (flag `time_cap`).
- Env workarounds (set in `run_batch.sh`):
  - `VLLM_USE_V2_MODEL_RUNNER=0`: the v2 runner rejects the n-gram logits processor.
  - `VLLM_ENABLE_V1_MULTIPROCESSING=0`: otherwise the spawned engine re-imports the script.
  - `VLLM_USE_FLASHINFER_SAMPLER=0`: its JIT build fails, and greedy decoding doesn't need it.
  - `TRITON_ALLOW_NON_CONSTEXPR_GLOBALS=1`: the deepencoder kernel reads `LOG2E` as a plain global.
  - `CUDA_HOME` and `PATH` point at the venv's pip `nvidia/cu13` toolkit. No system nvcc matches torch cu130,
    and inductor needs one.
- Not bit-reproducible across process starts. The same page, code and cache can differ by a digit in a
  box coordinate, and now and then by a word (difflib ratio about 0.996). It differs similarly from the
  the second worker's `infer()`. The two-reader rule absorbs this.
- About 1% of pages hit `max_tokens`. Most are counting loops ("2600 2601 …", "FIG 1337. FIG 1338."), which
  the 35-gram rule can't stop because every step is new. Some drift into Chinese figure captions (图 334 …).
  A few are genuinely long pages (amended-section lists) cut off at the limit.

## Other checks

- Blank page: a render with no pixel below 128 gives GLM 0 chars and DeepSeek "1. 1. 1. …". Report it as no
  reading, not a failure.
- Track servers by PID. Never `pkill` or `pgrep -f` a pattern that also appears in your own command line: it
  matches your own shell.
- Model licence gate: run a model only if its output is unrestricted (Apache-2.0 or MIT). Download only from
  PyPI, Hugging Face or the project's GitHub, and turn off hosted-API defaults.
