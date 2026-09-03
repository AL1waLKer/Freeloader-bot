import asyncio
import logging
import os
import re
import tempfile
import time
from urllib.parse import urlparse

from aiogram import Bot, F, Router
from aiogram.types import FSInputFile, Message

from config import (
    ADMIN_IDS,
    DOWNLOAD_COOLDOWN_SECONDS,
    DOWNORA_AUTO,
    PLATFORMS,
    STAR_PER_DOWNLOAD,
    TELEGRAM_UPLOAD_LIMIT_MB,
    is_admin,
)
from database.downloads import create_pending_download, delete_pending, get_pending_by_admin_msg
from database.subscriptions import consume_download, refund_slot
from database.users import get_user, update_balance
from i18n import t
from keyboards.inline import topup_menu_keyboard
from services import downora

router = Router()
logger = logging.getLogger(__name__)

_last_request: dict[int, float] = {}

_MAX_UPLOAD_BYTES = TELEGRAM_UPLOAD_LIMIT_MB * 1024 * 1024


def parse_platform_url(text: str) -> tuple[str, str, str | None] | None:
    urls = re.findall(r"https?://[^\s]+", text)
    for url in urls:
        try:
            host = urlparse(url).netloc.lower().removeprefix("www.")
        except Exception:
            continue
        for domain, info in PLATFORMS.items():
            if host == domain or host.endswith("." + domain):
                return url, info["name"], info.get("slug")
    return None


def is_magnific_video_url(url: str) -> bool:
    """True for Magnific 'premium-video' links — only images/graphics are supported."""
    try:
        parts = urlparse(url)
    except Exception:
        return False
    host = parts.netloc.lower().removeprefix("www.")
    if not (host == "magnific.com" or host.endswith(".magnific.com")):
        return False
    return "/premium-video" in parts.path.lower()


async def process_download_link(message: Message, user: dict) -> None:
    lang = user["language"]
    chat_id = message.from_user.id
    admin = is_admin(chat_id)

    now = time.time()
    last = _last_request.get(chat_id, 0)
    if not admin and now - last < DOWNLOAD_COOLDOWN_SECONDS:
        wait = int(DOWNLOAD_COOLDOWN_SECONDS - (now - last)) + 1
        await message.answer(t("cooldown", lang, seconds=wait))
        return
    _last_request[chat_id] = now

    parsed = parse_platform_url(message.text or "")
    if not parsed:
        await message.answer(t("invalid_link", lang))
        return

    link, platform_name, slug = parsed

    if is_magnific_video_url(link):
        await message.answer(t("magnific_video_not_supported", lang))
        return

    cost = STAR_PER_DOWNLOAD
    new_balance = user["balance"]
    via_sub = False

    if admin:
        cost = 0
    else:
        allowed, sub = await consume_download(chat_id)
        if allowed:
            via_sub = True
            cost = 0
        elif sub is not None:
            # obuna bor, lekin bugungi limit tugagan -> balansdan
            if user["balance"] < STAR_PER_DOWNLOAD:
                await message.answer(
                    t("sub_limit_reached", lang, limit=sub["daily_limit"]),
                    reply_markup=topup_menu_keyboard(lang),
                )
                return
            new_balance = await update_balance(
                chat_id, -STAR_PER_DOWNLOAD, reason="download_payment"
            )
        else:
            if user["balance"] < STAR_PER_DOWNLOAD:
                await message.answer(
                    t(
                        "insufficient_balance",
                        lang,
                        required=STAR_PER_DOWNLOAD,
                        balance=user["balance"],
                    ),
                    reply_markup=topup_menu_keyboard(lang),
                )
                return
            new_balance = await update_balance(
                chat_id, -STAR_PER_DOWNLOAD, reason="download_payment"
            )

    bot: Bot = message.bot

    if via_sub:
        await message.answer(t("download_accepted_sub", lang))
    else:
        await message.answer(
            t("download_accepted", lang, cost=cost, balance=new_balance)
        )

    refund_stars = 0 if (admin or via_sub) else cost

    # Downora orqali avtomatik yuklab olish (imkoni bo'lsa).
    if DOWNORA_AUTO and slug and downora.has_credentials():
        asyncio.create_task(
            _auto_fulfil(bot, chat_id, user, link, slug, platform_name, refund_stars, via_sub)
        )
        return

    # Aks holda — adminga xabar, admin qo'lda fayl yuboradi.
    await _notify_admins(bot, chat_id, user, link, platform_name, refund_stars)


async def _refund(chat_id: int, refund_stars: int, via_sub: bool) -> None:
    if via_sub:
        await refund_slot(chat_id)
    elif refund_stars:
        await update_balance(chat_id, refund_stars, reason="download_refund")


async def _notify_admins(
    bot: Bot,
    chat_id: int,
    user: dict,
    link: str,
    platform_name: str,
    refund_stars: int,
    note: str = "",
) -> None:
    admin_text = (
        f"📥 Yangi so'rov (qo'lda)\n\n"
        f"Platforma: {platform_name}\n"
        f"Link: {link}\n"
        f"Foydalanuvchi: {user['full_name']} (@{user['username'] or '—'})\n"
        f"ID: {chat_id}"
    )
    if note:
        admin_text += f"\n\n{note}"

    for admin_id in ADMIN_IDS:
        try:
            msg = await bot.send_message(admin_id, admin_text)
            await create_pending_download(
                admin_msg_id=msg.message_id,
                chat_id=chat_id,
                link=link,
                platform=platform_name,
                price=refund_stars,
                was_free=False,
            )
        except Exception as e:
            logger.error("Failed to send download request to admin %s: %s", admin_id, e)


async def _auto_fulfil(
    bot: Bot,
    chat_id: int,
    user: dict,
    link: str,
    slug: str,
    platform_name: str,
    refund_stars: int,
    via_sub: bool,
) -> None:
    """downora'dan faylni olib, foydalanuvchiga yuboradi.

    request_download xato bersa — ⭐ (yoki obuna sloti) qaytariladi va
    so'rov admin qo'liga o'tadi.
    """
    lang = user["language"]
    idem = f"tg-{chat_id}-{int(time.time())}-{slug}"

    try:
        result = await downora.request_download(slug, link, idem)
    except downora.DownoraError as e:
        logger.warning(
            "Downora auto-fulfil failed (chat=%s slug=%s): %s", chat_id, slug, e
        )
        await _refund(chat_id, refund_stars, via_sub)
        try:
            await bot.send_message(chat_id, t("download_failed_refund", lang))
        except Exception:
            pass
        if e.is_auth:
            note = (
                "⚠️ Downora sessiya tokeni eskirdi/bekor qilindi "
                f"({e.code}). /token bilan yangilang. ⭐ qaytarildi."
            )
        else:
            note = f"⚠️ Avtomatik xato: {e.code}. ⭐ qaytarildi. Qo'lda yuboring."
        await _notify_admins(
            bot, chat_id, user, link, platform_name, refund_stars, note=note
        )
        return

    # Fayl juda katta bo'lsa yoki yuklab bo'lmasa — havolani yuboramiz.
    async def _send_link_fallback() -> None:
        await bot.send_message(
            chat_id,
            t("download_link_ready", lang, url=result.download_url),
            disable_web_page_preview=True,
        )
        await bot.send_message(chat_id, t("download_delivered", lang))

    if result.file_size and result.file_size > _MAX_UPLOAD_BYTES:
        await _send_link_fallback()
        return

    tmp_dir = tempfile.mkdtemp(prefix="downora_")
    path = None
    try:
        path, size, filename = await downora.fetch_file(
            result.download_url, tmp_dir, _MAX_UPLOAD_BYTES
        )
        await bot.send_document(
            chat_id,
            document=FSInputFile(path, filename=filename),
            caption=platform_name,
        )
        await bot.send_message(chat_id, t("download_delivered", lang))
    except downora.DownoraError as e:
        if e.code == "TOO_LARGE":
            await _send_link_fallback()
        else:
            logger.warning("Downora file fetch failed (chat=%s): %s", chat_id, e)
            await _send_link_fallback()
    except Exception as e:
        logger.exception("Failed to deliver auto-download to %s: %s", chat_id, e)
        await _send_link_fallback()
    finally:
        try:
            if path and os.path.exists(path):
                os.remove(path)
            os.rmdir(tmp_dir)
        except OSError:
            pass


@router.message(F.reply_to_message, F.from_user.id.in_(ADMIN_IDS))
async def admin_reply_download(message: Message, bot: Bot) -> None:
    if not is_admin(message.from_user.id):
        return

    reply_id = message.reply_to_message.message_id
    pending = await get_pending_by_admin_msg(reply_id)
    if not pending:
        return

    chat_id = pending["chat_id"]
    user = await get_user(chat_id)
    lang = user["language"] if user else "uz"

    try:
        if message.photo:
            await bot.send_photo(
                chat_id,
                photo=message.photo[-1].file_id,
                caption=message.caption,
            )
        elif message.document:
            await bot.send_document(
                chat_id,
                document=message.document.file_id,
                caption=message.caption,
            )
        else:
            await message.reply("❌ Iltimos, rasm (photo) yoki fayl (document) yuboring.")
            return

        await bot.send_message(chat_id, t("download_delivered", lang))
        await delete_pending(reply_id)

        admin_name = message.from_user.full_name or message.from_user.username or "Admin"
        try:
            await message.reply_to_message.edit_text(
                message.reply_to_message.text
                + f"\n\n✅ Admin {admin_name} faylni yubordi."
            )
        except Exception:
            pass

    except Exception as e:
        logger.error("Failed to deliver file to user %s: %s", chat_id, e)
