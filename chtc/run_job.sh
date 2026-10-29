#!/bin/bash
# One CHTC GPU job: start vLLM, run the agent for one condition, score, characterize.
# Args: RUN_NAME MECHANISMS EVIDENCE(yes|no) [EXTRA_AGENT_ARGS...]
#   MECHANISMS: none, or names joined with '+', e.g. db_memory+error_hints
# Env:  MODEL (default Qwen/Qwen2.5-Coder-7B-Instruct)
#       PREFIX_CACHE=1|0  (vLLM automatic prefix caching on/off; scope-1 KV condition)
set -euo pipefail
RUN_NAME=$1; MECHS=$2; EVIDENCE=$3; shift 3; EXTRA=("$@")
if [ "$EVIDENCE" = "yes" ]; then EXTRA+=(--use-evidence); fi
MODEL=${MODEL:-Qwen/Qwen2.5-Coder-7B-Instruct}
PREFIX_CACHE=${PREFIX_CACHE:-1}

tar xzf reasonreuse.tar.gz            # -> reasonreuse/
tar xzf bird_duckdb.tar.gz            # -> bird/duckdb/*.duckdb, bird/subset.json, bird/parity.json
export HF_HOME=$PWD/hf_cache
export PYTHONUSERBASE=$PWD/pyuser PATH=$PWD/pyuser/bin:$PATH
pip install --user -q duckdb

if [ "$PREFIX_CACHE" = "1" ]; then PC=--enable-prefix-caching; else PC=--no-enable-prefix-caching; fi
python3 -m vllm.entrypoints.openai.api_server --model "$MODEL" --port 8000 \
    --max-model-len 32768 --seed 0 $PC --enable-prompt-tokens-details \
    > vllm.log 2>&1 &
VLLM_PID=$!
for i in $(seq 1 240); do
  if curl -sf http://localhost:8000/v1/models > /dev/null; then break; fi
  sleep 5
done
curl -sf http://localhost:8000/v1/models > /dev/null || { tail -50 vllm.log; exit 1; }

OUT=runs/$RUN_NAME
python3 reasonreuse/scripts/run_agent.py --tasks bird/subset.json --db-dir bird/duckdb \
    --model "$MODEL" --mechanisms "$MECHS" --out "$OUT" --workers 8 --db-threads 2 ${EXTRA[@]+"${EXTRA[@]}"}
python3 reasonreuse/scripts/score.py --run "$OUT" --db-dir bird/duckdb --parity bird/parity.json
python3 reasonreuse/scripts/characterize.py --run "$OUT" --plots
cp vllm.log "$OUT/"
tar czf "results_${RUN_NAME}.tar.gz" "$OUT"
kill $VLLM_PID || true
