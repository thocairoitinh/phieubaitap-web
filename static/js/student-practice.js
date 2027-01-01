/* ==========================================================================
   PHIEUBAITAP.NET — STUDENT PRACTICE & ZERO-LEAKAGE SERVER ANSWER CHECKER
   - Thu thập bài làm học sinh từ <input class="student-ans-input"> & MCQ lựa chọn.
   - Chấm điểm hoàn toàn phía Backend qua POST /api/v1/worksheets/check-answers.
   ========================================================================== */
(function () {
    "use strict";

    function pickStudentMcq(optEl) {
        const card = optEl.closest("[data-q-sec='mcq'][data-q-id]");
        if (!card) return;
        card.querySelectorAll(".student-mcq-opt").forEach(function (el) {
            el.classList.remove("is-picked", "is-ans-correct", "is-ans-wrong");
        });
        optEl.classList.add("is-picked");
        card.dataset.studentVal = optEl.dataset.optLetter || "";
    }

    function collectStudentAnswers() {
        const answers = { matching: {}, mcq: {}, fill: {}, scramble: {}, reading: {} };
        document.querySelectorAll(".student-ans-input[data-q-sec][data-q-id]").forEach(function (inp) {
            const sec = inp.dataset.qSec;
            const qid = inp.dataset.qId;
            if (answers[sec]) {
                answers[sec][qid] = (inp.value || "").trim();
            }
        });
        document.querySelectorAll("[data-q-sec='mcq'][data-q-id]").forEach(function (card) {
            const qid = card.dataset.qId;
            if (card.dataset.studentVal) {
                answers.mcq[qid] = card.dataset.studentVal;
            }
        });
        return answers;
    }

    async function submitStudentWorksheet(shortId, revealKeyOnly) {
        const btn = document.getElementById("btn-check-student-answers");
        const badge = document.getElementById("student-score-summary");
        if (btn) btn.disabled = true;
        try {
            const payload = {
                worksheet_id: shortId || "8f2a9",
                answers: collectStudentAnswers(),
                include_key: Boolean(revealKeyOnly),
            };
            const res = await fetch("/api/v1/worksheets/check-answers", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            let data = {};
            try { data = await res.json(); } catch (_e) { data = {}; }
            if (!res.ok || !data.ok) {
                if (badge) {
                    badge.textContent = data.detail || "Không thể kiểm tra đáp án lúc này.";
                    badge.className = "badge bg-red-lt text-red fw-bold px-3 py-2";
                }
                return data;
            }

            // Tô màu đúng / sai trên từng ô nhập và phương án trắc nghiệm
            const details = data.details || {};
            document.querySelectorAll(".student-ans-input[data-q-sec][data-q-id]").forEach(function (inp) {
                const secMap = details[inp.dataset.qSec] || {};
                const row = secMap[inp.dataset.qId];
                inp.classList.remove("is-ans-correct", "is-ans-wrong");
                if (!row) return;
                inp.classList.add(row.is_correct ? "is-ans-correct" : "is-ans-wrong");
                if (!row.is_correct && row.expected) {
                    inp.title = "Đáp án đúng: " + row.expected;
                } else {
                    inp.removeAttribute("title");
                }
            });

            document.querySelectorAll("[data-q-sec='mcq'][data-q-id]").forEach(function (card) {
                const row = (details.mcq || {})[card.dataset.qId];
                if (!row) return;
                card.querySelectorAll(".student-mcq-opt").forEach(function (opt) {
                    opt.classList.remove("is-ans-correct", "is-ans-wrong");
                    const letter = opt.dataset.optLetter;
                    if (letter === row.expected) {
                        opt.classList.add("is-ans-correct");
                    } else if (opt.classList.contains("is-picked") && !row.is_correct) {
                        opt.classList.add("is-ans-wrong");
                    }
                });
            });

            if (badge) {
                badge.textContent = `Kết quả: ${data.correct}/${data.total} câu đúng (${data.score_10}/10 điểm)`;
                badge.className = "badge bg-green text-white fw-bold px-3 py-2";
            }
            return data;
        } catch (_err) {
            if (badge) {
                badge.textContent = "Mất kết nối máy chủ chấm điểm. Vui lòng thử lại.";
                badge.className = "badge bg-red-lt text-red fw-bold px-3 py-2";
            }
            return { ok: false };
        } finally {
            if (btn) btn.disabled = false;
        }
    }

    window.PBTStudentPractice = {
        pickMcq: pickStudentMcq,
        submit: submitStudentWorksheet,
    };
})();

