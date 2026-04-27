import argparse
import asyncio

from beaverhabits.app.crud import backfill_completion_history
from beaverhabits.app.db import create_db_and_tables
from beaverhabits.logger import logger


async def init_database() -> None:
    await create_db_and_tables()


async def backfill_history() -> None:
    count = await backfill_completion_history()
    logger.info(f"Backfilled completion history for {count} users")


async def run() -> None:
    parser = argparse.ArgumentParser(description="BeaverHabits maintenance tasks")
    parser.add_argument(
        "task",
        choices=("init-db", "backfill-history"),
        help="Maintenance task to run",
    )
    args = parser.parse_args()

    if args.task == "init-db":
        await init_database()
    elif args.task == "backfill-history":
        await backfill_history()


if __name__ == "__main__":
    asyncio.run(run())


def main() -> None:
    asyncio.run(run())
