#!/bin/bash
# Final GPU queue (Dec 2026), from the folder holding reasonreuse/ and bird/:
#   1. bird/fresh_load.json: 628 questions in neither subset.json nor the pre-registered v7 set
#   2. load test, chtc/runs_load.txt -> runs_final/ (table: runs_final/summary.md)
#   3. only with RUN_V7=1: the pre-registered v7 fresh-set confirmation, Srimathi's chtc/runs_v7_fresh.txt
#      exactly as committed in 1f5df0c (docs/preregistration_v7.md) -> runs_v7/
# Stops the VM when done (POWEROFF=1 by default; the disk and results are kept).
#   tmux new -s final;  RUN_V7=0 bash reasonreuse/scripts/run_final.sh 2>&1 | tee final.log
set -uo pipefail
[ -f ~/rr-venv/bin/activate ] && source ~/rr-venv/bin/activate
export HF_HOME=${HF_HOME:-$HOME/hf} VLLM_USE_FLASHINFER_SAMPLER=0
sudo shutdown -c 2>/dev/null; sudo shutdown -h +960 2>/dev/null   # backstop: 16 h
echo "code $(cat reasonreuse/REVISION 2>/dev/null)  RUN_V7=${RUN_V7:-0}  start $(date '+%F %T')"
TASKS_SRC=${TASKS_SRC:-bird/tasks.json}
if [ ! -f bird/fresh_load.json ]; then
  python3 reasonreuse/scripts/make_fresh.py --tasks "$TASKS_SRC" --parity bird/parity.json \
      --exclude bird/subset.json reasonreuse/bird_meta/fresh_v7.json --out bird/fresh_load.json \
      || { echo "FATAL: could not build the load-test question set" >&2; exit 1; }
fi
ALL_DBS=california_schools,card_games,codebase_community,debit_card_specializing,european_football_2,financial,formula_1,student_club,superhero,thrombosis_prediction,toxicology
TASKS=bird/fresh_load.json SPLIT=all DBS=$ALL_DBS RUNS_DIR=runs_final POWEROFF=0 \
  bash reasonreuse/scripts/run_scope3.sh reasonreuse/chtc/runs_load.txt
if [ "${RUN_V7:-0}" = "1" ]; then
  # inputs at the paths the pre-registered run list names (docs/preregistration_v7.md, section 3)
  cp reasonreuse/bird_meta/fresh_v7.json bird/fresh_v7.json
  mkdir -p runs_v5/v5_ugt_probe && cp reasonreuse/results/v5/v5_ugt_probe/taus.json runs_v5/v5_ugt_probe/taus.json
  md5sum bird/fresh_v7.json runs_v5/v5_ugt_probe/taus.json reasonreuse/chtc/runs_v7_fresh.txt
  RUNS_DIR=runs_v7 POWEROFF=0 bash reasonreuse/scripts/run_all.sh reasonreuse/chtc/runs_v7_fresh.txt
fi
echo "=== final queue done ($(date '+%F %T'))"
if [ "${POWEROFF:-1}" = "1" ]; then sudo shutdown -h +2; fi
