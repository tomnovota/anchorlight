#!/usr/bin/env bash
# Re-generate every file in results/ from data/ (order matters).
set -euo pipefail
cd "$(dirname "$0")"
python3 src/catalogue.py
python3 src/mentions.py
python3 src/checks.py
python3 src/report_quality.py > /dev/null
python3 src/cost.py > /dev/null
python3 src/retrieval.py > /dev/null
python3 src/extra_checks.py > /dev/null
python3 src/bootstrap.py > /dev/null
python3 src/design_cost.py > /dev/null
python3 src/prototype.py > /dev/null
echo "results/ regenerated:"; ls results/
