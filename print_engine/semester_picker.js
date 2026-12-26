/* =============================================================================
   SEMESTER PICKER — Chọn nhanh Môn học -> Lớp -> Học kỳ -> Tạo đề ngay
   ============================================================================= */
(function () {
    const KWS = ["học kỳ", "học kì", "giữa kỳ", "giữa kì", "cuối kỳ", "cuối kì"];
    const LANG_ICON = {
        "Tiếng Anh": "🇬🇧", "Toán học": "📐", "Tiếng Việt": "📖", "KHTN (6–9)": "🔬",
    };
    const langName = l => String(l || "").replace(/^[^\p{L}]+/u, "").trim();
    const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));

    let treeCache = null, root = null, lastFocus = null;
    const state = { lang: "", grade: "", idx: 0 };

    function detectBadge(unit) {
        const u = unit.toLowerCase();
        if (/giữa\s*(kỳ|kì|hk)\s*(ii|2)\b/.test(u)) return { badge: "Giữa kỳ II", rank: 3 };
        if (/giữa\s*(kỳ|kì|hk)\s*(i|1)\b/.test(u)) return { badge: "Giữa kỳ I", rank: 1 };
        if (/(học\s*kỳ|học\s*kì|cuối\s*kỳ|cuối\s*kì|hk)\s*(ii|2)\b/.test(u)) return { badge: "Học kỳ II", rank: 4 };
        if (/(học\s*kỳ|học\s*kì|cuối\s*kỳ|cuối\s*kì|hk)\s*(i|1)\b/.test(u)) return { badge: "Học kỳ I", rank: 2 };
        return { badge: "Ôn thi Cuối kỳ", rank: 5 };
    }

    function extractTopic(unit) {
        const dash = unit.indexOf(" — ");
        if (dash !== -1) return unit.slice(dash + 3).trim();
        const colon = unit.indexOf(": ");
        if (colon !== -1) return unit.slice(colon + 2).trim();
        return unit;
    }

    function buildIndex() {
        if (treeCache) return treeCache;
        const raw = document.getElementById("json-lang-tree")?.textContent;
        const langTree = raw ? JSON.parse(raw) : {};
        const out = {};
        for (const [lang, books] of Object.entries(langTree)) {
            const byGrade = {};
            for (const [book, grades] of Object.entries(books || {})) {
                for (const [grade, units] of Object.entries(grades || {})) {
                    for (const u of (units || [])) {
                        const low = String(u).toLowerCase();
                        if (!KWS.some(k => low.includes(k))) continue;
                        const { badge, rank } = detectBadge(String(u));
                        (byGrade[grade] ||= []).push({
                            book, grade, unit: String(u), badge, rank, topic: extractTopic(String(u)),
                        });
                    }
                }
            }
            const sortedGrades = Object.keys(byGrade).sort((a, b) => parseInt(a, 10) - parseInt(b, 10));
            if (sortedGrades.length) {
                for (const g of sortedGrades) {
                    byGrade[g].sort((a, b) => a.rank - b.rank || a.unit.localeCompare(b.unit, "vi"));
                }
                out[lang] = { grades: sortedGrades, byGrade };
            }
        }
        treeCache = out;
        return out;
    }

    function ensureValidState(idxMap) {
        const langs = Object.keys(idxMap);
        if (!langs.length) return false;
        if (!idxMap[state.lang]) state.lang = langs[0];
        const grades = idxMap[state.lang].grades;
        if (!grades.includes(state.grade)) state.grade = grades[0];
        const items = idxMap[state.lang].byGrade[state.grade] || [];
        if (state.idx < 0 || state.idx >= items.length) state.idx = 0;
        return true;
    }

    function buildModal() {
        const wrap = document.createElement("div");
        wrap.className = "pw-backdrop";
        wrap.hidden = true;
        wrap.setAttribute("role", "dialog");
        wrap.setAttribute("aria-modal", "true");
        wrap.setAttribute("aria-labelledby", "sp-title");
        wrap.innerHTML = `<div class="pw-card">
            <div class="pw-top">
                <span class="badge text-bg-warning-subtle text-warning-emphasis fw-bold px-3 py-2 rounded-pill">🔥 Ôn thi Học kỳ chuẩn A4</span>
                <button type="button" class="pw-close" aria-label="Đóng">✕</button>
            </div>
            <div class="pw-head">
                <div class="pw-mascot" aria-hidden="true">📋</div>
                <div>
                    <h2 id="sp-title" class="pw-ask">Chọn đề ôn thi Học kỳ</h2>
                    <p class="pw-hint">Chọn nhanh Môn học, Lớp và Học kỳ rồi tạo đề ngay.</p>
                </div>
            </div>
            <div class="pw-body">
                <div class="sp-sec">
                    <div class="sp-label">1. Chọn môn học</div>
                    <div class="sp-pills" id="sp-langs"></div>
                </div>
                <div class="sp-sec">
                    <div class="sp-label">2. Chọn lớp</div>
                    <div class="sp-pills" id="sp-grades"></div>
                </div>
                <div class="sp-sec">
                    <div class="sp-label">3. Chọn học kỳ</div>
                    <div class="sp-terms" id="sp-terms"></div>
                </div>
                <button type="button" class="pw-go" id="sp-go">🔥 Tạo đề thi học kỳ ngay</button>
                <a href="/danh-muc?level=semester" class="sp-all-link">Xem toàn bộ kho đề học kỳ →</a>
            </div>
        </div>`;
        wrap.addEventListener("click", e => { if (e.target === wrap) close(); });
        wrap.querySelector(".pw-close").addEventListener("click", close);
        wrap.querySelector("#sp-go").addEventListener("click", submit);
        wrap.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); close(); } });
        document.body.appendChild(wrap);
        root = wrap;
    }

    function render() {
        const idxMap = buildIndex();
        if (!ensureValidState(idxMap)) return;

        const langsEl = root.querySelector("#sp-langs");
        langsEl.innerHTML = Object.keys(idxMap).map(l => {
            const name = langName(l);
            const icon = LANG_ICON[name] || "📘";
            return `<button type="button" class="sp-pill${state.lang === l ? " is-picked" : ""}" data-lang="${esc(l)}">${icon} ${esc(name)}</button>`;
        }).join("");
        langsEl.querySelectorAll(".sp-pill").forEach(b => b.addEventListener("click", () => {
            state.lang = b.dataset.lang;
            state.idx = 0;
            render();
        }));

        const gradesEl = root.querySelector("#sp-grades");
        gradesEl.innerHTML = idxMap[state.lang].grades.map(g =>
            `<button type="button" class="sp-pill${state.grade === g ? " is-picked" : ""}" data-grade="${esc(g)}">Lớp ${esc(g)}</button>`
        ).join("");
        gradesEl.querySelectorAll(".sp-pill").forEach(b => b.addEventListener("click", () => {
            state.grade = b.dataset.grade;
            state.idx = 0;
            render();
        }));

        const items = idxMap[state.lang].byGrade[state.grade] || [];
        const termsEl = root.querySelector("#sp-terms");
        termsEl.innerHTML = items.map((it, i) => `
            <button type="button" class="sp-term${state.idx === i ? " is-picked" : ""}" data-i="${i}">
                <span class="sp-term-badge">${esc(it.badge)}</span>
                <span class="sp-term-topic">${esc(it.topic)}</span>
            </button>`).join("");
        termsEl.querySelectorAll(".sp-term").forEach(b => b.addEventListener("click", () => {
            state.idx = +b.dataset.i;
            render();
        }));
    }

    function submit() {
        const idxMap = buildIndex();
        if (!ensureValidState(idxMap)) return;
        const picked = idxMap[state.lang].byGrade[state.grade][state.idx];
        const go = root.querySelector("#sp-go");
        go.disabled = true;
        go.textContent = "Đang tạo đề học kỳ... ⏳";
        const form = document.createElement("form");
        form.method = "post";
        form.action = "/generate";
        form.hidden = true;
        Object.entries({
            book: picked.book,
            grade: picked.grade,
            unit_name: picked.unit,
            style: "exam_term",
            mode: "library",
        }).forEach(([k, v]) => {
            const inp = document.createElement("input");
            inp.name = k;
            inp.value = v;
            form.appendChild(inp);
        });
        document.body.appendChild(form);
        form.submit();
    }

    function open() {
        const idxMap = buildIndex();
        if (!Object.keys(idxMap).length) { location.href = "/danh-muc?level=semester"; return; }
        if (!root) buildModal();
        const mathLang = Object.keys(idxMap).find(l => langName(l).toLowerCase().includes("toán")) || Object.keys(idxMap)[0];
        state.lang = mathLang;
        state.grade = "";
        try {
            const ctx = JSON.parse(document.getElementById("json-current-context")?.textContent || "{}");
            if (ctx.lang && idxMap[ctx.lang]) {
                state.lang = ctx.lang;
            }
            state.grade = String(ctx.grade || "");
        } catch (e) { }
        state.idx = 0;
        lastFocus = document.activeElement;
        root.hidden = false;
        document.documentElement.classList.add("pw-open");
        render();
        root.querySelector("#sp-go")?.focus();
    }

    function close() {
        if (!root) return;
        root.hidden = true;
        document.documentElement.classList.remove("pw-open");
        if (lastFocus && lastFocus.focus) lastFocus.focus();
    }

    window.openSemesterPicker = open;
    window.addEventListener("DOMContentLoaded", () => {
        document.getElementById("btn-open-semester")?.addEventListener("click", open);
    });
})();
