import re
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Form
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ai_engine.generator import mix_worksheet_from_library
from ai_engine.service import save_library_worksheet

router = APIRouter()
_SAFE_STYLE_RE = re.compile(r"[^a-zA-Z0-9_-]")


def _clean_style(style: str) -> str:
    return _SAFE_STYLE_RE.sub("", str(style or ""))[:32] or "standard"


class BatchGenerateRequest(BaseModel):
    book: str = Field(..., min_length=1, max_length=160)
    grade: int = Field(..., ge=0, le=12)
    unit_name: str = Field(..., min_length=1, max_length=240)
    style: str = Field(default="standard", max_length=32)
    count: int = Field(default=5, ge=1, le=20)


def _mix_non_repeating_worksheet(request: Request, book: str, grade: int, unit_name: str, style: str) -> dict:
    """Tạo đề từ kho dữ liệu nội bộ, không lưu trạng thái cá nhân trên server."""
    return mix_worksheet_from_library(book, grade, unit_name, style=style)


@router.post("/generate")
def generate_new_worksheet(
    request: Request,
    book: str = Form(...),
    grade: int = Form(...),
    unit_name: str = Form(...),
    style: str = Form("standard"),
):
    safe_style = _clean_style(style)
    res = _mix_non_repeating_worksheet(request, book, grade, unit_name, style=safe_style)
    short_id = save_library_worksheet("", book, grade, unit_name, res["worksheet"])
    qs = urlencode({"wid": short_id, "style": safe_style})
    return RedirectResponse(url=f"/?{qs}", status_code=303)


@router.post("/api/generate-batch")
def generate_batch_worksheets(payload: BatchGenerateRequest):
    """Sinh N đề khác nhau (tránh lặp câu hỏi) từ kho đề chuẩn."""
    safe_style = _clean_style(payload.style)
    n = int(payload.count)
    used_keys: set = set()
    wids = []
    for _ in range(n):
        res = mix_worksheet_from_library(
            payload.book, payload.grade, payload.unit_name, style=safe_style, exclude_keys=used_keys
        )
        wids.append(save_library_worksheet("", payload.book, payload.grade, payload.unit_name, res["worksheet"]))
    return {"wids": wids, "count": len(wids), "style": safe_style}

