"""
DB ROUTER — ĐIỀU PHỐI KẾT NỐI TỚI DATABASE PHÂN MẢNH CHUẨN HÓA (Sharded SQLite v2)
===================================================================================
databases/
├── core_users.db                  # BẢO VỆ TUYỆT ĐỐI: users, site_settings, ad_campaigns
├── core_system.db                 # BẢO VỆ TUYỆT ĐỐI: worksheets (/q/...), transactions
├── _backup_legacy/                # Bản sao lưu các DB đề thi cũ trước khi đại phẫu
└── {lang}/{curriculum_slug}.db    # Ngân hàng câu hỏi chuẩn hóa (units + passages + questions)
"""
import json
import logging
import os
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from core.storage import ensure_curriculum_shards

log = logging.getLogger("db_router")
ROOT_DIR = Path(__file__).resolve().parent.parent
DATABASES_DIR = ensure_curriculum_shards(ROOT_DIR, Path(os.getenv("PBT_DATABASES_DIR")) if os.getenv("PBT_DATABASES_DIR") else None)
SCHEMA_VERSION = "2"

PROTECTED_DB_NAMES = frozenset({"core_users.db", "core_system.db"})

SECTION_MAP = {"tracing_pool": "tracing", "matching_pool": "matching", "mcq_pool": "mcq", "fill_pool": "fill", "scramble_pool": "scramble", "reading_pool": "reading"}
SECTION_MAP_REVERSE = {v: k for k, v in SECTION_MAP.items()}


@dataclass(frozen=True)
class ShardSpec:
    lang: str
    slug: str
    display_name: str
    kind: str
    curriculum_code: str = "global_success"

    @property
    def path(self) -> Path:
        return DATABASES_DIR / self.lang / f"{self.slug}.db"

    @property
    def shard_id(self) -> str:
        return f"{self.lang}/{self.slug}"


SHARDS: Dict[str, ShardSpec] = {s.shard_id: s for s in [
    ShardSpec("en", "sgk_global_success", "Global Success", "sgk", "global_success"),
    ShardSpec("en", "exam_thpt_qg", "Đề Thi Tốt Nghiệp THPT Quốc Gia", "cert", "thpt_qg"),
    ShardSpec("en", "exam_vao_10", "Đề Thi Tuyển Sinh Vào Lớp 10 THPT", "cert", "vao_10"),
    ShardSpec("en", "cert_toeic", "TOEIC", "cert", "toeic"),
    ShardSpec("en", "cert_toefl", "TOEFL (Primary / Junior)", "cert", "toefl"),
    ShardSpec("en", "cert_cambridge", "Cambridge (Starters, Movers, Flyers, KET, PET)", "cert", "cambridge"),
    ShardSpec("en", "cert_ielts", "IELTS", "cert", "ielts"),
    ShardSpec("en", "sgk_smart_start", "i-Learn Smart Start", "sgk", "smart_start"),
    ShardSpec("en", "sgk_family_and_friends", "Family and Friends", "sgk", "family_and_friends"),
    ShardSpec("en", "sgk_friends_global", "Friends Plus / Friends Global", "sgk", "friends_global"),
    ShardSpec("en", "grammar_general", "Ngữ pháp / Chuyên đề chung", "grammar", "global_success"),
    ShardSpec("zh", "cert_hsk", "Tiếng Trung HSK & Hán Ngữ", "cert", "hsk"),
    ShardSpec("ja", "book_minna_no_nihongo", "Tiếng Nhật Minna no Nihongo", "book", "jlpt"),
    ShardSpec("ko", "cert_topik", "Tiếng Hàn Tổng Hợp & TOPIK", "cert", "topik"),
    ShardSpec("vi", "pre_primary_standard", "Hành Trang Tiền Tiểu Học (Chuẩn Bị Vào Lớp 1)", "sgk", "tien_tieu_hoc"),
    ShardSpec("vi", "sgk_ket_noi_tri_thuc", "Tiếng Việt Tiểu Học (Kết Nối Tri Thức)", "sgk", "ket_noi_tri_thuc"),
    ShardSpec("vi", "math_primary", "Toán Tiểu Học Chuẩn GDPT 2018 (Lớp 1 – Lớp 5)", "sgk", "toan_tieu_hoc"),
    ShardSpec("vi", "math_secondary", "Toán THCS & Ôn Thi Vào Lớp 10 (Lớp 6 – Lớp 9)", "sgk", "toan_thcs"),
    ShardSpec("vi", "math_highschool", "Toán THPT & Thi Tốt Nghiệp THPT (Lớp 10 – Lớp 12)", "sgk", "toan_thpt"),
    ShardSpec("vi", "science_secondary", "Khoa Học Tự Nhiên THCS GDPT 2018 (Lớp 6 – Lớp 9)", "sgk", "khtn_thcs"),
]}

FALLBACK_SHARD = SHARDS["en/grammar_general"]
LEGACY_ETS_BOOK = "Luyện Thi TOEIC & TOEFL (Chuẩn ETS)"
TOEIC_BOOK = "Luyện Thi TOEIC (Chuẩn ETS)"
TOEFL_BOOK = "Luyện Thi TOEFL Primary & Junior (ETS)"


def canonical_book_name(book_series: str, level: object = "") -> str:
    b = (book_series or "").strip()
    if b == LEGACY_ETS_BOOK:
        return TOEIC_BOOK if str(level).strip() in {"3", "4", "5"} else TOEFL_BOOK
    return b


_BOOK_TO_SHARD = {
    "Global Success": "en/sgk_global_success",
    "Đề Thi Tốt Nghiệp THPT Quốc Gia": "en/exam_thpt_qg",
    "Đề Thi Tuyển Sinh Vào Lớp 10 THPT": "en/exam_vao_10",
    TOEIC_BOOK: "en/cert_toeic",
    TOEFL_BOOK: "en/cert_toefl",
    "i-Learn Smart Start": "en/sgk_smart_start",
    "Family and Friends": "en/sgk_family_and_friends",
    "Friends Plus": "en/sgk_friends_global",
    "Friends Global": "en/sgk_friends_global",
    "Tiếng Trung HSK & Hán Ngữ": "zh/cert_hsk",
    "Tiếng Nhật Minna no Nihongo": "ja/book_minna_no_nihongo",
    "Tiếng Hàn Tổng Hợp & TOPIK": "ko/cert_topik",
    "Hành Trang Tiền Tiểu Học (Chuẩn Bị Vào Lớp 1)": "vi/pre_primary_standard",
    "Tiếng Việt Tiểu Học (Kết Nối Tri Thức)": "vi/sgk_ket_noi_tri_thuc",
    "Toán Tiểu Học Chuẩn GDPT 2018 (Lớp 1 – Lớp 5)": "vi/math_primary",
    "Toán THCS & Ôn Thi Vào Lớp 10 (Lớp 6 – Lớp 9)": "vi/math_secondary",
    "Toán THPT & Thi Tốt Nghiệp THPT (Lớp 10 – Lớp 12)": "vi/math_highschool",
    "Khoa Học Tự Nhiên THCS GDPT 2018 (Lớp 6 – Lớp 9)": "vi/science_secondary",
}

_KEYWORD_RULES: List[Tuple[Tuple[str, ...], str]] = [
    (("tốt nghiệp thpt", "thpt quốc gia", "thpt 2025", "thpt 2026", "thpt_qg"), "en/exam_thpt_qg"),
    (("tuyển sinh vào lớp 10", "vào lớp 10", "thi vào 10", "vao_10"), "en/exam_vao_10"),
    (("toeic",), "en/cert_toeic"),
    (("toefl",), "en/cert_toefl"),
    (("ielts",), "en/cert_ielts"),
    (("cambridge", "starters", "movers", "flyers", "ket", "pet"), "en/cert_cambridge"),
    (("global success",), "en/sgk_global_success"),
    (("smart start",), "en/sgk_smart_start"),
    (("family and friends",), "en/sgk_family_and_friends"),
    (("friends plus", "friends global"), "en/sgk_friends_global"),
    (("hsk", "hán ngữ", "trung"), "zh/cert_hsk"),
    (("minna", "nhật", "jlpt"), "ja/book_minna_no_nihongo"),
    (("topik", "hàn"), "ko/cert_topik"),
    (("tiền tiểu học", "hành trang vào lớp 1"), "vi/pre_primary_standard"),
    (("toán thpt", "toán 10", "toán 11", "toán 12"), "vi/math_highschool"),
    (("toán thcs", "toán 6", "toán 7", "toán 8", "toán 9"), "vi/math_secondary"),
    (("toán tiểu học", "toán lớp 1", "toán 1", "toán 2", "toán 3", "toán 4", "toán 5"), "vi/math_primary"),
    (("khoa học tự nhiên", "khtn"), "vi/science_secondary"),
    (("tiếng việt", "kết nối tri thức"), "vi/sgk_ket_noi_tri_thuc"),
]


def resolve_shard(book_series: str, unit_name: str = "") -> ShardSpec:
    book = (book_series or "").strip()
    unit_l = (unit_name or "").lower()
    if book == "Global Success" and unit_l:
        for kw, sid in _KEYWORD_RULES[:2]:
            if any(k in unit_l for k in kw):
                return SHARDS[sid]
    if book in _BOOK_TO_SHARD:
        return SHARDS[_BOOK_TO_SHARD[book]]
    for kw, sid in _KEYWORD_RULES[:6]:
        if any(k in unit_l for k in kw if len(k) > 3):
            return SHARDS[sid]
    book_l = book.lower()
    for kw, sid in _KEYWORD_RULES:
        if any(k in book_l for k in kw):
            return SHARDS[sid]
    return FALLBACK_SHARD


def connect_shard(spec: ShardSpec, readonly: bool = True) -> sqlite3.Connection:
    if spec.path.name in PROTECTED_DB_NAMES:
        raise RuntimeError(f"Cấm truy cập DB người dùng qua db_router: {spec.path}")
    if readonly:
        con = sqlite3.connect(f"file:{spec.path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        con.execute("PRAGMA temp_store=MEMORY")
    else:
        spec.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(spec.path)
    con.row_factory = sqlite3.Row
    return con


def connect_for(book_series: str, unit_name: str = "") -> Optional[sqlite3.Connection]:
    spec = resolve_shard(book_series, unit_name)
    return connect_shard(spec) if spec.path.exists() else None


def active_languages() -> frozenset:
    raw = os.getenv("ACTIVE_LANGUAGES", "en,vi").strip().lower()
    if raw in ("all", "*"):
        return frozenset({"en", "vi", "ja", "ko", "zh"})
    return frozenset(x.strip() for x in raw.split(",") if x.strip()) or frozenset({"en", "vi"})

def built_shards() -> List[ShardSpec]:
    allowed = active_languages()
    return [s for s in SHARDS.values() if s.lang in allowed and s.path.exists()]


_lock = threading.Lock()
_index_cache: Dict[str, object] = {"sig": None, "keys": []}


def _shards_signature() -> tuple:
    return tuple((s.shard_id, s.path.stat().st_mtime_ns) for s in built_shards())


def invalidate_cache() -> None:
    from core import perf_cache
    with _lock:
        _index_cache.update(sig=None, keys=[])
    perf_cache.invalidate_all()


def shards_ready() -> bool:
    return bool(built_shards())


def list_pool_keys() -> List[str]:
    if not shards_ready():
        return []
    sig = _shards_signature()
    with _lock:
        if _index_cache["sig"] == sig:
            return list(_index_cache["keys"])  # type: ignore[arg-type]
    rows: List[Tuple[int, str]] = []
    for spec in built_shards():
        con = connect_shard(spec)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "units" not in tables:
                continue
            for r in con.execute("SELECT pool_order, book_series, level, unit_name FROM units WHERE question_count > 0"):
                c_book = canonical_book_name(r["book_series"], r["level"])
                rows.append((r["pool_order"], f'{c_book}|{r["level"]}|{r["unit_name"]}'))
        finally:
            con.close()
    keys = [k for _, k in sorted(rows)]
    with _lock:
        _index_cache.update(sig=sig, keys=keys)
    return list(keys)


def _row_to_pool_item(r: sqlite3.Row) -> Tuple[str, dict]:
    sec = r["section"]
    if r["payload_json"]:
        return SECTION_MAP_REVERSE[sec], json.loads(r["payload_json"])
    opts_map = json.loads(r["options_json"] or "{}")
    letters = ["A", "B", "C", "D"]
    if sec == "mcq":
        opts = [opts_map.get(k, "") for k in letters]
        ans_idx = letters.index(r["correct_answer"]) if r["correct_answer"] in letters else 0
        return "mcq_pool", {
            "question_stem": r["question_stem"],
            "options": opts,
            "correct_option_index": ans_idx,
            "explanation_vi": r["explanation"] or "",
        }
    if sec == "fill":
        ans = opts_map.get(r["correct_answer"], r["correct_answer"])
        return "fill_pool", {
            "sentence_with_blank": r["question_stem"],
            "correct_word": ans,
            "first_letter_hint": ans[:1] if ans else "a",
        }
    if sec == "scramble":
        return "scramble_pool", {
            "scrambled_text": r["question_stem"],
            "correct_sentence": r["correct_answer"],
        }
    return "matching_pool", {"q": r["question_stem"], "a": r["correct_answer"]}


def _load_unit_pool_uncached(book_series: str, level: str, unit_name: str) -> Optional[dict]:
    con = connect_for(book_series, unit_name)
    if con is None:
        return None
    try:
        cand_books = (book_series, LEGACY_ETS_BOOK) if book_series in {TOEIC_BOOK, TOEFL_BOOK, LEGACY_ETS_BOOK} else (book_series,)
        placeholders = ",".join("?" for _ in cand_books)
        unit = con.execute(
            f"SELECT id FROM units WHERE book_series IN ({placeholders}) AND level=? AND unit_name=?",
            (*cand_books, level, unit_name),
        ).fetchone()
        if unit is None:
            return None
        pool = {k: [] for k in SECTION_MAP}
        q_rows = con.execute(
            "SELECT passage_id, section, question_stem, options_json, correct_answer, explanation, payload_json "
            "FROM questions WHERE unit_id=? ORDER BY section, position, id",
            (unit["id"],),
        ).fetchall()
        passage_groups: Dict[int, List[sqlite3.Row]] = {}
        for r in q_rows:
            if r["section"] == "reading" and r["passage_id"] and not r["payload_json"]:
                passage_groups.setdefault(int(r["passage_id"]), []).append(r)
                continue
            pool_key, item = _row_to_pool_item(r)
            pool[pool_key].append(item)
        for pid, r_list in passage_groups.items():
            p_row = con.execute("SELECT title, content_html FROM passages WHERE id=?", (pid,)).fetchone()
            if not p_row:
                continue
            qs = []
            for idx, rq in enumerate(r_list, 1):
                opts = json.loads(rq["options_json"] or "{}")
                qs.append({"id": idx, "question": rq["question_stem"], "answer": opts.get(rq["correct_answer"], rq["correct_answer"]),
                           "options": [opts.get(k, "") for k in ("A", "B", "C", "D")] if opts else [], "correct_letter": rq["correct_answer"]})
            pool["reading_pool"].append({"passage_title": p_row["title"], "passage_text": p_row["content_html"], "questions": qs})
        return pool
    finally:
        con.close()


def load_unit_pool(book_series: str, grade, unit_name: str) -> Optional[dict]:
    from core import perf_cache
    level = str(grade)
    sig = _shards_signature()
    return perf_cache.get_cached_pool(sig, f"{book_series}|{level}|{unit_name}", lambda: _load_unit_pool_uncached(book_series, level, unit_name))


def export_pool() -> Dict[str, dict]:
    return {k: load_unit_pool(*k.split("|", 2)) for k in list_pool_keys()}
