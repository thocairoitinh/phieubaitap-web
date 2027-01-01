/* =============================================================================
   QUICK PDF — TẢI THẲNG FILE PDF A4 (1 ĐỀ HOẶC BỘ NHIỀU ĐỀ) NGAY TRÊN TRÌNH DUYỆT
   - 100% xử lý phía trình duyệt (không tạo / không lưu PDF trên server).
   - Mỗi tờ `.sheet` đang hiển thị = đúng 1 trang A4 (210 x 297 mm).
   - Bản "In / Lưu PDF" (window.print) vẫn là bản chữ sắc nét nhất; bản này là ảnh.
   ============================================================================= */
(function () {
    "use strict";

    const LIBS = [
        ["html2canvas", "https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"],
        ["jspdf", "https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js"],
    ];
    const PAGE_W = 210;
    const PAGE_H = 297;
    const SKIP_SELECTOR = ".no-print, .d-print-none, .no-print-ad, .ad-slot-container, .adsbygoogle";
    let _libsPromise = null;
    let _busy = false;

    function _loadScript(src) {
        return new Promise(function (resolve, reject) {
            const s = document.createElement("script");
            s.src = src;
            s.async = true;
            s.onload = resolve;
            s.onerror = function () { reject(new Error("Không tải được thư viện: " + src)); };
            document.head.appendChild(s);
        });
    }

    function loadLibs() {
        if (!_libsPromise) {
            _libsPromise = Promise.all(LIBS.map(function (pair) {
                return window[pair[0]] ? null : _loadScript(pair[1]);
            })).catch(function (err) {
                _libsPromise = null;
                throw err;
            });
        }
        return _libsPromise;
    }

    function _toast(text) {
        let el = document.getElementById("pbt-quick-pdf-toast");
        if (!text) {
            if (el) el.remove();
            return;
        }
        if (!el) {
            el = document.createElement("div");
            el.id = "pbt-quick-pdf-toast";
            el.className = "no-print d-print-none";
            el.setAttribute("role", "status");
            el.style.cssText = "position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:2000;" +
                "background:#0f172a;color:#fff;padding:10px 18px;border-radius:999px;font-weight:700;" +
                "font-size:14px;box-shadow:0 10px 30px rgba(15,23,42,.35);";
            document.body.appendChild(el);
        }
        el.textContent = text;
    }

    function _safeName(text) {
        const base = String(text || "PhieuBaiTap")
            .replace(/đ/g, "d").replace(/Đ/g, "D")
            .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            .replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
        return (base || "PhieuBaiTap").slice(0, 80);
    }

    function visibleSheets(onlyBatch) {
        const wrapper = document.getElementById("a4-sheets-wrapper");
        if (!wrapper) return [];
        const selector = onlyBatch ? ":scope > .sheet.batch-pack-sheet" : ":scope > .sheet:not(.batch-pack-sheet)";
        return Array.from(wrapper.querySelectorAll(selector)).filter(function (s) {
            return getComputedStyle(s).display !== "none" && s.offsetHeight > 0;
        });
    }

    // Bản sao dùng để chụp: bỏ CSS zoom (html2canvas không hỗ trợ zoom), hiện hình chìm như bản in.
    function _prepareClone(doc) {
        const isVip = document.body.classList.contains("is-vip-user");
        doc.querySelectorAll(".a4-body").forEach(function (b) { b.style.zoom = "1"; });
        doc.querySelectorAll(".a4-free-watermark").forEach(function (w) {
            w.style.display = isVip ? "none" : "inline";
        });
        doc.querySelectorAll(".sheet").forEach(function (s) {
            s.style.boxShadow = "none";
            s.style.margin = "0";
        });
    }

    async function _sheetToImage(sheet, scale) {
        const canvas = await window.html2canvas(sheet, {
            scale: scale,
            useCORS: true,
            logging: false,
            backgroundColor: "#ffffff",
            scrollX: -window.scrollX,
            scrollY: -window.scrollY,
            windowWidth: document.documentElement.scrollWidth,
            windowHeight: document.documentElement.scrollHeight,
            ignoreElements: function (node) {
                return !!(node.matches && node.matches(SKIP_SELECTOR));
            },
            onclone: _prepareClone,
        });
        return { data: canvas.toDataURL("image/jpeg", 0.92), w: canvas.width, h: canvas.height };
    }

    // Đặt ảnh tờ phiếu vào đúng 1 trang A4: tờ chuẩn phủ kín trang; tờ dài hơn thì thu nhỏ vừa trang.
    function _placeOnPage(pdf, img) {
        if (!img || !img.w || !img.h) return;
        let w = PAGE_W;
        let h = PAGE_W * img.h / img.w;
        if (h > PAGE_H) {
            h = PAGE_H;
            w = PAGE_H * img.w / img.h;
        }
        pdf.addImage(img.data, "JPEG", (PAGE_W - w) / 2, 0, w, h, undefined, "FAST");
    }

    async function buildPdf(sheets, onProgress) {
        await loadLibs();
        if (document.fonts && document.fonts.ready) await document.fonts.ready;
        const JsPDF = window.jspdf && window.jspdf.jsPDF;
        if (!JsPDF || typeof window.html2canvas !== "function") throw new Error("Thiếu thư viện tạo PDF");
        const pdf = new JsPDF({ unit: "mm", format: "a4", orientation: "portrait", compress: true });
        const scale = sheets.length > 4 ? 1.6 : 2;
        for (let i = 0; i < sheets.length; i++) {
            if (onProgress) onProgress(i + 1, sheets.length);
            if (i > 0) pdf.addPage("a4", "portrait");
            _placeOnPage(pdf, await _sheetToImage(sheets[i], scale));
        }
        return pdf;
    }

    function _beforeCapture() {
        if (window.PBTGuard && typeof window.PBTGuard.authorizePrint === "function") window.PBTGuard.authorizePrint();
        if (typeof window.ensureFreeWatermarkIntegrity === "function") window.ensureFreeWatermarkIntegrity(true);
        if (typeof window.resetA4ScaleForPrint === "function") window.resetA4ScaleForPrint();
    }

    function _afterCapture() {
        if (window.PBTGuard && typeof window.PBTGuard.revokePrint === "function") window.PBTGuard.revokePrint();
        if (typeof window.scaleA4ForMobile === "function") setTimeout(window.scaleA4ForMobile, 50);
    }

    async function downloadSheets(sheets, filename) {
        const list = Array.from(sheets || []).filter(function (s) { return s && s.offsetHeight > 0; });
        if (!list.length) throw new Error("Không có tờ phiếu nào để tải");
        if (_busy) return;
        _busy = true;
        _beforeCapture();
        try {
            _toast("Đang tạo file PDF...");
            const pdf = await buildPdf(list, function (i, n) {
                _toast(n > 1 ? `Đang tạo file PDF... trang ${i}/${n}` : "Đang tạo file PDF...");
            });
            pdf.save(filename || "PhieuBaiTap.pdf");
            _toast("Đã tải xong file PDF ✓");
            setTimeout(function () { _toast(""); }, 2500);
        } catch (err) {
            _toast("");
            alert("Chưa tạo được file PDF. Thầy cô vui lòng dùng nút \"In / Lưu PDF\" và chọn \"Lưu dưới dạng PDF\".");
            throw err;
        } finally {
            _busy = false;
            _afterCapture();
        }
    }

    function downloadCurrent() {
        const title = (typeof CURRENT_TITLE === "string" && CURRENT_TITLE)
            || document.querySelector(".sheet .ws-title")?.innerText || "PhieuBaiTap";
        const code = String(window.__activeExamCode || "101");
        return downloadSheets(visibleSheets(false), `PhieuBaiTap_${_safeName(title)}_Ma_${code}.pdf`);
    }

    window.PBTQuickPdf = {
        loadLibs: loadLibs,
        buildPdf: buildPdf,
        visibleSheets: visibleSheets,
        downloadSheets: downloadSheets,
        downloadCurrent: downloadCurrent,
        safeName: _safeName,
    };
})();
