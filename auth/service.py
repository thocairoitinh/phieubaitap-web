import re
import secrets
from datetime import datetime
from typing import List, Optional, Tuple

from fastapi import Request
from sqlalchemy import or_

from core.config import settings
from core.database import SessionLocal, User, UserSessionLocal, Worksheet
from core.user_db import hash_password, verify_password

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s.]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^0\d{8,11}$")
_PHONE_CLEAN_RE = re.compile(r"[\s.\-()]")


def normalize_phone(raw: str) -> str:
    cleaned = _PHONE_CLEAN_RE.sub("", (raw or "").strip())
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    return cleaned


def sync_vip_status(user: User, db) -> User:
    """Đồng bộ trạng thái VIP theo hạn dùng thực tế và vai trò tài khoản."""
    if not user:
        return user
    changed = False
    now = datetime.utcnow()
    if user.role == "admin" and not user.is_vip:
        user.is_vip = True
        changed = True
    elif user.role != "admin" and user.vip_expires_at and user.vip_expires_at <= now:
        if user.is_vip:
            user.is_vip = False
            changed = True
        if user.role == "vip_teacher":
            user.role = "teacher"
            changed = True
    elif user.role == "vip_teacher" and not user.is_vip:
        user.is_vip = True
        changed = True

    if changed:
        db.commit()
        db.refresh(user)
    return user


def get_current_user_optional(request: Request) -> Optional[User]:
    if "session" not in request.scope:
        return None
    uid = request.session.get("user_id")
    email = request.session.get("user_email")
    if not uid and not email:
        return None

    db = UserSessionLocal()
    try:
        user = (
            db.query(User).filter(User.id == int(uid)).first()
            if uid else None
        )
        if user is None and email:
            user = db.query(User).filter(User.email == str(email).strip().lower()).first()
        if user is None or not user.is_active:
            request.session.pop("user_id", None)
            request.session.pop("user_email", None)
            request.session.pop("admin_user_id", None)
            return None
        sync_vip_status(user, db)
        db.expunge(user)
        return user
    finally:
        db.close()


def authenticate_user(identifier: str, password: str) -> Tuple[Optional[User], Optional[str]]:
    raw = (identifier or "").strip()
    if not raw or not password:
        return None, "Vui lòng nhập đầy đủ Email/Số điện thoại và mật khẩu."

    norm_email = raw.lower()
    norm_phone = normalize_phone(raw)

    db = UserSessionLocal()
    try:
        filters = [User.email == norm_email]
        if norm_phone:
            filters.append(User.phone == norm_phone)
        user = db.query(User).filter(or_(*filters)).first()
        if user is None or not verify_password(password, user.hashed_password):
            return None, "Email/Số điện thoại hoặc mật khẩu chưa chính xác. Thầy/cô vui lòng kiểm tra lại."
        if not user.is_active:
            return None, "Tài khoản này hiện đang tạm khóa. Vui lòng liên hệ Quản trị viên."

        user.last_active_at = datetime.utcnow()
        sync_vip_status(user, db)
        db.commit()
        db.refresh(user)
        db.expunge(user)
        return user, None
    finally:
        db.close()


def register_teacher(
    full_name: str,
    contact: str,
    password: str,
    school_name: str = "",
    utm_source: Optional[str] = None,
) -> Tuple[Optional[User], Optional[str]]:
    clean_name = (full_name or "").strip()[:120]
    raw_contact = (contact or "").strip()
    clean_school = (school_name or "").strip()[:200] or None

    if len(clean_name) < 2:
        return None, "Vui lòng nhập Họ và tên của thầy/cô (tối thiểu 2 ký tự)."
    if not raw_contact:
        return None, "Vui lòng nhập Email hoặc Số điện thoại để đăng nhập."
    if len(password or "") < 6:
        return None, "Mật khẩu cần có tối thiểu 6 ký tự để đảm bảo an toàn."

    if "@" in raw_contact:
        norm_email = raw_contact.lower()
        if len(norm_email) > 254 or not EMAIL_RE.match(norm_email):
            return None, "Địa chỉ Email chưa đúng định dạng (ví dụ: colan@gmail.com)."
        norm_phone = None
    else:
        norm_phone = normalize_phone(raw_contact)
        if not PHONE_RE.match(norm_phone):
            return None, "Số điện thoại chưa hợp lệ (ví dụ: 0912345678) hoặc hãy nhập địa chỉ Email."
        norm_email = f"{norm_phone}@phone.phieubaitap.net"

    db = UserSessionLocal()
    try:
        if db.query(User).filter(User.email == norm_email).first():
            return None, "Email hoặc Số điện thoại này đã được đăng ký. Thầy/cô hãy chuyển sang Đăng nhập."
        if norm_phone and db.query(User).filter(User.phone == norm_phone).first():
            return None, "Số điện thoại này đã được đăng ký tài khoản. Thầy/cô hãy chuyển sang Đăng nhập."

        user = User(
            email=norm_email,
            phone=norm_phone,
            hashed_password=hash_password(password),
            full_name=clean_name,
            role="teacher",
            is_active=True,
            school_name=clean_school,
            credits=0,
            is_vip=False,
            utm_source=(utm_source or "direct")[:100],
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        db.expunge(user)
        return user, None
    finally:
        db.close()


def update_teacher_profile(
    user_id: int,
    full_name: str,
    phone: str,
    department_name: str,
    school_name: str,
    default_class: str,
    default_subject: str,
    custom_footer_contact: str,
    new_password: str = "",
) -> Tuple[Optional[User], Optional[str]]:
    clean_name = (full_name or "").strip()[:120]
    if len(clean_name) < 2:
        return None, "Họ và tên không được để trống."

    norm_phone = normalize_phone(phone) if (phone or "").strip() else None
    if norm_phone and not PHONE_RE.match(norm_phone):
        return None, "Số điện thoại chưa đúng định dạng (ví dụ: 0912345678)."
    if new_password and len(new_password) < 6:
        return None, "Mật khẩu mới cần tối thiểu 6 ký tự."

    db = UserSessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return None, "Không tìm thấy tài khoản người dùng."

        if norm_phone:
            clash = db.query(User).filter(User.phone == norm_phone, User.id != user_id).first()
            if clash:
                return None, "Số điện thoại này đang gắn với một tài khoản khác."

        user.full_name = clean_name
        user.phone = norm_phone
        user.department_name = (department_name or "").strip()[:200] or None
        user.school_name = (school_name or "").strip()[:200] or None
        user.default_class = (default_class or "").strip()[:80] or None
        user.default_subject = (default_subject or "").strip()[:100] or None
        user.custom_footer_contact = (custom_footer_contact or "").strip()[:150] or None
        if new_password:
            user.hashed_password = hash_password(new_password)

        db.commit()
        db.refresh(user)
        db.expunge(user)
        return user, None
    finally:
        db.close()


def get_or_create_oauth_user(
    email: str, full_name: str = "", avatar_url: str = "", utm_source: Optional[str] = None
) -> Optional[User]:
    norm_email = (email or "").strip().lower()
    clean_name = (full_name or "").strip()[:120]
    db = UserSessionLocal()
    try:
        user = db.query(User).filter(User.email == norm_email).first()
        if not user:
            user = User(
                email=norm_email,
                hashed_password=hash_password(secrets.token_urlsafe(24)),
                full_name=clean_name or norm_email.split("@")[0],
                role="teacher",
                is_active=True,
                avatar_url=(avatar_url or "").strip()[:500] or None,
                credits=0,
                is_vip=False,
                utm_source=(utm_source or "direct")[:100],
            )
            db.add(user)
        else:
            if not user.is_active:
                return None
            user.last_active_at = datetime.utcnow()
            if clean_name and not user.full_name:
                user.full_name = clean_name
            if avatar_url:
                user.avatar_url = avatar_url.strip()[:500]
            sync_vip_status(user, db)
        db.commit()
        db.refresh(user)
        db.expunge(user)
        return user
    finally:
        db.close()


def list_user_worksheets(email: str) -> List[Worksheet]:
    db = SessionLocal()
    try:
        return db.query(Worksheet).filter(Worksheet.user_email == email).order_by(Worksheet.created_at.desc()).all()
    finally:
        db.close()


def save_user_branding(email: str, custom_header_title: str, custom_footer_contact: str) -> None:
    db = UserSessionLocal()
    try:
        u = db.query(User).filter(User.email == email).first()
        if u:
            u.custom_header_title = (custom_header_title or "").strip()[:150] or None
            u.custom_footer_contact = (custom_footer_contact or "").strip()[:150] or None
            db.commit()
    finally:
        db.close()

