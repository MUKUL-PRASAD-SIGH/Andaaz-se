$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param(
        [string]$Label,
        [scriptblock]$Command
    )
    Write-Host "==> $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

Invoke-Checked "Running Ruff lint check" {
    .\.venv\Scripts\ruff.exe check packages services tests
}

Invoke-Checked "Running Ruff format check" {
    .\.venv\Scripts\ruff.exe format --check packages services tests
}

Invoke-Checked "Running Mypy strict type check" {
    .\.venv\Scripts\mypy.exe packages/shared/python services/processor services/api
}

Invoke-Checked "Running Pytest suite" {
    .\.venv\Scripts\python.exe -m pytest
}

Invoke-Checked "Running TypeScript contract typecheck" {
    Push-Location "packages/shared"
    try {
        npm run typecheck
    }
    finally {
        Pop-Location
    }
}

Write-Host "==> All P3 verification checks passed!"
