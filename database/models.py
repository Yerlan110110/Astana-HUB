from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(slots=True)
class ServiceRequest:
    user_id: int
    username: Optional[str]
    warehouse: str
    category: str
    subcategory: str
    amount: float
    comment: str
    file_id: str
    file_name: str
    file_path: str
    file_drive_url: str = ""
    status: str = "pending"
    approval_step: int = 0
    total_steps: int = 1
    current_approver_id: Optional[int] = None
    history: Optional[list[dict]] = None
    id: Optional[int] = None
