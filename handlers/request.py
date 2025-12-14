from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import Settings
from database.db import get_request, insert_request, update_request
from database.models import ServiceRequest
from services.drive import upload_to_drive
from services.sheets import append_request_to_sheet, update_status_in_sheet
from states.request import RequestStates

WAREHOUSES = ["Алматы", "Капчагай"]
CATEGORIES = {
    "IT": ["Ноутбуки", "Серверное оборудование"],
    "Офис": ["Мебель", "Расходники"],
    "Логистика": ["Доставка", "Складские работы"],
}


def _inline_keyboard(options: list[str], prefix: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in options:
        builder.button(text=item, callback_data=f"{prefix}:{item}")
    builder.adjust(1)
    return builder.as_markup()


def _confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data="confirm_request")
    builder.button(text="↩️ Отмена", callback_data="cancel_request")
    builder.adjust(2)
    return builder.as_markup()


def _approval_keyboard(request_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Утвердить", callback_data=f"approve:{request_id}")
    builder.button(text="Отклонить", callback_data=f"reject:{request_id}")
    builder.adjust(2)
    return builder.as_markup()


def setup_request_router(settings: Settings) -> Router:
    router = Router()

    @router.message(CommandStart())
    async def start(message: Message, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(RequestStates.warehouse)
        await message.answer(
            "Выбери склад:",
            reply_markup=_inline_keyboard(WAREHOUSES, "wh"),
        )

    @router.callback_query(RequestStates.warehouse, F.data.startswith("wh:"))
    async def warehouse_chosen(callback: CallbackQuery, state: FSMContext) -> None:
        warehouse = callback.data.split(":", maxsplit=1)[1]
        await state.update_data(warehouse=warehouse)
        await state.set_state(RequestStates.category)
        await callback.message.edit_text(
            f"Склад: {warehouse}\nВыбери категорию:",
            reply_markup=_inline_keyboard(list(CATEGORIES.keys()), "cat"),
        )
        await callback.answer()

    @router.callback_query(RequestStates.category, F.data.startswith("cat:"))
    async def category_chosen(callback: CallbackQuery, state: FSMContext) -> None:
        category = callback.data.split(":", maxsplit=1)[1]
        await state.update_data(category=category)
        await state.set_state(RequestStates.subcategory)
        subcats = CATEGORIES.get(category, [])
        await callback.message.edit_text(
            f"Категория: {category}\nВыбери подкатегорию:",
            reply_markup=_inline_keyboard(subcats, "subcat"),
        )
        await callback.answer()

    @router.callback_query(RequestStates.subcategory, F.data.startswith("subcat:"))
    async def subcategory_chosen(callback: CallbackQuery, state: FSMContext) -> None:
        subcategory = callback.data.split(":", maxsplit=1)[1]
        await state.update_data(subcategory=subcategory)
        await state.set_state(RequestStates.amount)
        await callback.message.edit_text("Введи сумму (только число):")
        await callback.answer()

    @router.message(RequestStates.amount)
    async def amount_entered(message: Message, state: FSMContext) -> None:
        try:
            amount = float(message.text.replace(",", "."))
        except (ValueError, AttributeError):
            await message.answer("Нужна сумма числом, попробуй еще раз.")
            return
        await state.update_data(amount=amount)
        await state.set_state(RequestStates.comment)
        await message.answer("Комментарий (можно пропустить, отправь '-' если нет):")

    @router.message(RequestStates.comment)
    async def comment_entered(message: Message, state: FSMContext) -> None:
        comment = "" if not message.text or message.text.strip() == "-" else message.text.strip()
        await state.update_data(comment=comment)
        await state.set_state(RequestStates.file)
        await message.answer("Пришли файл (pdf или фото).")

    @router.message(RequestStates.file, F.document | F.photo)
    async def file_received(message: Message, state: FSMContext, bot: Bot) -> None:
        file_id: str
        file_name: str
        if message.document:
            doc = message.document
            if doc.mime_type and not (
                doc.mime_type.startswith("application/pdf") or doc.mime_type.startswith("image/")
            ):
                await message.answer("Нужен pdf или изображение.")
                return
            file_id = doc.file_id
            file_name = doc.file_name or f"document_{doc.file_unique_id}.bin"
        else:
            photo = message.photo[-1]
            file_id = photo.file_id
            file_name = f"photo_{photo.file_unique_id}.jpg"

        save_path = settings.upload_dir / file_name
        await bot.download(file_id, destination=save_path)

        await state.update_data(file_id=file_id, file_name=file_name, file_path=str(save_path))
        await state.set_state(RequestStates.confirm)
        data = await state.get_data()
        await message.answer(_format_summary(data), reply_markup=_confirm_keyboard())

    @router.message(RequestStates.file)
    async def file_expected(message: Message) -> None:
        await message.answer("Пришли pdf или изображение.")

    @router.callback_query(RequestStates.confirm, F.data == "cancel_request")
    async def cancel_request(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await callback.message.edit_text("Заявка отменена. /start чтобы начать заново.")
        await callback.answer()

    @router.callback_query(RequestStates.confirm, F.data == "confirm_request")
    async def confirm_request(callback: CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        request_id = await _save_request(callback, data, settings)
        drive_link = await upload_to_drive(
            Path(data["file_path"]),
            category=data["category"],
            subcategory=data["subcategory"],
            request_id=request_id,
            root_folder_id=settings.gdrive_root_id,
            credentials_file=settings.google_service_account_file,
        )
        await update_request(settings.db_path, request_id, file_drive_url=drive_link)
        data["file_drive_url"] = drive_link
        await append_request_to_sheet(
            {
                "id": request_id,
                "author": callback.from_user.username or callback.from_user.id,
                "warehouse": data["warehouse"],
                "category": data["category"],
                "subcategory": data["subcategory"],
                "amount": data["amount"],
                "comment": data.get("comment"),
                "status": "pending",
            },
            settings,
        )
        await _notify_approver(
            bot=callback.bot,
            approver_id=settings.approver_ids[0],
            request_id=request_id,
            payload=data,
            step=1,
            total=len(settings.approver_ids),
        )
        await callback.message.edit_text("Заявка сохранена и отправлена.")
        await state.clear()
        await callback.answer("Сохранено")

    @router.callback_query(F.data.startswith("approve:") | F.data.startswith("reject:"))
    async def approval_action(callback: CallbackQuery) -> None:
        action, _, req_id_str = callback.data.partition(":")
        request_id = int(req_id_str)
        row = await get_request(settings.db_path, request_id)
        if not row:
            await callback.answer("Заявка не найдена", show_alert=True)
            return
        if row["current_approver_id"] != callback.from_user.id:
            await callback.answer("Вы не текущий согласователь", show_alert=True)
            return
        history = json.loads(row["history"])
        if action == "approve":
            await _handle_approve(callback, row, history, settings)
        else:
            await _handle_reject(callback, row, history, settings)

    return router


async def _save_request(callback: CallbackQuery, data: dict, settings: Settings) -> int:
    request = ServiceRequest(
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        warehouse=data["warehouse"],
        category=data["category"],
        subcategory=data["subcategory"],
        amount=float(data["amount"]),
        comment=data.get("comment", ""),
        file_id=data["file_id"],
        file_name=data["file_name"],
        file_path=data["file_path"],
        file_drive_url="",
        status="pending",
        approval_step=0,
        total_steps=len(settings.approver_ids),
        current_approver_id=settings.approver_ids[0],
        history=[
            {"action": "created", "by": callback.from_user.id, "ts": datetime.utcnow().isoformat()}
        ],
    )
    return await insert_request(settings.db_path, request)


def _format_summary(data: dict) -> str:
    comment = data.get("comment") or "-"
    return (
        "Проверь данные:\n"
        f"Склад: {data['warehouse']}\n"
        f"Категория: {data['category']}\n"
        f"Подкатегория: {data['subcategory']}\n"
        f"Сумма: {data['amount']}\n"
        f"Комментарий: {comment}\n"
        f"Файл: {data.get('file_name')}"
    )


async def _notify_approver(bot: Bot, approver_id: int, request_id: int, payload: dict, step: int, total: int) -> None:
    file_info = payload.get("file_drive_url") or payload.get("file_name")
    text = (
        f"Заявка #{request_id}\n"
        f"Этап {step}/{total}\n"
        f"Склад: {payload['warehouse']}\n"
        f"Категория: {payload['category']}\n"
        f"Подкатегория: {payload['subcategory']}\n"
        f"Сумма: {payload['amount']}\n"
        f"Комментарий: {payload.get('comment') or '-'}\n"
        f"Файл: {file_info}"
    )
    await bot.send_message(approver_id, text, reply_markup=_approval_keyboard(request_id))


async def _handle_approve(callback: CallbackQuery, row, history: list[dict], settings: Settings) -> None:
    request_id = row["id"]
    next_step = row["approval_step"] + 1
    total = row["total_steps"]
    history.append({"action": "approved", "by": callback.from_user.id, "ts": datetime.utcnow().isoformat()})

    if next_step >= total:
        await update_request(
            settings.db_path,
            request_id,
            status="approved",
            approval_step=next_step,
            current_approver_id=None,
            history=history,
        )
        await update_status_in_sheet(request_id, "approved", settings)
        await callback.bot.send_message(row["user_id"], f"Заявка #{request_id} утверждена ✅")
        await callback.message.edit_text(f"Заявка #{request_id} утверждена окончательно.")
        await callback.answer("Утверждено")
    else:
        next_approver = settings.approver_ids[next_step]
        await update_request(
            settings.db_path,
            request_id,
            approval_step=next_step,
            current_approver_id=next_approver,
            history=history,
        )
        await callback.answer("Передано дальше")
        payload = {
            "warehouse": row["warehouse"],
            "category": row["category"],
            "subcategory": row["subcategory"],
            "amount": row["amount"],
            "comment": row["comment"],
            "file_name": row["file_name"],
            "file_drive_url": row["file_drive_url"],
        }
        await _notify_approver(callback.bot, next_approver, request_id, payload, next_step + 1, total)
        await callback.message.edit_text(f"Заявка #{request_id} согласована и передана дальше.")


async def _handle_reject(callback: CallbackQuery, row, history: list[dict], settings: Settings) -> None:
    request_id = row["id"]
    history.append({"action": "rejected", "by": callback.from_user.id, "ts": datetime.utcnow().isoformat()})
    await update_request(
        settings.db_path,
        request_id,
        status="rejected",
        approval_step=row["approval_step"],
        current_approver_id=None,
        history=history,
    )
    await update_status_in_sheet(request_id, "rejected", settings)
    await callback.bot.send_message(row["user_id"], f"Заявка #{request_id} отклонена ❌")
    await callback.message.edit_text(f"Заявка #{request_id} отклонена.")
    await callback.answer("Отклонено")
