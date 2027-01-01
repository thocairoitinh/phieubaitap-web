"""
SEO & GEO CATALOG SERVICE — ĐỌC METADATA TỰ ĐỘNG TỪ SHARDED SQLITE (CHỈ ĐỌC 100%)
=================================================================================
- Tuyệt đối chỉ mở các shard bằng `db_router.connect_shard(spec, readonly=True)` (`?mode=ro`).
- Tự động sinh định danh URL thân thiện (`unit_slug`), nhận diện ngôn ngữ (`inLanguage`),
  khung năng lực (`CEFR A1-C2`, `GDPT 2018`, `TOEIC`, `IELTS`, `HSK`, `JLPT`, `TOPIK`),
  và gợi ý Topic Cluster (4-6 phiếu bài tập liên quan cùng chuyên đề / cấp độ liền kề).
"""
from datetime import datetime, timezone
import hashlib, re, threading, unicodedata
from typing import Dict, List, Optional, Tuple

from ai_engine.schemas import WorksheetSchema
from core import db_router
from core.database import SessionLocal, Worksheet
from seo.catalog_ux import apply_active_2026_filter, apply_level_filter

_LANG_NAMES = {
    "en": "Tiếng Anh (English)", "zh": "Tiếng Trung (中文 - HSK)", "ja": "Tiếng Nhật (日本語 - JLPT)",
    "ko": "Tiếng Hàn (한국어 - TOPIK)", "vi": "Tiếng Việt (GDPT 2018)", "fr": "Tiếng Pháp (Français)",
}
_QUERY_ALIASES = {"khtn": "khoa học tự nhiên", "tv": "tiếng việt", "ta": "tiếng anh"}
_lock = threading.Lock()
_cat_cache: Dict[str, object] = {"sig": None, "entries": [], "by_slug": {}, "by_key": {}, "shards": []}


def expand_search_query(q: str) -> str:
    return re.sub(r"\b(khtn|tv|ta)\b", lambda m: _QUERY_ALIASES[m.group(1)], (q or "").strip().lower())


def slugify_vi(text: str, max_len: int = 72) -> str:
    s = str(text or "").replace("đ", "d").replace("Đ", "d")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:max_len].strip("-") or "worksheet"


def make_unit_slug(book_series: str, level: str, unit_name: str) -> str:
    short_hash = hashlib.sha1(f"{book_series}|{level}|{unit_name}".encode("utf-8")).hexdigest()[:8]
    return f"u-{short_hash}-{slugify_vi(f'{book_series}-lop-{level}-{unit_name}', max_len=68)}"


def detect_iso_lang(book_series: str, unit_topic: str = "") -> str:
    hay = f"{book_series or ''} {unit_topic or ''}".lower()
    if any(k in hay for k in ("tiếng việt", "kết nối tri thức", "tiền tiểu học", "hành trang", "toán", "khoa học tự nhiên", "khtn")): return "vi"
    if any(k in hay for k in ("hsk", "hán", "trung")): return "zh"
    if any(k in hay for k in ("minna", "nhật", "jlpt")): return "ja"
    if any(k in hay for k in ("topik", "tiếng hàn")): return "ko"
    if "pháp" in hay: return "fr"
    return "en"


def infer_educational_level(book_series: str, grade: int, unit_topic: str = "") -> str:
    hay = f"{book_series or ''} {unit_topic or ''}".lower()
    g = int(grade if grade is not None else 3)
    if "tiền tiểu học" in hay or g == 0:
        return "Tiền Tiểu Học (5–6 Tuổi — Hành trang chuẩn bị vào Lớp 1)"
    if "toán" in hay:
        return f"Toán Lớp {g} — {'Tiểu học' if g <= 5 else ('THCS' if g <= 9 else 'THPT')} GDPT 2018"
    if "khoa học tự nhiên" in hay or "khtn" in hay:
        return f"Khoa học Tự nhiên Lớp {g} — THCS GDPT 2018"
    if "tiếng việt" in hay:
        return f"Tiểu học GDPT 2018 — Lớp {g}"
    if "toefl" in (unit_topic or "").lower() or ("toefl" in hay and "toeic" not in (unit_topic or "").lower() and g <= 2):
        return "TOEFL Junior (CEFR A2–B2)" if g >= 2 else "TOEFL Primary (CEFR A1–A2)"
    if "toeic" in hay:
        toeic_map = {3: "Mục tiêu TOEIC 450+ (CEFR B1)", 4: "Mục tiêu TOEIC 650+ (CEFR B2)", 5: "Mục tiêu TOEIC 800+ (CEFR C1)"}
        return toeic_map.get(g, "TOEIC Listening & Reading (CEFR B1–C1)")
    if "ielts" in hay:
        return "IELTS Academic & General (CEFR B1–C2)"
    if "toefl" in hay:
        return "TOEFL Primary / Junior (CEFR A1–B2)"
    if any(k in hay for k in ("cambridge", "starters", "movers", "flyers", "ket", "pet")):
        return "Cambridge English Qualifications (Pre-A1 Starters – B1 PET)"
    if "hsk" in hay or "hán" in hay:
        return f"HSK Cấp độ {max(1, min(6, g))} (Chinese Proficiency)"
    if "jlpt" in hay or "minna" in hay:
        jlpt_map = {5: "JLPT N5 (Sơ cấp)", 4: "JLPT N4 (Sơ trung cấp)", 3: "JLPT N3 (Trung cấp)", 2: "JLPT N2", 1: "JLPT N5 (Sơ cấp)"}
        return jlpt_map.get(g, "Tiếng Nhật Sơ–Trung cấp (JLPT N5)")
    if "topik" in hay or "tiếng hàn" in hay:
        return f"TOPIK Cấp {max(1, min(6, g))} (Korean Proficiency)"
    if "thpt" in hay or g == 12:
        return f"Lớp {g} — THPT Quốc Gia (CEFR B1 / Bậc 3)"
    if "lớp 10" in hay or "vào 10" in hay or g == 9:
        return f"Lớp {g} — Ôn thi vào Lớp 10 THPT (CEFR A2+)"
    if g <= 2:
        return f"Lớp {g} — Tiểu học Làm quen (CEFR Pre-A1)"
    if g <= 5:
        return f"Lớp {g} — Tiểu học GDPT 2018 (CEFR A1)"
    if g <= 9:
        return f"Lớp {g} — THCS GDPT 2018 (CEFR A2)"
    return f"Lớp {g} — THPT GDPT 2018 (CEFR B1)"


def infer_default_style(book_series: str, unit_name: str) -> str:
    hay = f"{book_series or ''} {unit_name or ''}".lower()
    uname = (unit_name or "").lower()
    if "thpt" in hay: return "exam_thpt"
    if "lớp 10" in hay or "vào 10" in hay: return "exam_lop10"
    if "toefl" in uname: return "exam_toefl"
    if "toeic" in hay: return "exam_toeic"
    if "toefl" in hay: return "exam_toefl"
    if "học kỳ" in hay or "cuối kỳ" in hay or "giữa kỳ" in hay: return "exam_term"
    if "45 phút" in hay: return "exam_45m"
    if "15 phút" in hay: return "exam_15m"
    return "standard"


def summarize_worksheet_metrics(ws: WorksheetSchema, style: str = "standard") -> dict:
    st = (style or "standard").strip()
    trace_cnt = len(ws.tracing_section or [])
    match_cnt = len(ws.matching_section or [])
    mcq_cnt = len(ws.mcq_section or [])
    fill_cnt = len(ws.fill_blank_section.questions) if ws.fill_blank_section else 0
    scram_cnt = len(ws.scramble_section or [])
    read_cnt = len(ws.reading_section.questions) if ws.reading_section else 0
    total_q = trace_cnt + match_cnt + mcq_cnt + fill_cnt + scram_cnt + read_cnt

    is_exam = st.startswith("exam_") or any(
        k in f"{ws.worksheet_title} {ws.unit_topic}".lower()
        for k in ("đề thi", "kiểm tra", "tốt nghiệp", "tuyển sinh", "toeic", "ielts", "hsk", "jlpt", "topik")
    )
    minutes_map = {"exam_15m": 15, "exam_45m": 45, "exam_midterm": 45, "exam_term": 45, "exam_lop10": 60, "exam_thpt": 50, "exam_toeic": 120}
    iso_lang = detect_iso_lang(ws.book_series, ws.unit_topic)
    b, g = (ws.book_series or "").lower(), int(ws.grade or 0)
    if iso_lang == "vi":
        base_min, skills = (
            (50 if g >= 10 else 45 if g >= 6 else 35, ["Khái niệm & Công thức", "Tính toán & Trắc nghiệm", "Giải toán có lời văn"]) if "toán" in b
            else (45, ["Khái niệm & Đơn vị đo", "Trắc nghiệm khoa học", "Vận dụng thực tế"]) if "khoa học tự nhiên" in b
            else (30, ["Nhận biết chữ cái & số", "Tư duy hình ảnh", "Tập tô & Đọc to"]) if g == 0
            else (35, ["Chính tả & Từ ngữ", "Luyện từ và câu", "Đọc hiểu văn bản"]))
    else:
        base_min = 45 if is_exam else 30
        skills = [s for s, ok in (("Từ vựng & Ngữ âm", trace_cnt or ws.audio_vocabulary_list), ("Ngữ pháp & Giao tiếp", mcq_cnt or match_cnt),
                                  ("Đọc hiểu văn bản", read_cnt), ("Viết câu & Điền từ", fill_cnt or scram_cnt)) if ok]
    rec_minutes = minutes_map.get(st, base_min)

    return {
        "iso_lang": iso_lang,
        "lang_name": _LANG_NAMES.get(iso_lang, "Đa ngôn ngữ"),
        "educational_level": infer_educational_level(ws.book_series, ws.grade, ws.unit_topic),
        "resource_type": "Practice Exam" if is_exam else "Worksheet",
        "resource_type_vi": "Đề thi / Kiểm tra chuẩn A4" if is_exam else "Phiếu bài tập thực hành A4",
        "question_count": total_q,
        "recommended_minutes": rec_minutes,
        "skills": skills or ["Từ vựng", "Ngữ pháp", "Đọc hiểu"],
    }


def _ensure_catalog_loaded() -> None:
    shards = db_router.built_shards()
    sig = tuple((s.shard_id, s.path.stat().st_mtime_ns) for s in shards)
    with _lock:
        if _cat_cache["sig"] == sig:
            return
    entries: List[dict] = []
    by_slug: Dict[str, dict] = {}
    by_key: Dict[str, dict] = {}
    shard_summaries: List[dict] = []

    for spec in shards:
        mtime_iso = datetime.fromtimestamp(spec.path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
        con = db_router.connect_shard(spec, readonly=True)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "units" not in tables:
                continue
            rows = con.execute(
                "SELECT book_series, level, unit_name, unit_order, pool_order, question_count "
                "FROM units WHERE question_count > 0 ORDER BY CAST(level AS INTEGER), unit_order, pool_order"
            ).fetchall()
            total_q_in_shard = sum(int(r["question_count"] or 0) for r in rows)
            shard_summaries.append({
                "shard_id": spec.shard_id,
                "slug": spec.slug,
                "lang": spec.lang,
                "lang_name": _LANG_NAMES.get(spec.lang, spec.lang),
                "display_name": spec.display_name,
                "kind": spec.kind,
                "unit_count": len(rows),
                "question_count": total_q_in_shard,
                "lastmod": mtime_iso,
            })
            for r in rows:
                book = r["book_series"]
                lv = str(r["level"])
                c_book = db_router.canonical_book_name(book, lv)
                grade_int = int(lv) if lv.isdigit() else 6
                uname = r["unit_name"]
                u_slug = make_unit_slug(book, lv, uname)
                def_style = infer_default_style(c_book, uname)
                entry = {
                    "slug": u_slug,
                    "shard_slug": spec.slug,
                    "lang": spec.lang,
                    "lang_name": _LANG_NAMES.get(spec.lang, spec.lang),
                    "book_series": c_book,
                    "grade": grade_int,
                    "level": lv,
                    "unit_name": uname,
                    "unit_order": int(r["unit_order"] or 1),
                    "pool_order": int(r["pool_order"] or 0),
                    "question_count": int(r["question_count"] or 0),
                    "educational_level": infer_educational_level(c_book, grade_int, uname),
                    "default_style": def_style,
                    "lastmod": mtime_iso,
                    "url": f"/worksheet/{u_slug}",
                    "md_url": f"/worksheet/{u_slug}.md",
                }
                entries.append(entry)
                by_slug[u_slug] = entry
                by_key[f"{book}|{lv}|{uname}"] = entry
                by_key[f"{c_book}|{lv}|{uname}"] = entry
        finally:
            con.close()

    with _lock:
        _cat_cache.update(sig=sig, entries=entries, by_slug=by_slug, by_key=by_key, shards=shard_summaries)


def list_catalog_entries(shard_slug: Optional[str] = None) -> List[dict]:
    _ensure_catalog_loaded()
    items: List[dict] = list(_cat_cache["entries"])  # type: ignore[arg-type]
    if shard_slug:
        return [e for e in items if e["shard_slug"] == shard_slug]
    return items


def list_shard_summaries() -> List[dict]:
    _ensure_catalog_loaded()
    return list(_cat_cache["shards"])  # type: ignore[arg-type]


def get_entry_by_slug(slug: str) -> Optional[dict]:
    _ensure_catalog_loaded()
    return _cat_cache["by_slug"].get(slug)  # type: ignore[union-attr]


def get_entry_for_unit(book_series: str, grade: object, unit_name: str) -> Optional[dict]:
    _ensure_catalog_loaded()
    return _cat_cache["by_key"].get(f"{book_series}|{grade}|{unit_name}")  # type: ignore[union-attr]


def list_recent_public_worksheets(limit: int = 40) -> List[Tuple[str, str]]:
    db = SessionLocal()
    try:
        rows = db.query(Worksheet.id, Worksheet.created_at).order_by(Worksheet.created_at.desc()).limit(limit).all()
        return [(r[0], (r[1].strftime("%Y-%m-%d") if r[1] else datetime.now(timezone.utc).strftime("%Y-%m-%d"))) for r in rows]
    except Exception:
        return []
    finally:
        db.close()


def query_exam_repository(q: str = "", page: int = 1, per_page: int = 36, level: str = "") -> dict:
    db = SessionLocal()
    try:
        allowed = db_router.active_languages()
        qry = db.query(Worksheet.id, Worksheet.title, Worksheet.book_series, Worksheet.grade, Worksheet.unit_name)
        for lg, kws in (("zh", ("%HSK%", "%Trung%", "%Hán%")), ("ja", ("%Minna%", "%Nhật%", "%JLPT%")), ("ko", ("%TOPIK%", "%Tiếng Hàn%"))):
            if lg not in allowed:
                for kw_ex in kws:
                    qry = qry.filter(~Worksheet.book_series.ilike(kw_ex))
        qry = apply_active_2026_filter(qry, Worksheet)
        total_all = qry.count()
        qry = apply_level_filter(qry, Worksheet, level)
        kw = expand_search_query(q)
        if kw:
            like_kw = f"%{kw}%"
            qry = qry.filter((Worksheet.title.ilike(like_kw)) | (Worksheet.book_series.ilike(like_kw)) | (Worksheet.unit_name.ilike(like_kw)))
        filtered_total = qry.count() if (kw or (level or "").strip()) else total_all
        total_pages = max(1, (filtered_total + per_page - 1) // per_page)
        p = min(max(1, int(page or 1)), total_pages)
        rows = qry.order_by(Worksheet.created_at.desc()).offset((p - 1) * per_page).limit(per_page).all()
        exams = [{"id": r[0], "title": r[1], "book_series": r[2], "grade": r[3], "unit_name": r[4], "url": f"/worksheet/{r[0]}", "md_url": f"/worksheet/{r[0]}.md"} for r in rows]
        return {"total_all": total_all, "filtered_total": filtered_total, "page": p, "total_pages": total_pages, "exams": exams}
    except Exception:
        return {"total_all": 0, "filtered_total": 0, "page": 1, "total_pages": 1, "exams": []}
    finally:
        db.close()


def get_related_worksheets(book_series: str, grade: int, unit_topic: str, limit: int = 6) -> List[dict]:
    book_series = db_router.canonical_book_name(book_series, grade)
    entries = list_catalog_entries()
    cur_key = f"{book_series}|{grade}|{unit_topic}"
    same_book_grade = [e for e in entries if e["book_series"] == book_series and e["grade"] == grade and f"{e['book_series']}|{e['level']}|{e['unit_name']}" != cur_key]
    near_grade = sorted([e for e in entries if e["book_series"] == book_series and e["grade"] != grade], key=lambda e: abs(e["grade"] - int(grade or 3)))
    same_lang = sorted([e for e in entries if e["lang"] == detect_iso_lang(book_series, unit_topic) and e["book_series"] != book_series and abs(e["grade"] - int(grade or 3)) <= 1], key=lambda e: abs(e["grade"] - int(grade or 3)))

    out: List[dict] = []
    seen = set()
    for group in (same_book_grade, near_grade, same_lang):
        for item in group:
            if item["slug"] not in seen:
                seen.add(item["slug"])
                out.append(item)
                if len(out) >= limit:
                    return out
    return out
