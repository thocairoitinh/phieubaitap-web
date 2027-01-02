import re
from datetime import datetime
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import or_
from starlette.requests import Request

from auth.service import normalize_phone
from core.user_db import User, UserSessionLocal, verify_password


class AdminAuth(AuthenticationBackend):
    """Chỉ cho phép tài khoản có `role == 'admin'` và `is_active == True` truy cập `/admin`."""

    async def login(self, request: Request) -> bool:
        form = await request.form()
        raw_ident = str(form.get("username") or "").strip()
        password = str(form.get("password") or "")
        if not raw_ident or not password:
            return False

        norm_email = raw_ident.lower()
        norm_phone = normalize_phone(raw_ident)

        db = UserSessionLocal()
        try:
            filters = [User.email == norm_email]
            if norm_phone:
                filters.append(User.phone == norm_phone)
            user = db.query(User).filter(or_(*filters)).first()
            if (
                user is not None
                and user.is_active is True
                and user.role == "admin"
                and verify_password(password, user.hashed_password)
            ):
                user.last_active_at = datetime.utcnow()
                db.commit()
                request.session.update({
                    "admin_user_id": user.id,
                    "user_id": user.id,
                    "user_email": user.email,
                })
                return True
            return False
        finally:
            db.close()

    async def logout(self, request: Request) -> bool:
        request.session.pop("admin_user_id", None)
        request.session.pop("is_admin", None)
        return True

    async def authenticate(self, request: Request) -> bool:
        uid = request.session.get("admin_user_id") or request.session.get("user_id")
        email = request.session.get("user_email")
        if not uid and not email:
            return False

        db = UserSessionLocal()
        try:
            user = (
                db.query(User).filter(User.id == int(uid)).first()
                if uid else db.query(User).filter(User.email == str(email).lower()).first()
            )
            return bool(user and user.is_active is True and user.role == "admin")
        finally:
            db.close()
