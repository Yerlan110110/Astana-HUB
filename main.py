from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode

from config import Settings, load_settings
from database.db import init_db
from handlers.request import setup_request_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def run_bot(settings: Settings) -> None:
    await init_db(settings.db_path)

    bot = Bot(settings.bot_token, parse_mode=ParseMode.HTML)
    dp = Dispatcher()
    dp.include_router(setup_request_router(settings))

    await dp.start_polling(bot)


async def main() -> None:
    settings = load_settings()
    await run_bot(settings)


if __name__ == "__main__":
    asyncio.run(main())
