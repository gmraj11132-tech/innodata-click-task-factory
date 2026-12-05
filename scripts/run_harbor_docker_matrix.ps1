# Execute the full Innodata AI Hackathon Harbor v0.25.x Docker validation matrix on Windows
# Requires: Docker Desktop running + `harbor==0.25.*` on PATH
param(
    [string]$OutDir = ".\harbor_jobs"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Get-ChildItem -Path ".\generated_tasks" -Directory | Sort-Object Name | ForEach-Object {
    $taskDir = $_.FullName
    $taskName = $_.Name
    Write-Host "=== Linting $taskName ===" -ForegroundColor Cyan
    harbor lint $taskDir

    Write-Host "=== Running Baseline (nop) for $taskName (expected reward: 0.0) ===" -ForegroundColor Yellow
    harbor run -p $taskDir -a nop -k 1 -o "$OutDir\$taskName-nop" --no-delete -y

    Write-Host "=== Running Reference (oracle) for $taskName (expected reward: 1.0) ===" -ForegroundColor Green
    harbor run -p $taskDir -a oracle -k 1 -o "$OutDir\$taskName-oracle" --no-delete -y
}

Write-Host "All 5 Harbor tasks completed Docker nop & oracle matrix!" -ForegroundColor Green
