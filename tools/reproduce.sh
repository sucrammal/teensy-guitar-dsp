#!/usr/bin/env bash
# Regenerate every table and figure in report/report.pdf.
#   bash tools/reproduce.sh
# Printed output goes to results/, figures to figs/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results figs
PY=${PYTHON:-python3}

$PY tools/analyze_tuner.py   | tee results/tuner_logs.txt
$PY tools/tuner_model.py     | tee results/tuner_model.txt
$PY tools/tuner_figs.py      | tee results/tuner_octave.txt
$PY tools/guitar_real.py     | tee results/guitar_clip.txt
$PY tools/design_filters.py  | sed "s|$PWD/||" | tee results/filter.txt
$PY tools/simulate_drive.py  | tee results/drive.txt
if command -v g++ >/dev/null; then
  $PY tools/host_test/run.py | tee results/host_test.txt
else
  echo "g++ not found: skipping tools/host_test/run.py"
fi
