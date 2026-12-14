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

  let drag = null;
  let saving = false;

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

  grid.addEventListener("dragstart", (pointer) => {
    const event = pointer.target.closest("[data-course-id]");
    if (!event || saving || !pointer.dataTransfer) {
      pointer.preventDefault();
      return;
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

  grid.addEventListener("drop", async (pointer) => {
    const destination = targetAt(pointer);
    if (!destination) return;
    pointer.preventDefault();
    const { courseId, originalStart, originalEnd } = drag.event.dataset;
    const startsAt = startAt(destination.track.dataset.day, destination.minute);
    clearDrag();
    if (startsAt === originalStart) return;

    saving = true;
    showFeedback("正在儲存課程時間…", false);
    try {
      const response = await fetch("/scheduling/courses/" + courseId + "/move", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": grid.dataset.csrf },
        body: JSON.stringify({ starts_at: startsAt, original_start: originalStart, original_end: originalEnd }),
      });
      if (!response.ok) {
        const result = await response.json();
        throw new Error(typeof result.detail === "string" ? result.detail : "無法更新課程時間");
      }
      const url = new URL(window.location.href);
      url.searchParams.set("moved", "1");
      url.searchParams.set("focus", courseId);
      window.location.assign(url);
    } catch (error) {
      showFeedback((error.message || "無法更新課程時間") + "。", true);
      saving = false;
    }
  });
}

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
