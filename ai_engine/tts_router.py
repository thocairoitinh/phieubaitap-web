"""
NGĂN 2 — ROUTER API HYBRID TTS (KOKORO v1.0 + VIENEU-TTS)
=========================================================
Endpoints:
  - POST /api/tts/generate : Tổng hợp giọng đọc đa ngôn ngữ / song ngữ có bộ nhớ đệm SHA-256.
  - GET  /api/tts/voices   : Danh sách giọng đọc chuẩn theo 5 ngôn ngữ (en, ja, ko, vi, zh).
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ai_engine.tts_service import get_tts_service
from auth.dependencies import is_local_dev_request

router = APIRouter(prefix="/api/tts", tags=["Hybrid TTS Engine"])


class TTSGenerateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=3500, description="Văn bản hoặc đoạn hội thoại cần đọc")
    language: str = Field(default="en", description="Mã ngôn ngữ: en, ja, ko, vi, zh")
    voice_id: Optional[str] = Field(default=None, description="ID giọng đọc chuẩn (VD: en_female_warm, vi_female_north)")
    grade: Optional[int] = Field(default=3, ge=1, le=12, description="Khối lớp (1-5: 0.88x, 6-12: 0.96x)")
    speed: Optional[float] = Field(default=None, ge=0.5, le=1.6, description="Tốc độ đọc tùy chỉnh (tùy chọn)")


@router.get("/voices")
def list_tts_voices():
    """Trả về danh sách các giọng đọc chuẩn theo 5 ngôn ngữ được hỗ trợ."""
    svc = get_tts_service()
    return svc.list_voices()


@router.post("/generate")
def generate_tts_audio(payload: TTSGenerateRequest):
    """Tổng hợp file MP3 96kbps chuẩn hóa âm lượng (hoặc trả ngay từ bộ nhớ đệm SHA-256 <10ms)."""
    svc = get_tts_service()
    try:
        return svc.synthesize(
            text=payload.text,
            language=payload.language,
            voice_id=payload.voice_id,
            grade=payload.grade,
            speed=payload.speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tổng hợp giọng nói Hybrid TTS: {exc}") from exc


@router.post("/release")
def release_tts_models(request: Request):
    """Trả engine TTS về trạng thái nhàn rỗi (chỉ cho phép từ máy cục bộ)."""
    if not is_local_dev_request(request):
        raise HTTPException(status_code=403, detail="Thao tác này chỉ khả dụng trên ứng dụng cục bộ.")
    return get_tts_service().release_models()
