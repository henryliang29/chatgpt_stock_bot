from __future__ import annotations

import argparse
import asyncio

from .config import BotConfig
from .polymarket import PolymarketClient


async def _run(config_path: str) -> None:
    config = BotConfig.from_file(config_path)
    client = PolymarketClient(config)
    try:
        tokens = await client.discover_tokens()
        quotes = await client.prices(tokens[:20]) if tokens else {}
        print(f"tokens={len(tokens)} quotes={len(quotes)}")
    finally:
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="One-shot API smoke test")
    parser.add_argument("--config", default="config.example.json")
    args = parser.parse_args()
    asyncio.run(_run(args.config))


if __name__ == "__main__":
    main()
