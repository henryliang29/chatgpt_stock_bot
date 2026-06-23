from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .config import BotConfig
from .models import OutcomeToken, Quote


class PolymarketClient:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        timeout = aiohttp.ClientTimeout(total=8, connect=2)
        connector = aiohttp.TCPConnector(limit=32, ttl_dns_cache=300)
        self.session = aiohttp.ClientSession(timeout=timeout, connector=connector)

    async def close(self) -> None:
        await self.session.close()

    async def discover_tokens(self) -> list[OutcomeToken]:
        if self.config.tag_ids:
            chunks = await asyncio.gather(
                *(self._events(tag_id=tag_id) for tag_id in self.config.tag_ids)
            )
            events = [event for chunk in chunks for event in chunk]
        else:
            events = await self._events(tag_id=None)

        tokens: list[OutcomeToken] = []
        seen: set[str] = set()
        for event in events:
            title = str(event.get("title") or event.get("question") or "")
            markets = event.get("markets") or []
            for market in markets:
                if not self._market_is_allowed(title, market):
                    continue
                tokens.extend(self._tokens_from_market(title, market, seen))
        return tokens

    async def prices(self, tokens: list[OutcomeToken]) -> dict[str, Quote]:
        now_tokens = tokens[:500]
        body = [
            {"token_id": token.token_id, "side": side}
            for token in now_tokens
            for side in ("BUY", "SELL")
        ]
        async with self.session.post(f"{self.config.clob_url}/prices", json=body) as resp:
            resp.raise_for_status()
            payload = await resp.json(content_type=None)

        quotes: dict[str, Quote] = {}
        for token in now_tokens:
            row = payload.get(token.token_id) or {}
            buy = _to_float(row.get("BUY"))
            sell = _to_float(row.get("SELL"))
            if buy and sell:
                quotes[token.token_id] = Quote(token.token_id, buy, sell, asyncio.get_running_loop().time())
        return quotes

    async def _events(self, tag_id: int | None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "active": "true",
            "closed": "false",
            "order": "volume_24hr",
            "ascending": "false",
            "limit": str(self.config.market_limit),
        }
        if tag_id is not None:
            params["tag_id"] = str(tag_id)
            params["related_tags"] = "true"

        async with self.session.get(f"{self.config.gamma_url}/events", params=params) as resp:
            resp.raise_for_status()
            payload = await resp.json(content_type=None)
        return payload if isinstance(payload, list) else payload.get("events", [])

    def _market_is_allowed(self, event_title: str, market: dict[str, Any]) -> bool:
        if market.get("closed") or market.get("active") is False:
            return False
        text = f"{event_title} {market.get('question', '')} {market.get('slug', '')}".lower()
        if self.config.keywords and not any(word.lower() in text for word in self.config.keywords):
            return False
        return (
            _to_float(market.get("liquidity")) >= self.config.min_liquidity
            and _to_float(market.get("volume24hr") or market.get("volume_24hr")) >= self.config.min_volume_24h
        )

    def _tokens_from_market(
        self, event_title: str, market: dict[str, Any], seen: set[str]
    ) -> list[OutcomeToken]:
        outcomes = _maybe_json_list(market.get("outcomes"))
        token_ids = _maybe_json_list(market.get("clobTokenIds") or market.get("clob_token_ids"))
        if len(outcomes) != len(token_ids):
            return []

        tokens: list[OutcomeToken] = []
        for outcome, token_id in zip(outcomes, token_ids):
            token_id = str(token_id)
            if not token_id or token_id in seen:
                continue
            seen.add(token_id)
            tokens.append(
                OutcomeToken(
                    token_id=token_id,
                    outcome=str(outcome),
                    market_id=str(market.get("conditionId") or market.get("id") or ""),
                    market_slug=str(market.get("slug") or ""),
                    event_title=event_title,
                    market_question=str(market.get("question") or ""),
                    liquidity=_to_float(market.get("liquidity")),
                    volume_24h=_to_float(market.get("volume24hr") or market.get("volume_24hr")),
                    neg_risk=bool(market.get("negRisk") or market.get("neg_risk")),
                    tick_size=str(market.get("tickSize") or market.get("tick_size") or "0.01"),
                )
            )
        return tokens


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _maybe_json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []
