import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from analytics.models import AdCampaign, seed_default_ad_campaigns
from auth.exam_room_models import ExamRoom, ExamSubmission, ensure_exam_room_tables
from core.storage import is_serverless_env, resolve_writable_db_path
from core.user_db import (
    USER_DB_PATH,
    SavedWorksheet,
    SiteSetting,
    User,
    UserBase,
    UserSessionLocal,
    init_user_db,
    user_engine,
)

# ---------------------------------------------------------------------------
# CORE SYSTEM DB (`databases/core_system.db`): lưu lịch sử đề (/q/...) & giao dịch.
# Bảng `users` & `site_settings` tách riêng tại `databases/core_users.db` (core/user_db.py).
# Ngân hàng câu hỏi nằm riêng ở `databases/{lang}/{curriculum}.db` (core/db_router.py).
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).resolve().parent.parent
CORE_DB_PATH = resolve_writable_db_path("CORE_DB_PATH", "core_system.db", _ROOT)
_LEGACY_DB_PATH = _ROOT / "worksheet_saas.db"

if not is_serverless_env() and not CORE_DB_PATH.exists() and _LEGACY_DB_PATH.exists():
    logging.getLogger("database").warning(
        "Chưa có %s -> tạm dùng %s. Hãy chạy: python scripts/shard_databases.py",
        CORE_DB_PATH,
        _LEGACY_DB_PATH.name,
    )
    CORE_DB_PATH = _LEGACY_DB_PATH

DATABASE_URL = f"sqlite:///{CORE_DB_PATH.as_posix()}"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    except Exception:
        pass
    finally:
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Worksheet(Base):
    __tablename__ = "worksheets"
    id = Column(String(36), primary_key=True, index=True)
    user_email = Column(String(255), index=True, nullable=False)
    title = Column(String(255), nullable=False)
    book_series = Column(String(100), index=True)
    grade = Column(Integer, index=True)
    unit_name = Column(String(150))
    worksheet_json = Column(Text, nullable=False)
    prompt_tokens = Column(Integer, default=0)
    cached_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    ai_cost_vnd = Column(Float, default=0.0)
    generation_time_ms = Column(Integer, default=0)
    qr_scan_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    transaction_code = Column(String(50), unique=True, index=True, nullable=False)
    user_email = Column(String(255), index=True, nullable=False)
    amount_vnd = Column(Integer, nullable=False)
    credits_added = Column(Integer, default=0)
    plan_type = Column(String(50), default="CREDITS")
    status = Column(String(30), default="PENDING", index=True)
    ad_event_sent = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


# SessionMaker đa nguồn cho SQLAdmin: định tuyến tự động User/SiteSetting/AdCampaign -> core_users.db
# và Worksheet/Transaction -> core_system.db
AdminSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    binds={
        User: user_engine,
        SiteSetting: user_engine,
        SavedWorksheet: user_engine,
        AdCampaign: user_engine,
        Worksheet: engine,
        Transaction: engine,
    },
)


_init_lock = threading.Lock()
_db_initialized = False


def init_db() -> None:
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if _db_initialized:
            return
        Base.metadata.create_all(bind=engine)
        init_user_db(legacy_db_path=CORE_DB_PATH)
        ensure_exam_room_tables()
        seed_default_ad_campaigns()
        _db_initialized = True


__all__ = [
    "CORE_DB_PATH",
    "USER_DB_PATH",
    "engine",
    "user_engine",
    "SessionLocal",
    "UserSessionLocal",
    "AdminSessionLocal",
    "Base",
    "UserBase",
    "User",
    "SavedWorksheet",
    "AdCampaign",
    "Worksheet",
    "Transaction",
    "SiteSetting",
    "init_db",
    "init_user_db",
]