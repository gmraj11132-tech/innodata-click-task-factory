#!/usr/bin/env bash
# Execute the full Innodata AI Hackathon Harbor v0.25.x Docker validation matrix
# Requires: Docker daemon running + `pip install "harbor==0.25.*"`
set -euo pipefail

OUT_DIR="${1:-./harbor_jobs}"
mkdir -p "$OUT_DIR"

for task_dir in generated_tasks/*; do
  [ -d "$task_dir" ] || continue
  task_name="$(basename "$task_dir")"
  echo "=== Linting $task_name ==="
  harbor lint "$task_dir"

  echo "=== Running Baseline (nop) for $task_name (expected reward: 0.0) ==="
  harbor run -p "$task_dir" -a nop -k 1 -o "$OUT_DIR/${task_name}-nop" --no-delete -y

  echo "=== Running Reference (oracle) for $task_name (expected reward: 1.0) ==="
  harbor run -p "$task_dir" -a oracle -k 1 -o "$OUT_DIR/${task_name}-oracle" --no-delete -y
done

echo "All 5 Harbor tasks completed Docker nop & oracle matrix!"
