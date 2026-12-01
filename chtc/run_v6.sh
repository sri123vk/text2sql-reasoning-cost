#!/bin/bash
# v6 on one GPU VM, from the folder holding reasonreuse_v6/ (this code), bird/, rr-venv/, runs_v5/:
#   chtc/runs_v6.txt (run_agent conditions), then chtc/runs_s6.txt (concurrent shared-board runs).
source ~/rr-venv/bin/activate
cd ~
sudo shutdown -c 2>/dev/null; sudo shutdown -h +900   # backstop: 15 h
export VLLM_USE_FLASHINFER_SAMPLER=0 HF_HOME=~/hf CODE_DIR=reasonreuse_v6
echo "code $(cat reasonreuse_v6/REVISION)"
sed 's#reasonreuse/chtc/run_job.sh#reasonreuse_v6/chtc/run_job.sh#' reasonreuse_v6/scripts/run_all.sh > /tmp/run_all_v6.sh
RUNS_DIR=runs_v6 POWEROFF=0 bash /tmp/run_all_v6.sh reasonreuse_v6/chtc/runs_v6.txt
RUNS_DIR=runs_s6 POWEROFF=1 bash reasonreuse_v6/scripts/run_scope3.sh reasonreuse_v6/chtc/runs_s6.txt
