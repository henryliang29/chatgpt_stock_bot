from __future__ import annotations

from collections import defaultdict, deque
from time import time

from .config import BotConfig
from .models import OutcomeToken, Position, Quote, Trade


class MomentumProfitStrategy:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.history: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=max(2, config.momentum_window_ticks))
        )

    def update_history(self, quotes: dict[str, Quote]) -> None:
        for quote in quotes.values():
            self.history[quote.token_id].append(quote.buy_price)

    def exit_signal(self, position: Position, quote: Quote) -> Trade | None:
        pnl = position.pnl_pct(quote.sell_price)
        held = time() - position.opened_at
        if pnl >= self.config.profit_target_pct:
            return Trade("SELL", position.token, position.size, quote.sell_price, f"profit {pnl:.2f}%")
        if pnl <= -self.config.stop_loss_pct:
            return Trade("SELL", position.token, position.size, quote.sell_price, f"stop {pnl:.2f}%")
        if held >= self.config.max_hold_seconds:
            return Trade("SELL", position.token, position.size, quote.sell_price, f"max hold {held:.0f}s")
        return None

    def entry_signal(self, token: OutcomeToken, quote: Quote, open_count: int) -> Trade | None:
        if open_count >= self.config.max_open_positions:
            return None
        if not (self.config.min_price <= quote.buy_price <= self.config.max_price):
            return None

        prices = self.history[quote.token_id]
        if len(prices) < prices.maxlen:
            return None

        first = prices[0]
        momentum_pct = ((quote.buy_price - first) / first) * 100 if first > 0 else 0
        if momentum_pct < self.config.min_momentum_pct:
            return None

        size = round(self.config.stake_usd / quote.buy_price, 4)
        return Trade("BUY", token, size, quote.buy_price, f"momentum {momentum_pct:.2f}%")
