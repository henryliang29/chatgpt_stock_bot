$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath ".\config.json")) {
    Copy-Item -LiteralPath ".\config.example.json" -Destination ".\config.json"
    Write-Host "Created config.json from config.example.json"
}

python -m prediction_bot.dashboard --config config.json
