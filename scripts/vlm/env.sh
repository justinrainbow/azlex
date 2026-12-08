# Sourced by the GPU worker's VLM scripts. Override any of these in the environment.
#   VLM_HOME   venvs/, hf/ (HF cache), renders/, work/ (logs, row files), scripts/
#   AZLEX_REPO the azlex checkout on this machine (PDFs in data/azmemory/pdf, outputs in data/research/vlm_full/out)
#   MAC_HOST   rsync/ssh target for the coordinating checkout (user@host); set MAC_HOST and MAC_REPO to sync
#   MAC_REPO   path of the azlex checkout on that host, relative to its home or absolute
export VLM_HOME=${VLM_HOME:-$HOME/vlm}
export AZLEX_REPO=${AZLEX_REPO:-$HOME/azlex}
export MAC_HOST=${MAC_HOST:-}
export MAC_REPO=${MAC_REPO:-}
export HF_HOME=${HF_HOME:-$VLM_HOME/hf} HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
SSH="ssh -4 -o BatchMode=yes -o ConnectTimeout=20"
OUT_LOCAL=$AZLEX_REPO/data/research/vlm_full/out
mac_dest() { [ -n "$MAC_HOST" ] && [ -n "$MAC_REPO" ] && echo "$MAC_HOST:$MAC_REPO/data/research/vlm_full/out/$1/"; }
