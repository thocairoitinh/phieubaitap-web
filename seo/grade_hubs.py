"""
PROGRAMMATIC SEO LANDING HUBS — LỚP 1–9, MÔN × LỚP & ĐỀ THI HỌC KỲ 2026–2027
==============================================================================
Học hỏi từ kiến trúc SEO dẫn đầu của VnDoc, VietJack, K5Learning & CommonCoreSheets:
  - GET /lop-{grade}                      (9 trang tổng hợp Lớp 1–9)
  - GET /de-thi-hoc-ky/lop-{grade}        (9 trang Đề thi Học kì I & II Lớp 1–9)
  - GET /phieu-bai-tap/{subj}-lop-{grade} (27 trang Môn × Lớp: Toán 1–9, Tiếng Anh 1–9, Tiếng Việt 1–5, KHTN 6–9)
Tất cả sinh 100% từ dữ liệu thật (223 chuyên đề, 6.518 câu hỏi) kèm BreadcrumbList + CollectionPage + FAQPage JSON-LD.
"""
import json
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from core import perf_cache
from core.config import BASE_DIR, settings
from seo.catalog import list_catalog_entries
from seo.catalog_ux import enrich_card, is_active_2026_book, matches_level
from seo.structured_data import (
    build_og_image_url,
    build_org_and_website_nodes,
    build_seo_meta_tags,
    resolve_base_url,
)

router = APIRouter(tags=["SEO Grade & Subject Hubs"])
_templates = Jinja2Templates(directory=[str(BASE_DIR / "print_engine"), str(BASE_DIR / "templates")])
_templates.env.globals["asset_v"] = perf_cache.get_asset_version()

SUBJECT_SPECS: Dict[str, Dict[str, object]] = {
    "toan": {
        "name": "Toán",
        "book_label": "Toán Kết nối tri thức (GDPT 2018)",
        "grades": list(range(1, 10)),
        "match": lambda b: "toán" in b.lower(),
        "pill_cls": "pill-blue",
    },
    "tieng-anh": {
        "name": "Tiếng Anh",
        "book_label": "Tiếng Anh Global Success (GDPT 2018)",
        "grades": list(range(1, 10)),
        "match": lambda b: "global success" in b.lower() or "tiếng anh" in b.lower(),
        "pill_cls": "pill-green",
    },
    "tieng-viet": {
        "name": "Tiếng Việt",
        "book_label": "Tiếng Việt Kết nối tri thức (GDPT 2018)",
        "grades": list(range(1, 6)),
        "match": lambda b: "tiếng việt" in b.lower(),
        "pill_cls": "pill-orange",
    },
    "khtn": {
        "name": "Khoa học Tự nhiên (KHTN)",
        "book_label": "KHTN Kết nối tri thức (GDPT 2018)",
        "grades": list(range(6, 10)),
        "match": lambda b: "khoa học tự nhiên" in b.lower() or "khtn" in b.lower(),
        "pill_cls": "pill-teal",
    },
}


def _active_entries_for_grade(grade: int) -> List[dict]:
    out = []
    for e in list_catalog_entries():
        if int(e.get("grade") or -1) == grade and is_active_2026_book(e.get("book_series", "")):
            out.append(enrich_card(e))
    return out


def _subjects_for_grade(grade: int) -> List[dict]:
    links = []
    for slug, spec in SUBJECT_SPECS.items():
        if grade in spec["grades"]:
            links.append({
                "slug": slug,
                "name": spec["name"],
                "url": f"/phieu-bai-tap/{slug}-lop-{grade}",
                "pill_cls": spec["pill_cls"],
            })
    return links


def _circular_basis(grade: int) -> str:
    return "Thông tư 27/2020/TT-BGDĐT (Tiểu học)" if grade <= 5 else "Công văn 7991/BGDĐT (THCS)"


def _build_hub_schema(
    base_url: str,
    canon_url: str,
    title: str,
    desc: str,
    items: List[dict],
    breadcrumbs: List[Tuple[str, str]],
    faqs: List[Tuple[str, str]],
) -> Markup:
    item_list = [
        {
            "@type": "ListItem",
            "position": i + 1,
            "name": f"{it['book_series']} Lớp {it['grade']} - {it['unit_name']}",
            "url": f"{base_url}{it['url']}",
        }
        for i, it in enumerate(items[:30])
    ]
    collection = {
        "@type": "CollectionPage",
        "@id": f"{canon_url}#collection",
        "name": title,
        "description": desc,
        "url": canon_url,
        "isAccessibleForFree": True,
        "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": item_list},
    }
    bc_node = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": idx + 1, "name": lbl, "item": f"{base_url}{path}"}
            for idx, (lbl, path) in enumerate(breadcrumbs)
        ],
    }
    faq_node = {
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faqs
        ],
    }
    payload = json.dumps(
        {"@context": "https://schema.org", "@graph": [*build_org_and_website_nodes(base_url), collection, bc_node, faq_node]},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return Markup(f'<script type="application/ld+json">{payload}</script>')


def list_grade_hub_sitemap_urls(base_url: str, today: str) -> List[Tuple[str, str, str, str]]:
    """Trả về toàn bộ 45 URL trang đích Lớp, Học kỳ & Môn × Lớp cho sitemap.xml."""
    urls: List[Tuple[str, str, str, str]] = []
    for g in range(1, 10):
        urls.append((f"{base_url}/lop-{g}", today, "weekly", "0.92"))
        urls.append((f"{base_url}/de-thi-hoc-ky/lop-{g}", today, "weekly", "0.92"))
    for slug, spec in SUBJECT_SPECS.items():
        for g in spec["grades"]:
            urls.append((f"{base_url}/phieu-bai-tap/{slug}-lop-{g}", today, "weekly", "0.90"))
    return urls


def _render_hub(
    request: Request,
    *,
    grade: int,
    hub_kind: str,
    title: str,
    h1: str,
    subtitle: str,
    desc: str,
    canon_path: str,
    items: List[dict],
    semester_items: List[dict],
    breadcrumbs: List[Tuple[str, str]],
    faqs: List[Tuple[str, str]],
    active_subject: Optional[str] = None,
):
    base_url = resolve_base_url(request)
    canon_url = f"{base_url}{canon_path}"
    total_q = sum(int(it.get("question_count") or 0) for it in items)
    og_img = build_og_image_url(
        base_url, h1, f"Lớp {grade} · GDPT 2018 (2026–2027)", _circular_basis(grade), max(20, total_q), f"Lớp {grade}",
    )
    return _templates.TemplateResponse(
        request=request,
        name="seo/grade_hub.html",
        context={
            "brand_display": settings.BRAND_DISPLAY,
            "grade": grade,
            "hub_kind": hub_kind,
            "active_subject": active_subject or "",
            "h1": h1,
            "subtitle": subtitle,
            "seo_title": title,
            "seo_meta": build_seo_meta_tags(title, desc, canon_url, og_img, og_type="website", md_url=f"{base_url}/llms-full.txt"),
            "schema_json": _build_hub_schema(base_url, canon_url, title, desc, items, breadcrumbs, faqs),
            "breadcrumbs": breadcrumbs,
            "subject_links": _subjects_for_grade(grade),
            "semester_items": semester_items,
            "items": items,
            "total_q": total_q,
            "faqs": faqs,
            "circular_basis": _circular_basis(grade),
        },
    )


@router.get("/lop-{grade}", response_class=HTMLResponse)
def grade_overview_hub(grade: int, request: Request):
    if not (1 <= grade <= 9):
        raise HTTPException(status_code=404, detail="Không tìm thấy khối lớp yêu cầu.")
    items = _active_entries_for_grade(grade)
    sem_items = [it for it in items if matches_level(grade, it["book_series"], "semester", it["unit_name"])]
    subjs = ", ".join(s["name"] for s in _subjects_for_grade(grade))
    title = f"Phiếu Bài Tập & Đề Thi Lớp {grade} Năm Học 2026–2027 ({subjs}) Chuẩn A4 | {settings.BRAND_DISPLAY}"
    h1 = f"Phiếu Bài Tập & Đề Thi Lớp {grade} — Năm Học 2026–2027"
    desc = (
        f"Tải & in miễn phí {len(items)} chuyên đề phiếu bài tập và đề thi Lớp {grade} các môn {subjs} "
        f"chuẩn khổ A4 kèm đáp án chi tiết theo {_circular_basis(grade)}, làm bài online chấm điểm không cần đăng nhập."
    )
    faqs = [
        (f"Kho phiếu bài tập Lớp {grade} gồm những môn học nào?",
         f"Bao gồm đầy đủ {len(items)} chuyên đề và đề thi học kỳ các môn {subjs}, biên soạn bám sát chương trình GDPT 2018 (Kết nối tri thức & Global Success) năm học 2026–2027."),
        (f"Làm sao để in nhiều mã đề Lớp {grade} khác nhau cho cả lớp?",
         "Thầy cô bấm 'Mở & In A4' vào bất kỳ phiếu nào, sau đó chọn 'Tải 5 đề PDF' hoặc 'In 5 đề A4' (tối đa 20 đề khác nhau) kèm bảng đáp án tổng hợp miễn phí 100%."),
    ]
    return _render_hub(
        request, grade=grade, hub_kind="grade", title=title, h1=h1,
        subtitle=f"Bám sát GDPT 2018 & {_circular_basis(grade)} · Miễn phí 100% · Không cần đăng nhập",
        desc=desc, canon_path=f"/lop-{grade}", items=items, semester_items=sem_items,
        breadcrumbs=[("Trang chủ", "/"), ("Kho học liệu A4", "/danh-muc"), (f"Lớp {grade}", f"/lop-{grade}")],
        faqs=faqs,
    )


@router.get("/de-thi-hoc-ky/lop-{grade}", response_class=HTMLResponse)
def semester_grade_hub(grade: int, request: Request):
    if not (1 <= grade <= 9):
        raise HTTPException(status_code=404, detail="Không tìm thấy khối lớp yêu cầu.")
    all_items = _active_entries_for_grade(grade)
    sem_items = [it for it in all_items if matches_level(grade, it["book_series"], "semester", it["unit_name"])]
    subjs = ", ".join(s["name"] for s in _subjects_for_grade(grade))
    title = f"Đề Thi Học Kì 1 & Học Kì 2 Lớp {grade} Năm 2026–2027 ({subjs}) Có Đáp Án | {settings.BRAND_DISPLAY}"
    h1 = f"Bộ Đề Thi Học Kì I & II Lớp {grade} (Năm Học 2026–2027)"
    desc = (
        f"Tuyển tập {len(sem_items)} bộ đề kiểm tra Giữa kỳ, Học kì 1 và Học kì 2 Lớp {grade} các môn {subjs} "
        f"theo {_circular_basis(grade)}. Trộn đề không trùng, tải PDF A4 kèm đáp án hoặc làm online chấm điểm ngay."
    )
    faqs = [
        (f"Đề thi học kì 1 và học kì 2 Lớp {grade} có bám sát {_circular_basis(grade)} không?",
         f"Có. Toàn bộ đề thi học kỳ Lớp {grade} được biên soạn chuẩn cấu trúc ma trận {_circular_basis(grade)}, gồm trắc nghiệm, nối/điền từ và đọc hiểu/tự luận kèm đáp án giải thích."),
        (f"Học sinh có thể tự luyện thi học kỳ Lớp {grade} trên điện thoại không?",
         "Có. Phụ huynh chỉ cần bấm nút 'Làm bài có chấm điểm ›' ở từng đề để học sinh làm trực tuyến và xem điểm 10/10 ngay lập tức, không lộ đáp án trước khi nộp."),
    ]
    return _render_hub(
        request, grade=grade, hub_kind="semester", title=title, h1=h1,
        subtitle=f"Đề kiểm tra Giữa kỳ, Học kì I & Học kì II chuẩn {_circular_basis(grade)} · Kèm đáp án & lời giải",
        desc=desc, canon_path=f"/de-thi-hoc-ky/lop-{grade}", items=sem_items, semester_items=[],
        breadcrumbs=[
            ("Trang chủ", "/"), ("Kho học liệu A4", "/danh-muc"),
            ("Đề thi Học kỳ", "/danh-muc?level=semester"), (f"Đề thi HK Lớp {grade}", f"/de-thi-hoc-ky/lop-{grade}"),
        ],
        faqs=faqs,
    )


@router.get("/phieu-bai-tap/{subject_slug}-lop-{grade}", response_class=HTMLResponse)
def subject_grade_hub(subject_slug: str, grade: int, request: Request):
    spec = SUBJECT_SPECS.get(subject_slug)
    if not spec or grade not in spec["grades"]:
        raise HTTPException(status_code=404, detail="Không tìm thấy chuyên mục môn học và lớp yêu cầu.")
    all_grade = _active_entries_for_grade(grade)
    items = [it for it in all_grade if spec["match"](it["book_series"])]
    sem_items = [it for it in items if matches_level(grade, it["book_series"], "semester", it["unit_name"])]
    sname = str(spec["name"])
    title = f"Phiếu Bài Tập {sname} Lớp {grade} Năm 2026–2027 ({spec['book_label']}) In A4 | {settings.BRAND_DISPLAY}"
    h1 = f"Phiếu Bài Tập & Đề Thi {sname} Lớp {grade} — Chuẩn In A4"
    desc = (
        f"Trọn bộ {len(items)} phiếu bài tập và đề kiểm tra {sname} Lớp {grade} ({spec['book_label']}) "
        f"chuẩn in A4 kèm đáp án giải thích, xuất nhiều mã đề PDF khác nhau và luyện làm online miễn phí."
    )
    faqs = [
        (f"Phiếu bài tập {sname} Lớp {grade} có kèm đáp án và lời giải chi tiết không?",
         f"Mọi phiếu {sname} Lớp {grade} đều đi kèm bảng đáp án (Answer Key) cuối trang có thể bật/tắt trước khi in A4, cùng chế độ làm online tự chấm điểm."),
        (f"Bộ phiếu {sname} Lớp {grade} có mất phí hay yêu cầu đăng nhập không?",
         "Hoàn toàn miễn phí 100%, không cần tạo tài khoản, không giới hạn số lượt tải PDF hoặc in giấy A4."),
    ]
    return _render_hub(
        request, grade=grade, hub_kind="subject", title=title, h1=h1,
        subtitle=f"{spec['book_label']} · {_circular_basis(grade)} · Tải PDF & Làm bài online miễn phí",
        desc=desc, canon_path=f"/phieu-bai-tap/{subject_slug}-lop-{grade}", items=items, semester_items=sem_items,
        breadcrumbs=[
            ("Trang chủ", "/"), ("Kho học liệu A4", "/danh-muc"),
            (f"Lớp {grade}", f"/lop-{grade}"), (f"{sname} Lớp {grade}", f"/phieu-bai-tap/{subject_slug}-lop-{grade}"),
        ],
        faqs=faqs, active_subject=subject_slug,
    )
