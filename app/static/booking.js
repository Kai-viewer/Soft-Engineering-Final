(function() {
    const root = document.querySelector("[data-equipment-availability-root]");
    const form = document.getElementById("booking-form");
    const modal = document.getElementById("booking-modal");
    const dateInput = document.getElementById("booking-date");
    const startInput = document.getElementById("start-time");
    const endInput = document.getElementById("end-time");
    const weekDateInput = document.getElementById("week-date");
    const weekDateDisplay = document.getElementById("week-date-display");

    function updateWeekDateWeekday() {
        if (!weekDateInput || !weekDateDisplay) return;
        if (!weekDateInput.value) {
            weekDateDisplay.value = "";
            return;
        }
        const [year, month, day] = weekDateInput.value.split("-").map(Number);
        const weekday = ["日", "一", "二", "三", "四", "五", "六"][new Date(year, month - 1, day).getDay()];
        weekDateDisplay.value = `${month}/${day}(${weekday})`;
    }

    if (weekDateInput) {
        updateWeekDateWeekday();
        weekDateInput.addEventListener("change", updateWeekDateWeekday);
    }

    function showValidationMessage(message) {
        const modalError = document.getElementById("booking-modal-error");
        if (modalError) {
            modalError.textContent = message;
            modalError.hidden = false;
        } else {
            alert(message);
        }
    }

    function validateRow(row) {
        const check = row.querySelector("[data-qty-check]");
        const input = row.querySelector("[data-qty-input]");
        const warning = row.querySelector("[data-row-warning]");
        if (!check || !input || !warning) return true;

        const remaining = parseInt(row.dataset.remaining || row.dataset.total || "0", 10);
        const raw = input.value.trim();
        const qty = raw === "" ? 0 : Number(raw);
        let message = "";

        if (check.checked) {
            if (remaining <= 0) {
                message = "該時段已借完，最多借用 0 個";
            } else if (!Number.isInteger(qty) || qty < 1) {
                message = "請輸入至少 1 個（最多借用 " + remaining + " 個）";
            } else if (qty > remaining) {
                message = "最多借用 " + remaining + " 個";
            }
        } else if (Number.isInteger(qty) && qty > remaining) {
            message = "最多借用 " + remaining + " 個";
        }

        warning.textContent = message;
        warning.hidden = !message;
        return !message;
    }

    if (root && form) {
        root.querySelectorAll(".equipment-item-row[data-equipment-id]").forEach(function(row) {
            const check = row.querySelector("[data-qty-check]");
            const input = row.querySelector("[data-qty-input]");
            if (!check || !input) return;

            check.addEventListener("change", function() {
                const remaining = parseInt(row.dataset.remaining || row.dataset.total || "0", 10);
                const current = Number(input.value || "0");
                if (check.checked) {
                    if (remaining > 0 && (!Number.isInteger(current) || current < 1)) input.value = "1";
                } else {
                    input.value = "0";
                }
                validateRow(row);
            });

            input.addEventListener("input", function() {
                const value = Number(input.value || "0");
                if (value > 0) check.checked = true;
                else if (!input.value || value <= 0) check.checked = false;
                validateRow(row);
            });
            validateRow(row);
        });

        async function refreshAvailability() {
            const bookingDate = dateInput ? dateInput.value : "";
            const startTime = startInput ? startInput.value : "";
            const endTime = endInput ? endInput.value : "";
            if (!bookingDate || !startTime || !endTime || startTime >= endTime) return;

            const params = new URLSearchParams({booking_date: bookingDate, start_time: startTime, end_time: endTime});
            try {
                const response = await fetch("/bookings/equipment-availability?" + params.toString());
                if (!response.ok) return;
                const data = await response.json();
                if (!data.items) return;
                data.items.forEach(function(item) {
                    if (item.mandatory) return;
                    const row = root.querySelector('.equipment-item-row[data-equipment-id="' + item.id + '"]');
                    if (!row) return;
                    const input = row.querySelector("[data-qty-input]");
                    row.dataset.remaining = String(item.remaining_quantity);
                    if (input) {
                        input.max = String(item.remaining_quantity);
                        input.title = "最多借用 " + item.remaining_quantity + " 個";
                    }
                    validateRow(row);
                });
            } catch (_error) {
            }
        }

        [dateInput, startInput, endInput].forEach(input => {
            if (input) input.addEventListener("change", refreshAvailability);
        });
        refreshAvailability();

        form.addEventListener("submit", function(event) {
            const bookingDate = dateInput ? dateInput.value : "";
            const start = startInput ? startInput.value : "";
            const end = endInput ? endInput.value : "";
            const today = root.dataset.today || "";
            if (bookingDate && today && bookingDate < today) {
                event.preventDefault();
                showValidationMessage("不能申請今日以前的日期");
                return;
            }
            if (start && end && start >= end) {
                event.preventDefault();
                showValidationMessage("結束時間必須晚於開始時間");
                return;
            }
            if (bookingDate === today && start) {
                const now = new Date();
                const currentTime = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
                if (start <= currentTime) {
                    event.preventDefault();
                    showValidationMessage("不能申請已過去的時段");
                    return;
                }
            }

            let firstInvalidInput = null;
            root.querySelectorAll(".equipment-item-row[data-equipment-id]").forEach(function(row) {
                if (!validateRow(row) && !firstInvalidInput) firstInvalidInput = row.querySelector("[data-qty-input]");
            });
            if (firstInvalidInput) {
                event.preventDefault();
                firstInvalidInput.focus();
            }
        });
    }

    if (modal) {
        const openButton = document.querySelector("[data-open-booking-modal]");
        const closeButtons = modal.querySelectorAll("[data-close-booking-modal]");
        const errorBox = document.getElementById("booking-modal-error");
        const confirmationModal = document.getElementById("booking-confirm-modal");
        const confirmationPeriod = document.getElementById("booking-confirm-period");
        const confirmationEquipment = document.getElementById("booking-confirm-equipment");
        let confirmationAccepted = false;

        function closeConfirmation() {
            if (!confirmationModal) return;
            confirmationModal.classList.remove("show");
            confirmationModal.setAttribute("aria-hidden", "true");
            const submitButton = form.querySelector("button[type='submit']");
            if (submitButton) submitButton.focus();
        }

        function updateConfirmation() {
            if (!confirmationModal || !confirmationPeriod || !confirmationEquipment) return false;
            const bookingParts = dateInput && dateInput.value ? dateInput.value.split("-").map(Number) : [];
            const monthDay = bookingParts.length ? `${bookingParts[1]}/${bookingParts[2]}` : "";
            const weekday = bookingParts.length
                ? ["日", "一", "二", "三", "四", "五", "六"][new Date(bookingParts[0], bookingParts[1] - 1, bookingParts[2]).getDay()]
                : "";
            const start = startInput ? startInput.value : "";
            const end = endInput ? endInput.value : "";
            confirmationPeriod.textContent = `${monthDay}(${weekday}) ${start}～${end}`;
            confirmationEquipment.replaceChildren();
            form.querySelectorAll(".equipment-item-row").forEach(function(row) {
                const checkbox = row.querySelector("input[type='checkbox']");
                if (!checkbox || !checkbox.checked) return;
                const name = row.querySelector(".equipment-name");
                const qtyInput = row.querySelector("[data-qty-input]");
                const fixedQty = row.querySelector("input[type='hidden'][name^='qty_']");
                const quantity = qtyInput ? qtyInput.value : fixedQty ? fixedQty.value : "1";
                const item = document.createElement("li");
                item.textContent = `${name ? name.textContent.trim() : "設備"} × ${quantity}`;
                confirmationEquipment.appendChild(item);
            });
            if (!confirmationEquipment.children.length) {
                const item = document.createElement("li");
                item.textContent = "未選擇設備";
                confirmationEquipment.appendChild(item);
            }
            confirmationModal.classList.add("show");
            confirmationModal.setAttribute("aria-hidden", "false");
            const backButton = confirmationModal.querySelector("[data-cancel-booking-confirm]");
            if (backButton) backButton.focus();
            return true;
        }

        function openModal() {
            modal.classList.add("show");
            modal.setAttribute("aria-hidden", "false");
            document.body.classList.add("modal-open");
            if (dateInput) dateInput.focus();
        }
        function closeModal() {
            modal.classList.remove("show");
            modal.setAttribute("aria-hidden", "true");
            document.body.classList.remove("modal-open");
        }

        if (openButton) openButton.addEventListener("click", openModal);
        closeButtons.forEach(button => button.addEventListener("click", closeModal));
        modal.addEventListener("click", event => {
            if (event.target === modal) closeModal();
        });
        document.addEventListener("keydown", event => {
            if (event.key !== "Escape") return;
            if (confirmationModal && confirmationModal.classList.contains("show")) closeConfirmation();
            else closeModal();
        });

        if (form) {
            form.addEventListener("submit", async function(event) {
                if (event.defaultPrevented) return;
                event.preventDefault();
                if (!confirmationAccepted) {
                    if (!updateConfirmation()) {
                        if (errorBox) {
                            errorBox.textContent = "確認視窗載入失敗，請重新整理頁面。";
                            errorBox.hidden = false;
                        }
                        return;
                    }
                    return;
                }
                confirmationAccepted = false;
                if (!errorBox) return;

                const submitButton = form.querySelector("button[type='submit']");
                errorBox.hidden = true;
                errorBox.textContent = "";
                if (submitButton) submitButton.disabled = true;
                try {
                    const response = await fetch(form.action, {
                        method: "POST",
                        body: new FormData(form),
                        headers: {"X-Requested-With": "XMLHttpRequest"},
                    });
                    const result = await response.json().catch(() => ({}));
                    if (!response.ok) {
                        const detail = Array.isArray(result.detail) ? result.detail.map(item => item.msg).join("、") : result.detail;
                        errorBox.textContent = result.error || detail || "送出失敗，請檢查資料後再試一次。";
                        errorBox.hidden = false;
                        errorBox.scrollIntoView({block: "nearest"});
                        return;
                    }
                    window.location.assign(result.redirect_url);
                } catch (_error) {
                    errorBox.textContent = "目前無法送出，請確認網路連線後再試一次。";
                    errorBox.hidden = false;
                } finally {
                    if (submitButton) submitButton.disabled = false;
                }
            });
            const confirmSubmit = confirmationModal && confirmationModal.querySelector("[data-confirm-booking-submit]");
            const confirmCancel = confirmationModal && confirmationModal.querySelector("[data-cancel-booking-confirm]");
            if (confirmSubmit) confirmSubmit.addEventListener("click", function() {
                confirmationAccepted = true;
                closeConfirmation();
                form.requestSubmit();
            });
            if (confirmCancel) confirmCancel.addEventListener("click", closeConfirmation);
            if (confirmationModal) confirmationModal.addEventListener("click", function(event) {
                if (event.target === confirmationModal) closeConfirmation();
            });
            form.addEventListener("input", function() {
                if (!errorBox) return;
                errorBox.hidden = true;
                errorBox.textContent = "";
            });
        }
    }

    const detailModal = document.getElementById("booking-details-modal");
    if (detailModal) {
        const detailFields = {
            room: detailModal.querySelector("[data-detail-room]"),
            applicant: detailModal.querySelector("[data-detail-applicant]"),
            email: detailModal.querySelector("[data-detail-email]"),
            period: detailModal.querySelector("[data-detail-period]"),
            status: detailModal.querySelector("[data-detail-status]"),
            equipment: detailModal.querySelector("[data-detail-equipment]"),
            purpose: detailModal.querySelector("[data-detail-purpose]"),
            reviewer: detailModal.querySelector("[data-detail-reviewer]"),
            reviewNote: detailModal.querySelector("[data-detail-review-note]"),
        };
        const reviewLink = detailModal.querySelector("[data-admin-review-link]");

        function openDetails(block) {
            Object.keys(detailFields).forEach(function(key) {
                const field = detailFields[key];
                if (field) field.textContent = block.dataset[key] || "無";
            });

            if (reviewLink) {
                const status = block.dataset.statusSlug === "pending" ? "pending" : "all";
                const params = new URLSearchParams({
                    status: status,
                    room_id: block.dataset.roomId || "",
                    week: block.dataset.bookingDate || "",
                });
                reviewLink.href = "/bookings/admin?" + params.toString();
            }

            detailModal.classList.add("show");
            detailModal.setAttribute("aria-hidden", "false");
            document.body.classList.add("modal-open");
            const closeButton = detailModal.querySelector("[data-close-booking-details]");
            if (closeButton) closeButton.focus();
        }

        function closeDetails() {
            detailModal.classList.remove("show");
            detailModal.setAttribute("aria-hidden", "true");
            document.body.classList.remove("modal-open");
        }

        document.querySelectorAll("[data-booking-details]").forEach(function(block) {
            block.addEventListener("click", function() { openDetails(block); });
            block.addEventListener("keydown", function(event) {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openDetails(block);
                }
            });
        });
        detailModal.querySelectorAll("[data-close-booking-details]").forEach(button => button.addEventListener("click", closeDetails));
        detailModal.addEventListener("click", function(event) {
            if (event.target === detailModal) closeDetails();
        });
        document.addEventListener("keydown", function(event) {
            if (event.key === "Escape") closeDetails();
        });
    }
})();
