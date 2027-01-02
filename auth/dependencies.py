from fastapi import Request
from auth.service import get_current_user_optional
from core.config import settings


def is_local_dev_request(request: Request) -> bool:
    """Chỉ cho phép thao tác giả lập/đăng nhập nhanh khi chạy localhost thực sự."""
    if not settings.dev_quick_login_enabled:
        return False
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if fwd and fwd not in ("127.0.0.1", "::1", "localhost"):
        return False
    client_host = (request.client.host if request.client else "").lower()
    return client_host in ("127.0.0.1", "::1", "localhost", "testclient")


def get_current_user(request: Request):
    return get_current_user_optional(request)


def current_user_dep(request: Request):
    return get_current_user_optional(request)


__all__ = [
    "get_current_user_optional",
    "get_current_user",
    "current_user_dep",
    "is_local_dev_request",
]
