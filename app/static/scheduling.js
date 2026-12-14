const grid = document.querySelector("[data-first-minute]");
const feedback = document.querySelector("#schedule-feedback");

function showFeedback(message, isError) {
  if (!feedback) return;
  feedback.hidden = false;
  feedback.textContent = message;
  feedback.classList.remove("schedule-feedback-error", "schedule-feedback-out");
  void feedback.offsetWidth;
  if (isError) feedback.classList.add("schedule-feedback-error");
}

function hideFeedbackLater() {
  if (!feedback || feedback.hidden) return;
  setTimeout(() => feedback.classList.add("schedule-feedback-out"), 2500);
  setTimeout(() => { feedback.hidden = true; }, 2900);
}

if (feedback && !feedback.hidden) hideFeedbackLater();

if (grid) {
  const firstMinute = Number(grid.dataset.firstMinute);
  const lastMinute = Number(grid.dataset.lastMinute);

  // Red line at the current Taipei time on today's column.
  const todayTrack = grid.querySelector('[data-day="' + grid.dataset.today + '"]');
  if (todayTrack) {
    const nowLine = document.createElement("div");
    nowLine.className = "schedule-now";
    nowLine.setAttribute("aria-hidden", "true");
    const taipeiClock = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Taipei", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    });
    function placeNowLine() {
      const [hour, minute] = taipeiClock.format(new Date()).split(":").map(Number);
      const now = hour * 60 + minute;
      if (now < firstMinute || now > lastMinute) {
        nowLine.remove();
        return;
      }
      nowLine.style.setProperty("--start", now - firstMinute);
      if (!nowLine.parentElement) todayTrack.append(nowLine);
    }
    placeNowLine();
    setInterval(placeNowLine, 60000);
  }
}

if (grid && grid.hasAttribute("data-schedule-grid")) {
  const firstMinute = Number(grid.dataset.firstMinute);
  const lastMinute = Number(grid.dataset.lastMinute);
  const periodStarts = Array.from(grid.querySelectorAll("[data-period-start]"),
    (period) => Number(period.dataset.periodStart));
  const preview = document.createElement("div");
  preview.className = "schedule-drop-preview";
  preview.setAttribute("aria-hidden", "true");
  const bar = document.querySelector("[data-edit-bar]");
  const barText = bar && bar.querySelector("[data-edit-count]");
  const saveButton = bar && bar.querySelector("[data-edit-save]");
  const cancelButton = bar && bar.querySelector("[data-edit-cancel]");

  let drag = null;
  let saving = false;
  let editing = false;
  // courseId -> { event, originalStart, originalEnd, startsAt, from: {track, style} }
  const staged = new Map();

  function clearTarget() {
    grid.querySelectorAll(".schedule-drop-target").forEach((track) => track.classList.remove("schedule-drop-target"));
  }

  function clearDrag() {
    if (drag) drag.event.classList.remove("schedule-dragging");
    drag = null;
    preview.remove();
    clearTarget();
  }

  function targetAt(pointer) {
    const track = pointer.target.closest("[data-day]");
    if (!drag || !track) return null;
    const bounds = track.getBoundingClientRect();
    const minuteAtPointer = firstMinute +
      (pointer.clientY - bounds.top) / bounds.height * (lastMinute - firstMinute);
    const desired = minuteAtPointer - drag.grabOffset;
    const starts = periodStarts.slice(0, periodStarts.length - drag.periodCount + 1);
    const minute = starts.reduce((nearest, start) =>
      Math.abs(start - desired) < Math.abs(nearest - desired) ? start : nearest);
    return { track, minute };
  }

  function clock(minute) {
    const hour = String(Math.floor(minute / 60)).padStart(2, "0");
    return hour + ":" + String(minute % 60).padStart(2, "0");
  }

  function startAt(day, minute) {
    // Perform wall-clock arithmetic in UTC to avoid the browser's time zone.
    const wallClock = new Date(day + "T00:00:00Z");
    wallClock.setUTCMinutes(minute);
    return wallClock.toISOString().slice(0, 19);
  }

  function setEditing(on) {
    editing = on;
    grid.classList.toggle("schedule-editing", on);
    if (bar) bar.hidden = !on;
    grid.querySelectorAll("[data-course-id]").forEach((event) => {
      event.draggable = on;
    });
  }

  function updateBar() {
    if (!bar) return;
    const count = staged.size;
    barText.textContent = count
      ? "編輯模式：已調整 " + count + " 堂課，按「儲存」才會真的更新。"
      : "編輯模式：所有課程都可以拖曳，調整完請按「儲存」。";
    saveButton.disabled = saving || count === 0;
  }

  function restoreAll() {
    staged.forEach((item) => {
      item.event.classList.remove("schedule-staged");
      item.from.track.append(item.event);
      item.event.style.cssText = item.from.style;
      item.event.dataset.startMinute = item.from.startMinute;
    });
    staged.clear();
  }

  function enterEditing() {
    if (!editing) {
      setEditing(true);
      updateBar();
    }
  }

  // The week is read-only until the admin presses "編輯時間表" or starts dragging.
  const editButton = document.querySelector("[data-edit-start]");
  if (editButton) editButton.addEventListener("click", () => { enterEditing(); editButton.hidden = true; });

  grid.addEventListener("pointerdown", (pointer) => {
    // Pressing on a course is the first step of a drag: switch the whole table to edit mode.
    if (!editing && !saving && pointer.target.closest("[data-course-id]") && !pointer.target.closest("a")) {
      enterEditing();
      if (editButton) editButton.hidden = true;
    }
  });

  grid.addEventListener("dragstart", (pointer) => {
    const event = pointer.target.closest("[data-course-id]");
    if (!event || saving || !pointer.dataTransfer) {
      pointer.preventDefault();
      return;
    }
    if (!editing) {
      enterEditing();
      if (editButton) editButton.hidden = true;
    }
    const track = event.closest("[data-day]");
    const bounds = track.getBoundingClientRect();
    const minuteAtPointer = firstMinute +
      (pointer.clientY - bounds.top) / bounds.height * (lastMinute - firstMinute);
    const grabOffset = Math.max(0, minuteAtPointer - Number(event.dataset.startMinute));
    drag = { event, grabOffset, periodCount: Number(event.dataset.periodCount) };
    // Wait one frame so the browser's drag image keeps the normal look.
    requestAnimationFrame(() => event.classList.add("schedule-dragging"));
    pointer.dataTransfer.effectAllowed = "move";
    pointer.dataTransfer.setData("text/plain", event.dataset.courseId);
  });

  grid.addEventListener("dragover", (pointer) => {
    const destination = targetAt(pointer);
    if (!destination) {
      preview.remove();
      clearTarget();
      return;
    }
    pointer.preventDefault();
    pointer.dataTransfer.dropEffect = "move";
    preview.style.setProperty("--start", destination.minute - firstMinute);
    preview.textContent = clock(destination.minute);
    if (preview.parentElement !== destination.track) {
      clearTarget();
      destination.track.classList.add("schedule-drop-target");
      destination.track.append(preview);
    }
  });

  grid.addEventListener("dragend", clearDrag);

  grid.addEventListener("drop", (pointer) => {
    const destination = targetAt(pointer);
    if (!destination) return;
    pointer.preventDefault();
    const event = drag.event;
    const { courseId, originalStart, originalEnd } = event.dataset;
    const startsAt = startAt(destination.track.dataset.day, destination.minute);
    clearDrag();
    // Only stage the move on the page; nothing is sent until 儲存 is pressed.
    let item = staged.get(courseId);
    if (!item) {
      item = {
        event, originalStart, originalEnd,
        from: { track: event.closest("[data-day]"), style: event.style.cssText, startMinute: event.dataset.startMinute },
      };
    }
    if (startsAt === originalStart) {
      if (staged.has(courseId)) {
        event.classList.remove("schedule-staged");
        item.from.track.append(event);
        event.style.cssText = item.from.style;
        staged.delete(courseId);
      }
      updateBar();
      return;
    }
    item.startsAt = startsAt;
    staged.set(courseId, item);
    event.classList.add("schedule-staged");
    event.style.setProperty("--start", destination.minute - firstMinute);
    event.style.setProperty("--lane", 0);
    event.style.setProperty("--lanes", 1);
    event.dataset.startMinute = destination.minute;
    destination.track.append(event);
    updateBar();
  });

  async function save(force) {
    saving = true;
    updateBar();
    showFeedback("正在儲存課程時間…", false);
    const moves = Array.from(staged, ([courseId, item]) => ({
      course_id: Number(courseId), starts_at: item.startsAt,
      original_start: item.originalStart, original_end: item.originalEnd,
    }));
    try {
      const response = await fetch("/scheduling/courses/move-batch", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": grid.dataset.csrf },
        body: JSON.stringify({ moves, force }),
      });
      const result = await response.json().catch(() => ({}));
      if (response.status === 409 && result.conflict) {
        saving = false;
        updateBar();
        feedback.hidden = true;
        const again = await askConflict(result.detail);
        if (again) return save(true);
        return;
      }
      if (!response.ok) {
        throw new Error(typeof result.detail === "string" ? result.detail : "無法更新課程時間");
      }
      const url = new URL(window.location.href);
      url.searchParams.set("moved", "1");
      url.searchParams.delete("focus");
      window.location.assign(url);
    } catch (error) {
      showFeedback((error.message || "無法更新課程時間") + "。", true);
      saving = false;
      updateBar();
    }
  }

  function askConflict(message) {
    return new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "schedule-dialog-overlay";
      overlay.setAttribute("role", "alertdialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.innerHTML = '<div class="schedule-dialog"><h3>這個時段已經有借用了</h3><p></p>' +
        '<p>仍然要儲存嗎？確定後衝突的借用會列入「借用衝突名單」，由管理員決定通過或不通過。</p>' +
        '<div class="schedule-actions"><button type="button" data-yes>仍然儲存</button>' +
        '<button type="button" class="secondary" data-no>取消</button></div></div>';
      overlay.querySelector("p").textContent = message;
      const close = (answer) => { overlay.remove(); resolve(answer); };
      overlay.querySelector("[data-yes]").addEventListener("click", () => close(true));
      overlay.querySelector("[data-no]").addEventListener("click", () => close(false));
      document.body.append(overlay);
      overlay.querySelector("[data-no]").focus();
    });
  }

  if (saveButton) saveButton.addEventListener("click", () => { if (staged.size && !saving) save(false); });
  if (cancelButton) cancelButton.addEventListener("click", () => {
    restoreAll();
    setEditing(false);
    if (editButton) editButton.hidden = false;
    feedback.hidden = true;
  });
  window.addEventListener("beforeunload", (event) => {
    if (staged.size && !saving) { event.preventDefault(); event.returnValue = ""; }
  });
  setEditing(false);
}

// Period picker: combine date + start period + end period into the hidden starts_at / ends_at fields.
document.querySelectorAll("[data-period-picker]").forEach((picker) => {
  const day = picker.querySelector("[data-picker-day]");
  const from = picker.querySelector("[data-picker-from]");
  const to = picker.querySelector("[data-picker-to]");
  const start = picker.querySelector("[data-picker-start]");
  const end = picker.querySelector("[data-picker-end]");
  function sync() {
    start.value = day.value && from.value ? day.value + "T" + from.value : "";
    end.value = day.value && to.value ? day.value + "T" + to.value : "";
    start.dispatchEvent(new Event("input", { bubbles: true }));
  }
  [day, from, to].forEach((field) => field.addEventListener("change", sync));
  sync();
});

// Weekly repeat toggle and the booking-conflict confirmation on the course form.
const repeatToggle = document.querySelector("[data-repeat-toggle]");
const repeatWeeks = document.querySelector("[data-repeat-weeks]");
if (repeatToggle && repeatWeeks) {
  repeatToggle.addEventListener("change", () => { repeatWeeks.hidden = !repeatToggle.checked; });
}
const conflictDialog = document.querySelector("[data-conflict-dialog]");
if (conflictDialog) {
  const courseForm = conflictDialog.closest("form") || document.querySelector(".schedule-form");
  conflictDialog.querySelector("[data-conflict-force]").addEventListener("click", () => {
    courseForm.querySelector("[data-force-field]").value = "1";
    courseForm.requestSubmit();
  });
  conflictDialog.querySelector("[data-conflict-cancel]").addEventListener("click", () => conflictDialog.remove());
  conflictDialog.querySelector("[data-conflict-cancel]").focus();
}

// Inline editing on the course list.
document.querySelectorAll("[data-edit-toggle]").forEach((button) => {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  function setOpen(open) {
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    button.closest("tr").classList.toggle("is-open", open);
  }
  button.addEventListener("click", () => setOpen(panel.hidden));
  panel.querySelectorAll("[data-edit-close]").forEach((close) =>
    close.addEventListener("click", () => { setOpen(false); button.focus(); }));
});

// Course form: show the length of the class while typing the times.
const durationHint = document.querySelector("[data-duration]");
const startsInput = document.querySelector("#starts-at");
const endsInput = document.querySelector("#ends-at");

if (durationHint && startsInput && endsInput) {
  function updateDuration() {
    const start = new Date(startsInput.value);
    const end = new Date(endsInput.value);
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
      durationHint.hidden = true;
      return;
    }
    const minutes = Math.round((end - start) / 60000);
    const wasBad = durationHint.classList.contains("schedule-duration-bad");
    durationHint.hidden = false;
    if (minutes <= 0) {
      durationHint.textContent = "下課時間早於開課時間，請確認日期與上午／下午（AM／PM）。";
      if (!wasBad) {
        durationHint.classList.remove("schedule-duration-bad");
        void durationHint.offsetWidth;
        durationHint.classList.add("schedule-duration-bad");
      }
      return;
    }
    durationHint.classList.remove("schedule-duration-bad");
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    let text = "課程長度：";
    if (hours) text += hours + " 小時";
    if (rest) text += (hours ? " " : "") + rest + " 分鐘";
    durationHint.textContent = text;
  }
  startsInput.addEventListener("input", updateDuration);
  endsInput.addEventListener("input", updateDuration);
  updateDuration();
}
