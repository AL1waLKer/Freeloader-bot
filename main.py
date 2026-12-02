import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

import runtime_config
from config import BOT_TOKEN, DOWNORA_SESSION_TOKEN, LOG_PATH, is_admin
from database import free_tokens
from database.db import init_db
from handlers import (
    admin_balance,
    admin_config,
    balance,
    broadcast,
    downloads,
    payments,
    referral,
    start,
)
from services.sla_scheduler import start_sla_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


async def main() -> None:
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN not set in .env")
        sys.exit(1)

    await init_db()
    await runtime_config.load()
    # Eski yagona sessiya tokenini bepul akkauntlar puliga bir marta ko'chiramiz
    imported = await free_tokens.import_legacy(
        [runtime_config.get("downora_session_token"), DOWNORA_SESSION_TOKEN]
    )
    if imported:
        logger.info("Imported %s legacy Downora token(s) into free pool", imported)

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    dp.include_router(admin_config.router)
    dp.include_router(admin_balance.router)
    dp.include_router(broadcast.router)
    dp.include_router(payments.router)
    dp.include_router(balance.router)
    dp.include_router(referral.router)
    dp.include_router(downloads.router)
    dp.include_router(start.router)

    @dp.errors()
    async def global_error_handler(event: ErrorEvent) -> None:
        logger.exception("Unhandled error: %s", event.exception)

    start_sla_scheduler(bot)

    logger.info("Bot starting...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
