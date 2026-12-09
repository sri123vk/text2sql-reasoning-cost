#!/bin/bash
# Run as root. Arg 1: vm1 or vm2. Waits for the current batch (tmux v9 or v10), then runs the v11 batch, then powers off.
VM=$1; U=${RUN_USER:?set RUN_USER}; H=/home/$U
cd $H && rm -rf reasonreuse_v11 && tar xzf /tmp/reasonreuse_v11.tar.gz && cp /tmp/REVISION_v11 reasonreuse_v11/REVISION && chown -R $U:$U reasonreuse_v11
if [ "$VM" = vm1 ]; then WAIT=v9; else WAIT=v10; fi
cat > $H/run_v11.sh <<EOF
#!/bin/bash
source ~/rr-venv/bin/activate
cd ~
while tmux has-session -t $WAIT 2>/dev/null; do sleep 15; done
sudo shutdown -c 2>/dev/null; sudo shutdown -h +240
echo "v11 ($VM) start \$(date -Is)"
export VLLM_USE_FLASHINFER_SAMPLER=0 HF_HOME=~/hf HF_HUB_OFFLINE=1 CODE_DIR=reasonreuse_v11 BIRD_DIR=bird POWEROFF=0
export VLLM_EXTRA='--speculative-config {"method":"ngram","num_speculative_tokens":5,"prompt_lookup_max":5,"prompt_lookup_min":2}'
if [ "$VM" = vm1 ]; then
  sed 's#reasonreuse/chtc/run_job.sh#reasonreuse_v11/chtc/run_job.sh#' reasonreuse_v11/scripts/run_all.sh > /tmp/run_all_v11.sh
  RUNS_DIR=runs_v11 VLLM_EXTRA= bash /tmp/run_all_v11.sh reasonreuse_v11/chtc/runs_v11_best.txt
  RUNS_DIR=runs_v11/concurrent bash reasonreuse_v11/scripts/run_scope3.sh reasonreuse_v11/chtc/runs_v11_concurrent_nothink.txt
else
  sed 's#scripts/run_concurrent.py#scripts/run_concurrent_txn.py#' reasonreuse_v11/scripts/run_scope3.sh > /tmp/run_txn_v11.sh
  RUNS_DIR=runs_v11/txn bash /tmp/run_txn_v11.sh reasonreuse_v11/chtc/runs_v11_txn_nothink.txt
fi
echo "v11 ($VM) done \$(date -Is)"
sudo shutdown -h +2
EOF
chown $U:$U $H/run_v11.sh
sudo -iu $U tmux kill-session -t v11 2>/dev/null || true
sudo -iu $U tmux new-session -d -s v11 "bash $H/run_v11.sh > $H/run_v11.log 2>&1"
sleep 2; sudo -iu $U tmux ls
