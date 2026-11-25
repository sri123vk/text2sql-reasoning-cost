#!/bin/bash
# One GPU job: start vLLM, check prefix caching, run the agent for one condition,
# score, characterize, pack. Works on CHTC (inside the vLLM container) and on any
# Linux GPU machine with vLLM installed (scripts/run_all.sh calls it per condition).
# Args: RUN_NAME MECHANISMS EVIDENCE(yes|no) [EXTRA_AGENT_ARGS...]
#   MECHANISMS: none, or names joined with '+', e.g. db_memory+error_hints
# Env:  MODEL         (default Qwen/Qwen2.5-Coder-7B-Instruct)
#       PREFIX_CACHE  1|0  (vLLM automatic prefix caching on/off; scope-1 KV condition)
#       CODE_DIR      (default reasonreuse)   BIRD_DIR (default bird: duckdb/, subset.json, parity.json)
#       RUNS_DIR      (default runs_v3)       HF_HOME  (model cache; keep it on persistent disk)
#       VLLM_EXTRA    extra vllm args, e.g. "--tensor-parallel-size 2 --dtype float16" on 2xT4
#       SPEC          none (default) | ngram | suffix: speculative decoding (lossless at
#                     temperature 0 up to floating-point effects); suffix needs arctic-inference
#       GEN_CONFIG    vllm (default: neutral sampling defaults) | auto (apply the model's
#                     generation_config.json, which for Qwen2.5-Coder adds repetition_penalty 1.1)
set -uo pipefail   # no -e: a harness error must not skip scoring and packing
RUN_NAME=$1; MECHS=$2; EVIDENCE=$3; shift 3; EXTRA=("$@")
if [ "$EVIDENCE" = "yes" ]; then EXTRA+=(--use-evidence); fi
MODEL=${MODEL:-Qwen/Qwen2.5-Coder-7B-Instruct}
PREFIX_CACHE=${PREFIX_CACHE:-1}
CODE_DIR=${CODE_DIR:-reasonreuse}; BIRD_DIR=${BIRD_DIR:-bird}; RUNS_DIR=${RUNS_DIR:-runs_v3}
GEN_CONFIG=${GEN_CONFIG:-vllm}
DUCKDB_VERSION=2.0.0   # must match the version that built the .duckdb files
OUT=$RUNS_DIR/$RUN_NAME
die() { echo "FATAL: $*" >&2; exit 1; }

[ -f reasonreuse.tar.gz ] && [ ! -d "$CODE_DIR" ] && tar xzf reasonreuse.tar.gz
[ -f bird_duckdb.tar.gz ] && [ ! -d "$BIRD_DIR" ] && tar xzf bird_duckdb.tar.gz
export HF_HOME=${HF_HOME:-$PWD/hf_cache}
# FlashInfer's top-k/top-p sampler JIT-compiles with nvcc, which driver-only VMs lack.
# Decoding is greedy (temperature 0), so the sampler kernel never chooses a token.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}
# Once the model is in HF_HOME, don't contact the Hub: a DNS blip on the GCP VM made
# vLLM fail at startup and lost 3 runs (2026-10-31).
if ls "$HF_HOME"/hub/models--*/snapshots/*/config.json >/dev/null 2>&1; then export HF_HUB_OFFLINE=1; fi
if [ ! -w "$(python3 -c 'import site; print(site.getsitepackages()[0])')" ]; then
  export PYTHONUSERBASE=$PWD/pyuser PATH=$PWD/pyuser/bin:$PATH; PIPUSER=--user
fi
python3 -c "import duckdb, sys; sys.exit(duckdb.__version__ != '$DUCKDB_VERSION')" 2>/dev/null \
  || pip install ${PIPUSER:-} -q "duckdb==$DUCKDB_VERSION" || die "cannot install duckdb==$DUCKDB_VERSION"
mkdir -p "$OUT"

# The flag that turns prefix caching off was renamed across vLLM versions: use whichever this one has.
HELP=$(python3 -m vllm.entrypoints.openai.api_server --help=all 2>/dev/null || python3 -m vllm.entrypoints.openai.api_server --help 2>&1)
if [ "$PREFIX_CACHE" = "1" ]; then PC=--enable-prefix-caching
elif grep -q -- "--no-enable-prefix-caching" <<<"$HELP"; then PC=--no-enable-prefix-caching
elif grep -q -- "--disable-prefix-caching" <<<"$HELP"; then PC=--disable-prefix-caching
else die "this vLLM has no flag to turn prefix caching off"; fi
grep -q -- "--enable-prompt-tokens-details" <<<"$HELP" || die "this vLLM has no --enable-prompt-tokens-details"

SPEC=${SPEC:-none}
case "$SPEC" in
  none) SPEC_ARGS=() ;;
  ngram) SPEC_ARGS=(--speculative-config '{"method": "ngram", "num_speculative_tokens": 5, "prompt_lookup_max": 5, "prompt_lookup_min": 2}') ;;
  suffix) python3 -c "import arctic_inference" 2>/dev/null || pip install ${PIPUSER:-} -q arctic-inference \
            || die "cannot install arctic-inference for suffix decoding"
          SPEC_ARGS=(--speculative-config '{"method": "suffix", "num_speculative_tokens": 16}') ;;
  *) die "unknown SPEC=$SPEC" ;;
esac

# The previous run's server must be gone, or it would answer the readiness check below.
for i in $(seq 1 60); do curl -sf http://localhost:8000/v1/models > /dev/null || break; sleep 2; done
curl -sf http://localhost:8000/v1/models > /dev/null && die "port 8000 is still served by an old vLLM"
python3 -m vllm.entrypoints.openai.api_server --model "$MODEL" --port 8000 \
    --max-model-len 32768 --seed 0 $PC --enable-prompt-tokens-details \
    --generation-config "$GEN_CONFIG" ${SPEC_ARGS[@]+"${SPEC_ARGS[@]}"} ${VLLM_EXTRA:-} > "$OUT/vllm.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null; wait $VLLM_PID 2>/dev/null' EXIT
for i in $(seq 1 360); do
  curl -sf http://localhost:8000/v1/models > /dev/null && break
  kill -0 $VLLM_PID 2>/dev/null || break
  sleep 5
done
{ kill -0 $VLLM_PID 2>/dev/null && curl -sf http://localhost:8000/v1/models > /dev/null; } \
  || { tail -50 "$OUT/vllm.log"; die "vLLM did not start"; }

# Sanity check before spending GPU time: the same long prompt twice must give
# cached_tokens > 0 with prefix caching on, and 0 with it off.
python3 - "$MODEL" "$PREFIX_CACHE" > "$OUT/cache_probe.json" <<'EOF' || { cat "$OUT/cache_probe.json"; die "prefix-cache probe failed"; }
import json, sys, urllib.request
model, pc = sys.argv[1], sys.argv[2] == "1"
msg = [{"role": "user", "content": "Repeat the word ok. " + "Context line for the cache probe. " * 150}]
def call():
    body = json.dumps({"model": model, "messages": msg, "max_tokens": 1, "temperature": 0}).encode()
    req = urllib.request.Request("http://localhost:8000/v1/chat/completions", body, {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())["usage"]
first, second = call(), call()
cached = (second.get("prompt_tokens_details") or {}).get("cached_tokens")
ok = cached is not None and ((cached > 0) if pc else (cached == 0))
print(json.dumps({"prefix_cache": pc, "first": first, "second": second, "ok": ok}, indent=1))
sys.exit(0 if ok else 1)
EOF

{ echo "vllm $(python3 -c 'import vllm; print(vllm.__version__)')"; echo "prefix_cache_flag $PC"
  echo "VLLM_USE_FLASHINFER_SAMPLER $VLLM_USE_FLASHINFER_SAMPLER"
  echo "generation_config $GEN_CONFIG"; echo "spec $SPEC ${SPEC_ARGS[*]:-}"; echo "HF_HUB_OFFLINE ${HF_HUB_OFFLINE:-0}"
  echo "code $(cat "$CODE_DIR/REVISION" 2>/dev/null || echo unknown)"
  grep -h "overridden by the model" "$OUT/vllm.log" || echo "no sampling override from generation_config.json"
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader; } > "$OUT/env.txt" 2>&1

# Retry (resume) up to twice while the server is healthy; finished questions are kept.
for attempt in 1 2 3; do
  python3 "$CODE_DIR/scripts/run_agent.py" --tasks "$BIRD_DIR/subset.json" --db-dir "$BIRD_DIR/duckdb" \
      --model "$MODEL" --mechanisms "$MECHS" --out "$OUT" --workers 8 --db-threads 2 ${EXTRA[@]+"${EXTRA[@]}"}
  AGENT_RC=$?
  [ $AGENT_RC -eq 0 ] && break
  { kill -0 $VLLM_PID 2>/dev/null && curl -sf http://localhost:8000/v1/models > /dev/null; } || break
  echo "run_agent exited $AGENT_RC; resuming (attempt $((attempt + 1)))" >&2
done
python3 "$CODE_DIR/scripts/score.py" --run "$OUT" --db-dir "$BIRD_DIR/duckdb" --parity "$BIRD_DIR/parity.json"
python3 "$CODE_DIR/scripts/characterize.py" --run "$OUT" --plots
tar czf "$RUNS_DIR/results_${RUN_NAME}.tar.gz" "$OUT"
[ $AGENT_RC -eq 0 ] || echo "WARNING: run_agent exited $AGENT_RC (see $OUT/errors.jsonl); rerun to retry failed questions" >&2
exit $AGENT_RC
