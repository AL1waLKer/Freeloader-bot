"""Telegram Stars orqali to'ldirish: balans paketlari va tarif planlar."""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from config import (
    REFERRAL_PURCHASE_PERCENT,
    STAR_PACKS,
    SUB_PLANS,
)
from database.subscriptions import activate_sub, get_active_sub
from database.topups import record_purchase
from database.users import get_user, update_balance
from i18n import t
from keyboards.inline import topup_menu_keyboard

router = Router()
logger = logging.getLogger(__name__)


async def show_topup_menu(message: Message, lang: str, edit: bool = False) -> None:
    send = message.edit_text if edit else message.answer
    try:
        await send(t("topup_menu_text", lang), reply_markup=topup_menu_keyboard(lang))
    except Exception:
        await message.answer(
            t("topup_menu_text", lang), reply_markup=topup_menu_keyboard(lang)
        )


@router.callback_query(F.data == "topup:start")
async def cb_topup(callback: CallbackQuery) -> None:
    user = await get_user(callback.from_user.id)
    lang = user["language"] if user else "uz"
    await show_topup_menu(callback.message, lang, edit=True)
    await callback.answer()


@router.callback_query(F.data == "topup:back")
async def cb_topup_back(callback: CallbackQuery) -> None:
    from handlers.balance import build_balance_text
    from keyboards.inline import topup_inline

    user = await get_user(callback.from_user.id)
    if not user:
        await callback.answer()
        return
    text = await build_balance_text(callback.from_user.id, user)
    try:
        await callback.message.edit_text(
            text, reply_markup=topup_inline(user["language"])
        )
    except Exception:
        await callback.message.answer(
            text, reply_markup=topup_inline(user["language"])
        )
    await callback.answer()


@router.callback_query(F.data.startswith("buy:pack:"))
async def cb_buy_pack(callback: CallbackQuery, bot: Bot) -> None:
    idx = int(callback.data.split(":")[2])
    if not 0 <= idx < len(STAR_PACKS):
        await callback.answer()
        return
    pay, credited = STAR_PACKS[idx]
    user = await get_user(callback.from_user.id)
    lang = user["language"] if user else "uz"
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=t("pack_invoice_title", lang, credited=credited),
        description=t("pack_invoice_desc", lang, pay=pay, credited=credited),
        payload=f"pack:{idx}",
        currency="XTR",
        prices=[LabeledPrice(label=f"{credited} ⭐", amount=pay)],
    )
    await callback.answer()


@router.callback_query(F.data.startswith("buy:sub:"))
async def cb_buy_sub(callback: CallbackQuery, bot: Bot) -> None:
    key = callback.data.split(":")[2]
    plan = SUB_PLANS.get(key)
    if not plan:
        await callback.answer()
        return
    name, price, days, limit = plan
    user = await get_user(callback.from_user.id)
    lang = user["language"] if user else "uz"
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=t("sub_invoice_title", lang, name=name),
        description=t("sub_invoice_desc", lang, name=name, days=days, limit=limit),
        payload=f"sub:{key}",
        currency="XTR",
        prices=[LabeledPrice(label=name, amount=price)],
    )
    await callback.answer()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


async def _pay_referral_bonus(bot: Bot, buyer: dict, stars_paid: int) -> None:
    ref_id = buyer.get("referred_by")
    if not ref_id:
        return
    bonus = stars_paid * REFERRAL_PURCHASE_PERCENT // 100
    if bonus <= 0:
        return
    ref_balance = await update_balance(ref_id, bonus, reason="referral_purchase")
    referrer = await get_user(ref_id)
    if not referrer:
        return
    try:
        await bot.send_message(
            ref_id,
            t(
                "referral_purchase_bonus",
                referrer["language"],
                bonus=bonus,
                name=buyer.get("full_name") or "—",
                balance=ref_balance,
            ),
        )
    except Exception as e:
        logger.error("Referral purchase bonus notify %s: %s", ref_id, e)


@router.message(F.successful_payment)
async def on_success(message: Message, bot: Bot) -> None:
    sp = message.successful_payment
    payload = sp.invoice_payload or ""
    stars_paid = sp.total_amount  # XTR: butun ⭐
    charge_id = sp.telegram_payment_charge_id
    chat_id = message.from_user.id
    user = await get_user(chat_id)
    lang = user["language"] if user else "uz"

    if payload.startswith("pack:"):
        idx = int(payload.split(":")[1])
        _, credited = STAR_PACKS[idx]
        new_balance = await update_balance(chat_id, credited, reason="topup_stars")
        await record_purchase(chat_id, stars_paid, credited, charge_id, kind="pack")
        await message.answer(
            t("topup_done", lang, credited=credited, balance=new_balance)
        )
        if user:
            await _pay_referral_bonus(bot, user, stars_paid)

    elif payload.startswith("sub:"):
        key = payload.split(":")[1]
        name, price, days, limit = SUB_PLANS[key]
        expires_at = await activate_sub(chat_id, key, days, limit)
        await record_purchase(chat_id, stars_paid, 0, charge_id, kind="sub")
        await message.answer(
            t(
                "sub_activated",
                lang,
                name=name,
                limit=limit,
                until=expires_at[:16],
            )
        )
        if user:
            await _pay_referral_bonus(bot, user, stars_paid)

    else:
        logger.warning("Unknown successful_payment payload: %r", payload)


@router.message(Command("mysub"))
async def cmd_mysub(message: Message) -> None:
    user = await get_user(message.from_user.id)
    lang = user["language"] if user else "uz"
    sub = await get_active_sub(message.from_user.id)
    if not sub:
        await message.answer(t("sub_none", lang))
        return
    name = SUB_PLANS.get(sub["plan"], (sub["plan"],))[0]
    from database.subscriptions import _today

    used = sub["used_today"] if sub["used_date"] == _today() else 0
    await message.answer(
        t(
            "sub_status",
            lang,
            name=name,
            used=used,
            limit=sub["daily_limit"],
            until=sub["expires_at"][:16],
        )
    )
