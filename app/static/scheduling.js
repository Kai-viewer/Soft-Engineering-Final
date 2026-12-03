const grid = document.querySelector("[data-schedule-grid]");
const feedback = document.querySelector("#schedule-feedback");

if (grid) {
  const firstMinute = Number(grid.dataset.firstHour) * 60;
  const lastMinute = Number(grid.dataset.lastHour) * 60;
  const preview = document.createElement("div");
  preview.className = "schedule-drop-preview";
  preview.setAttribute("aria-hidden", "true");

  let drag = null;
  let saving = false;

  function clearDrag() {
    if (drag) drag.event.classList.remove("schedule-dragging");
    drag = null;
    preview.remove();
  }

  function targetAt(pointer) {
    const track = pointer.target.closest("[data-day]");
    if (!drag || !track) return null;
    const bounds = track.getBoundingClientRect();
    const minuteAtPointer = firstMinute +
      (pointer.clientY - bounds.top) / bounds.height * (lastMinute - firstMinute);
    const snapped = Math.round((minuteAtPointer - drag.grabOffset) / 15) * 15;
    const minute = Math.max(firstMinute, Math.min(lastMinute - 15, snapped));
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
    drag = { event, grabOffset };
    event.classList.add("schedule-dragging");
    pointer.dataTransfer.effectAllowed = "move";
    pointer.dataTransfer.setData("text/plain", event.dataset.courseId);
  });

  grid.addEventListener("dragover", (pointer) => {
    const destination = targetAt(pointer);
    if (!destination) {
      preview.remove();
      return;
    }
    pointer.preventDefault();
    pointer.dataTransfer.dropEffect = "move";
    preview.style.setProperty("--start", destination.minute - firstMinute);
    preview.textContent = clock(destination.minute);
    if (preview.parentElement !== destination.track) destination.track.append(preview);
  });

  grid.addEventListener("dragend", clearDrag);

  grid.addEventListener("drop", async (pointer) => {
    const destination = targetAt(pointer);
    if (!destination) return;
    pointer.preventDefault();
    const { courseId, originalStart, originalEnd, segmentOffset } = drag.event.dataset;
    const startsAt = startAt(destination.track.dataset.day, destination.minute - Number(segmentOffset));
    clearDrag();
    if (startsAt === originalStart) return;

    saving = true;
    feedback.hidden = false;
    feedback.textContent = "正在儲存課程時間…";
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
      window.location.assign(url);
    } catch (error) {
      feedback.textContent = (error.message || "無法更新課程時間") + "。";
      saving = false;
    }
  });
}
