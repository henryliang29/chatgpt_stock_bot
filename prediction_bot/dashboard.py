from __future__ import annotations

import argparse
import asyncio
import json
from collections import deque
from dataclasses import asdict
from time import time
from typing import Any

from aiohttp import web

from .bot import SpeedBot
from .config import BotConfig


class DashboardState:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.started_at = time()
        self.status = "starting"
        self.last_error = ""
        self.token_count = 0
        self.quote_count = 0
        self.quotes: list[dict[str, Any]] = []
        self.positions: list[dict[str, Any]] = []
        self.trades: deque[dict[str, Any]] = deque(maxlen=100)
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self.subscribers: set[asyncio.Queue[str]] = set()

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        now = time()
        if event_type == "status":
            self.status = str(payload.get("message") or "running")
        elif event_type == "error":
            self.status = "connection issue"
            self.last_error = str(payload.get("message") or "")
        elif event_type == "discovery":
            self.status = "tracking markets"
            self.token_count = int(payload.get("token_count") or 0)
        elif event_type == "quotes":
            self.status = "streaming quotes"
            self.quote_count = int(payload.get("quote_count") or 0)
            self.quotes = list(payload.get("quotes") or [])
            self.positions = list(payload.get("positions") or [])
        elif event_type == "trade":
            trade = dict(payload.get("trade") or {})
            if trade:
                self.trades.appendleft(trade)
            self.positions = list(payload.get("positions") or self.positions)

        event = {"type": event_type, "payload": payload, "time": now}
        self.events.appendleft(event)
        message = f"data: {json.dumps(self.snapshot(), separators=(',', ':'))}\n\n"
        stale: list[asyncio.Queue[str]] = []
        for queue in self.subscribers:
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                stale.append(queue)
        for queue in stale:
            self.subscribers.discard(queue)

    def snapshot(self) -> dict[str, Any]:
        return {
            "config": {
                "mode": self.config.mode,
                "stake_usd": self.config.stake_usd,
                "profit_target_pct": self.config.profit_target_pct,
                "stop_loss_pct": self.config.stop_loss_pct,
                "poll_interval_ms": self.config.poll_interval_ms,
                "max_open_positions": self.config.max_open_positions,
            },
            "status": self.status,
            "last_error": self.last_error,
            "uptime_seconds": int(time() - self.started_at),
            "token_count": self.token_count,
            "quote_count": self.quote_count,
            "quotes": self.quotes,
            "positions": self.positions,
            "trades": list(self.trades),
            "events": list(self.events)[:30],
        }


async def index(_: web.Request) -> web.Response:
    return web.Response(text=HTML, content_type="text/html")


async def state(request: web.Request) -> web.Response:
    dashboard: DashboardState = request.app["dashboard"]
    return web.json_response(dashboard.snapshot())


async def events(request: web.Request) -> web.StreamResponse:
    dashboard: DashboardState = request.app["dashboard"]
    queue: asyncio.Queue[str] = asyncio.Queue(maxsize=20)
    dashboard.subscribers.add(queue)

    response = web.StreamResponse(
        status=200,
        reason="OK",
        headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
    await response.prepare(request)
    await response.write(f"data: {json.dumps(dashboard.snapshot(), separators=(',', ':'))}\n\n".encode())
    try:
        while True:
            message = await queue.get()
            await response.write(message.encode())
    except (asyncio.CancelledError, ConnectionResetError):
        raise
    finally:
        dashboard.subscribers.discard(queue)
    return response


async def start_bot(app: web.Application) -> None:
    dashboard: DashboardState = app["dashboard"]
    bot = SpeedBot(dashboard.config, on_event=dashboard.publish)
    app["bot_task"] = asyncio.create_task(bot.run())


async def stop_bot(app: web.Application) -> None:
    task: asyncio.Task | None = app.get("bot_task")
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


def create_app(config: BotConfig) -> web.Application:
    app = web.Application()
    app["dashboard"] = DashboardState(config)
    app.router.add_get("/", index)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/events", events)
    app.on_startup.append(start_bot)
    app.on_cleanup.append(stop_bot)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the prediction bot with a live web UI")
    parser.add_argument("--config", default="config.json", help="Path to JSON config")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    config = BotConfig.from_file(args.config)
    print(f"dashboard: http://{args.host}:{args.port}", flush=True)
    web.run_app(create_app(config), host=args.host, port=args.port)


HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Prediction Market Bot</title>
  <style>
    :root {
      --bg: #f7f8fb;
      --panel: #ffffff;
      --ink: #18202f;
      --muted: #687386;
      --line: #dce2ea;
      --green: #167a4a;
      --red: #b53a37;
      --blue: #275d9f;
      --amber: #9a680c;
      --shadow: 0 10px 24px rgba(24, 32, 47, 0.08);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font: 14px/1.45 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 18px 22px;
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      position: sticky;
      top: 0;
      z-index: 5;
    }
    h1 {
      margin: 0;
      font-size: 20px;
      font-weight: 700;
      letter-spacing: 0;
    }
    main {
      max-width: 1440px;
      margin: 0 auto;
      padding: 18px;
    }
    .status {
      display: flex;
      align-items: center;
      gap: 10px;
      color: var(--muted);
      white-space: nowrap;
    }
    .dot {
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--green);
      box-shadow: 0 0 0 4px rgba(22, 122, 74, 0.12);
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .metric, section {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
    }
    .metric {
      padding: 14px;
      min-height: 78px;
    }
    .metric span {
      display: block;
      color: var(--muted);
      font-size: 12px;
    }
    .metric strong {
      display: block;
      margin-top: 6px;
      font-size: 22px;
    }
    .layout {
      display: grid;
      grid-template-columns: minmax(0, 1.6fr) minmax(320px, 0.8fr);
      gap: 16px;
    }
    section {
      overflow: hidden;
      margin-bottom: 16px;
    }
    section h2 {
      margin: 0;
      padding: 13px 14px;
      font-size: 15px;
      border-bottom: 1px solid var(--line);
      background: #fbfcfe;
    }
    table {
      width: 100%;
      border-collapse: collapse;
    }
    th, td {
      padding: 10px 12px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }
    th {
      color: var(--muted);
      font-size: 12px;
      font-weight: 650;
      background: #fbfcfe;
    }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    .label {
      max-width: 560px;
      overflow-wrap: anywhere;
    }
    .muted { color: var(--muted); }
    .pos { color: var(--green); font-weight: 700; }
    .neg { color: var(--red); font-weight: 700; }
    .buy { color: var(--blue); font-weight: 700; }
    .sell { color: var(--amber); font-weight: 700; }
    .empty {
      padding: 20px 14px;
      color: var(--muted);
    }
    .log {
      padding: 10px 14px;
      max-height: 360px;
      overflow: auto;
    }
    .log-row {
      padding: 9px 0;
      border-bottom: 1px solid var(--line);
    }
    .log-row:last-child { border-bottom: 0; }
    .error {
      margin-bottom: 16px;
      padding: 12px 14px;
      border: 1px solid #e6b7b4;
      border-radius: 8px;
      color: #7e2421;
      background: #fff4f3;
      display: none;
      overflow-wrap: anywhere;
    }
    @media (max-width: 980px) {
      header { align-items: flex-start; flex-direction: column; }
      .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .layout { grid-template-columns: 1fr; }
      .label { max-width: 360px; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Prediction Market Bot</h1>
    <div class="status"><span class="dot"></span><span id="status">connecting</span></div>
  </header>
  <main>
    <div id="error" class="error"></div>
    <div class="grid">
      <div class="metric"><span>Mode</span><strong id="mode">-</strong></div>
      <div class="metric"><span>Tracked Tokens</span><strong id="tokens">0</strong></div>
      <div class="metric"><span>Live Quotes</span><strong id="quotes">0</strong></div>
      <div class="metric"><span>Open Positions</span><strong id="positions">0</strong></div>
      <div class="metric"><span>Trades</span><strong id="trades">0</strong></div>
      <div class="metric"><span>Uptime</span><strong id="uptime">0s</strong></div>
    </div>
    <div class="layout">
      <div>
        <section>
          <h2>Live Markets</h2>
          <div id="quoteTable"></div>
        </section>
      </div>
      <aside>
        <section>
          <h2>Open Positions</h2>
          <div id="positionTable"></div>
        </section>
        <section>
          <h2>Trade Log</h2>
          <div id="tradeLog" class="log"></div>
        </section>
      </aside>
    </div>
  </main>
  <script>
    const fmt = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
    const money = new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 });

    function text(id, value) {
      document.getElementById(id).textContent = value;
    }

    function pct(value) {
      const cls = value >= 0 ? "pos" : "neg";
      return `<span class="${cls}">${fmt.format(value)}%</span>`;
    }

    function esc(value) {
      return String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
    }

    function renderQuotes(rows) {
      if (!rows.length) {
        document.getElementById("quoteTable").innerHTML = `<div class="empty">Waiting for live quotes.</div>`;
        return;
      }
      document.getElementById("quoteTable").innerHTML = `
        <table>
          <thead><tr><th>Market</th><th>Outcome</th><th class="num">Buy</th><th class="num">Sell</th><th class="num">24h Vol</th></tr></thead>
          <tbody>
            ${rows.map(row => `
              <tr>
                <td class="label">${esc(row.event_title)}</td>
                <td>${esc(row.outcome)}</td>
                <td class="num">${fmt.format(row.buy_price)}</td>
                <td class="num">${fmt.format(row.sell_price)}</td>
                <td class="num">${money.format(row.volume_24h)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>`;
    }

    function renderPositions(rows) {
      if (!rows.length) {
        document.getElementById("positionTable").innerHTML = `<div class="empty">No open positions.</div>`;
        return;
      }
      document.getElementById("positionTable").innerHTML = `
        <table>
          <thead><tr><th>Position</th><th class="num">Entry</th><th class="num">Mark</th><th class="num">PnL</th></tr></thead>
          <tbody>
            ${rows.map(row => `
              <tr>
                <td class="label">${esc(row.label)}</td>
                <td class="num">${fmt.format(row.entry_price)}</td>
                <td class="num">${fmt.format(row.mark_price)}</td>
                <td class="num">${pct(row.pnl_pct)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>`;
    }

    function renderTrades(rows) {
      if (!rows.length) {
        document.getElementById("tradeLog").innerHTML = `<div class="empty">No paper trades yet.</div>`;
        return;
      }
      document.getElementById("tradeLog").innerHTML = rows.map(row => `
        <div class="log-row">
          <div><span class="${row.action === "BUY" ? "buy" : "sell"}">${esc(row.action)}</span> ${fmt.format(row.size)} @ ${fmt.format(row.price)}</div>
          <div class="muted">${esc(row.reason)}</div>
          <div>${esc(row.label)}</div>
        </div>
      `).join("");
    }

    function render(data) {
      text("status", data.status || "running");
      text("mode", data.config.mode);
      text("tokens", data.token_count);
      text("quotes", data.quote_count);
      text("positions", data.positions.length);
      text("trades", data.trades.length);
      text("uptime", `${data.uptime_seconds}s`);
      const error = document.getElementById("error");
      if (data.last_error) {
        error.style.display = "block";
        error.textContent = data.last_error;
      } else {
        error.style.display = "none";
      }
      renderQuotes(data.quotes);
      renderPositions(data.positions);
      renderTrades(data.trades);
    }

    fetch("/api/state").then(r => r.json()).then(render);
    const source = new EventSource("/api/events");
    source.onmessage = event => render(JSON.parse(event.data));
    source.onerror = () => text("status", "reconnecting");
  </script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
