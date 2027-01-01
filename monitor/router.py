import re
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from ai_engine.service import get_worksheet_by_id, load_mock_worksheet, load_worksheet_for_qr
from auth.dependencies import get_current_user_optional, is_local_dev_request
from monitor.disaster_recovery import create_verified_snapshot, get_disaster_recovery_status
from monitor.schemas import AnswerSubmissionPayload, SnapshotTriggerPayload

router = APIRouter(tags=["Security, DR & Student Answer Verification"])

_LETTERS = ["A", "B", "C", "D"]


def _norm_text(val: str) -> str:
    clean = re.sub(r"[.!?,;:]+$", "", (val or "").strip().lower())
    return re.sub(r"\s+", " ", clean)


_OPEN_STOP_WORDS = {
    "là", "của", "và", "các", "có", "được", "một", "những", "trong", "cho", "với",
    "vậy", "vì", "nên", "do", "khi", "thì", "từ", "tại", "bằng", "theo", "sau", "lớp",
    "trồng", "làm", "tính", "đáp", "số", "kết", "luận", "the", "is", "are", "a", "an",
    "to", "of", "in", "and", "for", "with", "that", "this", "it", "they", "we",
}


def _extract_concluding_part(expected: str) -> str:
    parts = re.split(r"(?:^|[.;\n])\s*(?:vậy|đáp\s*số|kết\s*luận|suy\s*ra|do\s*đó|therefore|=>|→)\s*[:,]?\s*", expected, flags=re.IGNORECASE)
    return parts[-1].strip() if len(parts) > 1 and parts[-1].strip() else expected


def _is_open_answer_match(given: str, expected: str) -> bool:
    g_norm, e_norm = _norm_text(given), _norm_text(expected)
    if not g_norm or not e_norm:
        return False
    if g_norm == e_norm or (len(g_norm) >= 4 and g_norm in e_norm) or (len(e_norm) >= 4 and e_norm in g_norm):
        return True
    concl = _extract_concluding_part(expected)
    c_norm = _norm_text(concl)
    if c_norm and (g_norm == c_norm or (len(c_norm) >= 2 and c_norm in g_norm) or (len(g_norm) >= 4 and g_norm in c_norm)):
        return True
    num_re = r"(?<![a-zA-Z])\d+(?:[.,]\d+)?(?![a-zA-Z])"
    c_nums = re.findall(num_re, concl)
    g_nums = re.findall(num_re, given)
    if c_nums and g_nums:
        norm_num = lambda n: n.replace(",", ".")
        if set(map(norm_num, c_nums)) == set(map(norm_num, g_nums)):
            return True
    c_tokens = {w for w in re.findall(r"[^\W_]{2,}", c_norm) if w not in _OPEN_STOP_WORDS}
    g_tokens = {w for w in re.findall(r"[^\W_]{2,}", g_norm) if w not in _OPEN_STOP_WORDS}
    if c_tokens and g_tokens:
        overlap = len(c_tokens & g_tokens)
        if overlap >= 2 and overlap / len(c_tokens) >= 0.7:
            return True
    return False


def _resolve_worksheet_for_grading(wid: str):
    clean_id = (wid or "8f2a9").strip()
    if clean_id and clean_id != "8f2a9":
        _, ws = get_worksheet_by_id(clean_id)
        if ws:
            return clean_id, ws
    ws_qr = load_worksheet_for_qr(clean_id)
    if ws_qr:
        return clean_id, ws_qr
    return "8f2a9", load_mock_worksheet()


def _require_admin_or_local(request: Request) -> None:
    user = get_current_user_optional(request)
    if user and (getattr(user, "is_admin", False) or getattr(user, "role", "") == "admin"):
        return
    if is_local_dev_request(request):
        return
    raise HTTPException(status_code=403, detail="Chỉ Quản trị viên mới được phép truy cập công cụ Khôi phục Thảm họa.")


@router.get("/health")
@router.get("/api/v1/monitor/health")
def system_deep_health_check():
    """Endpoint cho Uptime Kuma / Cloudflare Load Balancer kiểm tra toàn vẹn SQLite (cache 60s)."""
    from core.perf_cache import get_cached_ttl

    def _build():
        status = get_disaster_recovery_status()
        return {
            "ok": status["ok"],
            "databases_healthy": status["databases_healthy"],
            "snapshots_count": status["snapshots_count"],
            "latest_snapshot": status["latest_snapshot"],
        }

    return get_cached_ttl("health", "deep", 60.0, _build)


@router.get("/api/v1/monitor/dr/status")
def admin_disaster_recovery_status(request: Request):
    """Báo cáo chi tiết toàn vẹn các phân mảnh DB, danh sách Snapshot WORM và trạng thái Litestream/Restic."""
    _require_admin_or_local(request)
    return get_disaster_recovery_status()


@router.post("/api/v1/monitor/dr/snapshot")
def admin_trigger_verified_snapshot(request: Request, payload: SnapshotTriggerPayload = SnapshotTriggerPayload()):
    """Tạo ngay bản sao lưu nóng (SQLite Online Backup API + PRAGMA integrity_check + SHA-256)."""
    _require_admin_or_local(request)
    try:
        return create_verified_snapshot(tag=payload.tag, keep_last=payload.keep_last)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/kho-de")
def redirect_kho_de_to_danh_muc():
    """Alias thân thiện cho Kho đề thi / Học liệu chuẩn A4."""
    return RedirectResponse(url="/danh-muc", status_code=302)


@router.get("/s/{wid}")
@router.get("/practice/{wid}")
def open_student_practice_mode(wid: str, style: str = "standard"):
    """Đường dẫn gọn cho Giáo viên gửi Học sinh làm bài trực tuyến (không lộ đáp án trong DOM)."""
    safe_wid = re.sub(r"[^a-zA-Z0-9_-]", "", str(wid or ""))[:32] or "8f2a9"
    safe_style = re.sub(r"[^a-zA-Z0-9_-]", "", str(style or ""))[:32] or "standard"
    qs = urlencode({"wid": safe_wid, "style": safe_style, "mode": "student"})
    return RedirectResponse(url=f"/?{qs}", status_code=302)


@router.post("/api/v1/worksheets/check-answers")
def check_student_worksheet_answers(payload: AnswerSubmissionPayload):
    """Chấm bài Học sinh 100% phía Backend — tuyệt đối không nhúng sẵn đáp án vào HTML DOM."""
    wid, ws = _resolve_worksheet_for_grading(payload.worksheet_id)
    sub = payload.answers or {}

    details = {"matching": {}, "mcq": {}, "fill": {}, "scramble": {}, "reading": {}}
    total = 0
    correct = 0

    sub_match = sub.get("matching") or {}
    for pair in ws.matching_section:
        qid = str(pair.id)
        expected = (pair.correct_match_letter or "").strip().upper()
        given = (sub_match.get(qid) or "").strip().upper()
        ok = bool(given and given == expected)
        total += 1
        correct += int(ok)
        details["matching"][qid] = {"is_correct": ok, "expected": expected, "given": given}

    sub_mcq = sub.get("mcq") or {}
    for q in ws.mcq_section:
        qid = str(q.id)
        idx = max(0, min(len(_LETTERS) - 1, int(q.correct_option_index)))
        expected = _LETTERS[idx]
        given = (sub_mcq.get(qid) or "").strip().upper()
        ok = bool(given and given == expected)
        total += 1
        correct += int(ok)
        details["mcq"][qid] = {
            "is_correct": ok,
            "expected": expected,
            "given": given,
            "explanation_vi": q.explanation_vi,
        }

    sub_fill = sub.get("fill") or {}
    for item in ws.fill_blank_section.questions:
        qid = str(item.id)
        expected = item.correct_word.strip()
        given = (sub_fill.get(qid) or "").strip()
        ok = bool(given and _norm_text(given) == _norm_text(expected))
        total += 1
        correct += int(ok)
        details["fill"][qid] = {"is_correct": ok, "expected": expected, "given": given}

    sub_scram = sub.get("scramble") or {}
    for item in ws.scramble_section:
        qid = str(item.id)
        expected = item.correct_sentence.strip()
        given = (sub_scram.get(qid) or "").strip()
        ok = bool(given and _norm_text(given) == _norm_text(expected))
        total += 1
        correct += int(ok)
        details["scramble"][qid] = {"is_correct": ok, "expected": expected, "given": given}

    if ws.reading_section:
        sub_read = sub.get("reading") or {}
        for rq in ws.reading_section.questions:
            qid = str(rq.id)
            expected = rq.answer.strip()
            given = (sub_read.get(qid) or "").strip()
            ok = _is_open_answer_match(given, expected)
            total += 1
            correct += int(ok)
            details["reading"][qid] = {"is_correct": ok, "expected": expected, "given": given}

    score_10 = round((correct / total) * 10.0, 2) if total > 0 else 0.0
    result = {
        "ok": True,
        "worksheet_id": wid,
        "total": total,
        "correct": correct,
        "score_10": score_10,
        "details": details,
    }
    if payload.include_key:
        result["summary"] = {
            "match_ans": " | ".join(f"{p.id}-{p.correct_match_letter}" for p in ws.matching_section),
            "mcq_ans": " | ".join(
                f"{q.id}:{_LETTERS[max(0, min(3, q.correct_option_index))]}" for q in ws.mcq_section
            ),
            "fill_ans": " | ".join(f"{f.id}: {f.correct_word}" for f in ws.fill_blank_section.questions),
            "scramble_ans": [{"id": s.id, "text": s.correct_sentence} for s in ws.scramble_section],
            "reading_ans": (
                [{"id": rq.id, "text": rq.answer} for rq in ws.reading_section.questions]
                if ws.reading_section
                else []
            ),
        }
    return result
