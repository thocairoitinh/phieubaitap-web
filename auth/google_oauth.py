from typing import List
from authlib.integrations.starlette_client import OAuth
from fastapi import Request
from markupsafe import escape

from analytics.ads import ads_context
from auth.dependencies import is_local_dev_request
from auth.service import (
    EMAIL_RE,
    get_current_user_optional as get_current_user,
    get_or_create_oauth_user as get_or_create_user,
    list_user_worksheets,
    save_user_branding,
)
from core.config import settings
from core.database import User, Worksheet

oauth = OAuth()
_google_registered = False


def google_oauth_enabled() -> bool:
    global _google_registered
    if settings.is_local_app:
        return False
    cid = (settings.GOOGLE_CLIENT_ID or "").strip()
    csec = (settings.GOOGLE_CLIENT_SECRET or "").strip()
    if not (cid and csec):
        return False
    if not _google_registered:
        oauth.register(
            name="google",
            client_id=cid,
            client_secret=csec,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
        _google_registered = True
    return True


def render_my_worksheets_html(user: User, items: List[Worksheet]) -> str:
    rows = "".join([
        f'<tr><td><span class="badge bg-blue-lt text-blue fw-bold">{escape(w.id)}</span></td>'
        f'<td class="fw-bold">{escape(w.title)}</td>'
        f'<td>{escape(w.book_series)} — Lớp {int(w.grade or 0)}</td>'
        f'<td class="text-end"><a href="/?wid={escape(w.id)}" class="btn btn-success btn-sm fw-bold">'
        f'<i class="ti ti-printer me-1"></i>Mở &amp; In lại</a></td></tr>'
        for w in items
    ]) or '<tr><td colspan="4" class="text-center text-secondary py-4">Thầy/cô chưa lưu phiếu bài tập nào.</td></tr>'

    account_label = "Quản trị viên" if user.is_admin else "Giáo viên"
    ads = ads_context(user)
    brand = escape(settings.BRAND_DISPLAY)
    return f"""<!DOCTYPE html><html lang="vi"><head><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Kho Đề Của Tôi | {brand}</title>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@tabler/core@1.0.0-beta20/dist/css/tabler.min.css">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@latest/tabler-icons.min.css">
    <link rel="stylesheet" href="/print_engine/ads.css">{ads["ad_head"]}</head>
    <body class="bg-light">
        <div class="container-xl py-4" style="max-width: 960px;">
            <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
                <div>
                    <h2 class="mb-1 fw-bold"><i class="ti ti-folder text-primary me-1"></i>Kho Đề Đã Tạo</h2>
                    <div class="text-secondary">
                        Giáo viên: <b>{escape(user.full_name or user.email)}</b> |
                        Tài khoản: <span class="badge bg-blue-lt text-blue fw-bold">{escape(account_label)}</span>
                    </div>
                </div>
                <div class="d-flex gap-2 flex-wrap">
                    <a href="/profile" class="btn btn-outline-primary fw-bold"><i class="ti ti-building-community me-1"></i>Cài đặt Trường/Lớp</a>
                    <a href="/donate" class="btn btn-outline-warning fw-bold"><i class="ti ti-heart me-1"></i>Ủng hộ dự án</a>
                    <a href="/" class="btn btn-dark fw-bold"><i class="ti ti-arrow-left me-1"></i>Về Trang In A4</a>
                </div>
            </div>
            <div class="mb-3">{ads["ad_slot"]("list", "banner")}</div>
            <div class="card shadow-sm">
                <div class="table-responsive">
                    <table class="table table-vcenter card-table mb-0" style="font-size: 0.98rem;">
                        <thead><tr><th>Mã Đề</th><th>Tiêu đề phiếu</th><th>Sách / Khối</th><th class="text-end">Thao tác</th></tr></thead>
                        <tbody>{rows}</tbody>
                    </table>
                </div>
            </div>
        </div>
    </body></html>"""


__all__ = [
    "EMAIL_RE",
    "oauth",
    "google_oauth_enabled",
    "is_local_dev_request",
    "get_current_user",
    "get_or_create_user",
    "list_user_worksheets",
    "save_user_branding",
    "render_my_worksheets_html",
]
