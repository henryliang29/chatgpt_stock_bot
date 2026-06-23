# Prediction Market Speed Bot

Small-position prediction-market bot for event and sports markets. It defaults to paper trading, scans active Polymarket events, buys small positions when a simple momentum/liquidity signal appears, and exits as soon as the configured profit target or stop loss is hit.

This is trading software, not financial advice. Prediction markets and sports/event wagering are regulated differently by location. Keep `mode` set to `paper` until you have confirmed the platform is available to you, funded the correct wallet, and reviewed the exchange rules.

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\run.ps1
```

Open `http://127.0.0.1:8080` to watch the bot in real time. The bot logs every simulated buy/sell to `trades.jsonl`.

If PowerShell blocks local scripts on your machine, run this from the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

If you only want the terminal bot without the UI, run:

```powershell
python -m prediction_bot --config config.json
```

## Configuration

Edit `config.json`:

- `mode`: `paper` or `live`. Live mode is intentionally blocked until a broker adapter is wired to a signed exchange client.
- `stake_usd`: size per entry. Keep this small.
- `profit_target_pct`: sell once the current sell price is at least this much above entry.
- `stop_loss_pct`: protective exit below entry.
- `poll_interval_ms`: quote refresh interval.
- `keywords`: event text to include, such as `nba`, `nfl`, `mlb`, `ufc`, `election`, `fed`.
- `tag_ids`: optional Polymarket tag IDs. Leave empty to use keyword filtering.

## Current Strategy

The default strategy is intentionally simple and fast:

1. Pull active, open events sorted by 24-hour volume.
2. Flatten tradable outcome tokens.
3. Batch fetch BUY and SELL prices from the CLOB API.
4. Enter when price is between configured bounds and short-window momentum clears `min_momentum_pct`.
5. Exit immediately when profit target, stop loss, or max hold time is reached.

The important knobs live in `config.example.json`.

## Live Trading

Polymarket trading requires authenticated CLOB orders signed through an official client. The public docs describe three APIs: Gamma for discovery, Data for user data, and CLOB for orderbook, pricing, and trading; trading endpoints require authentication. This project keeps live execution behind `LiveBroker` so it is hard to accidentally place real orders while testing.

To enable live trading, implement `LiveBroker` in `prediction_bot/brokers.py` using the official Polymarket SDK and your wallet configuration, then change `mode` to `live`.
