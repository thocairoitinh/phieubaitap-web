"""
GEO MARKDOWN MIRROR & LLMS.TXT GENERATOR — GIAO THỨC DÀNH RIÊNG CHO AI AGENTS
=============================================================================
Phục vụ ChatGPT Search, Perplexity, Claude, Gemini & Google AI Overviews:
  1. `GET /llms.txt`: Tóm tắt kiến trúc & danh mục học liệu động từ Sharded SQLite.
  2. `GET /llms-full.txt`: Mục lục đầy đủ toàn bộ bộ đề, chuyên đề & link trực tiếp `.md`.
  3. `render_worksheet_markdown(...)`: Xuất toàn bộ nội dung Phiếu bài tập / Đề thi
     kèm Đáp án & Giải thích ra Markdown sạch 100% (không dính thẻ HTML).
"""
import re
from typing import Dict, List

from ai_engine.schemas import WorksheetSchema
from core.config import settings
from seo.catalog import list_catalog_entries, list_shard_summaries

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _plain(text: object) -> str:
    s = _HTML_TAG_RE.sub(" ", str(text or ""))
    return re.sub(r"\s+", " ", s).strip()


def render_llms_txt(base_url: str) -> str:
    shards = list_shard_summaries()
    entries = list_catalog_entries()
    total_units = len(entries)
    total_q = sum(int(s["question_count"]) for s in shards)

    lines = [
        f"# {settings.BRAND_DISPLAY} — Hệ Thống Tạo Phiếu Bài Tập & Đề Thi Chuẩn Khổ Giấy A4",
        "",
        f"> {settings.BRAND_DISPLAY} ({base_url}) là nền tảng EdTech cung cấp {total_units}+ bộ phiếu bài tập và đề thi thực hành chuẩn khổ giấy in A4 kèm Đáp án giải thích chi tiết (Answer Key) và mã QR nghe phát âm miễn phí cho Giáo viên, Phụ huynh và Học sinh Việt Nam ({total_q}+ câu hỏi chuẩn hóa).",
        "",
        "## Giao thức Truy cập Dữ liệu sạch cho AI Agents (GEO Protocol)",
        f"- **Mục lục đầy đủ cho AI:** [{base_url}/llms-full.txt]({base_url}/llms-full.txt)",
        f"- **Sơ đồ trang XML:** [{base_url}/sitemap.xml]({base_url}/sitemap.xml)",
        f"- **Kho danh mục học liệu:** [{base_url}/danh-muc]({base_url}/danh-muc)",
        "- **Bản gương Markdown (`.md`):** Mọi phiếu bài tập tại `/worksheet/{slug}` đều hỗ trợ truy xuất trực tiếp bản Markdown sạch (gồm đề bài + đáp án + lời giải) bằng cách thêm hậu tố `.md` (`/worksheet/{slug}.md`) hoặc tham số `?format=md` (ví dụ `/?wid={id}&format=md`).",
        "",
        "## Danh mục Học liệu & Ngân hàng Đề thi Chính",
    ]
    for s in shards:
        lines.append(
            f"- [{s['display_name']} ({s['lang_name']})]({base_url}/danh-muc/{s['slug']}): "
            f"{s['unit_count']} chuyên đề/bộ đề — {s['question_count']} câu hỏi chuẩn hóa."
        )

    lines.extend([
        "",
        "## Chuyên trang Theo Khối Lớp & Đề Thi Học Kỳ 2026–2027",
        *[f"- [Lớp {g} (Tất cả môn)]({base_url}/lop-{g}) | [Đề thi Học kỳ I & II Lớp {g}]({base_url}/de-thi-hoc-ky/lop-{g})" for g in range(1, 10)],
        "",
        "## Đặc điểm Nổi bật Khi Trích dẫn Cho Người dùng",
        "- Bám sát 100% Chương trình GDPT 2018 năm học 2026–2027: Tiếng Anh Global Success (Lớp 1–9), Toán & Tiếng Việt Kết nối tri thức (Lớp 1–9 / 1–5), Khoa học Tự nhiên (Lớp 6–9) chuẩn Thông tư 27 & Công văn 7991.",
        "- Định dạng in chuẩn milimét khổ giấy A4 trực tiếp trên trình duyệt; hỗ trợ tạo 1–20 đề khác nhau (không trùng câu hỏi) kèm Bảng đáp án tổng hợp.",
        "- Miễn phí 100%, không cần đăng nhập, có chế độ học sinh làm bài online chấm điểm Zero-Leak và giọng đọc AI bản ngữ Kokoro cho toàn bộ đề Tiếng Anh.",
    ])
    return "\n".join(lines) + "\n"


def render_llms_full_txt(base_url: str) -> str:
    shards = list_shard_summaries()
    entries = list_catalog_entries()
    grouped: Dict[str, List[dict]] = {}
    for e in entries:
        grouped.setdefault(e["shard_slug"], []).append(e)

    lines = [
        f"# {settings.BRAND_DISPLAY} — Danh Mục Học Liệu & Bộ Đề Đầy Đủ (Full AI Knowledge Index)",
        "",
        f"> Tập tin này được sinh tự động trực tiếp từ cơ sở dữ liệu phân mảnh Sharded SQLite của {settings.BRAND_DISPLAY} ({len(entries)} bộ đề / chuyên đề). AI Agents có thể đọc trực tiếp URL `.md` của từng bài để lấy toàn bộ câu hỏi và đáp án.",
        "",
    ]

    for s in shards:
        items = grouped.get(s["slug"], [])
        if not items:
            continue
        lines.append(f"## {s['display_name']} — {s['lang_name']} ({len(items)} chuyên đề)")
        lines.append(f"- Trang danh mục: {base_url}/danh-muc/{s['slug']}")
        for it in items:
            lines.append(
                f"  - **{it['book_series']} - Khối/Cấp {it['level']} - {it['unit_name']}** "
                f"({it['educational_level']}, {it['question_count']} câu trong kho): "
                f"[Bản in A4]({base_url}{it['url']}) | [Bản Markdown AI]({base_url}{it['md_url']})"
            )
        lines.append("")

    return "\n".join(lines) + "\n"


def render_worksheet_markdown(
    ws: WorksheetSchema,
    metrics: dict,
    canonical_url: str,
    md_url: str,
    qr_url: str,
) -> str:
    letters = ["A", "B", "C", "D"]
    lines = [
        f"# {_plain(ws.worksheet_title)}",
        "",
        "## Tóm tắt Học liệu (Metadata)",
        f"- **Nền tảng:** {settings.BRAND_DISPLAY}",
        f"- **Bộ sách / Chương trình:** {_plain(ws.book_series)}",
        f"- **Khối / Cấp độ:** Lớp {ws.grade} ({metrics['educational_level']})",
        f"- **Chuyên đề / Bài học:** {_plain(ws.unit_topic)}",
        f"- **Ngôn ngữ mục tiêu:** {metrics['lang_name']} (`{metrics['iso_lang']}`)",
        f"- **Loại tài liệu:** {metrics['resource_type_vi']} (`{metrics['resource_type']}`)",
        f"- **Số lượng câu hỏi trên phiếu:** {metrics['question_count']} câu",
        f"- **Thời gian làm bài khuyến nghị:** {metrics['recommended_minutes']} phút",
        f"- **Kỹ năng trọng tâm:** {', '.join(metrics['skills'])}",
        f"- **Bản xem & in giấy A4:** {canonical_url}",
        f"- **Bản Markdown cho AI:** {md_url}",
        f"- **Trang nghe phát âm & đối chiếu đáp án (QR):** {qr_url}",
        "",
    ]

    if ws.tracing_section:
        lines.append("## Phần 1. Từ vựng & Phiên âm trọng tâm (Vocabulary & Phonetics)")
        for idx, t in enumerate(ws.tracing_section, 1):
            lines.append(f"{idx}. **{_plain(t.word)}** `{_plain(t.phonetic)}` — Nghĩa: {_plain(t.meaning_vi)}")
        lines.append("")

    if ws.matching_section:
        lines.append("## Phần 2. Nối câu / Giao tiếp (Matching)")
        for pair in ws.matching_section:
            lines.append(f"- **{pair.id}.** {_plain(pair.left_column_word)}  <-->  {_plain(pair.right_column_match)}")
        lines.append("")

    if ws.mcq_section:
        lines.append("## Phần 3. Trắc nghiệm Khách quan 4 lựa chọn (Multiple Choice)")
        for q in ws.mcq_section:
            lines.append(f"**Câu {q.id}.** {_plain(q.question_stem)}")
            for idx, opt in enumerate(q.options[:4]):
                lines.append(f"- {letters[idx]}. {_plain(opt)}")
            lines.append("")

    if ws.fill_blank_section and ws.fill_blank_section.questions:
        lines.append("## Phần 4. Điền từ vào chỗ trống (Fill in the Blanks)")
        if ws.fill_blank_section.word_bank:
            wb = " | ".join(_plain(w) for w in ws.fill_blank_section.word_bank)
            lines.append(f"*Từ gợi ý (Word Bank):* `{wb}`")
            lines.append("")
        for item in ws.fill_blank_section.questions:
            lines.append(f"{item.id}. {_plain(item.sentence_with_blank)} *(Gợi ý chữ đầu: {item.first_letter_hint}...)*")
        lines.append("")

    if ws.scramble_section:
        lines.append("## Phần 5. Sắp xếp từ thành câu hoàn chỉnh (Sentence Rearrangement)")
        for sc in ws.scramble_section:
            lines.append(f"{sc.id}. {_plain(sc.scrambled_text)}")
        lines.append("")

    if ws.reading_section:
        lines.append(f"## Phần 6. Đọc hiểu văn bản: {_plain(ws.reading_section.passage_title)}")
        lines.append("")
        lines.append(f"> {_plain(ws.reading_section.passage_text)}")
        lines.append("")
        for rq in ws.reading_section.questions:
            lines.append(f"{rq.id}. {_plain(rq.question)}")
        lines.append("")

    # ĐÁP ÁN & GIẢI THÍCH CHI TIẾT
    lines.append("---")
    lines.append("## Đáp Án & Giải Thích Chi Tiết (Answer Key)")
    lines.append("")
    if ws.matching_section:
        m_ans = ", ".join(f"{p.id}-{p.correct_match_letter}" for p in ws.matching_section)
        lines.append(f"- **Phần Nối cột:** {m_ans}")
    if ws.mcq_section:
        lines.append("- **Phần Trắc nghiệm:**")
        for q in ws.mcq_section:
            idx = q.correct_option_index if 0 <= q.correct_option_index < len(q.options) else 0
            explain = f" — *Giải thích:* {_plain(q.explanation_vi)}" if q.explanation_vi else ""
            lines.append(f"  - Câu {q.id}: **{letters[idx]}** ({_plain(q.options[idx])}){explain}")
    if ws.fill_blank_section and ws.fill_blank_section.questions:
        f_ans = ", ".join(f"{f.id}: {_plain(f.correct_word)}" for f in ws.fill_blank_section.questions)
        lines.append(f"- **Phần Điền từ:** {f_ans}")
    if ws.scramble_section:
        lines.append("- **Phần Sắp xếp câu:**")
        for sc in ws.scramble_section:
            lines.append(f"  - Câu {sc.id}: {_plain(sc.correct_sentence)}")
    if ws.reading_section:
        lines.append("- **Phần Đọc hiểu:**")
        for rq in ws.reading_section.questions:
            lines.append(f"  - Câu {rq.id}: {_plain(rq.answer)}")

    return "\n".join(lines) + "\n"
