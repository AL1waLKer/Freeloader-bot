import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import is_admin
from i18n import t
from keyboards.inline import broadcast_confirm_keyboard
from services.broadcast_service import run_broadcast
from states.fsm_states import BroadcastState

router = Router()
logger = logging.getLogger(__name__)


_POST_PROMPT = (
    "Yubormoqchi bo'lgan postni menga yuboring "
    "(matn, rasm, video — caption bilan yoki captionsiz)."
)


@router.message(Command("post"))
async def cmd_post(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    await state.set_state(BroadcastState.waiting_content)
    await message.answer(_POST_PROMPT)


@router.callback_query(F.data == "admin:post")
async def cb_post(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    await state.set_state(BroadcastState.waiting_content)
    await callback.message.answer(_POST_PROMPT)
    await callback.answer()


@router.message(BroadcastState.waiting_content)
async def receive_broadcast_content(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    await state.update_data(
        from_chat_id=message.chat.id,
        message_id=message.message_id,
    )

    await message.copy_to(message.chat.id)
    await message.answer(
        t("broadcast_preview", "uz"),
        reply_markup=broadcast_confirm_keyboard("uz"),
    )


@router.callback_query(F.data == "broadcast:send")
async def broadcast_send(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer()
        return

    data = await state.get_data()
    from_chat_id = data.get("from_chat_id")
    msg_id = data.get("message_id")

    if not from_chat_id or not msg_id:
        await callback.answer("Post topilmadi", show_alert=True)
        return

    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(t("broadcast_started", "uz"))

    import asyncio

    asyncio.create_task(
        run_broadcast(bot, from_chat_id, msg_id, callback.from_user.id)
    )
    await callback.answer()


@router.callback_query(F.data == "broadcast:cancel")
async def broadcast_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer()
        return

    await state.clear()
    await callback.message.edit_text(t("broadcast_cancelled", "uz"))
    await callback.answer()
