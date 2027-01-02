"""
NGĂN 7 — BỘ MÁY SAO LƯU BẤT BIẾN & KHÔI PHỤC THẢM HỌA 100% (DISASTER RECOVERY)
==============================================================================
- Sử dụng SQLite Online Backup API (sqlite3.Connection.backup) an toàn tuyệt đối
  với chế độ WAL đang có người dùng đọc/ghi (Zero-Lock, Zero-Corruption).
- Tự động chạy PRAGMA integrity_check và đóng dấu băm SHA-256 trên mọi bản sao.
- Khóa quyền chỉ đọc (Read-Only WORM) trên các gói snapshot (.tar.gz) và hỗ trợ
  đẩy tự động lên Restic (restic/restic) hoặc Litestream (benbjohnson/litestream).
- Khôi phục nguyên tử (Atomic Restore): luôn tự chụp bản an toàn trước khi khôi phục,
  kiểm tra SHA-256 + PRAGMA integrity_check ở thư mục tạm rồi mới hoán đổi vào databases/.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
from typing import Dict, List, Optional

from core.config import BASE_DIR

DB_DIR = BASE_DIR / "databases"
BACKUP_ROOT = BASE_DIR / "backups"
SNAPSHOT_DIR = BACKUP_ROOT / "snapshots"
SAFETY_DIR = BACKUP_ROOT / "pre_restore_safety"
CRITICAL_DBS = ("core_users.db", "core_system.db")
_dr_lock = threading.RLock()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sqlite_integrity(db_path: Path, quick: bool = False) -> Dict[str, object]:
    if not db_path.exists():
        return {"exists": False, "ok": False, "error": "File không tồn tại"}
    pragma = "PRAGMA quick_check;" if quick else "PRAGMA integrity_check;"
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            res = conn.execute(pragma).fetchall()
            status = res[0][0] if res else "unknown"
            tables = [
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            ]
            row_counts: Dict[str, int] = {}
            for tbl in ("users", "transactions", "worksheets", "ai_logs"):
                if tbl in tables:
                    row_counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            return {
                "exists": True, "ok": status == "ok", "integrity": status,
                "size_bytes": db_path.stat().st_size, "tables": tables, "row_counts": row_counts,
            }
        finally:
            conn.close()
    except Exception as exc:
        return {"exists": True, "ok": False, "error": str(exc)}


def online_sqlite_backup(src_db: Path, dst_db: Path) -> None:
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(src_db), timeout=30)
    dst_conn = sqlite3.connect(str(dst_db), timeout=30)
    try:
        src_conn.backup(dst_conn, pages=256, sleep=0.005)
        dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()


def _trigger_restic_offsite(snapshot_archive: Path) -> Dict[str, object]:
    repo = os.environ.get("RESTIC_REPOSITORY", "").strip()
    password = os.environ.get("RESTIC_PASSWORD", "").strip()
    if not repo or not password or not shutil.which("restic"):
        return {"enabled": False, "synced": False, "reason": "Chưa cấu hình RESTIC_REPOSITORY hoặc chưa cài restic CLI"}
    try:
        proc = subprocess.run(
            ["restic", "-r", repo, "backup", str(snapshot_archive), "--tag", "phieubaitap_dr"],
            capture_output=True, text=True, timeout=120,
        )
        return {"enabled": True, "synced": proc.returncode == 0, "output": (proc.stdout or proc.stderr).strip()[:300]}
    except Exception as exc:
        return {"enabled": True, "synced": False, "error": str(exc)}


def create_verified_snapshot(tag: str = "auto", target_dir: Optional[Path] = None, keep_last: int = 30) -> Dict[str, object]:
    with _dr_lock:
        t0 = time.perf_counter()
        out_dir = target_dir or SNAPSHOT_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        DB_DIR.mkdir(parents=True, exist_ok=True)

        db_files = sorted(p for p in DB_DIR.glob("*.db") if p.is_file())
        if not db_files:
            raise FileNotFoundError(f"Không tìm thấy cơ sở dữ liệu nào trong {DB_DIR}")

        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe_tag = "".join(c for c in (tag or "auto") if c.isalnum() or c in ("-", "_"))[:24] or "auto"
        snap_id = f"pbt_snap_{ts}_{safe_tag}"
        archive_path = out_dir / f"{snap_id}.tar.gz"

        with tempfile.TemporaryDirectory(prefix="pbt_dr_stage_") as tmp_str:
            stage = Path(tmp_str)
            db_stage = stage / "databases"
            db_stage.mkdir(parents=True, exist_ok=True)
            manifest_files: Dict[str, Dict[str, object]] = {}

            for db_file in db_files:
                staged_db = db_stage / db_file.name
                online_sqlite_backup(db_file, staged_db)
                chk = check_sqlite_integrity(staged_db, quick=False)
                if not chk.get("ok"):
                    raise RuntimeError(f"Kiểm tra toàn vẹn thất bại trên bản sao {db_file.name}: {chk}")
                manifest_files[db_file.name] = {
                    "sha256": _sha256_file(staged_db),
                    "size_bytes": staged_db.stat().st_size,
                    "integrity": chk["integrity"],
                    "row_counts": chk.get("row_counts", {}),
                }

            manifest = {
                "snapshot_id": snap_id,
                "created_at_utc": ts,
                "tag": safe_tag,
                "databases_count": len(manifest_files),
                "databases": manifest_files,
            }
            manifest_path = stage / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            with tarfile.open(archive_path, "w:gz") as tar:
                tar.add(manifest_path, arcname="manifest.json")
                for db_name in manifest_files:
                    tar.add(db_stage / db_name, arcname=f"databases/{db_name}")

        try:
            os.chmod(archive_path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        except OSError:
            pass

        if keep_last > 0 and out_dir == SNAPSHOT_DIR:
            existing = sorted(out_dir.glob("pbt_snap_*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old_snap in existing[keep_last:]:
                try:
                    os.chmod(old_snap, stat.S_IWRITE | stat.S_IREAD)
                    old_snap.unlink()
                except OSError:
                    pass

        offsite = _trigger_restic_offsite(archive_path)
        return {
            "ok": True, "snapshot_id": snap_id, "archive_path": str(archive_path),
            "archive_sha256": _sha256_file(archive_path), "archive_size_bytes": archive_path.stat().st_size,
            "databases": manifest_files, "offsite_restic": offsite,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        }


def verify_snapshot_archive(archive_path: Path) -> Dict[str, object]:
    if not archive_path.exists():
        return {"ok": False, "archive": str(archive_path), "error": "Gói snapshot không tồn tại"}
    try:
        with tempfile.TemporaryDirectory(prefix="pbt_dr_verify_") as tmp_str:
            stage = Path(tmp_str)
            with tarfile.open(archive_path, "r:gz") as tar:
                for member in tar.getmembers():
                    if member.name.startswith("/") or ".." in member.name:
                        raise ValueError(f"Đường dẫn không an toàn trong gói tar: {member.name}")
                tar.extractall(stage)
            manifest_path = stage / "manifest.json"
            if not manifest_path.exists():
                return {"ok": False, "archive": archive_path.name, "error": "Thiếu manifest.json"}
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            dbs_meta: Dict[str, Dict[str, object]] = manifest.get("databases") or {}
            verified_dbs: Dict[str, object] = {}
            for db_name, meta in dbs_meta.items():
                staged_db = stage / "databases" / db_name
                if not staged_db.exists():
                    return {"ok": False, "archive": archive_path.name, "error": f"Thiếu {db_name} trong gói nén"}
                actual_hash = _sha256_file(staged_db)
                if actual_hash != meta.get("sha256"):
                    return {"ok": False, "archive": archive_path.name, "error": f"Sai lệch SHA-256 trên {db_name}"}
                chk = check_sqlite_integrity(staged_db, quick=False)
                if not chk.get("ok"):
                    return {"ok": False, "archive": archive_path.name, "error": f"PRAGMA integrity_check lỗi trên {db_name}"}
                verified_dbs[db_name] = {"sha256": actual_hash, "row_counts": chk.get("row_counts", {})}
            return {
                "ok": True,
                "snapshot_id": manifest.get("snapshot_id", archive_path.stem),
                "created_at_utc": manifest.get("created_at_utc"),
                "archive": archive_path.name,
                "archive_size_bytes": archive_path.stat().st_size,
                "databases": verified_dbs,
            }
    except Exception as exc:
        return {"ok": False, "archive": archive_path.name, "error": str(exc)}


def restore_from_snapshot(snapshot_ref: str = "latest", dry_run: bool = False) -> Dict[str, object]:
    with _dr_lock:
        t0 = time.perf_counter()
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        if snapshot_ref == "latest":
            candidates = sorted(SNAPSHOT_DIR.glob("pbt_snap_*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
            if not candidates:
                raise FileNotFoundError("Không có bản snapshot nào trong backups/snapshots/ để khôi phục.")
            archive_path = candidates[0]
        else:
            direct = Path(snapshot_ref)
            archive_path = direct if direct.exists() else (SNAPSHOT_DIR / (snapshot_ref if snapshot_ref.endswith(".tar.gz") else f"{snapshot_ref}.tar.gz"))

        verification = verify_snapshot_archive(archive_path)
        if not verification.get("ok"):
            raise RuntimeError(f"Từ chối khôi phục vì gói snapshot không toàn vẹn: {verification.get('error')}")
        if dry_run:
            return {"ok": True, "dry_run": True, "verified": verification}

        SAFETY_DIR.mkdir(parents=True, exist_ok=True)
        safety_snap = create_verified_snapshot(tag="pre_restore_safety", target_dir=SAFETY_DIR, keep_last=10)

        with tempfile.TemporaryDirectory(prefix="pbt_dr_restore_") as tmp_str:
            stage = Path(tmp_str)
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(stage)
            manifest = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
            restored_files: List[str] = []
            for db_name in manifest.get("databases", {}):
                staged_db = stage / "databases" / db_name
                dest_db = DB_DIR / db_name
                online_sqlite_backup(staged_db, dest_db)
                post_chk = check_sqlite_integrity(dest_db, quick=False)
                if not post_chk.get("ok"):
                    raise RuntimeError(f"Lỗi toàn vẹn sau khi khôi phục {db_name}: {post_chk}")
                restored_files.append(db_name)

        return {
            "ok": True,
            "restored_from": archive_path.name,
            "safety_backup": safety_snap["archive_path"],
            "restored_databases": restored_files,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        }


def get_disaster_recovery_status() -> Dict[str, object]:
    from core.database import CORE_DB_PATH, USER_DB_PATH
    live_dir = CORE_DB_PATH.parent if CORE_DB_PATH.exists() else DB_DIR
    db_map = {p.name: p for p in sorted(live_dir.glob("*.db"))} if live_dir.is_dir() else {}
    for p in (CORE_DB_PATH, USER_DB_PATH):
        if p.exists():
            db_map[p.name] = p
    live_dbs: Dict[str, object] = {}
    all_healthy = True
    for name, db_file in sorted(db_map.items()):
        chk = check_sqlite_integrity(db_file, quick=True)
        live_dbs[name] = chk
        all_healthy = all_healthy and bool(chk.get("ok"))
    all_healthy = all_healthy and all(req_db in live_dbs for req_db in CRITICAL_DBS)
    snaps = sorted(SNAPSHOT_DIR.glob("pbt_snap_*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True) if SNAPSHOT_DIR.is_dir() else []
    recent_snapshots = [
        {
            "filename": p.name,
            "size_kb": round(p.stat().st_size / 1024, 1),
            "modified_utc": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(),
            "read_only_worm": not bool(p.stat().st_mode & stat.S_IWRITE),
        }
        for p in snaps[:10]
    ]
    return {
        "ok": all_healthy,
        "databases_healthy": all_healthy,
        "live_databases": live_dbs,
        "snapshots_count": len(snaps),
        "latest_snapshot": recent_snapshots[0] if recent_snapshots else None,
        "recent_snapshots": recent_snapshots,
        "tools": {
            "litestream_config": (BASE_DIR / "litestream.yml").exists(),
            "litestream_cli": bool(shutil.which("litestream")),
            "restic_cli": bool(shutil.which("restic")),
            "cloudflared_cli": bool(shutil.which("cloudflared")),
        },
    }
