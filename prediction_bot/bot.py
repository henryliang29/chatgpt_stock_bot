from __future__ import annotations

import asyncio
from aiohttp import ClientError
from time import monotonic
from typing import Any, Awaitable, Callable

from .brokers import LiveBroker, PaperBroker
from .config import BotConfig
from .models import OutcomeToken, Quote, Trade
from .polymarket import PolymarketClient
from .strategy import MomentumProfitStrategy

BotListener = Callable[[str, dict[str, Any]], Awaitable[None]]


class SpeedBot:
    def __init__(self, config: BotConfig, on_event: BotListener | None = None) -> None:
        self.config = config
        self.on_event = on_event
        self.market: PolymarketClient | None = None
        self.strategy = MomentumProfitStrategy(config)
        broker_cls = LiveBroker if config.mode == "live" else PaperBroker
        self.broker = broker_cls(config.trade_log_path, on_trade=self._emit_trade)
        self.tokens: list[OutcomeToken] = []
        self.last_discovery = 0.0

    async def run(self) -> None:
        self.market = PolymarketClient(self.config)
        print(f"starting bot in {self.config.mode} mode", flush=True)
        await self._emit("status", {"message": f"starting bot in {self.config.mode} mode"})
        try:
            while True:
                try:
                    await self._rediscover_if_needed()
                except ClientError as exc:
                    message = f"market data connection failed: {exc}"
                    print(message, flush=True)
                    await self._emit("error", {"message": message})
                    await asyncio.sleep(self.config.rediscover_seconds)
                    continue
                if not self.tokens:
                    print("no matching tradable tokens found; waiting", flush=True)
                    await self._emit("status", {"message": "no matching tradable tokens found; waiting"})
                    await asyncio.sleep(self.config.rediscover_seconds)
                    continue

                if self.market is None:
                    raise RuntimeError("market client is not initialized")
                try:
                    quotes = await self.market.prices(self.tokens)
                except ClientError as exc:
                    message = f"quote connection failed: {exc}"
                    print(message, flush=True)
                    await self._emit("error", {"message": message})
                    await asyncio.sleep(self.config.rediscover_seconds)
                    continue
                self.strategy.update_history(quotes)
                await self._emit_quotes(quotes)
                await self._process_exits(quotes)
                await self._process_entries(quotes)
                await asyncio.sleep(self.config.poll_interval_ms / 1000)
        finally:
            if self.market is not None:
                await self.market.close()

    async def _rediscover_if_needed(self) -> None:
        now = monotonic()
        if now - self.last_discovery < self.config.rediscover_seconds:
            return
        if self.market is None:
            raise RuntimeError("market client is not initialized")
        self.tokens = await self.market.discover_tokens()
        self.last_discovery = now
        print(f"tracking {len(self.tokens)} outcome tokens", flush=True)
        await self._emit("discovery", {"token_count": len(self.tokens), "tokens": [_token_payload(token) for token in self.tokens[:50]]})

    async def _process_exits(self, quotes) -> None:
        for token_id, position in list(self.broker.positions.items()):
            quote = quotes.get(token_id)
            if not quote:
                continue
            trade = self.strategy.exit_signal(position, quote)
            if trade:
                await self.broker.execute(trade)

    async def _process_entries(self, quotes) -> None:
        open_ids = set(self.broker.positions)
        token_by_id = {token.token_id: token for token in self.tokens}
        for token_id, quote in sorted(quotes.items(), key=lambda item: item[1].buy_price):
            if token_id in open_ids:
                continue
            token = token_by_id.get(token_id)
            if not token:
                continue
            trade = self.strategy.entry_signal(token, quote, len(self.broker.positions))
            if trade:
                await self.broker.execute(trade)

    async def _emit_trade(self, trade: Trade) -> None:
        await self._emit("trade", {"trade": _trade_payload(trade), "positions": self._positions_payload({})})

    async def _emit_quotes(self, quotes: dict[str, Quote]) -> None:
        await self._emit(
            "quotes",
            {
                "quote_count": len(quotes),
                "quotes": self._quotes_payload(quotes),
                "positions": self._positions_payload(quotes),
            },
        )

    async def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.on_event is not None:
            await self.on_event(event_type, payload)

    def _quotes_payload(self, quotes: dict[str, Quote]) -> list[dict[str, Any]]:
        token_by_id = {token.token_id: token for token in self.tokens}
        rows: list[dict[str, Any]] = []
        for token_id, quote in quotes.items():
            token = token_by_id.get(token_id)
            if token is None:
                continue
            rows.append(
                {
                    "token_id": token_id,
                    "label": token.label,
                    "event_title": token.event_title,
                    "outcome": token.outcome,
                    "buy_price": quote.buy_price,
                    "sell_price": quote.sell_price,
                    "spread": max(0.0, quote.buy_price - quote.sell_price),
                    "liquidity": token.liquidity,
                    "volume_24h": token.volume_24h,
                }
            )
        return sorted(rows, key=lambda row: row["volume_24h"], reverse=True)[:40]

    def _positions_payload(self, quotes: dict[str, Quote]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for position in self.broker.positions.values():
            quote = quotes.get(position.token.token_id)
            exit_price = quote.sell_price if quote else position.entry_price
            rows.append(
                {
                    "token_id": position.token.token_id,
                    "label": position.token.label,
                    "size": position.size,
                    "entry_price": position.entry_price,
                    "mark_price": exit_price,
                    "cost": position.cost,
                    "pnl_pct": position.pnl_pct(exit_price),
                }
            )
        return rows


def _token_payload(token: OutcomeToken) -> dict[str, Any]:
    return {
        "token_id": token.token_id,
        "label": token.label,
        "event_title": token.event_title,
        "outcome": token.outcome,
        "liquidity": token.liquidity,
        "volume_24h": token.volume_24h,
    }


def _trade_payload(trade: Trade) -> dict[str, Any]:
    return {
        "action": trade.action,
        "label": trade.token.label,
        "outcome": trade.token.outcome,
        "size": trade.size,
        "price": trade.price,
        "reason": trade.reason,
        "created_at": trade.created_at,
    }
