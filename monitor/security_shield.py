import datetime as dt
import json
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.datastructures import MutableHeaders

from core.config import settings

# Whitelist tuyệt đối cho Search Crawlers & AI Answer Engines (SEO / GEO)
SEO_AI_BOT_TOKENS = (
    "googlebot",
    "bingbot",
    "gptbot",
    "chatgpt-user",
    "oai-searchbot",
    "claudebot",
    "claude-web",
    "anthropic-ai",
    "perplexitybot",
    "applebot",
    "duckduckbot",
    "slurp",
    "yandexbot",
    "facebookexternalhit",
    "twitterbot",
    "zalopc",
)

# Công cụ cào dữ liệu thô bị chặn trực tiếp
HARD_BLOCK_SCRAPERS = (
    "scrapy",
    "httrack",
    "sqlmap",
    "nikto",
    "masscan",
    "zgrab",
    "webcopier",
    "teleport",
)

# Client tự động bị chặn trên các endpoint sinh đề / khai thác kho câu hỏi
AUTOMATION_CLI_UAS = (
    "python-requests",
    "curl/",
    "wget/",
    "postmanruntime",
    "go-http-client",
    "libwww-perl",
    "aiohttp/",
)

PROTECTED_HARVEST_PREFIXES = ("/generate", "/api/generate-batch", "/api/v1/", "/api/cabinet/")
MAX_GENERATIONS_PER_MINUTE = 15
WINDOW_SECONDS = 60.0

_rate_lock = threading.Lock()
_ip_windows: Dict[str, Deque[float]] = defaultdict(deque)


def reset_rate_limiter_state() -> None:
    with _rate_lock:
        _ip_windows.clear()


def _extract_client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if xff:
        return xff
    return request.client.host if request.client else "unknown"


def _is_seo_or_ai_bot(ua_lower: str) -> bool:
    return any(tok in ua_lower for tok in SEO_AI_BOT_TOKENS)


def _is_local_debug_bypass(request: Request, client_ip: str) -> bool:
    is_local = client_ip in ("127.0.0.1", "::1", "localhost", "testclient")
    if not is_local:
        return False
    return (
        request.query_params.get("debug_guard") == "off"
        or (request.headers.get("x-debug-guard") or "").lower() == "off"
    )


def _friendly_error_response(request: Request, status_code: int, message: str, retry_after: int = 0):
    path = request.url.path
    accept = (request.headers.get("accept") or "").lower()
    headers = {"Retry-After": str(retry_after)} if retry_after else {}
    if path.startswith("/api/") or "application/json" in accept:
        return JSONResponse(
            status_code=status_code,
            content={"ok": False, "detail": message},
            headers=headers,
        )
    html = (
        "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Thông báo bảo vệ hệ thống | {settings.BRAND_DISPLAY}</title>"
        "<style>body{font-family:system-ui,-apple-system,sans-serif;background:#f1f5f9;color:#0f172a;"
        "display:flex;align-items:center;justify-content:center;min-height:90vh;margin:0;padding:16px}"
        ".box{max-width:520px;background:#fff;border:1.5px solid #cbd5e1;border-radius:14px;padding:28px;"
        "box-shadow:0 10px 25px rgba(15,23,42,.08);text-align:center}"
        "a{display:inline-block;margin-top:16px;padding:10px 20px;background:#2563eb;color:#fff;"
        "text-decoration:none;border-radius:999px;font-weight:700}</style></head>"
        f"<body><div class='box'><h2>🛡️ Bảo vệ tài nguyên {settings.BRAND_DISPLAY}</h2>"
        f"<p>{message}</p><a href='/'>Quay lại Trang chủ</a></div></body></html>"
    )
    return HTMLResponse(content=html, status_code=status_code, headers=headers)


def _attach_security_headers(headers: MutableHeaders, path: str = "", has_version: bool = False):
    headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    headers.setdefault("Content-Security-Policy", "frame-ancestors 'self';")
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if settings.is_local_dev and not path.startswith("/static/audio/cache/"):
        headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        headers["Pragma"] = "no-cache"
        headers["Expires"] = "0"
    elif not settings.is_local_dev:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if "cache-control" not in headers:
            if path.startswith("/static/audio/cache/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            elif path.startswith(("/print_engine/", "/static/")):
                max_age = 604800 if (has_version or path.startswith("/static/img/")) else 3600
                headers["Cache-Control"] = f"public, max-age={max_age}, stale-while-revalidate=86400"
            elif path in ("/sitemap.xml", "/robots.txt", "/llms.txt", "/llms-full.txt"):
                headers["Cache-Control"] = "public, max-age=3600, s-maxage=3600"
            elif path == "/danh-muc" or path.startswith(("/danh-muc/", "/lop-", "/de-thi-hoc-ky/", "/phieu-bai-tap/")):
                headers["Cache-Control"] = "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"


class SecurityShieldMiddleware:
    """Pure ASGI Middleware chống cào dữ liệu, rate-limit theo IP và gắn Security/Cache Headers không tốn overhead BaseHTTPMiddleware."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        path = request.url.path
        has_ver = bool(request.query_params.get("v"))

        async def _send_with_headers(message):
            if message["type"] == "http.response.start":
                _attach_security_headers(MutableHeaders(scope=message), path, has_version=has_ver)
            await send(message)

        if path.startswith(("/static/", "/print_engine/", "/favicon.ico")):
            await self.app(scope, receive, _send_with_headers)
            return

        ua_lower = (request.headers.get("user-agent") or "").lower()
        client_ip = _extract_client_ip(request)

        # 1. Cho phép tuyệt đối Googlebot, Bingbot, GPTBot, ClaudeBot, PerplexityBot...
        if _is_seo_or_ai_bot(ua_lower) or _is_local_debug_bypass(request, client_ip):
            await self.app(scope, receive, _send_with_headers)
            return

        # 2. Chặn cứng các công cụ cào web hàng loạt (Scrapy, HTTrack, sqlmap...)
        if any(bad in ua_lower for bad in HARD_BLOCK_SCRAPERS):
            resp = _friendly_error_response(
                request, 403,
                "Hệ thống từ chối truy cập từ công cụ thu thập dữ liệu tự động nhằm bảo vệ bản quyền học liệu.",
            )
            _attach_security_headers(resp.headers, path, has_version=has_ver)
            await resp(scope, receive, send)
            return

        if any(path.startswith(pref) for pref in PROTECTED_HARVEST_PREFIXES):
            if any(cli in ua_lower for cli in AUTOMATION_CLI_UAS):
                resp = _friendly_error_response(
                    request, 403,
                    "Vui lòng tạo và làm bài tập trực tiếp trên trình duyệt tại PhieuBaiTap.net.",
                )
                _attach_security_headers(resp.headers, path, has_version=has_ver)
                await resp(scope, receive, send)
                return

            now = time.monotonic()
            with _rate_lock:
                if len(_ip_windows) > 512:
                    stale_ips = [ip for ip, q in _ip_windows.items() if not q or (now - q[-1]) > WINDOW_SECONDS]
                    for ip in stale_ips:
                        _ip_windows.pop(ip, None)
                dq = _ip_windows[client_ip]
                while dq and (now - dq[0]) > WINDOW_SECONDS:
                    dq.popleft()
                if len(dq) >= MAX_GENERATIONS_PER_MINUTE:
                    resp = _friendly_error_response(
                        request, 429,
                        "Thầy/cô thao tác hơi nhanh (vượt quá 15 yêu cầu/phút). Vui lòng đợi khoảng 1 phút rồi thử lại nhé!",
                        retry_after=60,
                    )
                    _attach_security_headers(resp.headers, path, has_version=has_ver)
                    await resp(scope, receive, send)
                    return
                dq.append(now)

        await self.app(scope, receive, _send_with_headers)


def build_security_context(
    request: Request,
    user=None,
    short_id: str = "8f2a9",
    wm_ctx: dict | None = None,
) -> dict:
    """Khởi tạo ngữ cảnh bảo mật & chế độ Học sinh (Zero Answer Leakage) cho Jinja2."""
    mode_val = (request.query_params.get("mode") or request.query_params.get("view") or "").strip().lower()
    student_mode = mode_val in ("student", "practice", "exam")
    is_admin = bool(user and getattr(user, "is_admin", False))
    is_vip = bool((wm_ctx or {}).get("effective_is_vip")) or bool(
        user and (getattr(user, "is_vip", False) or is_admin)
    )
    wm_enabled = bool((wm_ctx or {}).get("wm_enabled", True))
    wm_text = str((wm_ctx or {}).get("wm_text") or settings.BRAND_DISPLAY)

    today_str = dt.date.today().strftime("%d/%m/%Y")
    if user:
        teacher_tag = (
            getattr(user, "school_name", None)
            or getattr(user, "full_name", None)
            or (getattr(user, "email", "") or "").split("@")[0]
        )
        user_wm = f"{teacher_tag} · {today_str}" if teacher_tag else f"{today_str} · #{short_id}"
    else:
        user_wm = f"{today_str} · Mã đề #{short_id}"

    sec_cfg = {
        "is_dev": bool(settings.is_local_dev),
        "is_admin": is_admin,
        "is_vip": is_vip,
        "allow_print": True,
        "allow_direct_print": bool(user is not None),
        "wm_enabled": wm_enabled,
        "wm_text": wm_text,
        "user_watermark": user_wm,
        "session_tag": short_id or "A4",
        "student_mode": student_mode,
    }
    return {
        "student_mode": student_mode,
        "security_config_json": json.dumps(sec_cfg, ensure_ascii=False),
    }

