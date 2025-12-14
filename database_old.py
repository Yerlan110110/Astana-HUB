from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import aiosqlite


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
    file_drive_url TEXT,
    file_local_path TEXT,
    status TEXT NOT NULL DEFAULT \'pending\',
    approval_step INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 1,
    current_approver_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


async def init_db(db_path: Path) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(SCHEMA)
        await db.commit()


async def create_request(
    db_path: Path,
    *,
    user_id: int,
    username: str,
    warehouse: str,
    category: str,
    subcategory: str,
    amount: float,
    comment: str,
    file_drive_url: str,
    file_local_path: str,
    total_steps: int,
    approver_id: Optional[int],
) -> int:
    query = """
        INSERT INTO service_requests (
            user_id, username, warehouse, category, subcategory, amount,
            comment, file_drive_url, file_local_path, total_steps,
            current_approver_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    values = (
        user_id,
        username,
        warehouse,
        category,
        subcategory,
        amount,
        comment,
        file_drive_url,
        file_local_path,
        total_steps,
        approver_id,
    )
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(query, values)
        await db.commit()
        return cursor.lastrowid


async def get_request(db_path: Path, request_id: int) -> Optional[aiosqlite.Row]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM service_requests WHERE id = ?", (request_id,)
        )
        return await cursor.fetchone()


async def update_request(
    db_path: Path,
    request_id: int,
    *,
    status: Optional[str] = None,
    approval_step: Optional[int] = None,
    approver_id: Optional[int] = None,
) -> None:
    parts: list[str] = []
    params: list[Any] = []
    if status is not None:
        parts.append("status = ?")
        params.append(status)
    if approval_step is not None:
        parts.append("approval_step = ?")
        params.append(approval_step)
    if approver_id is not None:
        parts.append("current_approver_id = ?")
        params.append(approver_id)
    if not parts:
        return
    parts.append("updated_at = CURRENT_TIMESTAMP")
    set_clause = ", ".join(parts)
    params.append(request_id)
    query = f"UPDATE service_requests SET {set_clause} WHERE id = ?"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(query, params)
        await db.commit()