#!/bin/bash
# Queue used on the Spot L4 VM (Dec 2-3, 2026), from the folder holding reasonreuse/, bird/ and runs_final/.
# 1. load-test controls (chtc/runs_load_controls.txt; finished runs are skipped)
# 2. the v7 runs not yet finished (finished runs are skipped without starting vLLM)
# Restart-safe: started at boot by an @reboot crontab line, because the Spot VM was reclaimed several times.
set -uo pipefail
cd ~/work
source ~/rr-venv/bin/activate
export HF_HOME=$HOME/hf VLLM_USE_FLASHINFER_SAMPLER=0
sudo shutdown -c 2>/dev/null
echo "=== extra4 start ($(date '+%F %T'))"
ALL_DBS=california_schools,card_games,codebase_community,debit_card_specializing,european_football_2,financial,formula_1,student_club,superhero,thrombosis_prediction,toxicology
TASKS=bird/fresh_load.json SPLIT=all DBS=$ALL_DBS RUNS_DIR=runs_final POWEROFF=0 \
  bash reasonreuse/scripts/run_scope3.sh reasonreuse/chtc/runs_load_controls.txt
echo "=== load controls done ($(date '+%F %T'))"
grep -E '^v7_.*_o[0-2],' reasonreuse/chtc/runs_v7_fresh.txt | while IFS=, read -r name rest; do
  [ -f "runs_v7/$name/scored.jsonl" ] || echo "$name,$rest"; done > v7_pending.txt
echo "v7 runs still to do: $(wc -l < v7_pending.txt)"
[ -s v7_pending.txt ] && RUNS_DIR=runs_v7 POWEROFF=0 bash reasonreuse/scripts/run_all.sh v7_pending.txt
echo "=== extra queue done ($(date '+%F %T'))"
