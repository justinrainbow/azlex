#!/bin/bash
# One re-read job: GLM-OCR, then DeepSeek-OCR-2, on the same renders, into
# $AZLEX_REPO/data/research/vlm_full/out/glm-ocr-TAG and .../deepseek-ocr-2-TAG, each with timing.tsv and RUN.txt;
# syncs both to MAC_HOST:MAC_REPO when set and compares file counts.
#
# usage: run_batch.sh TAG PAGE_LIST.tsv "what the pages are" [both|glm|deepseek]
#   PAGE_LIST.tsv: node_id<TAB>page with a header line (CRLF tolerated, duplicates dropped, file order kept)
#   PDF_DIR: where <node_id>.pdf live (default $AZLEX_REPO/data/azmemory/pdf, the Session Laws volumes)
. "$(dirname "$0")/env.sh"
TAG=$1; LIST=$2; DESC=$3; WHICH=${4:-both}
[ -n "$TAG" ] && [ -f "$LIST" ] && [ -n "$DESC" ] || { sed -n '2,8p' "$0"; exit 2; }
PDF_DIR=${PDF_DIR:-$AZLEX_REPO/data/azmemory/pdf}; PDF_REL=${PDF_DIR#$AZLEX_REPO/}
SC=$VLM_HOME/scripts; W=$VLM_HOME/work/$TAG; RD=$VLM_HOME/renders/$TAG
GO=$OUT_LOCAL/glm-ocr-$TAG; DO=$OUT_LOCAL/deepseek-ocr-2-$TAG
mkdir -p $W $RD $OUT_LOCAL
log() { echo "[$(date +%H:%M:%S)] $*"; }

# rows: kind node page session year (the runners' format); kind "act", session and year blank
tr -d '\r' < "$LIST" | awk -F'\t' 'NR>1 && $1!="" && !seen[$1"\t"$2]++ {print "act\t"$1"\t"$2"\t\t"}' > $W/rows_nohdr.tsv
{ printf 'kind\tnode\tpage\tsession\tyear\n'; cat $W/rows_nohdr.tsv; } > $W/rows.tsv
n=$(wc -l < $W/rows_nohdr.tsv)
missing=$(cut -f2 $W/rows_nohdr.tsv | sort -u | while read nd; do [ -f $PDF_DIR/$nd.pdf ] || echo $nd; done)
[ -z "$missing" ] || { log "missing PDFs: $missing"; exit 2; }
log "$TAG: $n pages"
if [ -n "$(mac_dest x)" ]; then
  $SSH $MAC_HOST "mkdir -p $MAC_REPO/data/research/vlm_full/out/glm-ocr-$TAG $MAC_REPO/data/research/vlm_full/out/deepseek-ocr-2-$TAG" || { log "cannot reach MAC_HOST"; exit 9; }
else
  log "MAC_HOST/MAC_REPO not set: no sync"
fi

run_glm() {
  # server tracked by PID (never pkill/pgrep -f a pattern that is also in this shell's command line); one restart
  for attempt in 1 2; do
    $SC/serve_glm.sh > $W/vllm_glm_$attempt.log 2>&1 &
    SERVER=$!; ok=0
    for i in $(seq 1 120); do curl -s -m 2 http://127.0.0.1:8080/v1/models | grep -q glm-ocr && { ok=1; break; }; sleep 5; done
    if [ $ok = 1 ]; then
      log "glm server ready (attempt $attempt)"
      $VLM_HOME/venvs/glm/bin/python $SC/run_glm_full.py $PDF_DIR $W/rows.tsv $RD $GO $SC/glm_local_config.yaml "$(mac_dest glm-ocr-$TAG)" > $W/glm.log 2>&1
      rc=$?
    else
      log "glm server failed to start"; rc=4
    fi
    kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null; sleep 5
    log "glm runner rc $rc"
    [ $rc = 0 ] && return 0
    [ $rc != 3 ] && [ $rc != 4 ] && return $rc
  done
  return 3
}

run_deepseek() {
  # vLLM 0.32 workarounds (README.md): v1 runner for the n-gram processor, in-process engine, no FlashInfer sampler,
  # deepencoder's LOG2E global, the venv's CUDA 13 toolkit for torch cu130
  C=$VLM_HOME/venvs/glm/lib/python3.12/site-packages/nvidia/cu13
  VLLM_USE_V2_MODEL_RUNNER=0 VLLM_ENABLE_V1_MULTIPROCESSING=0 VLLM_USE_FLASHINFER_SAMPLER=0 TRITON_ALLOW_NON_CONSTEXPR_GLOBALS=1 \
  PATH=$C/bin:$PATH CUDA_HOME=$C DS_DEST="$(mac_dest deepseek-ocr-2-$TAG)" DS_ROWS_DESC="$(basename "$LIST"), $n pages: $DESC, in file order" \
    $VLM_HOME/venvs/glm/bin/python -I $SC/run_deepseek_vllm.py $RD $W/rows_nohdr.tsv /dev/null $DO - 1 > $W/deepseek.log 2>&1
  rc=$?; log "deepseek runner rc $rc"; return $rc
}

if [ $WHICH != deepseek ]; then run_glm || exit $?; fi
if [ $WHICH != glm ]; then run_deepseek || exit $?; fi

# summary, GLM RUN.txt, final sync, count check
if [ -f $GO/timing.tsv ]; then
  G=$(awk -F'\t' 'NR>1{n++; s+=$4; if($5==0)e++; if($9!="")f++} END{printf "%d/%d, %d failures, %d empty outputs; mean %.1f s/page; %.0f s", n-f, n, f, e, s/n, s}' $GO/timing.tsv)
  T=$(grep -c 'timed out' $W/glm.log)
  cat > $GO/RUN.txt <<EOT
model: zai-org/GLM-OCR
revision: 2e85a62840ccac27daa451df36c736c4636b8628
license: MIT (layout model PaddlePaddle/PP-DocLayoutV3_safetensors, Apache-2.0)
quantisation: none (bf16)
pipeline: glmocr SDK 0.1.5 self-hosted, PP-DocLayoutV3 layout on CPU, region OCR via vLLM 0.32.0 on 127.0.0.1:8080 (--enforce-eager, MTP speculative 3, gpu-memory-utilization 0.72, max-model-len 16384); MaaS disabled (api_url pointed at a dead local port); glm_local_config.yaml, request_timeout 120 s; run_glm_full.py
host: $(hostname) (GPU worker, WSL2), $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1)
input: data/research/vlm_full/$(basename "$LIST") ($n pages: $DESC, file order), rendered locally from $PDF_REL with doc[page-1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY); whole pages only. The same renders were read by deepseek-ocr-2-$TAG.
output: <node>_pNNNN.txt = SDK markdown; .json = SDK layout regions; timing.tsv (image, kind, year, seconds, chars, regions, width, height, note; year left blank)
result: $G; $T region timeouts
EOT
  log "glm: $G; $T region timeouts"
  awk -F'\t' 'NR>1 && $5==0 {print "  glm empty: "$1}' $GO/timing.tsv
fi
if [ -f $DO/timing.tsv ]; then
  awk -F'\t' 'NR>1{n++; s+=$5; if($9!=""||$10!="")printf "  deepseek flag %s_p%04d %s %s\n",$1,$2,$9,$10} END{printf "deepseek: %d pages, mean %.1f s/page; %.0f s\n", n, s/n, s}' $DO/timing.tsv
  for f in $(awk -F'\t' 'NR>1 && $9!=""{printf "%s_p%04d\n",$1,$2}' $DO/timing.tsv); do echo "    $f tail: $(tail -c 80 $DO/$f.txt | tr '\n' ' ')"; done
fi
for d in glm-ocr-$TAG deepseek-ocr-2-$TAG; do
  [ -d $OUT_LOCAL/$d ] || continue
  if [ -n "$(mac_dest $d)" ]; then
    rsync -a -e "$SSH" $OUT_LOCAL/$d/ "$(mac_dest $d)" || log "rsync $d failed"
    log "$d local $(ls $OUT_LOCAL/$d | wc -l) remote $($SSH $MAC_HOST "ls $MAC_REPO/data/research/vlm_full/out/$d | wc -l")"
  else
    log "$d local $(ls $OUT_LOCAL/$d | wc -l) (not synced)"
  fi
done
log "expected files: glm $((2*n+2)), deepseek $((n+2))"
