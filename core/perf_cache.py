"""
CORE PERFORMANCE CACHE — BỘ NHỚ ĐỆM NHẸ TRONG RAM (THREAD-SAFE, TỰ LÀM MỚI THEO MTIME/TTL)
==========================================================================================
- Giảm truy vấn SQLite & serialize JSON lặp lại trên gói Render Free (0.1 vCPU, 512 MB RAM).
- Tự động vô hiệu hóa ngay lập tức khi file `.db` thay đổi chữ ký (mtime_ns) hoặc khi gọi `invalidate_all()`.
"""
import hashlib
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from core.config import BASE_DIR, settings

_lock = threading.Lock()
_pool_cache: Dict[Tuple[object, str], Optional[dict]] = {}
_pool_sig: Optional[tuple] = None
_curriculum_cache: Dict[str, Any] = {"sig": None, "payload": None}
_ttl_cache: Dict[Tuple[str, str], Tuple[float, Any]] = {}
_asset_version_cache: Optional[str] = None


def invalidate_all() -> None:
    """Xóa sạch toàn bộ cache trong RAM khi dữ liệu DB thay đổi."""
    global _pool_sig
    with _lock:
        _pool_cache.clear()
        _pool_sig = None
        _curriculum_cache["sig"] = None
        _curriculum_cache["payload"] = None
        _ttl_cache.clear()


def _clone_pool(pool: Optional[dict]) -> Optional[dict]:
    if pool is None:
        return None
    return {k: list(v) for k, v in pool.items()}


def get_cached_pool(sig: tuple, cache_key: str, loader: Callable[[], Optional[dict]]) -> Optional[dict]:
    """Đọc unit pool từ RAM (trả bản sao danh sách để an toàn khi trộn ngẫu nhiên)."""
    global _pool_sig
    with _lock:
        if _pool_sig == sig and cache_key in _pool_cache:
            return _clone_pool(_pool_cache[cache_key])
    loaded = loader()
    with _lock:
        if _pool_sig != sig:
            _pool_cache.clear()
            _pool_sig = sig
        _pool_cache[cache_key] = loaded
    return _clone_pool(loaded)


def get_cached_curriculum_payload(sig: tuple, builder: Callable[[], Tuple[str, str, str]]) -> Tuple[str, str, str]:
    """Cache 3 chuỗi JSON lớn (lang_tree_json, units_tree_json, pool_keys_json) theo chữ ký DB."""
    with _lock:
        if _curriculum_cache["sig"] == sig and _curriculum_cache["payload"] is not None:
            return _curriculum_cache["payload"]
    payload = builder()
    with _lock:
        _curriculum_cache["sig"] = sig
        _curriculum_cache["payload"] = payload
    return payload


def get_cached_ttl(bucket: str, key: str, ttl_seconds: float, builder: Callable[[], Any]) -> Any:
    """Cache kết quả nhẹ theo TTL (dùng cho /health, /sitemap.xml, /robots.txt, /llms.txt)."""
    now = time.monotonic()
    full_key = (bucket, key)
    with _lock:
        hit = _ttl_cache.get(full_key)
        if hit is not None and hit[0] > now:
            return hit[1]
    val = builder()
    with _lock:
        if len(_ttl_cache) > 128:
            expired = [k for k, (exp, _) in _ttl_cache.items() if exp <= now]
            for k in expired:
                _ttl_cache.pop(k, None)
        _ttl_cache[full_key] = (now + ttl_seconds, val)
    return val


def get_asset_version() -> str:
    """Sinh mã phiên bản ngắn từ mtime các file CSS/JS để browser cache lâu dài mà vẫn tự làm mới khi deploy."""
    global _asset_version_cache
    if _asset_version_cache is not None and not settings.is_local_dev:
        return _asset_version_cache
    h = hashlib.sha1(settings.APP_VERSION.encode("utf-8"))
    for rel in ("print_engine", "static/js", "static/css"):
        folder = BASE_DIR / rel
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*")):
            if p.is_file() and p.suffix in (".css", ".js"):
                try:
                    st = p.stat()
                    h.update(f"{p.name}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
                except OSError:
                    continue
    ver = h.hexdigest()[:8]
    _asset_version_cache = ver
    return ver
