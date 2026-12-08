"""DeepSeek-OCR-2 second reader on the results pages, vLLM path (the transformers infer() path needs 15.1 GiB reserved
on this 12 GiB card and spills to system memory). vLLM 0.32's DeepseekOCR2ForCausalLM, whose processor is fixed at
the infer() settings (base_size=1024, image_size=768, crop_mode=True). Prompt '<image>\n<|grounding|>Convert the
document to markdown. ', greedy (temperature 0), max_tokens 8192, no-repeat 35-gram over the whole output (vLLM's
NGramPerReqLogitsProcessor, window 8192, no whitelist) to match infer()'s no_repeat_ngram_size=35. Output decoded with
special tokens kept and the trailing end-of-sentence string stripped, as infer(eval_mode=True) does.
Per-page cap: request aborted 300 s after it was added, partial output kept (flag time_cap); max_tokens = 8192 produced.
Resumable: pages with a .txt in OUT or listed in DONE are skipped. Rsyncs OUT to DS_DEST every SYNC pages.

usage: python run_deepseek_vllm.py RENDER_DIR PAGES_TSV(header-less: kind node page session year) DONE_TXT OUT_DIR [LIMIT|-] [CONC]
env: DS_DEST (rsync destination), DS_ROWS_DESC (for RUN.txt), DS_PRIORITY (comma-separated nodes first), DS_REVERSE=1;
the vLLM workaround variables are set by run_batch.sh (see README.md)
"""

import os
import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import torch
import vllm
from PIL import Image
from vllm import LLM, SamplingParams
from vllm.model_executor.models.deepseek_ocr import NGramPerReqLogitsProcessor

RENDERS, PAGES, DONE, OUT = sys.argv[1:5]
LIMIT = int(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] != "-" else None
CONC = int(sys.argv[6]) if len(sys.argv) > 6 else 1
R, REV = "deepseek-ai/DeepSeek-OCR-2", "aaa02f3811945a91062062994c5c4a3f4c0af2b0"
PROMPT = "<image>\n<|grounding|>Convert the document to markdown. "
EOS = "<｜end▁of▁sentence｜>"
CAP, SYNC, MAXTOK = 300, 100, 8192
DEST = os.environ.get("DS_DEST", "")  # rsync destination (MAC_HOST:MAC_REPO/data/research/vlm_full/out/<dir>/); empty = no sync
ROWS_DESC = os.environ.get("DS_ROWS_DESC", "page list in file order")
PRIORITY = [n for n in os.environ.get("DS_PRIORITY", "").split(",") if n]  # nodes to read first
ENGINE = dict(
    model=R,
    revision=REV,
    tokenizer_revision=REV,
    trust_remote_code=False,
    dtype="bfloat16",
    max_model_len=8192,
    gpu_memory_utilization=0.85,
    max_num_seqs=max(CONC, 1),
    limit_mm_per_prompt={"image": 1},
    logits_processors=[NGramPerReqLogitsProcessor],
    enable_prefix_caching=False,
    mm_processor_cache_gb=0,
)

out = Path(OUT)
out.mkdir(parents=True, exist_ok=True)
done = set(Path(DONE).read_text().split())
rows = [l.rstrip("\n").split("\t") for l in open(PAGES) if l.strip()]
if os.environ.get("DS_REVERSE"):
    rows.reverse()  # default: file order
if PRIORITY:
    rows.sort(key=lambda r: PRIORITY.index(r[1]) if r[1] in PRIORITY else len(PRIORITY))
todo = [r for r in rows if f"{r[1]}_p{int(r[2]):04d}" not in done and not (out / f"{r[1]}_p{int(r[2]):04d}.txt").exists()]
todo = todo[:LIMIT]
print(f"{len(rows)} rows, {len(todo)} to do, concurrency {CONC}", flush=True)

t0 = time.perf_counter()
llm = LLM(**ENGINE)
eng = llm.llm_engine
load_s = time.perf_counter() - t0
print(f"loaded in {load_s:.1f}s", flush=True)
sp = SamplingParams(
    temperature=0.0, max_tokens=MAXTOK, skip_special_tokens=False, extra_args={"ngram_size": 35, "window_size": MAXTOK}
)


def write_run(status, n_done, secs):
    free, total = torch.cuda.mem_get_info()
    (out / "RUN.txt").write_text(
        "\n".join(
            [
                f"status: {status}",
                f"updated: {datetime.now().isoformat(timespec='seconds')}",
                f"pages done: {n_done} this run ({ROWS_DESC})",
                f"mean wall s/page this run: {secs / max(n_done, 1):.1f} (concurrency {CONC})",
                f"host: {platform.node()} (WSL2, {platform.platform()})",
                f"python: {platform.python_version()}",
                f"vllm: {vllm.__version__}",
                f"torch: {torch.__version__}",
                f"cuda: {torch.version.cuda}",
                f"device: {torch.cuda.get_device_name(0)} ({total / 2**30:.2f} GiB)",
                f"model: {R} @ {REV} (vLLM DeepseekOCR2ForCausalLM, bfloat16)",
                "why vLLM: transformers infer() peaked at 12.95 GiB allocated / 15.10 GiB reserved on this 12 GiB card, spilled to "
                "system memory and took 620 s to prefill one page (20977 p707)",
                "env: VLLM_USE_V2_MODEL_RUNNER=0 (the v2 runner rejects the n-gram processor), VLLM_ENABLE_V1_MULTIPROCESSING=0, VLLM_USE_FLASHINFER_SAMPLER=0 (greedy; its JIT build fails), TRITON_ALLOW_NON_CONSTEXPR_GLOBALS=1 (vLLM deepencoder kernel reads LOG2E as a plain global), CUDA_HOME = pip nvidia cu13 toolkit",
                "parity: 8 second-worker pages re-read here: 6 at difflib ratio 0.987-0.996 (box coordinates off by 1-2, wording the same), 2 diverged (21037 p1185 0.64, 20997 p1263 0.75: greedy decode took a different path, one without grounding tags)",
                f"engine: {ENGINE | {'logits_processors': ['NGramPerReqLogitsProcessor']}}",
                f"prompt: {PROMPT!r}",
                "image settings: base_size=1024, image_size=768, crop_mode=True (vLLM processor constants, same as infer())",
                f"decoding: temperature 0 (greedy), max_tokens {MAXTOK}, no-repeat 35-gram over the output (window {MAXTOK}, no whitelist); "
                "infer() uses no_repeat_ngram_size=35 (HF also counts the prompt; the prompt is image placeholders)",
                "output: decoded with special tokens kept, trailing end-of-sentence stripped, .strip() (as infer(eval_mode=True))",
                "render: 300 dpi grayscale, whole page, doc[page-1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY) (byte-identical check on 20977 p654)",
                "context: max_model_len 8192 (the model's max_position_embeddings), so prompt + output is capped at 8192 tokens; a page that reaches it is flagged max_tokens",
                f"per-page cap: request aborted {CAP}s after it was added (flag time_cap); flag max_tokens = hit {MAXTOK}; partial output kept",
                f"model load seconds: {load_s:.1f}",
                "peak GPU memory: vLLM preallocates; gpu_memory_utilization 0.85 of the card",
                "",
            ]
        )
    )


def sync():
    if not DEST:
        return
    r = subprocess.run(
        ["rsync", "-a", "--exclude", "_*", "-e", "ssh -4 -o BatchMode=yes", f"{out}/", DEST], capture_output=True, text=True
    )
    print(f"sync rc {r.returncode} {r.stderr.strip()[:200]}", flush=True)


tp = out / "timing.tsv"
new_file = not tp.exists()
tim = open(tp, "a")
if new_file:
    tim.write("node\tpage\tsession\tyear\tseconds\tnew_tokens\twidth\theight\tflags\tnote\n")


def finish(rid, info, text, ntok, flags, note=""):
    kind, node, page, sess, year, w, h, t = info
    txt = text[: -len(EOS)] if text.endswith(EOS) else text
    name = f"{node}_p{int(page):04d}"
    (out / f"{name}.txt").write_text(txt.strip())
    sec = time.perf_counter() - t
    tim.write(f"{node}\t{page}\t{sess}\t{year}\t{sec:.1f}\t{ntok}\t{w}\t{h}\t{','.join(flags)}\t{note}\n")
    tim.flush()
    print(f"{name}: {sec:.1f}s {ntok} tok {','.join(flags)} {note}", flush=True)


queue = list(todo)
live = {}
latest = {}
n = 0
status = "RUNNING"
run_t0 = time.perf_counter()
while queue or live:
    while queue and len(live) < CONC:
        kind, node, page, sess, year = queue.pop(0)
        name = f"{node}_p{int(page):04d}"
        img = Image.open(Path(RENDERS) / f"{name}.png")
        img.load()
        w, h = img.size
        eng.add_request(name, {"prompt": PROMPT, "multi_modal_data": {"image": img.convert("RGB")}}, sp)
        live[name] = (kind, node, page, sess, year, w, h, time.perf_counter())
    for o in eng.step():
        latest[o.request_id] = o
        if o.finished and o.request_id in live:
            c = o.outputs[0]
            ntok = len(c.token_ids)
            finish(o.request_id, live.pop(o.request_id), c.text, ntok, ["max_tokens"] if c.finish_reason == "length" else [])
            n += 1
            if n % SYNC == 0:
                write_run(status, n, time.perf_counter() - run_t0)
                sync()
    now = time.perf_counter()
    for rid, info in list(live.items()):
        if now - info[-1] >= CAP:
            eng.abort_request([rid])
            o = latest.get(rid)
            text, ntok = (o.outputs[0].text, len(o.outputs[0].token_ids)) if o and o.outputs else ("", 0)
            finish(rid, live.pop(rid), text, ntok, ["time_cap"])
            n += 1
            if n % SYNC == 0:
                write_run(status, n, time.perf_counter() - run_t0)
                sync()
status = "DONE" if LIMIT is None else f"TEST ({n} pages)"
write_run(status, n, time.perf_counter() - run_t0)
if LIMIT is None:
    sync()
print(status, flush=True)
