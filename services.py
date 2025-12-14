from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

from config import Settings


async def upload_to_drive(local_path: Path, settings: Settings) -> str:
    # Заглушка: имитируем загрузку файла и возвращаем ссылку в условной папке
    await asyncio.sleep(0)
    return f"https://drive.google.com/folder/{settings.gdrive_folder_id}/{local_path.name}"


async def append_to_sheet(data: dict[str, Any], settings: Settings) -> None:
    # Заглушка: отправляем данные в Google Sheets (оставляем для интеграции)
    await asyncio.sleep(0)
    log_line = (
        f"[{datetime.utcnow().isoformat()}] SHEET APPEND -> "
        f"request_id={data.get('request_id')} amount={data.get('amount')}"
    )
    print(log_line)