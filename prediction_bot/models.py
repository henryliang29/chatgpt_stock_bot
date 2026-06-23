from __future__ import annotations

from dataclasses import dataclass
from time import time


@dataclass(frozen=True)
class OutcomeToken:
    token_id: str
    outcome: str
    market_id: str
    market_slug: str
    event_title: str
    market_question: str
    liquidity: float
    volume_24h: float
    neg_risk: bool = False
    tick_size: str = "0.01"

    @property
    def label(self) -> str:
        return f"{self.event_title} | {self.market_question} | {self.outcome}"


@dataclass(frozen=True)
class Quote:
    token_id: str
    buy_price: float
    sell_price: float
    timestamp: float


@dataclass
class Position:
    token: OutcomeToken
    size: float
    entry_price: float
    opened_at: float

    @property
    def cost(self) -> float:
        return self.size * self.entry_price

    def pnl_pct(self, exit_price: float) -> float:
        if self.entry_price <= 0:
            return 0.0
        return ((exit_price - self.entry_price) / self.entry_price) * 100


@dataclass(frozen=True)
class Trade:
    action: str
    token: OutcomeToken
    size: float
    price: float
    reason: str
    created_at: float = 0.0

    def with_time(self) -> "Trade":
        return Trade(
            action=self.action,
            token=self.token,
            size=self.size,
            price=self.price,
            reason=self.reason,
            created_at=time(),
        )
