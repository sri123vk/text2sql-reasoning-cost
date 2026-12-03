#!/bin/bash
# Run the scope 3 conditions in chtc/runs_scope3.txt on one GPU machine.
# vLLM is restarted for every condition so each starts with a cold prefix cache
# (a warm cache from the previous condition would favour whichever runs later).
# Usage (from the folder holding reasonreuse/ and bird/, same layout as run_all.sh):
#   HF_HOME=/persistent/hf bash reasonreuse/scripts/run_scope3.sh [runs file]
# Env: MODEL, CODE_DIR (reasonreuse), BIRD_DIR (bird), RUNS_DIR (runs_scope3),
#      DBS (default codebase_community,card_games,formula_1), SPLIT (heldout), POWEROFF=1
set -uo pipefail
RUNS=${1:-reasonreuse/chtc/runs_scope3.txt}
MODEL=${MODEL:-Qwen/Qwen2.5-Coder-7B-Instruct}
CODE_DIR=${CODE_DIR:-reasonreuse}; BIRD_DIR=${BIRD_DIR:-bird}; RUNS_DIR=${RUNS_DIR:-runs_scope3}
DBS=${DBS:-codebase_community,card_games,formula_1}; SPLIT=${SPLIT:-heldout}
TASKS=${TASKS:-$BIRD_DIR/subset.json}  # final load test: bird/fresh_load.json with SPLIT=all
export HF_HOME=${HF_HOME:-$PWD/hf_cache}
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}
if ls "$HF_HOME"/hub/models--*/snapshots/*/config.json >/dev/null 2>&1; then export HF_HUB_OFFLINE=1; fi
mkdir -p "$RUNS_DIR"
grep -v '^\s*\(#\|$\)' "$RUNS" | while IFS='|' read -r name rest; do
  name=$(echo "$name" | xargs); OUT="$RUNS_DIR/$name"
  if [ -f "$OUT/scored.jsonl" ]; then echo "=== $name already done, skipping"; continue; fi
  rm -rf "$OUT"; mkdir -p "$OUT"
  echo "=== $name ($(date '+%F %T')): $rest"
  for i in $(seq 1 60); do curl -sf http://localhost:8000/v1/models > /dev/null || break; sleep 2; done
  python3 -m vllm.entrypoints.openai.api_server --model "$MODEL" --port 8000 \
      --max-model-len 32768 --seed 0 --enable-prefix-caching --enable-prompt-tokens-details \
      --generation-config vllm ${VLLM_EXTRA:-} > "$OUT/vllm.log" 2>&1 &
  VLLM_PID=$!
  for i in $(seq 1 360); do
    curl -sf http://localhost:8000/v1/models > /dev/null && break
    kill -0 $VLLM_PID 2>/dev/null || break; sleep 5
  done
  if ! curl -sf http://localhost:8000/v1/models > /dev/null; then
    tail -30 "$OUT/vllm.log"; echo "=== $name: vLLM did not start" >&2; kill $VLLM_PID 2>/dev/null; continue
  fi
  # shellcheck disable=SC2086
  python3 "$CODE_DIR/scripts/run_concurrent.py" --tasks "$TASKS" --db-dir "$BIRD_DIR/duckdb" \
      --model "$MODEL" --dbs "$DBS" --split "$SPLIT" --use-evidence --db-threads 2 --out "$OUT" $rest \
      2> "$OUT/run.log"
  RC=$?
  kill $VLLM_PID 2>/dev/null; wait $VLLM_PID 2>/dev/null
  python3 "$CODE_DIR/scripts/score.py" --run "$OUT" --db-dir "$BIRD_DIR/duckdb" --parity "$BIRD_DIR/parity.json"
  [ $RC -eq 0 ] || echo "=== $name exited $RC, see $OUT/run.log and $OUT/errors.jsonl" >&2
done
RUN_DIRS=$(for d in "$RUNS_DIR"/*/; do [ -f "$d/run_summary.json" ] && echo "${d%/}"; done)
python3 "$CODE_DIR/scripts/summarize_concurrent.py" $RUN_DIRS --out "$RUNS_DIR/summary.md"
echo "=== all done ($(date '+%F %T')); table in $RUNS_DIR/summary.md"
if [ "${POWEROFF:-0}" = "1" ]; then sudo shutdown -h +2; fi
