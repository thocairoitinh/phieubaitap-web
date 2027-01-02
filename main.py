import json
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from ai_engine.exam_pool import DEFAULT_STYLE_CURRICULUM, count_active_questions, get_exam_style_quotas
from ai_engine.generator import (
    detect_language_label,
    get_available_units_tree,
    get_language_curriculum_tree,
    is_vietnamese_subject,
    mix_worksheet_from_library,
)
from ai_engine.router import router as ai_router
from ai_engine.tts_router import router as tts_router
from ai_engine.service import (
    detect_speech_lang,
    get_worksheet_by_id,
    load_mock_worksheet,
    load_worksheet_for_qr,
)
from analytics.ads import ads_context
from analytics.router import router as ads_router
from auth.watermark import resolve_effective_watermark, router as watermark_router
from core import db_router, perf_cache
from core.config import BASE_DIR, settings
from core.database import init_db
from monitor import SecurityShieldMiddleware, build_security_context, router as monitor_router
from seo import build_worksheet_seo_context, router as seo_router
from seo.grade_hubs import router as grade_hubs_router
from seo.markdown_mirror import render_worksheet_markdown

init_db()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if not db_router.shards_ready():
        logging.getLogger("startup").critical(
            "KHÔNG TÌM THẤY KHO ĐỀ trong %s. Khôi phục từ databases/backups/ hoặc chạy "
            "python scripts/shard_databases.py --force-rebuild-from-json",
            db_router.DATABASES_DIR,
        )
    else:
        _get_curriculum_json_cached()
    yield


def _get_curriculum_json_cached():
    return perf_cache.get_cached_curriculum_payload(
        db_router._shards_signature(),
        lambda: (
            json.dumps(get_language_curriculum_tree(), ensure_ascii=False),
            json.dumps(get_available_units_tree(), ensure_ascii=False),
            json.dumps(db_router.list_pool_keys(), ensure_ascii=False),
        ),
    )


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=6)
app.add_middleware(SecurityShieldMiddleware)
_static_dir = BASE_DIR / "static"
if not _static_dir.exists():
    try:
        _static_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")
app.mount("/print_engine", StaticFiles(directory=str(BASE_DIR / "print_engine")), name="print_engine")
templates = Jinja2Templates(directory=[str(BASE_DIR / "print_engine"), str(BASE_DIR / "templates")])
templates.env.globals["asset_v"] = perf_cache.get_asset_version()

app.include_router(watermark_router)
app.include_router(ads_router)
app.include_router(ai_router)
app.include_router(tts_router)
app.include_router(monitor_router)
app.include_router(seo_router)
app.include_router(grade_hubs_router)


@app.get("/api/app-version", include_in_schema=False)
def app_version():
    return {
        "ok": True,
        "version": settings.APP_VERSION,
        "download_url": "https://phieubaitap.net/tai-phan-mem",
        "channel": "official",
    }


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/", response_class=HTMLResponse)
def preview_a4_worksheet(
    request: Request,
    wid: str = None,
    format: str = None,
):
    eff_style = request.query_params.get("style", "standard")
    short_id, worksheet_data = get_worksheet_by_id(wid) if (wid and wid != "8f2a9") else ("8f2a9", None)
    if not worksheet_data:
        if eff_style.startswith("exam_"):
            b_def, g_def, u_def = DEFAULT_STYLE_CURRICULUM.get(
                eff_style, ("Global Success", 6 if eff_style == "exam_term" else 3, "Unit 1: My New School" if eff_style == "exam_term" else "Unit 4: Our Bodies")
            )
            worksheet_data = mix_worksheet_from_library(b_def, g_def, u_def, style=eff_style)["worksheet"]
        else:
            worksheet_data = load_mock_worksheet()
    elif eff_style.startswith("exam_") and not (wid or "").startswith("cab_"):
        is_vi = is_vietnamese_subject(worksheet_data.book_series)
        q_cfg = get_exam_style_quotas(eff_style, worksheet_data.grade, book=worksheet_data.book_series, is_vi_book=is_vi)
        if q_cfg.get("target", 0) > 0 and count_active_questions(worksheet_data, eff_style, is_vi_book=is_vi) < q_cfg["target"]:
            worksheet_data = mix_worksheet_from_library(
                worksheet_data.book_series, worksheet_data.grade, worksheet_data.unit_topic, style=eff_style
            )["worksheet"]
    wm_ctx = resolve_effective_watermark(request, None)
    sec_ctx = build_security_context(request, None, short_id=short_id, wm_ctx=wm_ctx)
    seo_ctx = build_worksheet_seo_context(
        request, worksheet_data, short_id=short_id, style=eff_style,
        student_mode=bool(sec_ctx.get("student_mode")),
    )
    if (format or "").strip().lower() == "md":
        md = render_worksheet_markdown(
            worksheet_data,
            seo_ctx["seo_info"],
            canonical_url=seo_ctx["seo_info"]["canonical_url"],
            md_url=seo_ctx["seo_info"]["md_url"],
            qr_url=settings.get_short_qr_url(short_id),
        )
        return PlainTextResponse(content=md, media_type="text/markdown; charset=utf-8")

    custom_header = None
    custom_footer = None

    lang_tree_json, units_tree_json, pool_keys_json = _get_curriculum_json_cached()
    return templates.TemplateResponse(
        request=request,
        name="base_a4.html",
        context={
            "user": None,
            "current_user": None,
            "worksheet": worksheet_data,
            "brand_display": settings.BRAND_DISPLAY,
            "short_id": short_id,
            "qr_url": settings.get_short_qr_url(short_id),
            "custom_header": custom_header,
            "custom_footer": custom_footer,
            "lang_tree_json": lang_tree_json,
            "current_lang": detect_language_label(worksheet_data.book_series),
            "speech_lang": detect_speech_lang(worksheet_data.book_series),
            "qr_text": settings.get_short_qr_url(short_id),
            "style": eff_style,
            "units_tree_json": units_tree_json,
            "pool_keys_json": pool_keys_json,
            **wm_ctx,
            **sec_ctx,
            **seo_ctx,
            **ads_context(
                None,
                worksheet_data.book_series,
                worksheet_data.grade,
                force_vip=wm_ctx["effective_is_vip"],
                student_mode=bool(sec_ctx.get("student_mode")),
            ),
        },
    )


@app.get("/q/{short_id}", response_class=HTMLResponse)
def qr_audio_landing_page(
    request: Request,
    short_id: str,
    format: str = None,
):
    """Trang phụ huynh/học sinh quét QR: nghe phát âm + tự làm bài kiểm tra (Zero Answer Leakage)."""
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(short_id or ""))[:32] or "8f2a9"
    ws = load_worksheet_for_qr(safe_id)
    seo_ctx = build_worksheet_seo_context(request, ws, short_id=safe_id, style="standard", student_mode=True)
    if (format or "").strip().lower() == "md":
        md = render_worksheet_markdown(
            ws,
            seo_ctx["seo_info"],
            canonical_url=f"{seo_ctx['seo_info']['canonical_url']}",
            md_url=seo_ctx["seo_info"]["md_url"],
            qr_url=settings.get_short_qr_url(safe_id),
        )
        return PlainTextResponse(content=md, media_type="text/markdown; charset=utf-8")
    wm_ctx = resolve_effective_watermark(request, None)
    sec_ctx = build_security_context(request, None, short_id=safe_id, wm_ctx=wm_ctx)
    right = {
        r.right_column_match.split(".", 1)[0].strip(): r.right_column_match.split(".", 1)[-1].strip()
        for r in ws.matching_section
    }
    dialogues = [(p.left_column_word, right.get(p.correct_match_letter, "")) for p in ws.matching_section]
    return templates.TemplateResponse(
        request=request,
        name="qr_landing.html",
        context={
            "ws": ws,
            "short_id": safe_id,
            "user": None,
            "current_user": None,
            "dialogues": [d for d in dialogues if d[1]],
            "speech_lang": detect_speech_lang(ws.book_series),
            "brand_display": settings.BRAND_DISPLAY,
            **wm_ctx,
            **sec_ctx,
            **seo_ctx,
            **ads_context(None, ws.book_series, ws.grade, student_mode=True),
        },
    )


@app.get("/my-worksheets", response_class=HTMLResponse)
def my_local_worksheets(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="auth/my_cabinet.html",
        context={
            "brand_display": settings.BRAND_DISPLAY,
            "current_user": None,
        },
    )


if __name__ == "__main__":
    import os
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8068"))
    reload_flag = os.getenv("RELOAD", "true").lower() == "true"
    uvicorn.run("main:app", host=host, port=port, reload=reload_flag)
