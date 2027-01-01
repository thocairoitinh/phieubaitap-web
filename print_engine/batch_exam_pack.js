/* ==========================================================================
   BATCH EXAM PACK — XUẤT BỘ N ĐỀ KHÁC NHAU (1–20 ĐỀ) + BẢNG ĐÁP ÁN TỔNG HỢP
   - Sinh N đề thực sự khác nhau từ kho câu hỏi (/api/generate-batch).
   - Miễn phí cho mọi người dùng.
   ========================================================================== */
(function () {
    "use strict";

    let _pendingBatchCount = 5;
    let _pendingBatchMode = "print";
    const DYNAMIC_MATH_STYLES = ["pre_primary_fun", "math_vertical", "math_clock", "math_review"];

    function _esc(s) {
        return String(s ?? "").replace(/[&<>"]/g, function (c) {
            return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
        });
    }

    function openBatchVipModal() {
        const modal = document.getElementById("modal-vip-batch-pack") || document.getElementById("modal-vip-watermark");
        if (!modal) return;
        document.querySelectorAll(".vip-batch-backdrop").forEach(function (b) { b.remove(); });
        const backdrop = document.createElement("div");
        backdrop.className = "modal-backdrop fade show vip-batch-backdrop d-print-none no-print";
        backdrop.onclick = closeBatchVipModal;
        document.body.appendChild(backdrop);
        document.body.classList.add("modal-open");
        modal.style.display = "block";
        modal.removeAttribute("aria-hidden");
        requestAnimationFrame(function () { modal.classList.add("show"); });
    }

    function closeBatchVipModal() {
        const modal = document.getElementById("modal-vip-batch-pack");
        if (modal) {
            modal.classList.remove("show");
            modal.style.display = "none";
            modal.setAttribute("aria-hidden", "true");
        }
        document.querySelectorAll(".vip-batch-backdrop").forEach(function (b) { b.remove(); });
        document.body.classList.remove("modal-open");
    }

    function cleanupBatchExamPack() {
        document.querySelectorAll("#a4-sheets-wrapper > .batch-pack-sheet").forEach(function (el) { el.remove(); });
        document.body.classList.remove("is-batch-pack-printing");
        if (typeof window.scaleA4ForMobile === "function") setTimeout(window.scaleA4ForMobile, 50);
    }

    function _extractAnswersFromSheet(sh) {
        const items = [];
        sh.querySelectorAll("[data-ans]").forEach(function (it, i) {
            const rawNum = (it.dataset.num || it.querySelector(".q-num")?.textContent || String(i + 1)).replace(/[.\s]+$/, "");
            items.push({ num: rawNum, ans: (it.dataset.ans || "").trim() });
        });
        return items;
    }

    function buildMasterKeySheets(ansByLabel, labels, titleText, fontClass, fontScale) {
        const sheets = [];
        for (let start = 0; start < labels.length; start += 10) {
            const chunk = labels.slice(start, start + 10);
            const sec = document.createElement("section");
            sec.className = "sheet padding-10mm batch-pack-sheet " + (fontClass || "text-sheet-normal");
            sec.style.setProperty("--sheet-font-scale", fontScale || "1");
            const baseList = ansByLabel[chunk[0]] || [];
            const compact = chunk.length > 4;
            let rowsHtml = "";
            baseList.forEach(function (row, idx) {
                const cells = chunk.map(function (lb) {
                    return `<td>${_esc(((ansByLabel[lb] || [])[idx] || {}).ans || "")}</td>`;
                }).join("");
                rowsHtml += `<tr><td style="font-weight:700;text-align:center;">${_esc(row.num || String(idx + 1))}</td>${cells}</tr>`;
            });
            const headCols = chunk.map(function (lb) { return `<th>${_esc(lb)}</th>`; }).join("");
            const tableStyle = compact ? ' style="font-size:10px;"' : "";
            sec.innerHTML =
                '<div class="a4-body">' +
                '  <header class="ws-header"><div>' +
                `    <div class="ws-title">BẢNG ĐÁP ÁN TỔNG HỢP (${_esc(chunk[0])} – ${_esc(chunk[chunk.length - 1])})</div>` +
                `    <div style="font-size:12px;font-weight:600;">Đề: ${_esc(titleText)} — Dành cho Giáo viên chấm nhanh</div>` +
                `  </div><div class="ws-code-badge">${labels.length} ĐỀ</div></header>` +
                `  <table class="batch-master-key-table"${tableStyle}><thead><tr><th style="width:10%;">Câu</th>${headCols}</tr></thead><tbody>${rowsHtml}</tbody></table>` +
                "</div>";
            sheets.push(sec);
        }
        return sheets;
    }

    function triggerBatchExamPack(count, mode) {
        const n = Math.max(1, Math.min(20, Number(count) || 5));
        const m = (mode === "pdf") ? "pdf" : "print";
        if (n === 1) {
            if (m === "pdf" && typeof window.triggerQuickPdf === "function") { window.triggerQuickPdf(); return; }
            if (m === "print" && typeof window.triggerSmartPrint === "function") { window.triggerSmartPrint(Boolean(window.__IS_VIP_USER)); return; }
        }
        _pendingBatchCount = n;
        _pendingBatchMode = m;
        if (typeof window.triggerSmartPrint === "function") {
            window.triggerSmartPrint(true, m === "pdf" ? "batchpdf" : "batch");
            return;
        }
        printBatchExamPackNow(n, m);
    }

    async function _fetchDistinctExams(n) {
        const ctx = JSON.parse(document.getElementById("json-current-context")?.textContent || "{}");
        if (!ctx.book || !ctx.unit) throw new Error("Missing context");
        const style = ctx.style || "standard";
        const resp = await fetch("/api/generate-batch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book: ctx.book, grade: Number(ctx.grade || 3), unit_name: ctx.unit, style: style, count: n }),
        });
        if (!resp.ok) throw new Error("Batch API error");
        const data = await resp.json();
        const wids = data.wids || [];
        if (!wids.length) throw new Error("Empty wids");

        const htmlList = await Promise.all(wids.map(function (wid) {
            return fetch(`/?wid=${encodeURIComponent(wid)}&style=${encodeURIComponent(style)}`).then(function (r) {
                if (!r.ok) throw new Error("Fetch worksheet failed");
                return r.text();
            });
        }));

        const parser = new DOMParser();
        const clones = [];
        const labels = [];
        const ansByLabel = {};
        htmlList.forEach(function (html, idx) {
            const doc = parser.parseFromString(html, "text/html");
            const label = `Đề ${String(idx + 1).padStart(2, "0")}`;
            labels.push(label);
            const sheets = Array.from(doc.querySelectorAll("#a4-sheets-wrapper > .sheet:not(#answer-key-sheet):not(.ak-cont-sheet)"));
            const items = [];
            sheets.forEach(function (sh) {
                items.push(..._extractAnswersFromSheet(sh));
                const cloned = document.importNode(sh, true);
                cloned.removeAttribute("id");
                cloned.querySelectorAll("[id]").forEach(function (el) { el.removeAttribute("id"); });
                const badge = cloned.querySelector(".ws-code-badge");
                if (badge) badge.textContent = label.toUpperCase();
                cloned.classList.add("batch-pack-sheet");
                clones.push(cloned);
            });
            ansByLabel[label] = items;
        });
        return { clones: clones, labels: labels, ansByLabel: ansByLabel };
    }

    function _buildShuffledFallback(wrapper, n) {
        const origCode = String(window.__activeExamCode || "101");
        const clones = [];
        const labels = [];
        const ansByLabel = {};
        for (let i = 0; i < n; i++) {
            const code = String(101 + i);
            const label = `Mã ${code}`;
            labels.push(label);
            window.shuffleExamVariant(code);
            const examSheets = Array.from(
                wrapper.querySelectorAll(":scope > .sheet:not(#answer-key-sheet):not(.ak-cont-sheet):not(.batch-pack-sheet)")
            ).filter(function (s) { return window.getComputedStyle(s).display !== "none"; });
            const items = [];
            examSheets.forEach(function (sh) {
                items.push(..._extractAnswersFromSheet(sh));
                const cloned = sh.cloneNode(true);
                cloned.removeAttribute("id");
                cloned.querySelectorAll("[id]").forEach(function (el) { el.removeAttribute("id"); });
                cloned.classList.add("batch-pack-sheet");
                clones.push(cloned);
            });
            ansByLabel[label] = items;
        }
        window.shuffleExamVariant(origCode);
        return { clones: clones, labels: labels, ansByLabel: ansByLabel };
    }

    async function printBatchExamPackNow(count, mode) {
        const wrapper = document.getElementById("a4-sheets-wrapper");
        const n = Math.max(1, Math.min(20, Number(count || _pendingBatchCount) || 5));
        const outMode = mode || _pendingBatchMode;
        if (!wrapper || typeof window.shuffleExamVariant !== "function") {
            if (typeof window.triggerNativePrint === "function") window.triggerNativePrint();
            else window.print();
            return;
        }

        cleanupBatchExamPack();
        const firstLive = wrapper.querySelector(".sheet:not(#answer-key-sheet)");
        const fontClass = firstLive && firstLive.classList.contains("text-sheet-lg")
            ? "text-sheet-lg" : (firstLive && firstLive.classList.contains("text-sheet-sm") ? "text-sheet-sm" : "text-sheet-normal");
        const fontScale = firstLive ? getComputedStyle(firstLive).getPropertyValue("--sheet-font-scale").trim() || "1" : "1";
        const titleText = (wrapper.querySelector(".ws-title")?.innerText || "Phiếu bài tập chuẩn A4").trim();
        const curStyle = typeof CURRENT_STYLE === "string" ? CURRENT_STYLE : "standard";

        let pack = null;
        if (!DYNAMIC_MATH_STYLES.includes(curStyle)) {
            try { pack = await _fetchDistinctExams(n); } catch (e) { pack = null; }
        }
        if (!pack || !pack.clones.length) {
            pack = _buildShuffledFallback(wrapper, n);
        }

        const includeKey = !document.body.classList.contains("hide-answer-key");
        const keySheets = includeKey ? buildMasterKeySheets(pack.ansByLabel, pack.labels, titleText, fontClass, fontScale) : [];
        pack.clones.forEach(function (c) { wrapper.appendChild(c); });
        keySheets.forEach(function (ks) { wrapper.appendChild(ks); });
        document.body.classList.add("is-batch-pack-printing");

        if (typeof window.resetA4ScaleForPrint === "function") window.resetA4ScaleForPrint();
        if (window.PBTGuard) {
            window.PBTGuard.refreshWatermark();
            window.PBTGuard.authorizePrint();
        }

        if (outMode === "pdf" && window.PBTQuickPdf) {
            const fname = `PhieuBaiTap_Bo_${n}_De.pdf`;
            window.PBTQuickPdf.downloadSheets(pack.clones.concat(keySheets), fname)
                .catch(function () { /* đã báo lỗi cho người dùng */ })
                .finally(cleanupBatchExamPack);
            return;
        }

        window.addEventListener("afterprint", cleanupBatchExamPack, { once: true });
        setTimeout(function () { window.print(); }, 60);
    }

    window.triggerBatchExamPack = triggerBatchExamPack;
    window.printBatchExamPackNow = printBatchExamPackNow;
    window.closeBatchVipModal = closeBatchVipModal;
    window.cleanupBatchExamPack = cleanupBatchExamPack;
})();
