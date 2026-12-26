"""
SEO & GEO ROUTER — ENDPOINTS CHO GOOGLEBOT & AI SEARCH ENGINES
==============================================================
Bao gồm:
  - `GET /robots.txt`, `GET /sitemap.xml`
  - `GET /llms.txt`, `GET /llms-full.txt`
  - `GET /seo/og-image.svg`
  - `GET /danh-muc`, `GET /danh-muc/{shard_slug}`
  - `GET /worksheet/{identifier}.md`, `GET /worksheet/{identifier}`
"""
import json
import random
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.templating import Jinja2Templates

from ai_engine.generator import detect_language_label, get_available_units_tree, get_language_curriculum_tree, mix_worksheet_from_library
from ai_engine.schemas import WorksheetSchema
from ai_engine.service import detect_speech_lang, get_worksheet_by_id, load_mock_worksheet
from analytics.ads import ads_context
from auth.dependencies import get_current_user_optional
from auth.watermark import resolve_effective_watermark
from core import db_router, perf_cache
from core.config import BASE_DIR, settings
from monitor import build_security_context
from seo.catalog import (
    expand_search_query, get_entry_by_slug, get_entry_for_unit, get_related_worksheets,
    list_catalog_entries, list_shard_summaries, query_exam_repository, summarize_worksheet_metrics,
)
from seo.catalog_ux import build_catalog_ux_context, infer_curriculum_basis
from seo.markdown_mirror import render_llms_full_txt, render_llms_txt, render_worksheet_markdown
from seo.og_image import render_og_svg, render_robots_txt, render_sitemap_xml
from seo.structured_data import build_collection_schema, build_og_image_url, build_seo_meta_tags, build_worksheet_schemas, resolve_base_url

router = APIRouter(tags=["SEO & GEO"])
seo_templates = Jinja2Templates(directory=[str(BASE_DIR / "print_engine"), str(BASE_DIR / "templates")])
seo_templates.env.globals["asset_v"] = perf_cache.get_asset_version()


def _load_deterministic_unit_ws(entry: dict, style_override: Optional[str] = None) -> Tuple[str, WorksheetSchema, str]:
    style = (style_override or entry["default_style"] or "standard").strip()
    rng_state = random.getstate()
    try:
        random.seed(f"pbt-seo-v1|{entry['slug']}|{style}")
        res = mix_worksheet_from_library(entry["book_series"], int(entry["grade"]), entry["unit_name"], style=style)
        return entry["slug"], res["worksheet"], style
    finally:
        random.setstate(rng_state)


def resolve_worksheet_by_identifier(identifier: str, style_override: Optional[str] = None) -> Optional[Tuple[str, WorksheetSchema, str, bool]]:
    """Trả về (canonical_id, worksheet, style, is_catalog_slug)."""
    ident = (identifier or "").strip()
    if ident.endswith(".md"):
        ident = ident[:-3]
    if not ident:
        return None

    entry = get_entry_by_slug(ident)
    if entry is not None:
        slug, ws, st = _load_deterministic_unit_ws(entry, style_override)
        return slug, ws, st, True

    if ident in ("mock", "8f2a9"):
        return "8f2a9", load_mock_worksheet(), (style_override or "standard"), False

    short_id, ws = get_worksheet_by_id(ident)
    if ws is not None:
        return short_id, ws, (style_override or "standard"), False
    return None


def build_worksheet_seo_context(
    request: Request,
    ws: WorksheetSchema,
    short_id: str,
    style: str = "standard",
    canonical_slug: Optional[str] = None,
) -> dict:
    base_url = resolve_base_url(request)
    metrics = summarize_worksheet_metrics(ws, style=style)
    cat_entry = get_entry_by_slug(canonical_slug) if canonical_slug else get_entry_for_unit(ws.book_series, ws.grade, ws.unit_topic)
    shard_slug = cat_entry["shard_slug"] if cat_entry else db_router.resolve_shard(ws.book_series, ws.unit_topic).slug

    if canonical_slug:
        canonical_path = f"/worksheet/{canonical_slug}"
        md_path = f"/worksheet/{canonical_slug}.md"
    elif request.query_params.get("wid"):
        canonical_path = f"/?wid={short_id}" + (f"&style={style}" if style and style != "standard" else "")
        md_path = f"/worksheet/{short_id}.md"
    elif cat_entry:
        canonical_path = cat_entry["url"]
        md_path = cat_entry["md_url"]
    else:
        canonical_path = "/"
        md_path = f"/worksheet/{short_id}.md"

    canonical_url = f"{base_url}{canonical_path}"
    md_url = f"{base_url}{md_path}"
    og_image_url = build_og_image_url(
        base_url=base_url,
        title=ws.worksheet_title,
        book=f"{ws.book_series} - Lớp {ws.grade}",
        level=metrics["educational_level"],
        q_count=metrics["question_count"],
        lang=metrics["lang_name"],
    )
    page_title = f"{ws.worksheet_title} | {ws.book_series} Lớp {ws.grade} (Chuẩn In A4 + Đáp Án)"
    description = (
        f"Tải & in miễn phí {metrics['resource_type_vi']} {ws.book_series} Lớp {ws.grade} - {ws.unit_topic} "
        f"({metrics['educational_level']}): {metrics['question_count']} câu hỏi chọn lọc kèm đáp án giải thích chi tiết và mã QR nghe phát âm."
    )
    seo_info = {
        **metrics,
        "page_title": page_title,
        "description": description,
        "canonical_url": canonical_url,
        "md_url": md_url,
        "md_path": md_path,
        "shard_slug": shard_slug,
        "og_image_url": og_image_url,
        "curriculum_basis": infer_curriculum_basis(ws.book_series, ws.grade, ws.unit_topic),
    }
    return {
        "seo_title": page_title,
        "seo_meta": build_seo_meta_tags(page_title, description, canonical_url, og_image_url, og_type="article", md_url=md_url),
        "schema_json": build_worksheet_schemas(ws, metrics, base_url, canonical_url, md_url, og_image_url, shard_slug=shard_slug),
        "seo_info": seo_info,
        "related_worksheets": get_related_worksheets(ws.book_series, ws.grade, ws.unit_topic, limit=6),
    }


@router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
def robots_txt_endpoint(request: Request):
    b = resolve_base_url(request)
    txt = perf_cache.get_cached_ttl("seo", f"robots:{b}", 300.0, lambda: render_robots_txt(b))
    return PlainTextResponse(txt, media_type="text/plain; charset=utf-8")


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml_endpoint(request: Request):
    b = resolve_base_url(request)
    xml = perf_cache.get_cached_ttl("seo", f"sitemap:{b}", 300.0, lambda: render_sitemap_xml(b))
    return Response(content=xml, media_type="application/xml; charset=utf-8")


@router.get("/llms.txt", response_class=PlainTextResponse)
def llms_txt_endpoint(request: Request):
    b = resolve_base_url(request)
    txt = perf_cache.get_cached_ttl("seo", f"llms:{b}", 300.0, lambda: render_llms_txt(b))
    return PlainTextResponse(txt, media_type="text/markdown; charset=utf-8")


@router.get("/llms-full.txt", response_class=PlainTextResponse)
def llms_full_txt_endpoint(request: Request):
    b = resolve_base_url(request)
    txt = perf_cache.get_cached_ttl("seo", f"llms_full:{b}", 300.0, lambda: render_llms_full_txt(b))
    return PlainTextResponse(txt, media_type="text/markdown; charset=utf-8")


@router.get("/seo/og-image.svg", include_in_schema=False)
def og_image_svg_endpoint(
    title: str = "Phiếu Bài Tập & Đề Thi Chuẩn Khổ Giấy A4",
    book: str = "Global Success",
    level: str = "GDPT 2018 & CEFR",
    q: int = 20,
    lang: str = "Tiếng Anh",
):
    svg = render_og_svg(title=title, book=book, level=level, q_count=q, lang=lang)
    return Response(content=svg, media_type="image/svg+xml; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/worksheet/{identifier}.md", response_class=PlainTextResponse)
def worksheet_markdown_endpoint(identifier: str, request: Request, style: Optional[str] = None):
    resolved = resolve_worksheet_by_identifier(identifier, style_override=style)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiếu bài tập yêu cầu.")
    cid, ws, eff_style, is_slug = resolved
    base_url = resolve_base_url(request)
    metrics = summarize_worksheet_metrics(ws, style=eff_style)
    canon_url = f"{base_url}/worksheet/{cid}" if is_slug else f"{base_url}/?wid={cid}"
    md_url = f"{base_url}/worksheet/{cid}.md"
    qr_id = "8f2a9" if is_slug else cid
    md_body = render_worksheet_markdown(ws, metrics, canonical_url=canon_url, md_url=md_url, qr_url=f"{base_url}/q/{qr_id}")
    return PlainTextResponse(content=md_body, media_type="text/markdown; charset=utf-8")


@router.get("/worksheet/{identifier}", response_class=HTMLResponse)
def worksheet_canonical_page(
    identifier: str,
    request: Request,
    style: Optional[str] = None,
    format: Optional[str] = None,
    current_user=Depends(get_current_user_optional),
):
    if (format or "").strip().lower() == "md" or identifier.endswith(".md"):
        return worksheet_markdown_endpoint(identifier.removesuffix(".md"), request, style=style)

    resolved = resolve_worksheet_by_identifier(identifier, style_override=style)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiếu bài tập yêu cầu.")
    cid, ws, eff_style, is_slug = resolved
    qr_short_id = "8f2a9" if is_slug else cid

    custom_header = current_user.build_a4_header_line() if current_user else None
    custom_footer = (
        current_user.custom_footer_contact.strip()
        if (current_user and current_user.custom_footer_contact and current_user.custom_footer_contact.strip())
        else None
    )
    wm_ctx = resolve_effective_watermark(request, current_user)
    sec_ctx = build_security_context(request, current_user, short_id=qr_short_id, wm_ctx=wm_ctx)
    seo_ctx = build_worksheet_seo_context(request, ws, short_id=qr_short_id, style=eff_style, canonical_slug=(cid if is_slug else None))

    lang_tree_json, units_tree_json, pool_keys_json = perf_cache.get_cached_curriculum_payload(
        db_router._shards_signature(),
        lambda: (
            json.dumps(get_language_curriculum_tree(), ensure_ascii=False),
            json.dumps(get_available_units_tree(), ensure_ascii=False),
            json.dumps(db_router.list_pool_keys(), ensure_ascii=False),
        ),
    )
    return seo_templates.TemplateResponse(
        request=request,
        name="base_a4.html",
        context={
            "user": current_user,
            "current_user": current_user,
            "worksheet": ws,
            "brand_display": settings.BRAND_DISPLAY,
            "short_id": qr_short_id,
            "qr_url": settings.get_short_qr_url(qr_short_id),
            "custom_header": custom_header,
            "custom_footer": custom_footer,
            "lang_tree_json": lang_tree_json,
            "current_lang": detect_language_label(ws.book_series),
            "speech_lang": detect_speech_lang(ws.book_series),
            "qr_text": settings.get_short_qr_url(qr_short_id),
            "style": eff_style,
            "units_tree_json": units_tree_json,
            "pool_keys_json": pool_keys_json,
            **wm_ctx,
            **sec_ctx,
            **seo_ctx,
            **ads_context(current_user, ws.book_series, ws.grade, force_vip=wm_ctx["effective_is_vip"], student_mode=bool(sec_ctx.get("student_mode"))),
        },
    )


@router.get("/danh-muc", response_class=HTMLResponse)
@router.get("/danh-muc/{shard_slug}", response_class=HTMLResponse)
def catalog_hub_page(
    request: Request,
    shard_slug: Optional[str] = None,
    q: str = "",
    level: str = "",
    page: int = 1,
    current_user=Depends(get_current_user_optional),
):
    base_url = resolve_base_url(request)
    shards = list_shard_summaries()
    active_shard = next((s for s in shards if s["slug"] == shard_slug), None) if shard_slug else None
    if shard_slug and active_shard is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy danh mục chương trình học.")

    items = list_catalog_entries(shard_slug=shard_slug)
    kw = expand_search_query(q)
    if kw:
        items = [it for it in items if kw in f"{it['book_series']} {it['unit_name']} {it['educational_level']}".lower()]
    exam_repo = query_exam_repository(q=(active_shard["display_name"] if active_shard and not q else q), page=page, per_page=36, level=level)
    ux_ctx = build_catalog_ux_context(items, exam_repo, active_level=level)

    cnt_label = f"{exam_repo['total_all']:,} Đề Thi &" if exam_repo["total_all"] else f"{len(ux_ctx['items']):,}+ Chuyên Đề &"
    title = (
        f"Kho Phiếu Bài Tập & Đề Thi {active_shard['display_name']} ({active_shard['lang_name']}) Chuẩn A4"
        if active_shard else f"Kho {cnt_label} Phiếu Bài Tập Chuẩn In A4 Miễn Phí | {settings.BRAND_DISPLAY}"
    )
    desc = (
        f"Hệ thống {cnt_label} phiếu bài tập {active_shard['display_name'] if active_shard else 'Tiếng Anh, Toán, Tiếng Việt, KHTN & Tiền Tiểu Học'} "
        "chuẩn khổ giấy A4 kèm đáp án giải thích và làm bài có chấm điểm miễn phí."
    )
    canon_url = f"{base_url}/danh-muc/{shard_slug}" if shard_slug else f"{base_url}/danh-muc"
    og_img = build_og_image_url(base_url, title, active_shard["display_name"] if active_shard else "Tất cả Bộ sách", "GDPT 2018 & Quốc tế", exam_repo["total_all"], active_shard["lang_name"] if active_shard else "5 Ngôn ngữ")

    return seo_templates.TemplateResponse(
        request=request,
        name="seo/catalog_hub.html",
        context={
            "brand_display": settings.BRAND_DISPLAY, "current_user": current_user,
            "shards": shards, "active_shard": active_shard, "query": q, "seo_title": title,
            "seo_meta": build_seo_meta_tags(title, desc, canon_url, og_img, og_type="website", md_url=f"{base_url}/llms-full.txt"),
            "schema_json": build_collection_schema(base_url, canon_url, title, desc, ux_ctx["items"]),
            **ux_ctx,
        },
    )
