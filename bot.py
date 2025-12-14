from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

from config import Settings, load_settings
from database import create_request, get_request, init_db, update_request
from services import append_to_sheet, upload_to_drive
from states import RequestStates

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = load_settings()

WAREHOUSES = [
    "Центральный склад",
    "Склад Астана",
    "Склад Алматы",
]

CATEGORIES = {
    "IT": ["Ноутбуки", "Сеть", "ПО"],
    "Офис": ["Мебель", "Расходники"],
    "Логистика": ["Транспорт", "Упаковка"],
}

CANCEL_TEXT = "Отмена"
CREATE_TEXT = "Создать заявку"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.button(text=CREATE_TEXT)
    builder.adjust(1)
    return builder.as_markup(resize_keyboard=True)


def build_keyboard(options: list[str], *, add_cancel: bool = True) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for option in options:
        builder.button(text=option)
    if add_cancel:
        builder.button(text=CANCEL_TEXT)
    builder.adjust(2)
    return builder.as_markup(resize_keyboard=True, one_time_keyboard=True)


def confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Подтвердить", callback_data="confirm_request")
    builder.button(text="Вернуться", callback_data="cancel_request")
    builder.adjust(2)
    return builder.as_markup()


def approval_keyboard(request_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Approve ?", callback_data=f"approve:{request_id}")
    builder.button(text="Reject ?", callback_data=f"reject:{request_id}")
    builder.adjust(2)
    return builder.as_markup()


def format_amount(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ")


def format_request_payload(payload: dict[str, Any]) -> str:
    comment = payload.get("comment") or "—"
    amount = format_amount(float(payload["amount"]))
    text = (
        "\n".join(
            [
                f"Склад: {payload['warehouse']}",
                f"Категория: {payload['category']}",
                f"Подкатегория: {payload['subcategory']}",
                f"Сумма: {amount}",
                f"Комментарий: {comment}",
                f"Файл: {payload.get('file_name', 'не прикреплен')}",
            ]
        )
    )
    return text


def format_request_row(row: Any) -> str:
    comment = row["comment"] or "—"
    amount = format_amount(row["amount"])
    return (
        f"Заявка №{row['id']}\n"
        f"Склад: {row['warehouse']}\n"
        f"Категория: {row['category']}\n"
        f"Подкатегория: {row['subcategory']}\n"
        f"Сумма: {amount}\n"
        f"Комментарий: {comment}\n"
        f"Файл: {row['file_drive_url'] or row['file_local_path']}\n"
        f"Статус: {row['status']}"
    )


async def notify_next_approver(bot: Bot, request_id: int) -> None:
    row = await get_request(settings.db_path, request_id)
    if not row:
        logger.error("Request %s not found for approval", request_id)
        return

    step = row["approval_step"]
    total = row["total_steps"]
    if step >= total:
        return

    approver_id = settings.approver_ids[step]
    await update_request(settings.db_path, request_id, approver_id=approver_id, status="in_progress")

    text = (
        f"Новая заявка №{request_id}\n"
        f"Этап {step + 1} из {total}\n"
        f"{format_request_row(row)}"
    )
    try:
        await bot.send_message(
            approver_id,
            text,
            reply_markup=approval_keyboard(request_id),
        )
    except TelegramBadRequest as exc:
        logger.error("Failed to notify approver %s: %s", approver_id, exc)


async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Привет! Я помогу оформить служебную записку. Нажми \"Создать заявку\".",
        reply_markup=main_menu_keyboard(),
    )


async def start_request_flow(message: Message, state: FSMContext) -> None:
    await state.set_state(RequestStates.warehouse)
    await message.answer(
        "Выбери склад:",
        reply_markup=build_keyboard(WAREHOUSES),
    )


async def cancel_flow(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Заявка отменена.", reply_markup=main_menu_keyboard())


async def warehouse_chosen(message: Message, state: FSMContext) -> None:
    if message.text not in WAREHOUSES:
        await message.answer("Выбери склад из списка.")
        return
    await state.update_data(warehouse=message.text)
    await state.set_state(RequestStates.category)
    await message.answer("Теперь категория:", reply_markup=build_keyboard(list(CATEGORIES.keys())))


async def category_chosen(message: Message, state: FSMContext) -> None:
    if message.text not in CATEGORIES:
        await message.answer("Категория должна быть из списка.")
        return
    await state.update_data(category=message.text)
    await state.set_state(RequestStates.subcategory)
    await message.answer(
        "Выбери подкатегорию:",
        reply_markup=build_keyboard(CATEGORIES[message.text]),
    )


async def subcategory_chosen(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    current_category = data.get("category")
    if not current_category:
        await message.answer("Сначала выбери категорию.")
        return
    valid_subcategories = CATEGORIES[current_category]
    if message.text not in valid_subcategories:
        await message.answer("Подкатегория должна быть из списка.")
        return
    await state.update_data(subcategory=message.text)
    await state.set_state(RequestStates.amount)
    await message.answer("Введи сумму (только число):", reply_markup=build_keyboard([], add_cancel=True))


async def amount_received(message: Message, state: FSMContext) -> None:
    try:
        value = float(message.text.replace(",", "."))
    except (ValueError, AttributeError):
        await message.answer("Нужна сумма в цифрах.")
        return
    if value <= 0:
        await message.answer("Сумма должна быть больше нуля.")
        return
    await state.update_data(amount=value)
    await state.set_state(RequestStates.comment)
    await message.answer("Добавь комментарий (или напиши -):")


async def comment_received(message: Message, state: FSMContext) -> None:
    comment = message.text or ""
    await state.update_data(comment=comment if comment != "-" else "")
    await state.set_state(RequestStates.file)
    await message.answer("Пришли файл (документ/фото).")


async def file_received(message: Message, state: FSMContext, bot: Bot) -> None:
    data: dict[str, Any]
    file_id: str
    file_name: str
    if message.document:
        file_id = message.document.file_id
        file_name = message.document.file_name or f"document_{message.document.file_unique_id}.bin"
    elif message.photo:
        photo = message.photo[-1]
        file_id = photo.file_id
        file_name = f"photo_{photo.file_unique_id}.jpg"
    else:
        await message.answer("Отправь документ или фото.")
        return

    local_path = settings.upload_dir / file_name
    await bot.download(file_id, destination=local_path)

    await state.update_data(file_local_path=str(local_path), file_name=file_name)
    await state.set_state(RequestStates.confirm)
    payload = await state.get_data()
    await message.answer(
        "Проверь данные:\n" + format_request_payload(payload),
        reply_markup=confirm_keyboard(),
        parse_mode=ParseMode.HTML,
    )


async def confirm_request(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    if not data:
        await callback.answer("Нет данных", show_alert=True)
        return
    local_path = Path(data["file_local_path"])
    drive_url = await upload_to_drive(local_path, settings)

    user = callback.from_user
    request_id = await create_request(
        settings.db_path,
        user_id=user.id,
        username=user.username or user.full_name,
        warehouse=data["warehouse"],
        category=data["category"],
        subcategory=data["subcategory"],
        amount=float(data["amount"]),
        comment=data.get("comment", ""),
        file_drive_url=drive_url,
        file_local_path=str(local_path),
        total_steps=len(settings.approver_ids),
        approver_id=settings.approver_ids[0],
    )

    await append_to_sheet(
        {
            "request_id": request_id,
            "user_id": user.id,
            "warehouse": data["warehouse"],
            "category": data["category"],
            "subcategory": data["subcategory"],
            "amount": data["amount"],
            "comment": data.get("comment", ""),
            "file": drive_url,
        },
        settings,
    )

    await state.clear()
    await callback.message.answer(
        f"Заявка №{request_id} отправлена на согласование.",
        reply_markup=main_menu_keyboard(),
    )
    await notify_next_approver(bot, request_id)
    await callback.answer("Отправлено")


async def cancel_request(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Данные очищены.", reply_markup=main_menu_keyboard())
    await callback.answer()


async def approval_action(callback: CallbackQuery, bot: Bot) -> None:
    action, _, request_id_str = callback.data.partition(":")
    request_id = int(request_id_str)
    row = await get_request(settings.db_path, request_id)
    if not row:
        await callback.answer("Заявка не найдена", show_alert=True)
        return

    user_id = callback.from_user.id
    expected_approver = row["current_approver_id"]
    if user_id != expected_approver:
        await callback.answer("Заявка у другого согласующего", show_alert=True)
        return

    if row["status"] == "rejected" or row["status"] == "approved":
        await callback.answer("Заявка уже обработана", show_alert=True)
        return

    if action == "approve":
        await handle_approve(bot, row, callback)
    else:
        await handle_reject(bot, row, callback)


async def handle_approve(bot: Bot, row: Any, callback: CallbackQuery) -> None:
    request_id = row["id"]
    step = row["approval_step"]
    total = row["total_steps"]
    next_step = step + 1

    if next_step >= total:
        await update_request(settings.db_path, request_id, status="approved", approval_step=next_step, approver_id=None)
        await bot.send_message(row["user_id"], f"Заявка №{request_id} утверждена ?")
        await bot.send_message(settings.report_chat_id, f"Заявка №{request_id} утверждена. {row['category']} / {row['subcategory']} / {format_amount(row['amount'])}")
        await callback.message.edit_text(format_request_row(row) + "\nСтатус: approved")
        await callback.answer("Утверждено")
    else:
        await update_request(
            settings.db_path,
            request_id,
            approval_step=next_step,
            approver_id=settings.approver_ids[next_step],
        )
        await callback.answer("Передано дальше")
        await callback.message.edit_text(format_request_row(row) + "\nСтатус: согласовано текущим")
        await notify_next_approver(bot, request_id)


async def handle_reject(bot: Bot, row: Any, callback: CallbackQuery) -> None:
    request_id = row["id"]
    await update_request(settings.db_path, request_id, status="rejected", approver_id=None)
    await bot.send_message(row["user_id"], f"Заявка №{request_id} отклонена ?")
    await bot.send_message(settings.report_chat_id, f"Заявка №{request_id} отклонена")
    await callback.message.edit_text(format_request_row(row) + "\nСтатус: rejected")
    await callback.answer("Отклонено")


async def main() -> None:
    await init_db(settings.db_path)
    bot = Bot(settings.bot_token, parse_mode=ParseMode.HTML)
    dp = Dispatcher()

    dp.message.register(cmd_start, CommandStart())
    dp.message.register(cancel_flow, F.text == CANCEL_TEXT)
    dp.message.register(start_request_flow, F.text.func(lambda text: text and text.lower() == CREATE_TEXT.lower()))
    dp.message.register(warehouse_chosen, RequestStates.warehouse)
    dp.message.register(category_chosen, RequestStates.category)
    dp.message.register(subcategory_chosen, RequestStates.subcategory)
    dp.message.register(amount_received, RequestStates.amount)
    dp.message.register(comment_received, RequestStates.comment)
    dp.message.register(file_received, RequestStates.file)

    dp.callback_query.register(confirm_request, F.data == "confirm_request")
    dp.callback_query.register(cancel_request, F.data == "cancel_request")
    dp.callback_query.register(approval_action, F.data.func(lambda data: data.startswith("approve:") or data.startswith("reject:")))

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())