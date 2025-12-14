from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
load_dotenv(ENV_FILE)


@dataclass(slots=True)
class Settings:
    bot_token: str
    db_path: Path
    upload_dir: Path
    approver_ids: list[int]
    gdrive_root_id: str
    google_service_account_file: Path
    gsheet_id: str
    gsheet_worksheet: str


def load_settings() -> Settings:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is required in .env")

    approver_ids_raw = os.getenv("APPROVER_IDS", "")
    approver_ids = [int(x.strip()) for x in approver_ids_raw.split(",") if x.strip()]
    if not approver_ids:
        raise RuntimeError("APPROVER_IDS is required (comma-separated Telegram user ids)")

    gdrive_root_id = os.getenv("GDRIVE_ROOT_FOLDER_ID", "").strip()
    if not gdrive_root_id:
        raise RuntimeError("GDRIVE_ROOT_FOLDER_ID is required")

    sa_path_raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    if not sa_path_raw:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_FILE is required")
    sa_path = Path(sa_path_raw).expanduser()

    gsheet_id = os.getenv("GSPREAD_SHEET_ID", "").strip()
    if not gsheet_id:
        raise RuntimeError("GSPREAD_SHEET_ID is required")
    gsheet_worksheet = os.getenv("GSPREAD_SHEET_NAME", "Sheet1").strip() or "Sheet1"

    data_dir = BASE_DIR / "data"
    upload_dir = data_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    db_path = data_dir / "service_requests.db"

    return Settings(
        bot_token=bot_token,
        db_path=db_path,
        upload_dir=upload_dir,
        approver_ids=approver_ids,
        gdrive_root_id=gdrive_root_id,
        google_service_account_file=sa_path,
        gsheet_id=gsheet_id,
        gsheet_worksheet=gsheet_worksheet,
    )
