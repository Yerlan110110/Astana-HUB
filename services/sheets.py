from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import gspread
from gspread.exceptions import CellNotFound

from config import Settings


def _get_ws(settings: Settings):
    client = gspread.service_account(filename=str(settings.google_service_account_file))
    sh = client.open_by_key(settings.gsheet_id)
    return sh.worksheet(settings.gsheet_worksheet)


def _append_sync(data: dict, settings: Settings) -> None:
    ws = _get_ws(settings)
    row = [
        data["id"],
        datetime.utcnow().isoformat(),
        data.get("author") or "",
        data["warehouse"],
        data["category"],
        data["subcategory"],
        data["amount"],
        data.get("comment") or "",
        data.get("status") or "pending",
    ]
    ws.append_row(row, value_input_option="USER_ENTERED")


def _update_status_sync(request_id: int, status: str, settings: Settings) -> None:
    ws = _get_ws(settings)
    try:
        cell = ws.find(str(request_id), in_column=1)
    except CellNotFound:
        return
    ws.update_cell(cell.row, 9, status)


async def append_request_to_sheet(data: dict, settings: Settings) -> None:
    await asyncio.to_thread(_append_sync, data, settings)


async def update_status_in_sheet(request_id: int, status: str, settings: Settings) -> None:
    await asyncio.to_thread(_update_status_sync, request_id, status, settings)
