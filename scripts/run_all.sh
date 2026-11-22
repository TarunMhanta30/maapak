#!/usr/bin/env bash
# JAAL: everything that needs the OpenRouter key (Linux/macOS). See scripts/run_all.ps1 for Windows.
#   export OPENROUTER_API_KEY=...   then   bash scripts/run_all.sh [--skip-pilots]
set -euo pipefail
: "${OPENROUTER_API_KEY:?set OPENROUTER_API_KEY first}"
docker build -t jaal .
run=(docker run --rm -e OPENROUTER_API_KEY -v "$PWD:/app" jaal)
if [[ "${1:-}" != "--skip-pilots" ]]; then
  "${run[@]}" pilot --spec configs/pilot1.json --name pilot1
  "${run[@]}" pilot --spec configs/pilot2.json --name pilot2
fi
"${run[@]}" eval --tasks tasks/final --out results/final --title "Final results"
"${run[@]}" eval --tasks tasks/final --out results/side/blind --blind --title "Blind baseline (no image)"
"${run[@]}" readme
"${run[@]}" slides
"${run[@]}" site
"${run[@]}" check
