from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BotConfig:
    mode: str
    gamma_url: str
    clob_url: str
    stake_usd: float
    max_open_positions: int
    profit_target_pct: float
    stop_loss_pct: float
    max_hold_seconds: int
    poll_interval_ms: int
    rediscover_seconds: int
    market_limit: int
    min_price: float
    max_price: float
    min_liquidity: float
    min_volume_24h: float
    min_momentum_pct: float
    momentum_window_ticks: int
    keywords: list[str]
    tag_ids: list[int]
    trade_log_path: str

    @classmethod
    def from_file(cls, path: str | Path) -> "BotConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        config = cls(**data)
        if config.mode not in {"paper", "live"}:
            raise ValueError("mode must be 'paper' or 'live'")
        if config.stake_usd <= 0:
            raise ValueError("stake_usd must be positive")
        if config.poll_interval_ms < 250:
            raise ValueError("poll_interval_ms below 250ms is too aggressive for public APIs")
        return config
