#!/bin/bash
# Prepare the BIRD-train corpus on the GPU VM (or any Linux box with >= 100 GB free disk).
# Do NOT run this on the laptop: train.zip is 8.9 GB and the databases are ~30 GB unpacked.
#
#   1. download BIRD train (official: https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip,
#      linked from https://bird-bench.github.io; 8,919,543,554 bytes; resumable)
#   2. unpack it (train.json + the nested train_databases.zip -> <db>/<db>.sqlite)
#   3. get BIRD dev's dev.json for the leakage check (dev.zip, 346 MB, md5 04b4af22...; only
#      dev.json is extracted). Set DEV_JSON=/path/to/dev.json to skip the download.
#   4. convert the SQLite databases to DuckDB 2.0.0 (scripts/prepare_bird.py --method stored_type,
#      the same conversion as dev, see bird_meta/MANIFEST.md)
#   5. gold-SQL parity SQLite vs DuckDB (scripts/check_parity.py)
#   6. task files with the leakage assertion (scripts/make_train_corpus.py): subset.json
#      (train_design / train_calib), subset_k4.json, parity.json, corpus_manifest.json
#   7. MANIFEST.txt with checksums, sizes and versions
#
# Usage, from the folder that holds reasonreuse/ (the code) and rr-venv:
#   source ~/rr-venv/bin/activate
#   bash reasonreuse/scripts/prepare_bird_train.sh
# Env: CODE_DIR (reasonreuse)  RAW (bird_train_raw: downloads + SQLite)  OUT (bird_train: BIRD_DIR
#      for the runs; the sampled runs pass --tasks bird_train/subset_k4.json)  DEV_JSON (optional)  WORKERS (nproc)
#      KEEP_ZIP=1 keeps train.zip; KEEP_SQLITE=0 deletes the SQLite files after parity (~30 GB)
#      PARITY_TIMEOUT (60 s per gold query)  CORPUS_ARGS (extra make_train_corpus.py arguments)
# Every step is skipped when its output exists, so a rerun resumes.
set -euo pipefail
CODE_DIR=${CODE_DIR:-reasonreuse}
RAW=${RAW:-bird_train_raw}; OUT=${OUT:-bird_train}
WORKERS=${WORKERS:-$(nproc)}; PARITY_TIMEOUT=${PARITY_TIMEOUT:-60}
KEEP_ZIP=${KEEP_ZIP:-0}; KEEP_SQLITE=${KEEP_SQLITE:-1}
TRAIN_URL=https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip
TRAIN_BYTES=8919543554
DEV_URL=https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip
DEV_MD5=04b4af221c9186361f09b16abfd917ec
DUCKDB_VERSION=2.0.0
die() { echo "FATAL: $*" >&2; exit 1; }
log() { echo "=== $* ($(date '+%F %T'))"; }

[ -f "$CODE_DIR/scripts/prepare_bird.py" ] || die "run from the folder holding $CODE_DIR/"
command -v unzip >/dev/null || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q unzip
python3 -c "import duckdb, sys; sys.exit(duckdb.__version__ != '$DUCKDB_VERSION')" \
  || die "duckdb==$DUCKDB_VERSION required (run_job.sh checks the version that built the files)"
python3 -c "import sqlglot" 2>/dev/null || echo "WARNING: sqlglot missing: no transpiled parity retries" >&2
mkdir -p "$RAW" "$OUT"
FREE_GB=$(df -BG --output=avail . | tail -1 | tr -dc 0-9)
NEED_GB=$([ -d "$RAW/train_databases" ] && echo 25 || echo 90)
[ "$FREE_GB" -ge "$NEED_GB" ] || die "need >= ${NEED_GB} GB free here, have ${FREE_GB} GB"

# 1. download (resumable)
if [ ! -d "$RAW/train_databases" ]; then
  log "download train.zip"
  curl -fL --retry 10 --retry-delay 10 -C - -o "$RAW/train.zip" "$TRAIN_URL" \
    || { [ "$(stat -c %s "$RAW/train.zip" 2>/dev/null || echo 0)" = "$TRAIN_BYTES" ] || die "download failed"; }
  [ "$(stat -c %s "$RAW/train.zip")" = "$TRAIN_BYTES" ] || die "train.zip has the wrong size (expected $TRAIN_BYTES)"
  sha256sum "$RAW/train.zip" | tee "$RAW/train.zip.sha256"

  # 2. unpack: train/train.json, train/train_databases.zip (nested) -> train_databases/<db>/<db>.sqlite
  log "unzip train.zip"
  mkdir -p "$RAW/unz"
  unzip -q -o "$RAW/train.zip" -d "$RAW/unz"
  TJ=$(find "$RAW/unz" -name train.json | head -1); [ -n "$TJ" ] || die "no train.json in train.zip"
  cp "$TJ" "$RAW/train.json"
  NZ=$(find "$RAW/unz" -name 'train_databases.zip' | head -1)
  if [ -n "$NZ" ]; then
    log "unzip train_databases.zip"
    unzip -q -o "$NZ" -d "$RAW/dbz"; rm -f "$NZ"
    SRC=$(find "$RAW/dbz" -maxdepth 2 -type d -name train_databases | head -1)
  else
    SRC=$(find "$RAW/unz" -type d -name train_databases | head -1)
  fi
  [ -n "$SRC" ] || die "no train_databases/ in the archive"
  mv "$SRC" "$RAW/train_databases"
  rm -rf "$RAW/unz" "$RAW/dbz"
  [ "$KEEP_ZIP" = "1" ] || rm -f "$RAW/train.zip"
fi
N_DB=$(find "$RAW/train_databases" -name '*.sqlite' | wc -l)
python3 - "$RAW/train.json" "$N_DB" <<'EOF'
import json, sys
t = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"train.json: {len(t)} questions on {len({r['db_id'] for r in t})} databases; {sys.argv[2]} .sqlite files")
EOF

# 3. dev.json for the leakage check
if [ -z "${DEV_JSON:-}" ]; then
  DEV_JSON=$RAW/dev.json
  if [ ! -f "$DEV_JSON" ]; then
    log "download dev.zip (for dev.json only)"
    curl -fL --retry 10 -C - -o "$RAW/dev.zip" "$DEV_URL"
    [ "$(md5sum "$RAW/dev.zip" | cut -d' ' -f1)" = "$DEV_MD5" ] || die "dev.zip md5 mismatch"
    unzip -p "$RAW/dev.zip" '*/dev.json' > "$DEV_JSON" 2>/dev/null || unzip -p "$RAW/dev.zip" 'dev.json' > "$DEV_JSON"
    rm -f "$RAW/dev.zip"
  fi
fi
[ -s "$DEV_JSON" ] || die "no dev.json at $DEV_JSON"

# 4. SQLite -> DuckDB (tasks.json, duckdb/, prepare_log.json in $OUT)
if [ ! -f "$OUT/prepare_log.json" ]; then
  log "convert to DuckDB"
  python3 "$CODE_DIR/scripts/prepare_bird.py" --bird-dir "$RAW" --out-dir "$OUT" \
      --json train.json --db-subdir train_databases --method stored_type 2>&1 | tee "$OUT/prepare.log"
fi

# 5. gold parity
if [ ! -f "$OUT/parity_raw.json" ]; then
  log "parity check ($WORKERS workers, ${PARITY_TIMEOUT}s per query)"
  python3 "$CODE_DIR/scripts/check_parity.py" --tasks "$OUT/tasks.json" --sqlite-dir "$RAW/train_databases" \
      --target-dir "$OUT/duckdb" --out "$OUT/parity_raw.json" --workers "$WORKERS" \
      --timeout "$PARITY_TIMEOUT" | tee "$OUT/parity_summary.json"
fi

# 6. task files + leakage assertion (exits non-zero on any leak)
log "make_train_corpus"
python3 "$CODE_DIR/scripts/make_train_corpus.py" --tasks "$OUT/tasks.json" --parity "$OUT/parity_raw.json" \
    --dev-json "$DEV_JSON" --out-dir "$OUT" ${CORPUS_ARGS:-}

[ "$KEEP_SQLITE" = "1" ] || { log "delete SQLite files"; rm -rf "$RAW/train_databases"; }

# 7. manifest
{
  echo "BIRD train corpus, built $(date -u '+%F %T') UTC on $(hostname)"
  echo "source $TRAIN_URL ($TRAIN_BYTES bytes); $(cat "$RAW/train.zip.sha256" 2>/dev/null || echo 'sha256 in an earlier run')"
  echo "code $(cat "$CODE_DIR/REVISION" 2>/dev/null || git -C "$CODE_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "duckdb $(python3 -c 'import duckdb; print(duckdb.__version__)')  sqlglot $(python3 -c 'import sqlglot; print(sqlglot.__version__)' 2>/dev/null || echo none)"
  echo "duckdb dir size $(du -sh "$OUT/duckdb" | cut -f1)"
  for f in tasks.json parity_raw.json subset.json subset_k4.json parity.json; do echo "$f $(md5sum "$OUT/$f" | cut -d' ' -f1)"; done
  python3 -c "import json; m = json.load(open('$OUT/corpus_manifest.json')); print(json.dumps({k: m[k] for k in ('parity_status', 'corpus_questions', 'corpus_databases', 'by_split', 'by_difficulty', 'k4_questions')}))"
} | tee "$OUT/MANIFEST.txt"
log "done: BIRD_DIR=$OUT (chtc/runs_v7_train.txt)"
