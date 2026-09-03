import asyncio
import logging
import random
import time
from datetime import datetime, timezone

import runtime_config
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import (
    ADMIN_IDS,
    DOWNORA_API_KEY,
    SLA_CHECK_INTERVAL_MINUTES,
    SLA_DOWNLOAD_MINUTES,
    SUB_PLANS,
)
from database import app_config
from database.downloads import get_pending_downloads_for_sla, mark_download_reminder_sent
from database.subscriptions import mark_expiry_warned, subs_expiring_within
from database.users import get_all_users_lang, get_user, set_blocked
from i18n import t
from services.tips import TIPS

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()

# Downora tokeni tugashiga qancha qolganda ogohlantirish (soat) -> bosqich
_TOKEN_WARN_STEPS = [(48, 1), (24, 2), (6, 3), (0, 4)]


def _minutes_since(created_at: str) -> int:
    created = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone.utc
    )
    delta = datetime.now(timezone.utc) - created
    return int(delta.total_seconds() / 60)


async def check_sla(bot: Bot) -> None:
    downloads = await get_pending_downloads_for_sla(SLA_DOWNLOAD_MINUTES)
    for item in downloads:
        minutes = _minutes_since(item["created_at"])
        text = (
            f"⏰ Eslatma: {item['chat_id']} ID'li foydalanuvchi so'rovi "
            f"{minutes} daqiqadan beri javobsiz turibdi!\n"
            f"Platforma: {item['platform']}\n"
            f"Link: {item['link']}"
        )
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    admin_id,
                    text,
                    reply_to_message_id=item["admin_msg_id"],
                )
            except Exception as e:
                logger.error("SLA download reminder to %s: %s", admin_id, e)
        await mark_download_reminder_sent(item["admin_msg_id"])


async def check_sub_expiry(bot: Bot) -> None:
    """Obuna tugashiga 24 soat qolganda foydalanuvchiga eslatadi."""
    for sub in await subs_expiring_within(24):
        user = await get_user(sub["chat_id"])
        lang = user["language"] if user else "uz"
        name = SUB_PLANS.get(sub["plan"], (sub["plan"],))[0]
        try:
            await bot.send_message(
                sub["chat_id"],
                t("sub_expiring", lang, name=name, until=sub["expires_at"][:16]),
            )
        except Exception as e:
            logger.warning("Sub expiry notify %s: %s", sub["chat_id"], e)
        await mark_expiry_warned(sub["chat_id"])


async def check_token_expiry(bot: Bot) -> None:
    """Downora sessiya tokeni tugashidan oldin adminga eslatadi."""
    if DOWNORA_API_KEY:
        return  # pullik API — token muddati yo'q

    token = runtime_config.get("downora_session_token")
    payload = runtime_config.jwt_payload(token) if token else None
    if not payload or "exp" not in payload:
        return

    exp = int(payload["exp"])
    hours_left = (exp - int(time.time())) / 3600

    # bosqich: qancha eslatib bo'lingani (shu exp uchun)
    prev_exp = await app_config.get_value("token_warn_exp")
    prev_stage = int(await app_config.get_value("token_warn_stage") or 0)
    if prev_exp != str(exp):
        prev_stage = 0
        await app_config.set_value("token_warn_exp", str(exp))
        await app_config.set_value("token_warn_stage", "0")

    stage = 0
    for threshold, s in _TOKEN_WARN_STEPS:
        if hours_left <= threshold:
            stage = s
    if stage <= prev_stage:
        return

    when = datetime.fromtimestamp(exp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if hours_left <= 0:
        text = (
            "🔴 Downora tokeni MUDDATI TUGADI.\n"
            "Avtomatik yuklab olish ishlamaydi — /token <yangi_token> yuboring.\n"
            "(downora.app → login → DevTools → Network → download so'rovi → "
            "Authorization: Bearer …)"
        )
    else:
        text = (
            f"🟡 Downora tokeni ~{int(hours_left)} soatdan so'ng tugaydi ({when}).\n"
            f"Shu vaqtdan oldin /token <yangi_token> bilan almashtiring, "
            f"aks holda avtomatik yuklab olish to'xtaydi."
        )

    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except Exception as e:
            logger.error("Token expiry reminder to %s: %s", admin_id, e)

    await app_config.set_value("token_warn_stage", str(stage))


async def send_daily_tip(bot: Bot) -> None:
    """Har kuni 07:00–08:00 oralig'ida tasodifiy vaqtda tasodifiy eslatma yuboradi."""
    await asyncio.sleep(random.randint(0, 3600))  # 07:00 dan keyin tasodifiy siljish

    last = int(await app_config.get_value("last_tip_idx") or -1)
    choices = [i for i in range(len(TIPS)) if i != last] or list(range(len(TIPS)))
    idx = random.choice(choices)
    await app_config.set_value("last_tip_idx", str(idx))
    tip = TIPS[idx]

    users = await get_all_users_lang(include_blocked=False)
    sent = failed = 0
    for i, (chat_id, lang) in enumerate(users):
        try:
            await bot.send_message(chat_id, tip.get(lang) or tip["uz"])
            sent += 1
        except TelegramForbiddenError:
            failed += 1
            await set_blocked(chat_id, True)
        except Exception as e:
            failed += 1
            logger.warning("Daily tip to %s failed: %s", chat_id, e)
        await asyncio.sleep(0.05)
        if (i + 1) % 25 == 0:
            await asyncio.sleep(1)

    logger.info("Daily tip #%s sent: ok=%s failed=%s", idx, sent, failed)


def start_sla_scheduler(bot: Bot) -> None:
    scheduler.add_job(
        check_sla,
        "interval",
        minutes=SLA_CHECK_INTERVAL_MINUTES,
        args=[bot],
        id="sla_check",
        replace_existing=True,
    )
    scheduler.add_job(
        check_token_expiry,
        "interval",
        minutes=30,
        args=[bot],
        id="token_expiry_check",
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc),
    )
    scheduler.add_job(
        send_daily_tip,
        "cron",
        hour=7,
        minute=0,
        args=[bot],
        id="daily_tip",
        replace_existing=True,
    )
    scheduler.add_job(
        check_sub_expiry,
        "interval",
        hours=3,
        args=[bot],
        id="sub_expiry_check",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("SLA scheduler started (every %s min)", SLA_CHECK_INTERVAL_MINUTES)
