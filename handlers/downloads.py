import asyncio
import logging
import os
import re
import secrets
import tempfile
import time
from urllib.parse import urlparse

from aiogram import Bot, F, Router
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from config import (
    ADMIN_IDS,
    DOWNLOAD_COOLDOWN_SECONDS,
    DOWNORA_AUTO,
    FREE_DOWNLOADS_PER_USER,
    PLATFORMS,
    STAR_PER_DOWNLOAD,
    TELEGRAM_UPLOAD_LIMIT_MB,
    is_admin,
)
from database.downloads import create_pending_download, delete_pending, get_pending_by_admin_msg
from database.subscriptions import consume_download, get_active_sub, refund_slot
from database.users import (
    claim_free_download,
    get_user,
    refund_free_download,
    update_balance,
)
from i18n import t
from keyboards.inline import topup_menu_keyboard
from services import downora

router = Router()
logger = logging.getLogger(__name__)

_last_request: dict[int, float] = {}

_MAX_UPLOAD_BYTES = TELEGRAM_UPLOAD_LIMIT_MB * 1024 * 1024

# Bepul limit tugaganda "⭐ bilan yuklash" tugmasi uchun saqlangan havolalar.
# key -> (chat_id, link, slug, platform_name, created_ts)
_pay_offers: dict[str, tuple[int, str, str, str, float]] = {}
_OFFER_TTL_SECONDS = 6 * 3600

# Yuklab olish turlari
MODE_FREE = "free"  # bir martalik bepul — bepul akkauntlar pulidan
MODE_SUB = "sub"  # obuna sloti — pullik API
MODE_STARS = "stars"  # ⭐ balansdan — pullik API
MODE_ADMIN = "admin"  # admin — pullik API (bo'lmasa bepul pul)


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


def _pay_offer_keyboard(key: str, lang: str) -> InlineKeyboardMarkup:
    kb = topup_menu_keyboard(lang)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_pay_download", lang, price=STAR_PER_DOWNLOAD),
                    callback_data=f"paydl:{key}",
                )
            ],
            *kb.inline_keyboard,
        ]
    )


def _new_offer(chat_id: int, link: str, slug: str, platform_name: str) -> str:
    now = time.time()
    for k in [k for k, v in _pay_offers.items() if now - v[4] > _OFFER_TTL_SECONDS]:
        _pay_offers.pop(k, None)
    key = secrets.token_hex(6)
    _pay_offers[key] = (chat_id, link, slug, platform_name, now)
    return key


async def _charge_stars(chat_id: int) -> int | None:
    """⭐ yechadi. Balans yetmasa None."""
    user = await get_user(chat_id)
    if not user or user["balance"] < STAR_PER_DOWNLOAD:
        return None
    return await update_balance(chat_id, -STAR_PER_DOWNLOAD, reason="download_payment")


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

    bot: Bot = message.bot
    auto = DOWNORA_AUTO and slug and await downora.has_credentials()

    # 1) Admin
    if admin:
        mode = MODE_ADMIN
        await message.answer(t("download_accepted", lang, cost=0, balance=user["balance"]))
    else:
        sub = await get_active_sub(chat_id)
        # 2) Bir martalik bepul — obunasi yo'qlar uchun, bepul akkauntlardan
        if sub is None and auto and await claim_free_download(chat_id, FREE_DOWNLOADS_PER_USER):
            mode = MODE_FREE
            await message.answer(t("download_accepted_free", lang))
        else:
            allowed, sub = await consume_download(chat_id)
            if allowed:
                # 3) Obuna — pullik API
                mode = MODE_SUB
                await message.answer(t("download_accepted_sub", lang))
            else:
                # 4) ⭐ balans — pullik API
                new_balance = await _charge_stars(chat_id)
                if new_balance is None:
                    if sub is not None:
                        text = t("sub_limit_reached", lang, limit=sub["daily_limit"])
                    else:
                        text = t(
                            "insufficient_balance",
                            lang,
                            required=STAR_PER_DOWNLOAD,
                            balance=user["balance"],
                        )
                    await message.answer(text, reply_markup=topup_menu_keyboard(lang))
                    return
                mode = MODE_STARS
                await message.answer(
                    t("download_accepted", lang, cost=STAR_PER_DOWNLOAD, balance=new_balance)
                )

    if auto:
        asyncio.create_task(_auto_fulfil(bot, chat_id, user, link, slug, platform_name, mode))
        return

    # Avtomatik rejim o'chiq — adminga xabar, admin qo'lda fayl yuboradi.
    refund_stars = STAR_PER_DOWNLOAD if mode == MODE_STARS else 0
    await _notify_admins(bot, chat_id, user, link, platform_name, refund_stars)


@router.callback_query(F.data.startswith("paydl:"))
async def cb_pay_download(callback: CallbackQuery, bot: Bot) -> None:
    """Bepul limit tugaganda: foydalanuvchi ⭐ bilan to'lab, pullik API orqali yuklaydi."""
    key = callback.data.split(":", 1)[1]
    chat_id = callback.from_user.id
    user = await get_user(chat_id)
    lang = user["language"] if user else "uz"

    offer = _pay_offers.get(key)
    if not offer or offer[0] != chat_id:
        await callback.answer(t("offer_expired", lang), show_alert=True)
        return

    new_balance = await _charge_stars(chat_id)
    if new_balance is None:
        await callback.answer()
        await callback.message.answer(
            t(
                "insufficient_balance",
                lang,
                required=STAR_PER_DOWNLOAD,
                balance=user["balance"] if user else 0,
            ),
            reply_markup=topup_menu_keyboard(lang),
        )
        return

    _pay_offers.pop(key, None)
    _, link, slug, platform_name, _ = offer
    await callback.answer()
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(
        t("download_accepted", lang, cost=STAR_PER_DOWNLOAD, balance=new_balance)
    )
    asyncio.create_task(
        _auto_fulfil(bot, chat_id, user, link, slug, platform_name, MODE_STARS)
    )


async def _refund(chat_id: int, mode: str) -> None:
    if mode == MODE_FREE:
        await refund_free_download(chat_id)
    elif mode == MODE_SUB:
        await refund_slot(chat_id)
    elif mode == MODE_STARS:
        await update_balance(chat_id, STAR_PER_DOWNLOAD, reason="download_refund")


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


def _dead_token_notifier(bot: Bot):
    async def _hook(token_id: int, label: str, code: str) -> None:
        text = (
            f"🔴 Bepul Downora akkaunti #{token_id} ({label or '—'}) ishlamay qoldi: {code}.\n"
            "Akkauntga qayta kiring va yangi tokenni /addtoken <token> bilan qo'shing.\n"
            "Ro'yxat: /tokens"
        )
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id, text)
            except Exception as e:
                logger.error("Dead token notify %s: %s", admin_id, e)

    return _hook


async def _auto_fulfil(
    bot: Bot,
    chat_id: int,
    user: dict,
    link: str,
    slug: str,
    platform_name: str,
    mode: str,
) -> None:
    """downora'dan faylni olib, foydalanuvchiga yuboradi.

    MODE_FREE — bepul akkauntlar pulidan; qolganlari — pullik API.
    Xato bo'lsa sarflangan narsa (bepul urinish / obuna sloti / ⭐) qaytariladi.
    """
    lang = user["language"]
    idem = f"tg-{chat_id}-{int(time.time())}-{slug}"
    hook = _dead_token_notifier(bot)

    try:
        if mode == MODE_FREE:
            result = await downora.request_free(slug, link, idem, on_dead_token=hook)
        else:
            result = await downora.request_paid(slug, link, idem, on_dead_token=hook)
    except downora.DownoraError as e:
        await _refund(chat_id, mode)

        if mode == MODE_FREE and e.code == downora.POOL_EXHAUSTED:
            # Bugungi bepul limit tugagan — ertaga qaytsin yoki ⭐ bilan yuklasin
            logger.info("Free pool exhausted (chat=%s)", chat_id)
            fresh = await get_user(chat_id) or user
            if fresh["balance"] >= STAR_PER_DOWNLOAD:
                key = _new_offer(chat_id, link, slug, platform_name)
                markup = _pay_offer_keyboard(key, lang)
            else:
                markup = topup_menu_keyboard(lang)
            try:
                await bot.send_message(
                    chat_id,
                    t(
                        "free_pool_exhausted",
                        lang,
                        price=STAR_PER_DOWNLOAD,
                        balance=fresh["balance"],
                    ),
                    reply_markup=markup,
                )
            except Exception:
                pass
            return

        logger.warning(
            "Downora auto-fulfil failed (chat=%s slug=%s mode=%s): %s", chat_id, slug, mode, e
        )
        failed_key = "download_failed_free" if mode == MODE_FREE else "download_failed_refund"
        try:
            await bot.send_message(chat_id, t(failed_key, lang))
        except Exception:
            pass
        if e.code == downora.POOL_EXHAUSTED:
            note = (
                "⚠️ Pullik API kaliti yo'q va bepul akkauntlar limiti tugagan. "
                "Qaytarildi. Qo'lda yuboring."
            )
        elif e.is_auth:
            note = (
                f"⚠️ Downora pullik API kaliti rad etildi ({e.code}). "
                "DOWNORA_API_KEY ni tekshiring. Qaytarildi."
            )
        elif e.code in downora.QUOTA_CODES and mode != MODE_FREE:
            note = (
                f"⚠️ Downora pullik akkaunt balansi tugadi ({e.code}). "
                "Balansni to'ldiring. Qaytarildi. Qo'lda yuboring."
            )
        else:
            note = f"⚠️ Avtomatik xato: {e.code}. Qaytarildi. Qo'lda yuboring."
        refund_stars = STAR_PER_DOWNLOAD if mode == MODE_STARS else 0
        await _notify_admins(bot, chat_id, user, link, platform_name, refund_stars, note=note)
        return

    logger.info("Downora ok (chat=%s mode=%s source=%s)", chat_id, mode, result.source)
    await _deliver(bot, chat_id, lang, result, platform_name)

    # Bepul/⭐ dan keyin balans yetmasa — to'ldirishni tavsiya qilamiz
    if mode in (MODE_FREE, MODE_STARS):
        fresh = await get_user(chat_id)
        if fresh and fresh["balance"] < STAR_PER_DOWNLOAD and not await get_active_sub(chat_id):
            try:
                await bot.send_message(
                    chat_id,
                    t("low_balance_hint", lang, balance=fresh["balance"], price=STAR_PER_DOWNLOAD),
                    reply_markup=topup_menu_keyboard(lang),
                )
            except Exception:
                pass


async def _deliver(
    bot: Bot, chat_id: int, lang: str, result: downora.DownoraResult, platform_name: str
) -> None:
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
        if e.code != "TOO_LARGE":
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
