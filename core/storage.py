"""
CORE STORAGE — PHÁT HIỆN MÔI TRƯỜNG SERVERLESS / READ-ONLY FS & GIẢI NÉN KHO ĐỀ
===============================================================================
- Tự động nhận diện Vercel / AWS Lambda / Read-Only FS để chuyển DB ghi (core_system.db,
  core_users.db) sang thư mục tạm có quyền ghi (`/tmp/phieubaitap_db`).
- Tự động giải nén `data/curriculum_bundle.json.gz` (~637 KB) sang thư mục kho đề SQLite
  nếu môi trường triển khai chưa dựng sẵn `databases/{en,vi}/*.db`.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Optional

log = logging.getLogger("storage")
_TRUTHY = ("1", "true", "yes", "on")
_unpack_lock = threading.Lock()


def is_serverless_env() -> bool:
    for key in ("VERCEL", "VERCEL_ENV", "AWS_LAMBDA_FUNCTION_NAME", "PBT_READONLY_FS"):
        val = (os.getenv(key) or "").strip().lower()
        if val and val not in ("0", "false", "no", "off"):
            return True
    return False


def is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".pbt_write_probe_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_runtime_db_dir(base_dir: Path) -> Path:
    explicit = (os.getenv("PBT_RUNTIME_DB_DIR") or "").strip()
    if explicit:
        target = Path(explicit)
        if is_dir_writable(target):
            return target
    default_dir = base_dir / "databases"
    if not is_serverless_env() and is_dir_writable(default_dir):
        return default_dir
    tmp_dir = Path(tempfile.gettempdir()) / "phieubaitap_db"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


def resolve_writable_db_path(env_var: str, filename: str, base_dir: Path) -> Path:
    raw = (os.getenv(env_var) or "").strip()
    if raw:
        candidate = Path(raw)
        if is_dir_writable(candidate.parent):
            return candidate
        log.warning("%s=%s không có quyền ghi -> chuyển sang thư mục tạm.", env_var, candidate)
    return get_runtime_db_dir(base_dir) / filename


def _has_any_shard(db_dir: Path) -> bool:
    for lang in ("en", "vi"):
        folder = db_dir / lang
        if folder.is_dir() and any(folder.glob("*.db")):
            return True
    return False


def _unpack_bundle_into(bundle_path: Path, target_db_dir: Path) -> None:
    st = bundle_path.stat()
    sig = f"{st.st_size}:{st.st_mtime_ns}"
    marker = target_db_dir / ".bundle_ready"
    with _unpack_lock:
        if marker.exists() and marker.read_text(encoding="utf-8").strip() == sig and _has_any_shard(target_db_dir):
            return
        with gzip.open(bundle_path, "rt", encoding="utf-8") as f:
            payload = json.load(f)
        for rel, spec in payload.items():
            db_path = target_db_dir / rel
            db_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_db = db_path.with_suffix(".db.tmp")
            if tmp_db.exists():
                tmp_db.unlink()
            con = sqlite3.connect(tmp_db)
            try:
                con.execute("PRAGMA synchronous=OFF")
                con.execute("PRAGMA journal_mode=MEMORY")
                for ddl in spec["schema"]:
                    con.execute(ddl)
                if spec["units"]:
                    cols = ",".join(spec["u_cols"])
                    ph = ",".join(["?"] * len(spec["u_cols"]))
                    con.executemany(f"INSERT INTO units ({cols}) VALUES ({ph})", spec["units"])
                if spec["questions"]:
                    cols = ",".join(spec["q_cols"])
                    ph = ",".join(["?"] * len(spec["q_cols"]))
                    con.executemany(f"INSERT INTO questions ({cols}) VALUES ({ph})", spec["questions"])
                con.commit()
            finally:
                con.close()
            tmp_db.replace(db_path)
        marker.write_text(sig, encoding="utf-8")
        log.info("Đã giải nén %d kho đề SQLite vào %s", len(payload), target_db_dir)


def ensure_curriculum_shards(base_dir: Path, configured_dir: Optional[Path] = None) -> Path:
    db_dir = configured_dir or Path(os.getenv("PBT_DATABASES_DIR", str(base_dir / "databases")))
    if _has_any_shard(db_dir):
        return db_dir
    bundle_path = base_dir / "data" / "curriculum_bundle.json.gz"
    if not bundle_path.exists():
        return db_dir
    if not is_serverless_env() and is_dir_writable(db_dir):
        target_dir = db_dir
    else:
        target_dir = Path(tempfile.gettempdir()) / "phieubaitap_shards" / "databases"
        target_dir.mkdir(parents=True, exist_ok=True)
    try:
        _unpack_bundle_into(bundle_path, target_dir)
        return target_dir
    except Exception as exc:
        log.error("Không thể tự giải nén kho đề từ %s: %s", bundle_path, exc)
        return db_dir
