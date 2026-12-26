"""
EXAM POOL EXPANDER & OFFICIAL QUOTA MATRIX (`ai_engine/exam_pool.py`)
=====================================================================
Đảm bảo mọi Đề thi thực tế (`exam_*`) luôn có ĐỦ 100% số lượng câu hỏi chuẩn
theo quy chế của Bộ/Sở GD&ĐT và các tổ chức khảo thí quốc tế (ETS, Cambridge,
Hanban, JLPT/JFT, TOPIK), không bao giờ bị hụt câu do 1 Unit đơn lẻ ít dữ liệu.
"""
import random
import re
from typing import Callable, Dict, List, Optional

from core import db_router


def natural_unit_sort_key(unit_name: str) -> tuple:
    s = str(unit_name or "").strip()
    m = re.search(r"(?:unit|step|bài|tuần|lesson|chuyên đề)\s*(\d+)", s, re.I)
    if m:
        return (0, int(m.group(1)), s.lower())
    m_lead = re.match(r"^(\d+)\b", s)
    if m_lead:
        return (0, int(m_lead.group(1)), s.lower())
    return (1, 9999, s.lower())


def build_worksheet_title(unit_name: str, style: str = "standard") -> str:
    u = str(unit_name or "").strip()
    if re.search(r"\b(TOEIC|TOEFL|IELTS|CAMBRIDGE)\b", u, re.I):
        u = re.sub(r"\b(?:Unit|Step)\s*(\d+)\s*:", lambda m: f"Bộ đề số {int(m.group(1)):02d}:", u, flags=re.I)
        u = re.sub(r"\(Part\s*1\s*&\s*2\)", "(Full Test L&R)", u, flags=re.I)
    if re.match(r"^(đề\s+thi|đề\s+tuyển\s+sinh|đề\s+kiểm\s+tra)\b", u, re.I):
        return u.upper()
    st = (style or "standard").strip()
    if st in {"exam_15m", "exam_term"}:
        return f"ĐỀ KIỂM TRA - {u.upper()}"
    if st.startswith("exam_"):
        return f"ĐỀ LUYỆN THI - {u.upper()}"
    return f"PHIẾU BÀI TẬP - {u.upper()}"


def is_toefl_junior(book: str, grade: int) -> bool:
    g = int(grade or 1)
    if re.search(r"ETS|TOEIC|TOEFL", book or "", re.I):
        return g >= 2
    return g >= 6


def get_exam_style_quotas(style: str, grade: int, book: str = "", is_vi_book: bool = False) -> dict:
    """Định mức số câu chuẩn & danh sách phần hiển thị thực tế cho 17 biến thể đề thi."""
    st = (style or "standard").strip()
    g = int(grade or 3)

    if st == "exam_15m":
        return {"trace": 4, "match": 4, "mcq": 6, "fill": 4, "scram": 2, "read_q": 2, "target": 16,
                "active_secs": ("match", "mcq", "fill", "scram")}
    if st in ("exam_thpt", "exam_lop10"):
        return {"trace": 4, "match": 6, "mcq": 18, "fill": 6, "scram": 5, "read_q": 5, "target": 40,
                "active_secs": ("match", "mcq", "fill", "scram", "read")}
    if st == "exam_trangnguyen":
        return {"trace": 4, "match": 6, "mcq": 10, "fill": 6, "scram": 4, "read_q": 4, "target": 30,
                "active_secs": ("match", "mcq", "fill", "scram", "read")}
    if st == "exam_term":
        if is_vi_book:
            if g >= 2:
                return {"trace": 4, "match": 4, "mcq": 6, "fill": 4, "scram": 2, "read_q": 4, "target": 20,
                        "active_secs": ("match", "mcq", "fill", "scram", "read")}
            return {"trace": 4, "match": 4, "mcq": 4, "fill": 4, "scram": 2, "read_q": 2, "target": 20,
                    "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}
        if g >= 6:
            return {"trace": 4, "match": 4, "mcq": 12, "fill": 4, "scram": 4, "read_q": 4, "target": 32,
                    "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}
        return {"trace": 5, "match": 5, "mcq": 5, "fill": 5, "scram": 3, "read_q": 2, "target": 25,
                "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}
    if st == "exam_toeic":
        return {"trace": 6, "match": 10, "mcq": 16, "fill": 8, "scram": 2, "read_q": 10, "target": 50,
                "active_secs": ("trace", "match", "mcq", "fill", "read")}
    if st == "exam_toefl":
        if is_toefl_junior(book, g):
            return {"trace": 4, "match": 8, "mcq": 18, "fill": 8, "scram": 2, "read_q": 8, "target": 42,
                    "active_secs": ("match", "mcq", "fill", "read")}
        return {"trace": 6, "match": 6, "mcq": 12, "fill": 6, "scram": 2, "read_q": 6, "target": 36,
                "active_secs": ("trace", "match", "mcq", "fill", "read")}
    if st == "exam_cambridge":
        if g <= 2:
            return {"trace": 5, "match": 5, "mcq": 5, "fill": 5, "scram": 2, "read_q": 5, "target": 25,
                    "active_secs": ("trace", "match", "mcq", "fill", "read")}
        if g <= 4:
            return {"trace": 6, "match": 6, "mcq": 10, "fill": 7, "scram": 2, "read_q": 6, "target": 35,
                    "active_secs": ("trace", "match", "mcq", "fill", "read")}
        return {"trace": 7, "match": 7, "mcq": 14, "fill": 8, "scram": 2, "read_q": 8, "target": 44,
                "active_secs": ("trace", "match", "mcq", "fill", "read")}
    if st == "exam_ioe":
        return {"trace": 6, "match": 6, "mcq": 12, "fill": 6, "scram": 5, "read_q": 5, "target": 40,
                "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}
    if st == "exam_hsk12":
        return {"trace": 5, "match": 5, "mcq": 5, "fill": 5, "scram": 2, "read_q": 2, "target": 20,
                "active_secs": ("trace", "match", "mcq", "fill")}
    if st == "exam_hsk34":
        return {"trace": 4, "match": 6, "mcq": 14, "fill": 6, "scram": 4, "read_q": 6, "target": 40,
                "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}
    if st == "exam_jlpt":
        return {"trace": 4, "match": 5, "mcq": 12, "fill": 7, "scram": 5, "read_q": 6, "target": 35,
                "active_secs": ("match", "mcq", "fill", "scram", "read")}
    if st == "exam_jft":
        return {"trace": 4, "match": 8, "mcq": 14, "fill": 8, "scram": 2, "read_q": 6, "target": 36,
                "active_secs": ("match", "mcq", "fill", "read")}
    if st == "exam_topik":
        return {"trace": 4, "match": 8, "mcq": 16, "fill": 8, "scram": 2, "read_q": 8, "target": 40,
                "active_secs": ("match", "mcq", "fill", "read")}
    if st == "exam_epstopik":
        return {"trace": 6, "match": 8, "mcq": 12, "fill": 8, "scram": 2, "read_q": 6, "target": 40,
                "active_secs": ("trace", "match", "mcq", "fill", "read")}
    return {"trace": 4, "match": 4, "mcq": 4, "fill": 4, "scram": 3, "read_q": 2, "target": 0,
            "active_secs": ("trace", "match", "mcq", "fill", "scram", "read")}


def _load_all_units_from_shard(shard_id: str) -> List[dict]:
    spec = db_router.SHARDS.get(shard_id)
    if not spec or not spec.path.exists():
        return []
    con = db_router.connect_shard(spec)
    try:
        rows = con.execute("SELECT book_series, level, unit_name FROM units WHERE question_count > 0").fetchall()
        units_meta = [(r["book_series"], r["level"], r["unit_name"]) for r in rows]
    finally:
        con.close()
    random.shuffle(units_meta)
    return [p for b, lv, u in units_meta if (p := db_router.load_unit_pool(b, lv, u))]


def _append_dedup(target: list, seen: set, items: list, key_fn: Callable[[dict], str]) -> None:
    shuffled = list(items)
    random.shuffle(shuffled)
    for it in shuffled:
        k = str(key_fn(it) or "").strip().lower()
        if k and k not in seen:
            seen.add(k)
            target.append(it)


def build_expanded_pool(book: str, grade: int, unit_name: str, style: str = "standard") -> Optional[dict]:
    """Gộp câu hỏi theo thứ tự ưu tiên: Unit đang chọn -> Kho kỳ thi -> Cùng Lớp -> Khối lân cận."""
    st = (style or "standard").strip()
    canon_book = db_router.canonical_book_name(book, grade)
    primary = db_router.load_unit_pool(canon_book, grade, unit_name)
    if not st.startswith("exam_"):
        return primary

    merged: Dict[str, list] = {k: [] for k in db_router.SECTION_MAP}
    seen: Dict[str, set] = {k: set() for k in db_router.SECTION_MAP}
    key_fns = {
        "tracing_pool": lambda x: x.get("word", ""),
        "matching_pool": lambda x: f"{x.get('q', '')}|{x.get('a', '')}",
        "mcq_pool": lambda x: x.get("question_stem", ""),
        "fill_pool": lambda x: x.get("correct_word", ""),
        "scramble_pool": lambda x: x.get("correct_sentence", ""),
        "reading_pool": lambda x: x.get("passage_text", ""),
    }

    candidate_pools: List[dict] = [primary] if primary else []
    is_math = "toán" in (canon_book or "").lower()

    special_shards = {
        "exam_thpt": ["vi/math_highschool"] if is_math else ["en/exam_thpt_qg"],
        "exam_lop10": ["vi/math_secondary"] if is_math else ["en/exam_vao_10"],
        "exam_toeic": ["en/cert_toeic"],
        "exam_toefl": ["en/cert_toefl", "en/sgk_global_success"],
        "exam_cambridge": ["en/cert_cambridge", "en/sgk_global_success"],
        "exam_ioe": ["en/sgk_global_success"],
        "exam_trangnguyen": ["vi/math_primary"] if is_math else ["vi/sgk_ket_noi_tri_thuc"],
        "exam_hsk12": ["zh/cert_hsk"],
        "exam_hsk34": ["zh/cert_hsk"],
        "exam_jlpt": ["ja/book_minna_no_nihongo"],
        "exam_jft": ["ja/book_minna_no_nihongo"],
        "exam_topik": ["ko/cert_topik"],
        "exam_epstopik": ["ko/cert_topik"],
    }.get(st, [])
    for sid in special_shards:
        candidate_pools.extend(_load_all_units_from_shard(sid))

    all_keys = [k.split("|", 2) for k in db_router.list_pool_keys() if "|" in k]
    same_grade = [(b, lv, u) for b, lv, u in all_keys if b == canon_book and str(lv) == str(grade) and u != unit_name]
    random.shuffle(same_grade)

    def _grade_dist(lv_str: str) -> int:
        try:
            return abs(int(lv_str) - int(grade or 3))
        except ValueError:
            return 99

    is_khtn = "khoa học tự nhiên" in (canon_book or "").lower() or "khtn" in (canon_book or "").lower()
    near_grades = []
    if not is_khtn:
        for b, lv, u in all_keys:
            if b != canon_book or str(lv) == str(grade):
                continue
            if is_math and str(lv).isdigit() and int(lv) > int(grade or 3):
                continue
            near_grades.append((b, lv, u))
        random.shuffle(near_grades)
        near_grades.sort(key=lambda x: _grade_dist(x[1]))

    for b, lv, u in same_grade + near_grades:
        p = db_router.load_unit_pool(b, lv, u)
        if p:
            candidate_pools.append(p)

    if not candidate_pools:
        return None

    for p in candidate_pools:
        for pk, kfn in key_fns.items():
            _append_dedup(merged[pk], seen[pk], p.get(pk, []), kfn)

    return merged


def compose_reading_section(reading_candidates: List[dict], needed_questions: int) -> Optional[dict]:
    """Gộp 1 hoặc nhiều đoạn đọc hiểu để đạt đúng số câu hỏi đọc hiểu chuẩn của đề thi."""
    if not reading_candidates:
        return None
    target_q = max(1, int(needed_questions or 2))
    first = reading_candidates[0]
    if len(first.get("questions", [])) >= target_q or len(reading_candidates) == 1:
        qs = [{**q, "id": idx + 1} for idx, q in enumerate(first.get("questions", [])[:target_q])]
        return {
            "passage_title": first.get("passage_title", "Reading Comprehension"),
            "passage_text": first.get("passage_text", ""),
            "questions": qs,
        }

    picked_passages, collected_qs = [], []
    for p in reading_candidates:
        p_qs = p.get("questions", [])
        if not p_qs:
            continue
        picked_passages.append(p)
        for q in p_qs:
            collected_qs.append((len(picked_passages), q))
            if len(collected_qs) >= target_q:
                break
        if len(collected_qs) >= target_q:
            break

    if len(picked_passages) == 1:
        p0 = picked_passages[0]
        return {
            "passage_title": p0.get("passage_title", "Reading Comprehension"),
            "passage_text": p0.get("passage_text", ""),
            "questions": [{**q, "id": idx + 1} for idx, (_, q) in enumerate(collected_qs)],
        }

    combined_texts = []
    for idx, p in enumerate(picked_passages, 1):
        combined_texts.append(f"[{idx}] {str(p.get('passage_text', '')).strip()}")

    final_qs = []
    for idx, (p_num, q) in enumerate(collected_qs, 1):
        q_stem = str(q.get("question", "")).strip()
        prefixed_q = q_stem if q_stem.startswith("[") else f"[{p_num}] {q_stem}"
        final_qs.append({**q, "id": idx, "question": prefixed_q})

    return {
        "passage_title": picked_passages[0].get("passage_title", "Reading Passages"),
        "passage_text": "   ||   ".join(combined_texts),
        "questions": final_qs,
    }


DEFAULT_STYLE_CURRICULUM = {
    "exam_toeic": (db_router.TOEIC_BOOK, 3, "TOEIC 450+ Unit 1: Photographs & Office Routines (Part 1 & 2)"),
    "exam_toefl": (db_router.TOEFL_BOOK, 1, "TOEFL Primary Step 1: School Life & Everyday Objects"),
    "exam_thpt": ("Global Success", 12, "Đề Thi Tốt Nghiệp THPT 2026 — Chuẩn Bộ GD&ĐT (40 Câu / 50 Phút)"),
    "exam_lop10": ("Global Success", 9, "Đề Tuyển Sinh Vào Lớp 10 THPT (Chuẩn Sở GD&ĐT — 40 Câu)"),
    "exam_trangnguyen": ("Tiếng Việt Tiểu Học (Kết Nối Tri Thức)", 3, "Tuần 22: Biện Pháp So Sánh, Nhân Hóa & Luyện Thi Trạng Nguyên"),
    "exam_hsk12": ("Tiếng Trung HSK & Hán Ngữ", 1, "Bài 1: Xin chào (你好 - Nǐ hǎo)"),
    "exam_hsk34": ("Tiếng Trung HSK & Hán Ngữ", 1, "Bài 15: Tôi đi máy bay đến đây (我是坐飞机来的)"),
    "exam_jlpt": ("Tiếng Nhật Minna no Nihongo", 5, "Bài 1: Giới thiệu bản thân (はじめまして)"),
    "exam_jft": ("Tiếng Nhật Minna no Nihongo", 5, "Bài 5: Tôi đi Nhật Bản (にほんへ いきます)"),
    "exam_topik": ("Tiếng Hàn Tổng Hợp & TOPIK", 1, "Bài 1: Giới thiệu (소개 - Làm quen)"),
    "exam_epstopik": ("Tiếng Hàn Tổng Hợp & TOPIK", 1, "Bài 10: Giao thông và An toàn (교통과 안전 - EPS-TOPIK)"),
}


def count_active_questions(ws_obj, style: str, is_vi_book: bool = False) -> int:
    q_cfg = get_exam_style_quotas(style, ws_obj.grade, book=ws_obj.book_series, is_vi_book=is_vi_book)
    sec_counts = {
        "trace": len(ws_obj.tracing_section or []),
        "match": len(ws_obj.matching_section or []),
        "mcq": len(ws_obj.mcq_section or []),
        "fill": len(ws_obj.fill_blank_section.questions if ws_obj.fill_blank_section else []),
        "scram": len(ws_obj.scramble_section or []),
        "read": len(ws_obj.reading_section.questions if ws_obj.reading_section else []),
    }
    return sum(sec_counts[s] for s in q_cfg.get("active_secs", ()) if s in sec_counts)

