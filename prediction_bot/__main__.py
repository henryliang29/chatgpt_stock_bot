from __future__ import annotations

import argparse
import asyncio

from .bot import SpeedBot
from .config import BotConfig


def main() -> None:
    parser = argparse.ArgumentParser(description="Fast small-stake prediction-market bot")
    parser.add_argument("--config", default="config.json", help="Path to JSON config")
    args = parser.parse_args()

    config = BotConfig.from_file(args.config)
    asyncio.run(SpeedBot(config).run())


if __name__ == "__main__":
    main()
