import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest

from database.users import get_all_chat_ids, set_blocked

logger = logging.getLogger(__name__)


async def run_broadcast(
    bot: Bot,
    from_chat_id: int,
    message_id: int,
    admin_id: int,
) -> None:
    chat_ids = await get_all_chat_ids(include_blocked=False)
    sent = 0
    failed = 0

    for i, chat_id in enumerate(chat_ids):
        try:
            await bot.copy_message(
                chat_id=chat_id,
                from_chat_id=from_chat_id,
                message_id=message_id,
            )
            sent += 1
        except TelegramForbiddenError:
            failed += 1
            await set_blocked(chat_id, True)
            logger.info("User %s blocked bot during broadcast", chat_id)
        except TelegramBadRequest as e:
            failed += 1
            logger.warning("Broadcast to %s failed: %s", chat_id, e)
        except Exception as e:
            failed += 1
            logger.error("Broadcast to %s error: %s", chat_id, e)

        await asyncio.sleep(0.05)
        if (i + 1) % 25 == 0:
            await asyncio.sleep(1)

    try:
        await bot.send_message(
            admin_id,
            f"✅ Yuborildi: {sent} ta\n❌ Yuborilmadi (bloklangan/xato): {failed} ta",
        )
    except Exception as e:
        logger.error("Failed to send broadcast stats: %s", e)

    logger.info("Broadcast done: sent=%s failed=%s", sent, failed)
