/* ==========================================================================
   MOBILE-NATIVE EXAM & WORKSHEET PLAYER JS (`static/js/mobile-exam.js`)
   - Tự động chuyển sang bố cục Thẻ Chạm Điện Thoại (Touch Cards) khi màn hình < 768px
   - Hỗ trợ:
     1. Chế độ Từng phần (Stepper Mode - SurveyJS/Moodle style) & Cuộn thẻ (Card Feed)
     2. Chạm chọn đáp án Nối cột (Tap-to-Match - H5P style)
     3. Chạm điền từ gợi ý (Tap-to-Fill Word Bank)
     4. Chạm ghép từ thành câu (Duolingo Tap-Word-Chips Builder)
   ========================================================================== */
(function () {
    "use strict";

    function syncBodyMobileClass(forceMobile) {
        const isSmall = window.innerWidth < 768 || Boolean(forceMobile);
        document.body.classList.toggle("is-mobile-exam-layout", isSmall);
        return isSmall;
    }

    function pickMobileMatch(btnEl, qId, letter) {
        const card = btnEl.closest(".mob-match-card");
        if (card) {
            card.querySelectorAll(".mob-match-opt-btn").forEach(function (b) {
                b.classList.remove("is-picked");
            });
            btnEl.classList.add("is-picked");
        }
        const sel = document.querySelector(
            'select.er-ans-inp[data-q-sec="matching"][data-q-id="' + qId + '"]'
        );
        if (sel && !sel.disabled) {
            sel.value = letter;
            sel.dispatchEvent(new Event("change", { bubbles: true }));
        }
    }

    function tapWordBankChip(chipEl, qId, word) {
        const inp = document.querySelector(
            'input.er-ans-inp[data-q-sec="fill"][data-q-id="' + qId + '"], ' +
            'input.student-ans-input[data-q-sec="fill"][data-q-id="' + qId + '"]'
        );
        if (!inp || inp.disabled) return;
        inp.value = word;
        const wrap = chipEl.closest(".mob-wordbank-chips");
        if (wrap) {
            wrap.querySelectorAll(".mob-wb-chip").forEach(function (c) {
                c.classList.toggle("is-used", c === chipEl);
            });
        }
        inp.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function tapScrambleToken(chipEl, qId) {
        const inp = document.querySelector(
            'input.er-ans-inp[data-q-sec="scramble"][data-q-id="' + qId + '"], ' +
            'input.student-ans-input[data-q-sec="scramble"][data-q-id="' + qId + '"]'
        );
        if (!inp || inp.disabled) return;
        const token = (chipEl.dataset.token || "").trim();
        if (!token) return;

        let cur = (inp.value || "").trim();
        if (chipEl.classList.contains("is-picked")) {
            chipEl.classList.remove("is-picked");
            // Rebuild from remaining picked chips in order
            const container = chipEl.closest(".mob-scram-tokens");
            const ordered = container ? (container.dataset.pickedOrder || "").split("|").filter(Boolean) : [];
            const idx = ordered.indexOf(chipEl.dataset.tokenIdx);
            if (idx !== -1) ordered.splice(idx, 1);
            if (container) container.dataset.pickedOrder = ordered.join("|");
            inp.value = buildSentenceFromChipIndices(container, ordered);
        } else {
            chipEl.classList.add("is-picked");
            const container = chipEl.closest(".mob-scram-tokens");
            const ordered = container ? (container.dataset.pickedOrder || "").split("|").filter(Boolean) : [];
            ordered.push(chipEl.dataset.tokenIdx);
            if (container) container.dataset.pickedOrder = ordered.join("|");
            inp.value = buildSentenceFromChipIndices(container, ordered);
        }
        inp.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function buildSentenceFromChipIndices(container, indices) {
        if (!container || !indices.length) return "";
        const tokens = [];
        indices.forEach(function (idxStr) {
            const btn = container.querySelector('.mob-scram-chip[data-token-idx="' + idxStr + '"]');
            if (btn && btn.dataset.token) tokens.push(btn.dataset.token.trim());
        });
        let out = "";
        tokens.forEach(function (tk) {
            if ([".", "?", "!", ","].indexOf(tk) !== -1) {
                out = out.trimEnd() + tk;
            } else {
                out = (out ? out + " " : "") + tk;
            }
        });
        return out.trim();
    }

    function clearScrambleInput(qId) {
        const inp = document.querySelector(
            'input.er-ans-inp[data-q-sec="scramble"][data-q-id="' + qId + '"], ' +
            'input.student-ans-input[data-q-sec="scramble"][data-q-id="' + qId + '"]'
        );
        if (!inp || inp.disabled) return;
        inp.value = "";
        const container = document.querySelector('.mob-scram-tokens[data-q-id="' + qId + '"]');
        if (container) {
            container.dataset.pickedOrder = "";
            container.querySelectorAll(".mob-scram-chip").forEach(function (c) {
                c.classList.remove("is-picked");
            });
        }
        inp.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function initScrambleTokenBuilders() {
        document.querySelectorAll(".mob-scram-tokens[data-raw-scrambled]").forEach(function (box) {
            if (box.dataset.initialized === "1") return;
            box.dataset.initialized = "1";
            const raw = box.dataset.rawScrambled || "";
            const qId = box.dataset.qId || "";
            const parts = raw.split("/").map(function (s) { return s.trim(); }).filter(Boolean);
            box.innerHTML = "";
            parts.forEach(function (tk, i) {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "mob-scram-chip";
                btn.dataset.token = tk;
                btn.dataset.tokenIdx = String(i);
                btn.textContent = tk;
                btn.addEventListener("click", function () {
                    tapScrambleToken(btn, qId);
                });
                box.appendChild(btn);
            });
            const clearBtn = document.createElement("button");
            clearBtn.type = "button";
            clearBtn.className = "mob-scram-clear-btn ms-auto";
            clearBtn.innerHTML = "↺ Xóa làm lại";
            clearBtn.addEventListener("click", function () {
                clearScrambleInput(qId);
            });
            box.appendChild(clearBtn);
        });
    }

    window.addEventListener("DOMContentLoaded", function () {
        syncBodyMobileClass(false);
        initScrambleTokenBuilders();
    });
    window.addEventListener("resize", function () {
        syncBodyMobileClass(false);
    });

    window.PBTMobileExam = {
        syncBodyMobileClass: syncBodyMobileClass,
        pickMobileMatch: pickMobileMatch,
        tapWordBankChip: tapWordBankChip,
        tapScrambleToken: tapScrambleToken,
        clearScrambleInput: clearScrambleInput,
        initScrambleTokenBuilders: initScrambleTokenBuilders,
    };
})();
