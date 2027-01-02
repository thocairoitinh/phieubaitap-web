"""
CORE USER DATABASE (`databases/core_users.db`)
==============================================
Database SQLite độc lập chuyên lưu trữ:
  1. Bảng `users` (Quản lý Giáo viên, Quản trị viên, Phân quyền, Thông tin Trường/Lớp cho trang in A4).
  2. Bảng `site_settings` (Cấu hình hệ thống).
Tuyệt đối tách biệt khỏi các Sharded DB ngân hàng câu hỏi (`databases/{lang}/*.db`)
và DB lịch sử phiếu/giao dịch (`databases/core_system.db`).
"""
import logging
import os
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

import bcrypt
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from core.storage import is_serverless_env, resolve_writable_db_path

log = logging.getLogger("user_db")

_ROOT = Path(__file__).resolve().parent.parent
USER_DB_PATH = resolve_writable_db_path("USER_DB_PATH", "core_users.db", _ROOT)

USER_DATABASE_URL = f"sqlite:///{USER_DB_PATH.as_posix()}"
user_engine = create_engine(USER_DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(user_engine, "connect")
def _set_user_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    except Exception:
        pass
    finally:
        cursor.close()


UserSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=user_engine)
UserBase = declarative_base()


def is_bcrypt_hash(value: str) -> bool:
    val = (value or "").strip()
    return len(val) == 60 and val.startswith(("$2b$", "$2a$", "$2y$"))


def hash_password(plain_password: str) -> str:
    raw = (plain_password or "").encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not is_bcrypt_hash(hashed_password):
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8")[:72],
            hashed_password.strip().encode("utf-8"),
        )
    except ValueError:
        return False


class User(UserBase):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    phone = Column(String(30), unique=True, index=True, nullable=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False, default="Giáo viên")
    role = Column(String(30), default="teacher", nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False, index=True)

    # Thông tin tự động điền vào Header tờ giấy in A4
    department_name = Column(String(255), nullable=True)
    school_name = Column(String(255), nullable=True)
    default_class = Column(String(100), nullable=True)
    default_subject = Column(String(100), nullable=True)

    # Legacy billing fields are retained for existing databases; watermark remains user-configurable.
    avatar_url = Column(String(500), nullable=True)
    credits = Column(Integer, default=0, nullable=False)
    is_vip = Column(Boolean, default=False, nullable=False)
    vip_expires_at = Column(DateTime, nullable=True)
    watermark_enabled = Column(Boolean, default=True, nullable=False)
    watermark_text = Column(String(255), default="PhieuBaiTap.net", nullable=False)
    watermark_opacity = Column(Float, default=0.08, nullable=False)
    watermark_style = Column(String(30), default="diagonal", nullable=False)
    custom_header_title = Column(String(255), nullable=True)
    custom_footer_contact = Column(String(255), nullable=True)

    # Tracking & Thống kê
    utm_source = Column(String(100), nullable=True, index=True)
    utm_medium = Column(String(100), nullable=True)
    utm_campaign = Column(String(150), nullable=True, index=True)
    total_worksheets_created = Column(Integer, default=0)
    total_spent_vnd = Column(Integer, default=0, index=True)
    last_active_at = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def has_active_vip(self) -> bool:
        if self.role in ("admin", "vip_teacher"):
            return True
        if not bool(self.is_vip):
            return False
        if self.vip_expires_at and self.vip_expires_at < datetime.utcnow():
            return False
        return True

    @property
    def has_vip_badge(self) -> bool:
        return self.has_active_vip

    def build_a4_header_line(self) -> Optional[str]:
        parts = [
            (self.department_name or "").strip(),
            (self.school_name or "").strip(),
            (self.default_subject or "").strip(),
        ]
        parts = [p for p in parts if p]
        if parts:
            if self.full_name and len(parts) < 3 and not self.default_subject:
                parts.append(f"GV: {self.full_name.strip()}")
            return " — ".join(parts)
        if self.custom_header_title and self.custom_header_title.strip():
            return self.custom_header_title.strip()
        return None


class SiteSetting(UserBase):
    """Cấu hình hệ thống dạng key/value lưu chung trong core_users.db."""
    __tablename__ = "site_settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SavedWorksheet(UserBase):
    """Tủ Đề Của Tôi (`saved_worksheets`) lưu trong `databases/core_users.db` (~3KB JSON/đề)."""
    __tablename__ = "saved_worksheets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    user_email = Column(String(255), index=True, nullable=False)
    worksheet_id = Column(String(36), index=True, nullable=False)
    title = Column(String(255), nullable=False)
    book_series = Column(String(100), nullable=True)
    grade = Column(Integer, default=3)
    unit_name = Column(String(150), nullable=True)
    style = Column(String(50), default="standard")
    exam_code = Column(String(20), default="101")
    note = Column(String(255), nullable=True)
    worksheet_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


def _ensure_schema_columns() -> None:
    """Đảm bảo an toàn tuyệt đối khi nâng cấp bảng users hiện có (KHÔNG xóa DB, KHÔNG drop_all)."""
    needed = {
        "phone": "VARCHAR(30)",
        "hashed_password": "VARCHAR(255) DEFAULT ''",
        "role": "VARCHAR(30) DEFAULT 'teacher'",
        "is_active": "BOOLEAN DEFAULT 1",
        "department_name": "VARCHAR(255)",
        "school_name": "VARCHAR(255)",
        "default_class": "VARCHAR(100)",
        "default_subject": "VARCHAR(100)",
        "is_vip": "BOOLEAN DEFAULT 0",
        "vip_expires_at": "DATETIME",
        "watermark_enabled": "BOOLEAN DEFAULT 1",
        "watermark_text": "VARCHAR(255) DEFAULT 'PhieuBaiTap.net'",
        "watermark_opacity": "FLOAT DEFAULT 0.08",
        "watermark_style": "VARCHAR(30) DEFAULT 'diagonal'",
    }
    con = sqlite3.connect(USER_DB_PATH)
    try:
        existing = {r[1] for r in con.execute("PRAGMA table_info(users)").fetchall()}
        for col, ddl in needed.items():
            if col not in existing:
                con.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
                log.info("Đã bổ sung cột an toàn users.%s vào core_users.db", col)
        con.execute("UPDATE users SET is_vip = 0 WHERE is_vip IS NULL")
        con.execute("UPDATE users SET watermark_enabled = 1 WHERE watermark_enabled IS NULL")
        con.execute(
            "UPDATE users SET watermark_text = 'PhieuBaiTap.net' "
            "WHERE watermark_text IS NULL OR TRIM(watermark_text) = ''"
        )
        con.execute("UPDATE users SET watermark_opacity = 0.08 WHERE watermark_opacity IS NULL")
        con.execute(
            "UPDATE users SET watermark_style = 'diagonal' "
            "WHERE watermark_style IS NULL OR TRIM(watermark_style) = ''"
        )
        sw_cols = {r[1] for r in con.execute("PRAGMA table_info(saved_worksheets)").fetchall()}
        for col, ddl in {"exam_code": "VARCHAR(20) DEFAULT '101'", "note": "VARCHAR(255)", "worksheet_json": "TEXT"}.items():
            if sw_cols and col not in sw_cols:
                con.execute(f"ALTER TABLE saved_worksheets ADD COLUMN {col} {ddl}")
        con.commit()
    finally:
        con.close()


def _migrate_legacy_users_once(legacy_db_path: Path) -> None:
    """Chuyển người dùng cũ từ core_system.db sang core_users.db (nếu có) ở lần chạy đầu tiên."""
    if not legacy_db_path.exists() or legacy_db_path.resolve() == USER_DB_PATH.resolve():
        return
    db = UserSessionLocal()
    try:
        if db.query(User).count() > 0:
            return
        con = sqlite3.connect(legacy_db_path)
        con.row_factory = sqlite3.Row
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "users" in tables:
                for row in con.execute("SELECT * FROM users"):
                    d = dict(row)
                    is_vip = bool(d.get("is_vip"))
                    db.add(User(
                        email=d["email"],
                        hashed_password=hash_password(secrets.token_urlsafe(24)),
                        full_name=d.get("full_name") or d["email"].split("@")[0],
                        role="vip_teacher" if is_vip else "teacher",
                        is_active=True,
                        avatar_url=d.get("avatar_url"),
                        credits=int(d.get("credits") if d.get("credits") is not None else 0),
                        is_vip=is_vip,
                        custom_header_title=d.get("custom_header_title"),
                        custom_footer_contact=d.get("custom_footer_contact"),
                        utm_source=d.get("utm_source"),
                        total_worksheets_created=int(d.get("total_worksheets_created") or 0),
                        total_spent_vnd=int(d.get("total_spent_vnd") or 0),
                    ))
            if "site_settings" in tables:
                for row in con.execute("SELECT key, value FROM site_settings"):
                    db.merge(SiteSetting(key=row["key"], value=row["value"]))
            db.commit()
        finally:
            con.close()
    except Exception as exc:
        db.rollback()
        log.warning("Bỏ qua bước đồng bộ dữ liệu user cũ: %s", exc)
    finally:
        db.close()


def seed_default_admin() -> None:
    """Tạo tài khoản Admin mặc định nếu trong DB chưa có bất kỳ tài khoản admin nào."""
    db = UserSessionLocal()
    try:
        has_admin = db.query(User).filter(User.role == "admin").first()
        if has_admin:
            return
        existing = db.query(User).filter(User.email == "admin@phieubaitap.net").first()
        if existing:
            existing.role = "admin"
            existing.is_active = True
            existing.is_vip = True
            if not is_bcrypt_hash(existing.hashed_password):
                existing.hashed_password = hash_password("Admin@123456")
        else:
            db.add(User(
                email="admin@phieubaitap.net",
                hashed_password=hash_password("Admin@123456"),
                full_name="Quản Trị Viên",
                role="admin",
                is_active=True,
                is_vip=True,
                credits=9999,
                school_name="Hệ thống PhieuBaiTap.net",
            ))
        db.commit()
        log.info("Đã khởi tạo tài khoản Quản trị viên mặc định: admin@phieubaitap.net")
    finally:
        db.close()


def init_user_db(legacy_db_path: Optional[Path] = None) -> None:
    UserBase.metadata.create_all(bind=user_engine)
    _ensure_schema_columns()
    if legacy_db_path is not None and not is_serverless_env():
        _migrate_legacy_users_once(legacy_db_path)
    if not is_serverless_env():
        seed_default_admin()

