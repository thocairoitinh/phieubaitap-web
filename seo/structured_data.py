"""
SEO & GEO STRUCTURED DATA — JSON-LD SCHEMA.ORG, META/OPENGRAPH & DYNAMIC OG SVG
===============================================================================
Sinh tự động 100% từ dữ liệu thực tế của Phiếu bài tập & Sharded SQLite:
  - Trang Phiếu bài tập / Đề thi: Schema `["LearningResource", "Quiz"]` (kèm 3-5 `Question`
    mẫu trong `hasPart`), `FAQPage`, `BreadcrumbList`, `WebSite` & `EducationalOrganization`.
  - Trang Chủ & Trang Danh mục: `WebSite` (`SearchAction`), `EducationalOrganization`,
    `CollectionPage`, `BreadcrumbList`.
  - Ảnh OpenGraph động `/seo/og-image.svg` (1200x630) cho Zalo / Facebook / Telegram.
"""
import json
import re
from urllib.parse import urlencode
from typing import List, Optional

from fastapi import Request
from markupsafe import Markup, escape

from ai_engine.schemas import WorksheetSchema
from core.config import settings

_TAG_RE = re.compile(r"<[^>]+>")


def _clean_txt(text: object, max_len: int = 260) -> str:
    s = _TAG_RE.sub(" ", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:max_len]


def resolve_base_url(request: Optional[Request] = None) -> str:
    if request is not None:
        scheme = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
        host = request.headers.get("x-forwarded-host") or request.url.netloc
        if host:
            return f"{scheme}://{host}".rstrip("/")
    return settings.BASE_URL.rstrip("/")


def extract_sample_questions(ws: WorksheetSchema, limit: int = 5) -> List[dict]:
    """Trích xuất tự động 3-5 câu hỏi thực tế kèm đáp án chuẩn Schema.org/Question."""
    samples: List[dict] = []
    letters = ["A", "B", "C", "D"]

    for q in (ws.mcq_section or []):
        if len(samples) >= limit:
            break
        opts = list(q.options or [])
        idx = q.correct_option_index if 0 <= q.correct_option_index < len(opts) else 0
        ans_text = f"{letters[idx]}. {opts[idx]}" if opts else letters[idx]
        q_item = {
            "@type": "Question",
            "eduQuestionType": "Multiple choice",
            "text": _clean_txt(q.question_stem, 240),
            "suggestedAnswer": [{"@type": "Answer", "text": f"{letters[i]}. {_clean_txt(opt, 120)}"} for i, opt in enumerate(opts[:4])],
            "acceptedAnswer": {
                "@type": "Answer",
                "text": _clean_txt(ans_text, 160),
                "answerExplanation": {"@type": "Comment", "text": _clean_txt(q.explanation_vi, 220)},
            },
        }
        samples.append(q_item)

    if len(samples) < limit and ws.fill_blank_section:
        for f in ws.fill_blank_section.questions:
            if len(samples) >= limit:
                break
            samples.append({
                "@type": "Question",
                "eduQuestionType": "Fill in the blank",
                "text": _clean_txt(f.sentence_with_blank, 240),
                "acceptedAnswer": {"@type": "Answer", "text": _clean_txt(f.correct_word, 120)},
            })

    if len(samples) < limit and ws.scramble_section:
        for sc in ws.scramble_section:
            if len(samples) >= limit:
                break
            samples.append({
                "@type": "Question",
                "eduQuestionType": "Sentence rearrangement",
                "text": f"Reorder: {_clean_txt(sc.scrambled_text, 220)}",
                "acceptedAnswer": {"@type": "Answer", "text": _clean_txt(sc.correct_sentence, 220)},
            })

    if len(samples) < limit and ws.reading_section:
        for rq in ws.reading_section.questions:
            if len(samples) >= limit:
                break
            samples.append({
                "@type": "Question",
                "eduQuestionType": "Reading comprehension",
                "text": _clean_txt(rq.question, 220),
                "acceptedAnswer": {"@type": "Answer", "text": _clean_txt(rq.answer, 220)},
            })

    return samples[:limit]


def build_org_and_website_nodes(base_url: str) -> List[dict]:
    org = {
        "@type": "EducationalOrganization",
        "@id": f"{base_url}/#organization",
        "name": settings.BRAND_DISPLAY,
        "url": base_url,
        "description": (
            "Hệ thống tạo phiếu bài tập và đề thi chuẩn khổ giấy A4 đa ngôn ngữ "
            "(Tiếng Anh GDPT 2018, Global Success, TOEIC, IELTS, HSK, JLPT, TOPIK, Tiếng Việt) kèm đáp án & mã QR nghe phát âm."
        ),
    }
    site = {
        "@type": "WebSite",
        "@id": f"{base_url}/#website",
        "url": base_url,
        "name": settings.APP_NAME,
        "publisher": {"@id": f"{base_url}/#organization"},
        "inLanguage": ["vi", "en", "zh", "ja", "ko"],
        "potentialAction": {
            "@type": "SearchAction",
            "target": {"@type": "EntryPoint", "urlTemplate": f"{base_url}/danh-muc?q={{search_term_string}}"},
            "query-input": "required name=search_term_string",
        },
    }
    return [org, site]


def build_worksheet_schemas(
    ws: WorksheetSchema,
    metrics: dict,
    base_url: str,
    canonical_url: str,
    md_url: str,
    og_image_url: str,
    shard_slug: str = "sgk_global_success",
    student_mode: bool = False,
) -> Markup:
    """Sinh cặp thẻ JSON-LD chuẩn cho trang Phiếu bài tập / Đề thi (LearningResource+Quiz & FAQ+Breadcrumb)."""
    title = f"{ws.worksheet_title} — {ws.book_series} Lớp {ws.grade}"
    desc = (
        f"{metrics['resource_type_vi']} {ws.book_series} (Khối/Cấp {ws.grade} - {metrics['educational_level']}), "
        f"chuyên đề {ws.unit_topic}: gồm {metrics['question_count']} câu hỏi thực hành ({', '.join(metrics['skills'])}) "
        f"kèm đáp án chi tiết, file in A4 sắc nét và mã QR luyện nghe phát âm miễn phí."
    )
    quiz_schema = {
        "@context": "https://schema.org",
        "@type": ["LearningResource", "Quiz"],
        "@id": f"{canonical_url}#learning-resource",
        "name": _clean_txt(title, 180),
        "description": _clean_txt(desc, 300),
        "url": canonical_url,
        "image": og_image_url,
        "inLanguage": metrics["iso_lang"],
        "learningResourceType": metrics["resource_type"],
        "educationalLevel": metrics["educational_level"],
        "educationalUse": ["Homework", "Practice", "Assessment", "Print Worksheet"],
        "isAccessibleForFree": True,
        "timeRequired": f"PT{metrics['recommended_minutes']}M",
        "teaches": metrics["skills"],
        "about": [{"@type": "Thing", "name": ws.book_series}, {"@type": "Thing", "name": ws.unit_topic}],
        "provider": {"@type": "EducationalOrganization", "name": settings.BRAND_DISPLAY, "url": base_url},
        "encoding": {"@type": "MediaObject", "encodingFormat": "text/markdown", "contentUrl": md_url},
        **({} if student_mode else {"hasPart": extract_sample_questions(ws, limit=5)}),
    }

    breadcrumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base_url}/"},
            {"@type": "ListItem", "position": 2, "name": "Kho học liệu A4", "item": f"{base_url}/danh-muc"},
            {"@type": "ListItem", "position": 3, "name": ws.book_series, "item": f"{base_url}/danh-muc/{shard_slug}"},
            {"@type": "ListItem", "position": 4, "name": ws.unit_topic, "item": canonical_url},
        ],
    }
    faq_node = {
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": f"Phiếu bài tập {ws.unit_topic} ({ws.book_series}) dành cho trình độ nào và có bao nhiêu câu hỏi?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        f"Tài liệu thuộc trình độ {metrics['educational_level']}, gồm {metrics['question_count']} câu hỏi "
                        f"rèn luyện {', '.join(metrics['skills'])}, thời lượng khuyến nghị {metrics['recommended_minutes']} phút."
                    ),
                },
            },
            {
                "@type": "Question",
                "name": f"Làm sao để in phiếu {ws.unit_topic} chuẩn khổ giấy A4 kèm đáp án?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        "Thầy cô và phụ huynh chỉ cần bấm nút 'In Phiếu / Xuất PDF' (hoặc Ctrl + P) trực tiếp trên trình duyệt; "
                        "hệ thống tự động căn lề chuẩn milimét khổ A4 kèm bảng Đáp án (Answer Key) và mã QR nghe phát âm."
                    ),
                },
            },
        ],
    }
    graph_schema = {
        "@context": "https://schema.org",
        "@graph": [*build_org_and_website_nodes(base_url), breadcrumbs, faq_node],
    }
    s1 = json.dumps(quiz_schema, ensure_ascii=False).replace("</", "<\\/")
    s2 = json.dumps(graph_schema, ensure_ascii=False).replace("</", "<\\/")
    return Markup(
        f'<script type="application/ld+json">{s1}</script>\n'
        f'    <script type="application/ld+json">{s2}</script>'
    )


def build_collection_schema(base_url: str, canonical_url: str, title: str, description: str, items: List[dict]) -> Markup:
    item_list = [
        {"@type": "ListItem", "position": i + 1, "name": f"{it['book_series']} Lớp {it['grade']} - {it['unit_name']}", "url": f"{base_url}{it['url']}"}
        for i, it in enumerate(items[:30])
    ]
    collection = {
        "@type": "CollectionPage",
        "@id": f"{canonical_url}#collection",
        "name": title,
        "description": description,
        "url": canonical_url,
        "isAccessibleForFree": True,
        "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": item_list},
    }
    breadcrumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base_url}/"},
            {"@type": "ListItem", "position": 2, "name": title, "item": canonical_url},
        ],
    }
    payload = json.dumps({"@context": "https://schema.org", "@graph": [*build_org_and_website_nodes(base_url), collection, breadcrumbs]}, ensure_ascii=False).replace("</", "<\\/")
    return Markup(f'<script type="application/ld+json">{payload}</script>')


def build_seo_meta_tags(
    title: str,
    description: str,
    canonical_url: str,
    og_image_url: str,
    og_type: str = "article",
    md_url: Optional[str] = None,
) -> Markup:
    t = escape(_clean_txt(title, 160))
    d = escape(_clean_txt(description, 280))
    cu = escape(canonical_url)
    img = escape(og_image_url)
    md_link = f'\n    <link rel="alternate" type="text/markdown" href="{escape(md_url)}" title="Bản Markdown sạch cho AI Agents">' if md_url else ""
    return Markup(
        f'<meta name="description" content="{d}">\n'
        f'    <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        f'    <link rel="canonical" href="{cu}">{md_link}\n'
        f'    <meta property="og:site_name" content="{escape(settings.BRAND_DISPLAY)}">\n'
        f'    <meta property="og:locale" content="vi_VN">\n'
        f'    <meta property="og:type" content="{escape(og_type)}">\n'
        f'    <meta property="og:title" content="{t}">\n'
        f'    <meta property="og:description" content="{d}">\n'
        f'    <meta property="og:url" content="{cu}">\n'
        f'    <meta property="og:image" content="{img}">\n'
        f'    <meta property="og:image:width" content="1200">\n'
        f'    <meta property="og:image:height" content="630">\n'
        f'    <meta name="twitter:card" content="summary_large_image">\n'
        f'    <meta name="twitter:title" content="{t}">\n'
        f'    <meta name="twitter:description" content="{d}">\n'
        f'    <meta name="twitter:image" content="{img}">'
    )


def build_og_image_url(base_url: str, title: str, book: str, level: str, q_count: int, lang: str) -> str:
    qs = urlencode({"title": _clean_txt(title, 90), "book": _clean_txt(book, 50), "level": _clean_txt(level, 55), "q": int(q_count), "lang": _clean_txt(lang, 30)})
    return f"{base_url}/seo/og-image.svg?{qs}"
