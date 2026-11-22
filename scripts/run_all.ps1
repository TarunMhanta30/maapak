# JAAL: everything that needs the organisers' OpenRouter key, run on Windows PowerShell with Docker Desktop.
# Usage (from the repository folder):
#   $env:OPENROUTER_API_KEY = "<key from the hackathon dashboard>"
#   .\scripts\run_all.ps1            # pilots, final evaluation, README/slides/site refresh, format check
#   .\scripts\run_all.ps1 -SkipPilots
param([switch]$SkipPilots)
$ErrorActionPreference = "Stop"
if (-not $env:OPENROUTER_API_KEY) { throw "Set `$env:OPENROUTER_API_KEY first (the key is never stored in the repo)." }

docker build -t jaal .
# The repository is mounted at /app, so every output lands in this folder, rendered exactly as in the judges' container.
$run = @("run", "--rm", "-e", "OPENROUTER_API_KEY", "-v", "${PWD}:/app", "jaal")

if (-not $SkipPilots) {
    Write-Host "== Pilot 1: every template at difficulty 1, 2, 3 =="
    docker @run pilot --spec configs/pilot1.json --name pilot1
    Write-Host "Read results/pilots/pilot1/summary.md before going on (which templates were too easy?)."
    Write-Host "== Pilot 2: difficulty 3 only =="
    docker @run pilot --spec configs/pilot2.json --name pilot2
}

Write-Host "== Reported evaluation: tasks/final, both models =="
docker @run eval --tasks tasks/final --out results/final --title "Final results"

Write-Host "== Blind baseline (question without the image), kept apart from the reported numbers =="
docker @run eval --tasks tasks/final --out results/side/blind --blind --title "Blind baseline (no image)"

Write-Host "== Refresh README tables, slides and demo page =="
docker @run readme
docker @run slides
docker @run site

Write-Host "== Organisers' format checker (must show 0 FAIL) =="
docker @run check
