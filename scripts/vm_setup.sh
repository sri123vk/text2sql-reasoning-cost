#!/bin/bash
# One-time setup on a Linux GPU VM (e.g. Google Cloud g2-standard-8 with an L4).
# Run from the folder holding reasonreuse.tar.gz and bird_duckdb.tar.gz:
#   tar xzf reasonreuse.tar.gz && bash reasonreuse/scripts/vm_setup.sh
# Then: source ~/rr-venv/bin/activate and run the pilot / run_all (README).
set -euo pipefail
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader \
  || { echo "no GPU driver yet: wait a few minutes after first boot, then rerun" >&2; exit 1; }
[ -d bird ] || tar xzf bird_duckdb.tar.gz
# Triton compiles a small C helper at vLLM startup: needs Python.h and gcc.
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv python3-dev build-essential
python3 -m venv ~/rr-venv
source ~/rr-venv/bin/activate
pip install -q --upgrade pip
pip install -q "vllm==0.31.0" "duckdb==2.0.0" "matplotlib==3.11.2" "sqlglot==30.25.0"
python -c "import vllm, duckdb; print('vllm', vllm.__version__, '| duckdb', duckdb.__version__)"

# Pilot set: 30 design questions (seed 0), BIRD order kept, same databases and parity file.
mkdir -p bird_pilot
ln -sfn "$PWD/bird/duckdb" bird_pilot/duckdb
ln -sf "$PWD/bird/parity.json" bird_pilot/parity.json
python - <<'EOF'
import json, random
tasks = json.load(open("bird/subset.json", encoding="utf-8"))
design = [t for t in tasks if t["split"] == "design"]
pick = {t["question_id"] for t in random.Random(0).sample(design, 30)}
pilot = [t for t in tasks if t["question_id"] in pick]
json.dump(pilot, open("bird_pilot/subset.json", "w", encoding="utf-8"), indent=1)
print(f"pilot: {len(pilot)} design questions on {len({t['db_id'] for t in pilot})} databases")
EOF
mkdir -p ~/hf
echo "setup done"
