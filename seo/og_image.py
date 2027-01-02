"""
SEO OG-IMAGE, ROBOTS.TXT & SITEMAP.XML BUILDERS
===============================================
- `render_og_svg(...)`: Banner OpenGraph SVG động 1200x630 sắc nét cho Zalo / Facebook / Telegram.
- `render_robots_txt(...)`: Mở quyền tường minh cho Googlebot, Bingbot, Coccocbot & toàn bộ AI Search Bots.
- `render_sitemap_xml(...)`: Sinh XML Sitemap động từ Sharded SQLite + các phiếu công khai gần nhất.
"""
from datetime import datetime, timezone
import textwrap
from xml.sax.saxutils import escape as xml_escape

from core.config import settings
from seo.catalog import list_catalog_entries, list_recent_public_worksheets, list_shard_summaries
from seo.grade_hubs import list_grade_hub_sitemap_urls

AI_AND_SEARCH_BOTS = (
    "Googlebot",
    "Bingbot",
    "Coccocbot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "GPTBot",
    "PerplexityBot",
    "ClaudeBot",
    "anthropic-ai",
    "Google-Extended",
    "Applebot-Extended",
    "Meta-ExternalAgent",
)

DISALLOWED_PATHS = (
    "/admin",
    "/auth",
    "/api/private",
    "/api/sepay",
    "/api/watermark",
    "/billing",
    "/login",
    "/register",
    "/logout",
    "/profile",
)


def render_robots_txt(base_url: str) -> str:
    lines = [
        f"# robots.txt — {settings.BRAND_DISPLAY} (SEO + GEO AI-Ready Configuration)",
        f"# AI Knowledge Index: {base_url}/llms.txt",
        f"# Full Curriculum Index: {base_url}/llms-full.txt",
        "",
        "User-agent: *",
        "Allow: /",
    ]
    for p in DISALLOWED_PATHS:
        lines.append(f"Disallow: {p}")
    lines.append("")

    for bot in AI_AND_SEARCH_BOTS:
        lines.append(f"User-agent: {bot}")
        lines.append("Allow: /")
        lines.append("Allow: /llms.txt")
        lines.append("Allow: /llms-full.txt")
        lines.append("Allow: /worksheet/")
        lines.append("Allow: /danh-muc")
        for p in ("/admin", "/auth", "/api/private"):
            lines.append(f"Disallow: {p}")
        lines.append("")

    lines.append(f"Sitemap: {base_url}/sitemap.xml")
    return "\n".join(lines) + "\n"


def render_sitemap_xml(base_url: str) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    shards = list_shard_summaries()
    entries = list_catalog_entries()
    recent_wids = list_recent_public_worksheets(limit=40)

    urls = [
        (f"{base_url}/", today, "daily", "1.0"),
        (f"{base_url}/danh-muc", today, "daily", "0.95"),
        (f"{base_url}/danh-muc?level=semester", today, "weekly", "0.95"),
        (f"{base_url}/danh-muc?level=pre_primary", today, "weekly", "0.90"),
        (f"{base_url}/danh-muc?level=primary", today, "weekly", "0.90"),
        (f"{base_url}/danh-muc?level=secondary", today, "weekly", "0.90"),
        (f"{base_url}/?style=math_review", today, "weekly", "0.90"),
        (f"{base_url}/?style=pre_primary_fun", today, "weekly", "0.90"),
        (f"{base_url}/?style=math_vertical", today, "weekly", "0.90"),
        (f"{base_url}/?style=math_clock", today, "weekly", "0.90"),
    ]
    urls.extend(list_grade_hub_sitemap_urls(base_url, today))
    for s in shards:
        urls.append((f"{base_url}/danh-muc/{s['slug']}", s["lastmod"], "weekly", "0.85"))
    for e in entries:
        urls.append((f"{base_url}{e['url']}", e["lastmod"], "weekly", "0.80"))
    for wid, cdate in recent_wids:
        urls.append((f"{base_url}/?wid={wid}", cdate, "monthly", "0.65"))

    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod, freq, prio in urls:
        xml_lines.append(
            "  <url>"
            f"<loc>{xml_escape(loc)}</loc>"
            f"<lastmod>{xml_escape(lastmod)}</lastmod>"
            f"<changefreq>{freq}</changefreq>"
            f"<priority>{prio}</priority>"
            "</url>"
        )
    xml_lines.append("</urlset>")
    return "\n".join(xml_lines) + "\n"


def render_og_svg(
    title: str,
    book: str = "Global Success",
    level: str = "Chuẩn GDPT 2018 & CEFR",
    q_count: int = 20,
    lang: str = "Tiếng Anh",
) -> str:
    clean_title = (title or "Phiếu Bài Tập & Đề Thi Chuẩn Khổ Giấy A4").strip()
    wrapped = textwrap.wrap(clean_title, width=34)[:3]
    if not wrapped:
        wrapped = ["Phiếu Bài Tập Chuẩn A4"]

    title_tspans = "".join(
        f'<tspan x="76" dy="{0 if i == 0 else 58}">{xml_escape(line)}</tspan>'
        for i, line in enumerate(wrapped)
    )
    b_txt = xml_escape((book or "Chương trình chuẩn")[:42])
    lv_txt = xml_escape((level or "Đa cấp độ")[:48])
    lg_txt = xml_escape((lang or "Đa ngôn ngữ")[:28])
    q_txt = f"{max(1, int(q_count or 20))} câu hỏi + Đáp án"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-label="{xml_escape(clean_title)}">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="55%" stop-color="#1e3a8a"/>
      <stop offset="100%" stop-color="#1d4ed8"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="630" fill="url(#bgGrad)"/>
  <circle cx="1090" cy="90" r="210" fill="#3b82f6" opacity="0.16"/>
  <circle cx="980" cy="560" r="250" fill="#10b981" opacity="0.14"/>

  <!-- Biểu tượng tờ giấy A4 bên phải -->
  <g transform="translate(885, 92) rotate(3)">
    <rect x="0" y="0" width="245" height="346" rx="12" fill="#ffffff" opacity="0.96"/>
    <rect x="22" y="26" width="120" height="12" rx="6" fill="#2563eb"/>
    <rect x="22" y="50" width="198" height="8" rx="4" fill="#cbd5e1"/>
    <rect x="22" y="76" width="200" height="36" rx="6" fill="#eff6ff"/>
    <rect x="22" y="128" width="185" height="8" rx="4" fill="#94a3b8"/>
    <rect x="22" y="148" width="160" height="8" rx="4" fill="#cbd5e1"/>
    <rect x="22" y="176" width="190" height="8" rx="4" fill="#94a3b8"/>
    <rect x="22" y="196" width="150" height="8" rx="4" fill="#cbd5e1"/>
    <rect x="22" y="228" width="196" height="44" rx="8" fill="#ecfdf5"/>
    <text x="120" y="256" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="700" fill="#047857">CHUẨN KHỔ IN A4</text>
    <text x="120" y="312" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="14" font-weight="700" fill="#1e40af">Có Đáp Án &amp; Nghe Phát Âm</text>
  </g>

  <!-- Thương hiệu PhieuBaiTap.net -->
  <rect x="76" y="58" width="286" height="48" rx="24" fill="#f59e0b"/>
  <text x="219" y="89" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="800" fill="#0f172a">🖨️ PHIEUBAITAP.NET</text>
  <rect x="378" y="58" width="210" height="48" rx="24" fill="#1e293b" stroke="#60a5fa" stroke-width="1.5"/>
  <text x="483" y="89" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="19" font-weight="700" fill="#e0f2fe">{lg_txt}</text>

  <!-- Tiêu đề Phiếu bài tập -->
  <text x="76" y="188" font-family="Segoe UI, Arial, sans-serif" font-size="44" font-weight="800" fill="#ffffff">{title_tspans}</text>

  <!-- Huy hiệu Bộ sách / Khung năng lực / Số câu -->
  <g transform="translate(76, 430)">
    <rect x="0" y="0" width="760" height="56" rx="12" fill="#0f172a" opacity="0.58"/>
    <text x="22" y="36" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="700" fill="#93c5fd">📚 {b_txt}   ·   🎓 {lv_txt}</text>
  </g>

  <g transform="translate(76, 506)">
    <rect x="0" y="0" width="260" height="54" rx="27" fill="#10b981"/>
    <text x="130" y="35" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="800" fill="#ffffff">✓ {xml_escape(q_txt)}</text>
    <text x="285" y="35" font-family="Segoe UI, Arial, sans-serif" font-size="21" font-weight="600" fill="#e2e8f0">Tải PDF &amp; In ngay trên trình duyệt — Miễn phí</text>
  </g>
</svg>"""
