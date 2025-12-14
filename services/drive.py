from __future__ import annotations

import asyncio
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


SCOPES = ["https://www.googleapis.com/auth/drive"]


def _build_service(credentials_file: Path):
    creds = Credentials.from_service_account_file(str(credentials_file), scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _ensure_folder(service, name: str, parent_id: Optional[str]) -> str:
    query_parts = [
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
        f"name = '{name}'",
    ]
    if parent_id:
        query_parts.append(f"'{parent_id}' in parents")
    query = " and ".join(query_parts)
    response = service.files().list(q=query, spaces="drive", fields="files(id,name)", pageSize=1).execute()
    files = response.get("files", [])
    if files:
        return files[0]["id"]
    metadata = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        metadata["parents"] = [parent_id]
    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def _upload_file_sync(
    local_path: Path,
    *,
    category: str,
    subcategory: str,
    request_id: int,
    root_folder_id: str,
    credentials_file: Path,
) -> str:
    service = _build_service(credentials_file)
    category_id = _ensure_folder(service, category, root_folder_id)
    subcategory_id = _ensure_folder(service, subcategory, category_id)
    month_name = datetime.utcnow().strftime("%Y-%m")
    month_id = _ensure_folder(service, month_name, subcategory_id)

    dest_name = f"{request_id}{Path(local_path).suffix}"
    media = MediaFileUpload(str(local_path), resumable=True)
    file = (
        service.files()
        .create(
            body={"name": dest_name, "parents": [month_id]},
            media_body=media,
            fields="id, webViewLink, webContentLink",
        )
        .execute()
    )
    file_id = file["id"]
    service.permissions().create(fileId=file_id, body={"type": "anyone", "role": "reader"}).execute()
    return file.get("webViewLink") or file.get("webContentLink") or f"https://drive.google.com/file/d/{file_id}/view"


async def upload_to_drive(
    local_path: Path,
    *,
    category: str,
    subcategory: str,
    request_id: int,
    root_folder_id: str,
    credentials_file: Path | str,
) -> str:
    """
    Загружает файл и возвращает публичную ссылку.
    Структура: Категория/Подкатегория/YYYY-MM/Request_ID.ext
    """
    return await asyncio.to_thread(
        _upload_file_sync,
        Path(local_path),
        category=category,
        subcategory=subcategory,
        request_id=request_id,
        root_folder_id=root_folder_id,
        credentials_file=Path(credentials_file),
    )
