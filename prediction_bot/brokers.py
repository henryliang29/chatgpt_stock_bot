from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from time import time
from typing import Awaitable, Callable

from .models import Position, Trade

TradeListener = Callable[[Trade], Awaitable[None]]


class PaperBroker:
    def __init__(self, log_path: str, on_trade: TradeListener | None = None) -> None:
        self.log_path = Path(log_path)
        self.on_trade = on_trade
        self.positions: dict[str, Position] = {}

    async def execute(self, trade: Trade) -> None:
        trade = trade.with_time()
        if trade.action == "BUY":
            self.positions[trade.token.token_id] = Position(
                token=trade.token,
                size=trade.size,
                entry_price=trade.price,
                opened_at=time(),
            )
        elif trade.action == "SELL":
            self.positions.pop(trade.token.token_id, None)
        else:
            raise ValueError(f"unknown action {trade.action}")

        self._append_log(trade)
        if self.on_trade is not None:
            await self.on_trade(trade)
        print(f"{trade.action:<4} {trade.size:>9.4f} @ {trade.price:.4f} | {trade.reason} | {trade.token.label}", flush=True)

    def _append_log(self, trade: Trade) -> None:
        record = asdict(trade)
        self.log_path.parent.mkdir(parents=True, exist_ok=True) if self.log_path.parent != Path(".") else None
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")


class LiveBroker(PaperBroker):
    async def execute(self, trade: Trade) -> None:
        raise RuntimeError(
            "Live trading is intentionally disabled. Wire this adapter to an authenticated "
            "Polymarket SDK client after confirming jurisdiction, wallet funding, approvals, "
            "and order-signing setup."
        )
