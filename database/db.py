from __future__ import annotations

from pathlib import Path

import aiosqlite
import json

from database.models import ServiceRequest

_UNSET = object()

SCHEMA = """
CREATE TABLE IF NOT EXISTS service_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    warehouse TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    amount REAL NOT NULL,
    comment TEXT,
    file_id TEXT,
    file_name TEXT,
    file_path TEXT,
    file_drive_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    approval_step INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 1,
    current_approver_id INTEGER,
    history TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


async def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON;")
        await db.execute(SCHEMA)
        await db.commit()


async def insert_request(db_path: Path, request: ServiceRequest) -> int:
    query = """
    INSERT INTO service_requests (
        user_id, username, warehouse, category, subcategory, amount,
        comment, file_id, file_name, file_path, file_drive_url, status,
        approval_step, total_steps, current_approver_id, history
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    values = (
        request.user_id,
        request.username,
        request.warehouse,
        request.category,
        request.subcategory,
        request.amount,
        request.comment,
        request.file_id,
        request.file_name,
        request.file_path,
        request.file_drive_url,
        request.status,
        request.approval_step,
        request.total_steps,
        request.current_approver_id,
        json.dumps(request.history or []),
    )
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(query, values)
        await db.commit()
        return cursor.lastrowid


async def get_request(db_path: Path, request_id: int) -> aiosqlite.Row | None:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM service_requests WHERE id = ?", (request_id,))
        return await cursor.fetchone()


async def update_request(
    db_path: Path,
    request_id: int,
    *,
    status: str | None = None,
    approval_step: int | None = None,
    current_approver_id=_UNSET,
    history: list[dict] | None = None,
    file_drive_url=_UNSET,
) -> None:
    parts: list[str] = []
    params: list = []
    if status is not None:
        parts.append("status = ?")
        params.append(status)
    if approval_step is not None:
        parts.append("approval_step = ?")
        params.append(approval_step)
    if current_approver_id is not _UNSET:
        parts.append("current_approver_id = ?")
        params.append(current_approver_id)
    if history is not None:
        parts.append("history = ?")
        params.append(json.dumps(history))
    if file_drive_url is not _UNSET:
        parts.append("file_drive_url = ?")
        params.append(file_drive_url)
    if not parts:
        return
    query = f"UPDATE service_requests SET {', '.join(parts)} WHERE id = ?"
    params.append(request_id)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(query, params)
        await db.commit()
