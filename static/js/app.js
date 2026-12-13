"use strict";
const $ = (s) => document.querySelector(s);
let flowChart = null, flowChart2 = null, utilChart = null, forecastChart = null;
const ACCENT = "#1f7aec", ACCENT_FILL = "rgba(31,122,236,.12)", INK = "#0f172a";
const CHART_ANIM = { duration: 700, easing: "easeOutQuart" };

/* ---------- sidebar toggle: rail on desktop, off-canvas on mobile ---------- */
$("#sidebar-toggle").addEventListener("click", () => {
  if (window.matchMedia("(max-width: 860px)").matches) {
    document.body.classList.toggle("nav-open");
  } else {
    document.body.classList.toggle("nav-collapsed");
  }
});
$("#nav-backdrop").addEventListener("click", () => document.body.classList.remove("nav-open"));

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    btn.classList.add("active");
    $("#view-" + btn.dataset.view).classList.add("active");
    document.body.classList.remove("nav-open");
    refresh();
  });
});

async function getJSON(url) { const r = await fetch(url); return r.json(); }

/* Animated number counter: eases from the last shown value to the new one. */
function animateNumber(el, to, suffix = "") {
  if (!el) return;
  const from = parseInt(el.dataset.v || "0", 10);
  el.dataset.v = to;
  if (from === to) { el.textContent = to + suffix; return; }
  const t0 = performance.now(), dur = 650;
  (function step(t) {
    const p = Math.min(1, (t - t0) / dur);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = Math.round(from + (to - from) * eased) + suffix;
    if (p < 1) requestAnimationFrame(step);
  })(t0);
}

function slotHTML(s) {
  const cls = s.occupied ? "occupied" : "free";
  const detail = s.occupied ? (s.plate ? "Plate " + s.plate : "Track " + s.track_id) : "Available";
  return `<div class="slot ${cls}">${s.slot_id}<small>${detail}</small></div>`;
}

function renderOverview(o) {
  animateNumber($("#stat-free"), o.free_slots, " / " + o.total_slots);
  animateNumber($("#stat-counted"), o.vehicles_counted);
  $("#stat-congestion").textContent = o.congestion_level;
  animateNumber($("#stat-events"), o.active_events);
}

async function refreshOverview() { renderOverview(await getJSON("/api/overview")); }

async function refreshSlots() {
  const slots = await getJSON("/api/slots");
  const html = slots.map(slotHTML).join("");
  $("#slot-map").innerHTML = html;
  $("#slot-map-overview").innerHTML = html;
  const occ = slots.filter((s) => s.occupied).length;
  if (window.Chart) {
    const data = [slots.length - occ, occ];
    if (utilChart) { utilChart.data.datasets[0].data = data; utilChart.update(); }
    else utilChart = new Chart($("#util-chart"), { type: "bar",
      data: { labels: ["Free", "Occupied"], datasets: [{ data, backgroundColor: ["#16a34a", "#dc2626"] }] },
      options: { animation: CHART_ANIM, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { stepSize: 1 } } } } });
  }
}

async function refreshFlow() {
  const flow = await getJSON("/api/flow");
  const labels = flow.map((_, i) => i + 1);
  const data = flow.map((f) => f.vehicles);
  if (!window.Chart) return;
  const cfg = { type: "line", data: { labels, datasets: [{ label: "Vehicles in view", data,
    borderColor: ACCENT, backgroundColor: ACCENT_FILL, fill: true, tension: .3, pointRadius: 0 }] },
    options: { animation: CHART_ANIM, scales: { y: { beginAtZero: true } } } };
  if (flowChart) { flowChart.data.labels = labels; flowChart.data.datasets[0].data = data; flowChart.update(); }
  else flowChart = new Chart($("#flow-chart"), cfg);
  if (flowChart2) { flowChart2.data.labels = labels; flowChart2.data.datasets[0].data = data; flowChart2.update(); }
  else flowChart2 = new Chart($("#flow-chart-2"), cfg);
}

async function refreshCounts() {
  const cls = $("#filter-class").value, dir = $("#filter-direction").value;
  const rows = await getJSON(`/api/counts?class_name=${encodeURIComponent(cls)}&direction=${encodeURIComponent(dir)}`);
  $("#counts-table tbody").innerHTML = rows.map((r) =>
    `<tr><td>${r.class_name}</td><td>${r.direction}</td><td>${r.n}</td></tr>`).join("");
}

async function refreshPlates() {
  const q = $("#plate-search").value.trim();
  const rows = await getJSON("/api/plates?q=" + encodeURIComponent(q));
  $("#plates-empty").style.display = rows.length ? "none" : "block";
  $("#plates-table tbody").innerHTML = rows.map((r) =>
    `<tr><td>${r.plate}</td><td>${r.track_id}</td><td>${r.confidence}</td>` +
    `<td>${r.uncertain ? '<span class="badge uncertain">Uncertain</span>' : '<span class="badge">Read</span>'}</td></tr>`).join("");
}

async function refreshEvents() {
  const sev = $("#filter-severity").value;
  const rows = await getJSON("/api/events?severity=" + encodeURIComponent(sev));
  $("#events-empty").style.display = rows.length ? "none" : "block";
  $("#event-list").innerHTML = rows.map((e) =>
    `<li class="${e.severity}"><strong>${e.type.replaceAll("_", " ")}</strong> — ${e.detail}` +
    ` <span class="badge">${e.severity}</span></li>`).join("");
}

async function refreshForecast() {
  const f = await getJSON("/api/forecast");
  const el = $("#forecast-metrics");
  if (!f.actual) { el.textContent = f.message || "No forecast available yet."; return; }
  el.textContent = `Source: ${f.source}. LSTM MAE ${f.mae}, RMSE ${f.rmse}. ` +
    `Persistence baseline MAE ${f.baseline_mae}, RMSE ${f.baseline_rmse}.`;
  if (!window.Chart) return;
  const labels = f.actual.map((_, i) => i + 1);
  if (forecastChart) forecastChart.destroy();
  forecastChart = new Chart($("#forecast-chart"), { type: "line",
    data: { labels, datasets: [
      { label: "Actual", data: f.actual, borderColor: INK, pointRadius: 0, tension: .3 },
      { label: "Predicted", data: f.predicted, borderColor: ACCENT, pointRadius: 0, tension: .3 }] },
    options: { animation: CHART_ANIM } });
}

async function refreshIntersection() {
  const d = await getJSON("/api/intersection");
  $("#signal-state").textContent = d.signal ? d.signal.state : "not recorded";
  animateNumber($("#signal-violations"), d.violations.length);
  const rows = Object.keys(d.queues).map((a) =>
    `<tr><td>${a}</td><td>${d.queues[a]}</td><td>${d.recommended_green_s[a] ?? "–"}</td></tr>`).join("");
  $("#queue-table tbody").innerHTML = rows;
  $("#intersection-note").textContent = d.note;
  $("#violations-empty").style.display = d.violations.length ? "none" : "block";
  $("#violation-list").innerHTML = d.violations.map((e) =>
    `<li class="high"><strong>Red-light violation</strong> — ${e.detail}</li>`).join("");
}

async function refreshSigns() {
  const q = $("#sign-search").value.trim();
  const rows = await getJSON("/api/signs?q=" + encodeURIComponent(q));
  $("#signs-empty").style.display = rows.length ? "none" : "block";
  $("#signs-table tbody").innerHTML = rows.map((r) =>
    `<tr><td>${r.label}</td><td>${r.confidence}</td>` +
    `<td>${r.uncertain ? '<span class="badge uncertain">Uncertain</span>' : '<span class="badge">Read</span>'}</td>` +
    `<td>${r.scene || ""}</td></tr>`).join("");
}

function refresh() {
  refreshOverview(); refreshSlots(); refreshFlow();
  refreshCounts(); refreshPlates(); refreshEvents(); refreshForecast();
  refreshIntersection(); refreshSigns();
}
$("#plate-search").addEventListener("input", refreshPlates);
$("#filter-class").addEventListener("change", refreshCounts);
$("#filter-direction").addEventListener("change", refreshCounts);
$("#filter-severity").addEventListener("change", refreshEvents);
$("#sign-search").addEventListener("input", refreshSigns);
refresh();
setInterval(refreshOverview, 5000);
setInterval(refreshSlots, 5000);
setInterval(refreshFlow, 5000);

/* Live stats over the WebSocket endpoint; polling above stays as fallback. */
function connectWS() {
  try {
    const proto = location.protocol === "https:" ? "wss://" : "ws://";
    const ws = new WebSocket(proto + location.host + "/ws/stats");
    ws.onmessage = (m) => { try { renderOverview(JSON.parse(m.data)); } catch (e) { /* keep polling */ } };
    ws.onclose = () => setTimeout(connectWS, 4000);
    ws.onerror = () => ws.close();
  } catch (e) { /* WebSocket unavailable; polling covers it */ }
}
connectWS();

/* ---------- live test panels: upload or camera, real models ---------- */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function statGrid(pairs) {
  return `<div class="result-grid">${pairs.map(([k, v]) =>
    `<div class="result-stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join("")}</div>`;
}
function detTable(dets) {
  if (!dets || !dets.length) return "";
  return `<table><thead><tr><th>Class</th><th>Confidence</th></tr></thead><tbody>${
    dets.map((d) => `<tr><td>${esc(d.class_name)}</td><td>${esc(d.confidence)}</td></tr>`).join("")
  }</tbody></table>`;
}
function resultImg(r) { return r.image ? `<img alt="Annotated result" src="${r.image}">` : ""; }

const TEST_RENDERERS = {
  parking(r) {
    let html = resultImg(r) + statGrid([["Vehicles detected", r.vehicles_detected],
      ["Scene match", r.scene_match ? "Yes — slot map applied" : "No"]]);
    if (r.slots) {
      html += `<table><thead><tr><th>Slot</th><th>State</th></tr></thead><tbody>${
        r.slots.map((s) => `<tr><td>${esc(s.slot_id)}</td><td>${s.occupied
          ? '<span class="badge uncertain">Occupied</span>' : '<span class="badge">Free</span>'}</td></tr>`).join("")
      }</tbody></table>`;
    }
    return html + (r.note ? `<p class="muted">${esc(r.note)}</p>` : "") + detTable(r.detections);
  },
  traffic(r) {
    let html = resultImg(r);
    if (r.counts) {  // video result
      const speed = r.speed || {};
      html += statGrid([["Frames processed", r.frames_processed],
        ["Detections", r.detections], ["Vehicles counted", r.counts.total ?? 0],
        ["Processing", `${r.processing_fps ?? "–"} FPS`],
        ["Tracks with speed", speed.measured_tracks ?? 0],
        ["Median track speed", speed.median_track_speed_kmh == null ? "–" : `${speed.median_track_speed_kmh} km/h`],
        ["Fastest estimate", speed.max_speed_kmh == null ? "–" : `${speed.max_speed_kmh} km/h`],
        ["Over limit", speed.overspeed_tracks ?? 0]]);
      if (r.counts_detail && r.counts_detail.length) {
        html += `<h3>Line crossings</h3><table><thead><tr><th>Class</th><th>Direction</th><th>Counted</th></tr></thead><tbody>${
          r.counts_detail.map((c) => `<tr><td>${esc(c.class_name)}</td><td>${esc(c.direction)}</td><td>${esc(c.n)}</td></tr>`).join("")
        }</tbody></table>`;
      } else html += `<p class="muted">No vehicle crossed the counting line in this clip.</p>`;
      if (speed.tracks && speed.tracks.length) {
        html += `<h3>Vehicle speeds</h3><table><thead><tr><th>Track</th><th>Class</th><th>Mean</th><th>Median</th><th>Maximum</th><th>Samples</th></tr></thead><tbody>${
          speed.tracks.slice(0, 20).map((t) => `<tr><td>#${esc(t.track_id)}</td><td>${esc(t.class_name)}</td><td>${esc(t.mean_speed_kmh)} km/h</td><td>${esc(t.median_speed_kmh)} km/h</td><td class="${t.overspeed ? "speed-overspeed" : ""}">${esc(t.max_speed_kmh)} km/h</td><td>${esc(t.samples)}</td></tr>`).join("")
        }</tbody></table>`;
      }
      return html + (r.note ? `<p class="muted">${esc(r.note)}</p>` : "");
    }
    const byClass = Object.entries(r.by_class || {}).map(([k, v]) => [k, v]);
    return html + statGrid([["Vehicles detected", r.vehicles_detected], ...byClass]) + detTable(r.detections);
  },
  plates(r) {
    let html = resultImg(r);
    if (!r.found) return html + `<div class="test-error">${esc(r.message || "No plate was read.")}</div>`;
    html += `<div class="test-ok">${esc(r.message || "Plate read.")}</div>` + statGrid([
      ["Plate", r.plate], ["Confidence", r.confidence],
      ["Status", r.uncertain ? "Uncertain" : "Read"], ["Engine", r.engine || ""]]);
    return html;
  },
  signs(r) {
    let html = resultImg(r);
    if (!r.found) return html + `<div class="test-error">${esc(r.message || "The sign could not be classified.")}</div>`;
    html += `<div class="test-ok">${esc(r.message || "Sign recognised.")}</div>` + statGrid([
      ["Predicted sign", r.label], ["Confidence", r.confidence],
      ["Status", r.uncertain ? "Uncertain" : "Read"]]);
    if (r.top3 && r.top3.length) {
      html += `<table><thead><tr><th>Top 3</th><th>Confidence</th></tr></thead><tbody>${
        r.top3.map((t) => `<tr><td>${esc(t.label)}</td><td>${esc(t.confidence)}</td></tr>`).join("")
      }</tbody></table>`;
    }
    return html + (r.crop_used ? `<p class="muted">Crop used: ${esc(r.crop_used)}.</p>` : "");
  },
  intersection(r) {
    let html = resultImg(r) + statGrid([["Signal state", r.state], ["Score", r.score],
      ["Housing located", r.housing_found ? "Yes" : "No — whole image used"]]);
    if (r.note) html += `<p class="muted">${esc(r.note)}</p>`;
    if (r.message) html += `<div class="test-ok">${esc(r.message)}</div>`;
    return html;
  },
};

document.querySelectorAll("[data-test-panel]").forEach((panel) => {
  const name = panel.dataset.testPanel;
  const fileInput = panel.querySelector(".test-file");
  const analyseBtn = panel.querySelector(".test-analyse");
  const cameraBtn = panel.querySelector(".test-camera-btn");
  const cameraBox = panel.querySelector(".test-camera");
  const video = panel.querySelector(".test-video");
  const captureBtn = panel.querySelector(".test-capture");
  const status = panel.querySelector(".test-status");
  const result = panel.querySelector(".test-result");
  let chosen = null;   // File or Blob to send
  let stream = null;

  function setChosen(file, label) {
    chosen = file;
    analyseBtn.disabled = !chosen;
    if (file) result.innerHTML = `<p class="muted">Ready: ${esc(label || file.name || "captured photo")} — press Analyse.</p>`;
  }
  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0] || null;
    setChosen(file);
    if (name === "traffic") loadCalibrationPreview(file);
  });

  function stopCamera() {
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    cameraBox.hidden = true;
  }
  cameraBtn.addEventListener("click", async () => {
    if (!cameraBox.hidden) { stopCamera(); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      result.innerHTML = `<div class="test-error">Camera is not available in this browser. Please use the file upload instead.</div>`;
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      video.srcObject = stream;
      cameraBox.hidden = false;
    } catch (e) {
      result.innerHTML = `<div class="test-error">Camera permission was not granted, or no camera is available. Please allow camera access, or use the file upload instead.</div>`;
    }
  });
  captureBtn.addEventListener("click", () => {
    if (!stream || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth; canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      if (blob) setChosen(new File([blob], "camera-capture.jpg", { type: "image/jpeg" }), "camera capture");
      stopCamera();
    }, "image/jpeg", 0.92);
  });

  analyseBtn.addEventListener("click", async () => {
    if (!chosen) return;
    const isVideo = (chosen.type || "").startsWith("video/");
    const endpoint = isVideo && panel.dataset.endpointVideo
      ? panel.dataset.endpointVideo : panel.dataset.endpointImage;
    const fd = new FormData();
    fd.append("file", chosen, chosen.name || (isVideo ? "upload.mp4" : "upload.jpg"));
    if (name === "traffic" && isVideo) {
      if (calibrationPoints.length === 4) {
        fd.append("calibration_points", JSON.stringify(calibrationPoints));
      }
      fd.append("road_width_m", $("#road-width").value);
      fd.append("road_length_m", $("#road-length").value);
      fd.append("speed_limit_kmh", $("#speed-limit").value);
      fd.append("tracker_name", $("#traffic-tracker").value);
      fd.append("imgsz", $("#traffic-imgsz").value);
    }
    analyseBtn.disabled = true;
    status.hidden = false;
    result.innerHTML = "";
    try {
      const resp = await fetch(endpoint, { method: "POST", body: fd });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `Request failed (${resp.status})`);
      result.innerHTML = (TEST_RENDERERS[name] || (() => ""))(data);
      if (name === "plates") refreshPlates();
      if (name === "signs") refreshSigns();
      if (name === "intersection") refreshIntersection();
    } catch (e) {
      result.innerHTML = `<div class="test-error">${esc(e.message || "The analysis failed.")}</div>`;
    } finally {
      status.hidden = true;
      analyseBtn.disabled = !chosen;
    }
  });
});

/* ---------- visual road calibration ---------- */
let calibrationPoints = [];
let calibrationObjectUrl = null;
const calibrationVideo = $("#calibration-video");
const calibrationCanvas = $("#calibration-canvas");
const calibrationStage = $("#calibration-stage");

function calibrationDisplayRect() {
  const stage = calibrationStage.getBoundingClientRect();
  const intrinsicW = calibrationVideo.videoWidth || 16;
  const intrinsicH = calibrationVideo.videoHeight || 9;
  const scale = Math.min(stage.width / intrinsicW, stage.height / intrinsicH);
  const width = intrinsicW * scale;
  const height = intrinsicH * scale;
  return { left: (stage.width - width) / 2, top: (stage.height - height) / 2,
           width, height, stageWidth: stage.width, stageHeight: stage.height };
}

function drawCalibration() {
  const rect = calibrationStage.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  calibrationCanvas.width = Math.max(1, Math.round(rect.width * ratio));
  calibrationCanvas.height = Math.max(1, Math.round(rect.height * ratio));
  const ctx = calibrationCanvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);
  if (!calibrationPoints.length) return;
  const display = calibrationDisplayRect();
  const points = calibrationPoints.map(([x, y]) => [
    display.left + x * display.width,
    display.top + y * display.height,
  ]);
  ctx.strokeStyle = "#38bdf8";
  ctx.fillStyle = "rgba(56,189,248,.16)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  if (points.length === 4) {
    ctx.closePath();
    ctx.fill();
  }
  ctx.stroke();
  points.forEach(([x, y], index) => {
    ctx.beginPath();
    ctx.arc(x, y, 7, 0, Math.PI * 2);
    ctx.fillStyle = "#1f7aec";
    ctx.fill();
    ctx.fillStyle = "#fff";
    ctx.font = "bold 11px system-ui";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(index + 1), x, y);
  });
  $("#calibration-state").textContent = calibrationPoints.length === 4
    ? "Custom calibration ready"
    : `${calibrationPoints.length} of 4 points selected`;
}

function loadCalibrationPreview(file) {
  calibrationPoints = [];
  if (calibrationObjectUrl) URL.revokeObjectURL(calibrationObjectUrl);
  calibrationObjectUrl = null;
  if (!file || !(file.type || "").startsWith("video/")) {
    calibrationVideo.removeAttribute("src");
    calibrationVideo.load();
    $("#calibration-empty").style.display = "grid";
    $("#calibration-state").textContent = "Bundled calibration";
    drawCalibration();
    return;
  }
  calibrationObjectUrl = URL.createObjectURL(file);
  calibrationVideo.src = calibrationObjectUrl;
  calibrationVideo.currentTime = 0.1;
  $("#calibration-empty").style.display = "none";
  $("#calibration-state").textContent = "Bundled calibration";
}

calibrationVideo.addEventListener("loadedmetadata", drawCalibration);
window.addEventListener("resize", drawCalibration);
calibrationStage.addEventListener("click", (event) => {
  if (!calibrationVideo.videoWidth) return;
  if (calibrationPoints.length >= 4) calibrationPoints = [];
  const stage = calibrationStage.getBoundingClientRect();
  const display = calibrationDisplayRect();
  const x = (event.clientX - stage.left - display.left) / display.width;
  const y = (event.clientY - stage.top - display.top) / display.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return;
  calibrationPoints.push([Number(x.toFixed(5)), Number(y.toFixed(5))]);
  drawCalibration();
});
$("#calibration-clear").addEventListener("click", () => {
  calibrationPoints = [];
  $("#calibration-state").textContent = "Bundled calibration";
  drawCalibration();
});

/* ---------- live monitor ---------- */
let livePollTimer = null;

function renderLiveStatus(status) {
  $("#live-state").textContent = status.running ? "Running" : "Stopped";
  $("#live-start").disabled = Boolean(status.running);
  $("#live-stop").disabled = !status.running;
  const speed = status.speed || {};
  $("#live-stats").innerHTML = statGrid([
    ["Vehicles in view", status.vehicles_in_view ?? 0],
    ["Vehicles counted", status.counts?.total ?? 0],
    ["Frames processed", status.frames_processed ?? 0],
    ["Processing", `${status.processing_fps ?? 0} FPS`],
    ["Frame latency", status.latency_ms == null ? "–" : `${status.latency_ms} ms`],
    ["Median speed", speed.median_track_speed_kmh == null ? "–" : `${speed.median_track_speed_kmh} km/h`],
    ["Fastest estimate", speed.max_speed_kmh == null ? "–" : `${speed.max_speed_kmh} km/h`],
    ["Over limit", speed.overspeed_tracks ?? 0],
  ]);
  if (speed.tracks && speed.tracks.length) {
    $("#live-speed-table").innerHTML =
      `<h3>Current vehicle speeds</h3><table><thead><tr><th>Track</th><th>Class</th><th>Mean</th><th>Maximum</th></tr></thead><tbody>${
        speed.tracks.slice(0, 12).map((t) => `<tr><td>#${esc(t.track_id)}</td><td>${esc(t.class_name)}</td><td>${esc(t.mean_speed_kmh)} km/h</td><td class="${t.overspeed ? "speed-overspeed" : ""}">${esc(t.max_speed_kmh)} km/h</td></tr>`).join("")
      }</tbody></table>`;
  } else {
    $("#live-speed-table").innerHTML = status.error
      ? `<div class="test-error">${esc(status.error)}</div>` : "";
  }
}

async function pollLiveStatus() {
  try {
    const status = await getJSON("/api/live/status");
    renderLiveStatus(status);
    if (!status.running && livePollTimer) {
      clearInterval(livePollTimer);
      livePollTimer = null;
    }
  } catch (e) { /* dashboard polling remains available */ }
}

$("#live-source").addEventListener("change", () => {
  const custom = ["camera", "stream"].includes($("#live-source").value);
  $("#live-source-value-wrap").hidden = !custom;
  $("#live-source-value").placeholder = $("#live-source").value === "camera"
    ? "0" : "rtsp://camera/stream";
});

$("#live-start").addEventListener("click", async () => {
  const selected = $("#live-source").value;
  const source = ["camera", "stream"].includes(selected)
    ? $("#live-source-value").value.trim() : selected;
  const payload = {
    source,
    tracker: $("#live-tracker").value,
    imgsz: 640,
    speed_limit_kmh: Number($("#live-speed-limit").value || 80),
    road_width_m: Number($("#road-width").value || 14),
    road_length_m: Number($("#road-length").value || 55),
    calibration_points: calibrationPoints.length === 4
      ? calibrationPoints
      : [[80 / 1280, 1], [1180 / 1280, 1], [760 / 1280, 330 / 720], [430 / 1280, 330 / 720]],
    loop: true,
  };
  $("#live-state").textContent = "Starting…";
  try {
    const response = await fetch("/api/live/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not start the monitor.");
    const stream = $("#live-stream");
    stream.src = `/api/live/stream?t=${Date.now()}`;
    stream.hidden = false;
    $("#live-empty").style.display = "none";
    renderLiveStatus(data);
    if (livePollTimer) clearInterval(livePollTimer);
    livePollTimer = setInterval(pollLiveStatus, 1000);
    setTimeout(pollLiveStatus, 700);
  } catch (e) {
    $("#live-state").textContent = "Stopped";
    $("#live-speed-table").innerHTML = `<div class="test-error">${esc(e.message)}</div>`;
  }
});

$("#live-stop").addEventListener("click", async () => {
  const response = await fetch("/api/live/stop", { method: "POST" });
  const data = await response.json().catch(() => ({}));
  $("#live-stream").removeAttribute("src");
  $("#live-stream").hidden = true;
  $("#live-empty").style.display = "grid";
  renderLiveStatus(data);
});
