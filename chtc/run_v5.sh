#!/bin/bash
# v5 on one GPU VM, from the folder holding reasonreuse_v5/ (this code), bird/, rr-venv/:
#   1. UGT probe run on the design split (chtc/runs_v5a.txt)
#   2. thresholds fixed by scripts/calibrate_ugt.py (design questions only)
#   3. main and repeat runs (chtc/runs_v5b.txt)
# Waits first for an earlier queue (WAIT_LOG) to finish, and cancels its power-off.
source ~/rr-venv/bin/activate
cd ~
if [ -n "${WAIT_LOG:-}" ]; then
  until grep -q "=== all done" "$WAIT_LOG" 2>/dev/null; do sleep 20; done
fi
sudo shutdown -c 2>/dev/null; sudo shutdown -h +900   # backstop: 15 h
export VLLM_USE_FLASHINFER_SAMPLER=0 HF_HOME=~/hf RUNS_DIR=runs_v5 POWEROFF=0 CODE_DIR=reasonreuse_v5
echo "code $(cat reasonreuse_v5/REVISION)"
# run_all.sh calls reasonreuse/chtc/run_job.sh: point it at this code
sed 's#reasonreuse/chtc/run_job.sh#reasonreuse_v5/chtc/run_job.sh#' reasonreuse_v5/scripts/run_all.sh > /tmp/run_all_v5.sh
bash /tmp/run_all_v5.sh reasonreuse_v5/chtc/runs_v5a.txt
python3 reasonreuse_v5/scripts/calibrate_ugt.py runs_v5/v5_ugt_probe --agree 0.95 --out runs_v5/v5_ugt_probe/taus.json \
  || { echo "FATAL: calibration failed"; sudo shutdown -h +2; exit 1; }
POWEROFF=1 bash /tmp/run_all_v5.sh reasonreuse_v5/chtc/runs_v5b.txt
