#!/bin/bash
# Run every condition in chtc/runs.txt, one after another, on one GPU machine
# (cloud VM, Kaggle, lab server). Each condition restarts vLLM, so every run
# starts with a cold prefix cache. Finished questions are skipped on a rerun.
# Usage (from the folder holding reasonreuse/ and bird/):
#   HF_HOME=/path/on/persistent/disk bash reasonreuse/scripts/run_all.sh [runs.txt]
RUNS=${1:-reasonreuse/chtc/runs.txt}
# Line format: name, mechanisms, prefix_cache, evidence[, spec[, extra agent args]]
#   spec: none | ngram | suffix (speculative decoding preset, see chtc/run_job.sh)
grep -v '^\s*\(#\|$\)' "$RUNS" | while IFS=',' read -r name mechs pc ev spec extra; do
  name=$(echo $name); mechs=$(echo $mechs); pc=$(echo $pc); ev=$(echo $ev); spec=$(echo ${spec:-none})
  echo "=== $name ($(date '+%F %T')) spec=$spec extra=$extra"
  # $extra is split on spaces on purpose (agent arguments)
  SPEC=$spec PREFIX_CACHE=$pc bash reasonreuse/chtc/run_job.sh "$name" "$mechs" "$ev" $extra < /dev/null \
    || echo "=== $name finished with errors, see ${RUNS_DIR:-runs_v3}/$name" >&2
done
echo "=== all done ($(date '+%F %T'))"
# POWEROFF=1: stop the VM when finished so it stops billing (the disk and results stay).
if [ "${POWEROFF:-0}" = "1" ]; then sudo shutdown -h +2; fi
