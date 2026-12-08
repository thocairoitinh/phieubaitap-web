import logging
import os
import secrets
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DATA_DIR = Path(os.getenv("PBT_APP_DATA_DIR", "")) if os.getenv("PBT_APP_DATA_DIR") else None
load_dotenv(BASE_DIR / ".env", override=APP_DATA_DIR is None)
if APP_DATA_DIR:
    load_dotenv(APP_DATA_DIR / ".env", override=True)

_WEAK_SECRETS = {
    "",
    "phieubaitap-super-secret-key-2026",
    "doi-thanh-chuoi-ngau-nhien-dai-va-bi-mat",
    "changeme",
    "secret",
}


def _is_loopback_url(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    APP_NAME: str = "PhieuBaiTap.net - Tạo Phiếu Bài Tập Tiếng Anh Chuẩn SGK"
    BRAND_DISPLAY: str = "PhieuBaiTap.net"
    APP_VERSION: str = os.getenv("APP_VERSION", "1.1.0")
    BASE_URL: str = os.getenv("BASE_URL", "https://phieubaitap.net")
    USE_MOCK_DATA: bool = os.getenv("USE_MOCK_DATA", "True").lower() == "true"
    DESKTOP_APP: bool = os.getenv("DESKTOP_APP", "False").lower() in ("true", "1", "yes", "on")
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "")
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    ALLOW_DEV_QUICK_LOGIN: str = os.getenv("ALLOW_DEV_QUICK_LOGIN", "auto")
    DEV_MOCK_AUTH: str = os.getenv("DEV_MOCK_AUTH", "auto")
    DONATE_URL: str = os.getenv("DONATE_URL", "")
    DONATE_QR_IMAGE_URL: str = os.getenv("DONATE_QR_IMAGE_URL", "")
    ACTIVE_LANGUAGES: str = os.getenv("ACTIVE_LANGUAGES", "en,vi")
    TTS_CDN_BASE_URL: str = (os.getenv("TTS_CDN_BASE_URL") or "").strip() or (
        "https://thocairoitinh.github.io/phieubaitap-audio"
        if os.getenv("TTS_STATIC_ONLY", "False").lower() in ("true", "1", "yes", "on")
        else ""
    )
    TTS_STATIC_ONLY: bool = os.getenv("TTS_STATIC_ONLY", "False").lower() in ("true", "1", "yes", "on")

    @property
    def active_languages_set(self) -> frozenset:
        raw = (self.ACTIVE_LANGUAGES or "en,vi").strip().lower()
        if raw in ("all", "*"):
            return frozenset({"en", "vi", "ja", "ko", "zh"})
        return frozenset(x.strip() for x in raw.split(",") if x.strip()) or frozenset({"en", "vi"})

    # --- Thông tin Pháp lý Thương mại điện tử (Nghị định 52/2013/NĐ-CP & 85/2021/NĐ-CP & NĐ 13/2023/NĐ-CP) ---
    LEGAL_ENTITY_NAME: str = os.getenv("LEGAL_ENTITY_NAME", "Đơn vị vận hành Nền tảng Giáo dục PhieuBaiTap.net")
    LEGAL_TAX_ID: str = os.getenv("LEGAL_TAX_ID", "Đang cập nhật MST / Giấy CN ĐKKD")
    LEGAL_ISSUE_INFO: str = os.getenv("LEGAL_ISSUE_INFO", "Cấp theo quy định pháp luật Việt Nam")
    LEGAL_ADDRESS: str = os.getenv("LEGAL_ADDRESS", "Việt Nam")
    LEGAL_REPRESENTATIVE: str = os.getenv("LEGAL_REPRESENTATIVE", "Phan Văn Hoành")
    LEGAL_SUPPORT_PHONE: str = os.getenv("LEGAL_SUPPORT_PHONE", "0912.345.678")
    LEGAL_SUPPORT_EMAIL: str = os.getenv("LEGAL_SUPPORT_EMAIL", "hotro@phieubaitap.net")

    # --- Quảng cáo thông minh (Ngăn 6: analytics/ads.py) ---
    ADS_ENABLED: bool = True
    ADSENSE_ENABLED: bool = os.getenv("ADSENSE_ENABLED", "False").lower() in ("true", "1", "yes", "on")
    ADSENSE_CLIENT_ID: str = os.getenv("ADSENSE_CLIENT_ID", "")
    ADSENSE_CLIENT: str = os.getenv("ADSENSE_CLIENT", "")
    ADSENSE_SLOTS: str = os.getenv("ADSENSE_SLOTS", "")
    ADS_TEST_MODE: bool = False

    @property
    def effective_adsense_client(self) -> str:
        return (self.ADSENSE_CLIENT_ID or self.ADSENSE_CLIENT or "").strip()

    @property
    def is_adsense_active(self) -> bool:
        return bool(self.ADS_ENABLED and self.ADSENSE_ENABLED and self.effective_adsense_client)

    @model_validator(mode="before")
    @classmethod
    def _normalize_env_flags(cls, data):
        if isinstance(data, dict):
            raw = str(data.get("ADS_TEST_MODE", os.getenv("ADS_TEST_MODE", "auto"))).strip().lower()
            base = str(data.get("BASE_URL", os.getenv("BASE_URL", "https://phieubaitap.net")))
            data["ADS_TEST_MODE"] = raw in ("true", "1", "yes", "on") or (
                raw == "auto" and _is_loopback_url(base)
            )
        return data

    @property
    def is_local_dev(self) -> bool:
        return _is_loopback_url(self.BASE_URL)

    @property
    def is_local_app(self) -> bool:
        return self.DESKTOP_APP

    @property
    def dev_quick_login_enabled(self) -> bool:
        """Tuyệt đối KHÔNG bật đăng nhập nhanh không mật khẩu trên môi trường thật."""
        if self.is_local_app or not self.is_local_dev:
            return False
        flag = (self.ALLOW_DEV_QUICK_LOGIN or "auto").strip().lower()
        return flag in ("auto", "true", "1", "yes")

    @property
    def dev_mock_auth_enabled(self) -> bool:
        """Cho phép nút chuyển đổi thử nghiệm FREE <-> VIP trên thanh công cụ khi test giao diện."""
        if self.is_local_app:
            return False
        flag = (self.DEV_MOCK_AUTH or "auto").strip().lower()
        if flag in ("false", "0", "no", "off"):
            return False
        if flag in ("true", "1", "yes", "on"):
            return True
        return self.is_local_dev

    def validate_security(self) -> None:
        key = (self.SECRET_KEY or "").strip()
        if key in _WEAK_SECRETS or len(key) < 32:
            if not self.is_local_dev:
                raise RuntimeError(
                    "BẢO MẬT NGHIÊM TRỌNG: SECRET_KEY đang trống hoặc dùng giá trị mặc định/yếu (<32 ký tự). "
                    "Hãy cấu hình SECRET_KEY ngẫu nhiên trong .env trước khi chạy production!"
                )
            self.SECRET_KEY = secrets.token_hex(32)
            logging.getLogger("security").warning(
                "SECRET_KEY chưa đặt hoặc quá ngắn trên localhost -> đã sinh khóa tạm cho phiên chạy này."
            )

    def get_short_qr_url(self, worksheet_id: str) -> str:
        return f"{self.BASE_URL.rstrip('/')}/q/{worksheet_id}"


settings = Settings()
settings.validate_security()
