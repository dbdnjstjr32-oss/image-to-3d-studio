/* Image → 3D Studio — frontend logic (no build step, no framework).
   3D preview is handled by viewer.js (Three.js, exposed as window.studioViewer). */

"use strict";

const $ = (sel) => document.querySelector(sel);

const MAX_IMAGES = 32;

const state = {
  files: [],        // [{file, url, viewTag}]
  models: [],
  selectedJob: null,
  jobs: [],
};

/* ============================ helpers ============================ */

async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* noop */ }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

function fmtAge(ts) {
  const s = Math.max(0, (Date.now() / 1000) - ts);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  return `${Math.round(s / 3600)}h ago`;
}

/* ============================ GPU badge ============================ */

async function loadHealth() {
  try {
    const h = await api("/api/health");
    const el = $("#gpu-status");
    if (h.gpu.cuda_available && h.gpu.gpus.length) {
      const g = h.gpu.gpus[0];
      el.textContent = `GPU: ${g.name} · ${(g.vram_free_mb / 1024).toFixed(1)} / ${(g.vram_total_mb / 1024).toFixed(1)} GB free`;
    } else {
      el.textContent = "No NVIDIA GPU detected — only the mock backend will work.";
    }
  } catch (e) {
    $("#gpu-status").textContent = "server unreachable";
  }
}

/* ============================ models ============================ */

async function loadModels() {
  state.models = await api("/api/models");
  const select = $("#model-select");
  select.innerHTML = "";
  for (const m of state.models) {
    const opt = document.createElement("option");
    opt.value = m.id;
    opt.textContent = m.available ? m.name : `${m.name} (not installed)`;
    if (m.default && m.available) opt.selected = true;
    select.appendChild(opt);
  }
  select.addEventListener("change", renderModelInfo);
  renderModelInfo();
}

function currentModel() {
  return state.models.find((m) => m.id === $("#model-select").value);
}

function renderModelInfo() {
  const m = currentModel();
  if (!m) return;
  const bits = [
    m.multi_image ? `multi-image (max ${m.max_images})` : "single image",
    m.textured ? "textured output" : "geometry only",
    m.min_vram_gb > 0 ? `≥${m.min_vram_gb} GB VRAM` : "CPU ok",
    m.license,
  ];
  let html = `${m.description}<br><b>${bits.join(" · ")}</b>`;
  if (!m.available) {
    html += `<br><span style="color:var(--err)">${m.unavailable_reason}</span>`;
  }
  $("#model-info").innerHTML = html;
  updateGenerateButton();
}

/* ============================ upload ============================ */

function setupDropzone() {
  const dz = $("#dropzone");
  const input = $("#file-input");
  dz.addEventListener("click", () => input.click());
  input.addEventListener("change", () => { addFiles(input.files); input.value = ""; });
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    addFiles(e.dataTransfer.files);
  });
}

function addFiles(fileList) {
  const ok = ["image/png", "image/jpeg", "image/webp"];
  for (const f of fileList) {
    if (!ok.includes(f.type)) continue;
    if (state.files.length >= MAX_IMAGES) break;
    state.files.push({ file: f, url: URL.createObjectURL(f), viewTag: "auto" });
  }
  renderThumbs();
}

function renderThumbs() {
  const ul = $("#thumbs");
  ul.innerHTML = "";
  state.files.forEach((item, idx) => {
    const li = document.createElement("li");

    const img = document.createElement("img");
    img.src = item.url;
    li.appendChild(img);

    const sel = document.createElement("select");
    for (const v of ["auto", "front", "back", "left", "right"]) {
      const o = document.createElement("option");
      o.value = v; o.textContent = v;
      if (v === item.viewTag) o.selected = true;
      sel.appendChild(o);
    }
    sel.addEventListener("change", () => { item.viewTag = sel.value; });
    li.appendChild(sel);

    const rm = document.createElement("button");
    rm.className = "rm";
    rm.textContent = "×";
    rm.addEventListener("click", () => {
      URL.revokeObjectURL(item.url);
      state.files.splice(idx, 1);
      renderThumbs();
    });
    li.appendChild(rm);

    ul.appendChild(li);
  });
  updateGenerateButton();
}

function updateGenerateButton() {
  const m = currentModel();
  $("#generate-btn").disabled =
    !m || !m.available || state.files.length === 0 ||
    state.files.length > (m ? m.max_images : MAX_IMAGES) ||
    (!m.multi_image && state.files.length > 1);
  const err = $("#create-error");
  if (m && !m.multi_image && state.files.length > 1) {
    err.textContent = `${m.name} accepts a single image — remove extras or pick a multi-view model.`;
  } else if (m && state.files.length > m.max_images) {
    err.textContent = `${m.name} accepts at most ${m.max_images} images.`;
  } else {
    err.textContent = "";
  }
}

/* ============================ create job ============================ */

async function createJob() {
  const btn = $("#generate-btn");
  btn.disabled = true;
  $("#create-error").textContent = "";
  try {
    const params = {
      seed: parseInt($("#seed").value, 10) || 0,
      quality: $("#quality").value,
      texture: $("#texture").checked,
      remove_background: $("#remove-bg").checked,
      align_images: $("#align").checked,
      repair: $("#repair").checked,
      remesh: $("#remesh").value,
      target_faces: parseInt($("#target-faces").value, 10) || 0,
      view_tags: state.files.map((f) => f.viewTag),
    };
    const fd = new FormData();
    for (const f of state.files) fd.append("images", f.file, f.file.name);
    fd.append("model_id", $("#model-select").value);
    fd.append("params", JSON.stringify(params));

    const job = await api("/api/jobs", { method: "POST", body: fd });
    state.selectedJob = job.id;
    await refreshJobs();
  } catch (e) {
    $("#create-error").textContent = e.message;
  } finally {
    updateGenerateButton();
  }
}

/* ============================ job list ============================ */

async function refreshJobs() {
  try {
    state.jobs = await api("/api/jobs");
  } catch (_) {
    return; // transient — keep last known list
  }
  const ul = $("#job-list");
  ul.innerHTML = "";
  if (!state.jobs.length) {
    ul.innerHTML = '<li class="muted" style="cursor:default">No jobs yet.</li>';
  }
  for (const j of state.jobs) {
    const li = document.createElement("li");
    if (j.id === state.selectedJob) li.classList.add("selected");

    const pct = Math.round((j.progress || 0) * 100);
    const stage = j.status === "running"
      ? `${j.stage || ""} ${pct}% ${j.message || ""}`
      : (j.status === "failed" ? (j.error || "").split("\n").pop() : fmtAge(j.created_at));

    li.innerHTML = `
      <div class="row1">
        <span>${j.model_id} · ${j.images.length} img</span>
        <span>
          <span class="status ${j.status}">${j.status}</span>
          <button class="job-del" title="delete / cancel">✕</button>
        </span>
      </div>
      <div class="stage"></div>
      ${j.status === "running" ? `<div class="bar"><div style="width:${pct}%"></div></div>` : ""}
    `;
    li.querySelector(".stage").textContent = stage;
    li.addEventListener("click", () => selectJob(j.id));
    li.querySelector(".job-del").addEventListener("click", async (e) => {
      e.stopPropagation();
      try { await api(`/api/jobs/${j.id}`, { method: "DELETE" }); } catch (_) { /* noop */ }
      if (state.selectedJob === j.id) selectJob(null);
      refreshJobs();
    });
    ul.appendChild(li);
  }
  renderResult();
}

/* ============================ result panel ============================ */

let lastPreviewJob = null;
let lastValidationJob = null;

function selectJob(id) {
  state.selectedJob = id;
  lastPreviewJob = null;
  lastValidationJob = null;
  refreshJobs();
}

async function renderResult() {
  const job = state.jobs.find((j) => j.id === state.selectedJob);
  const viewerEl = $("#viewer");
  const placeholder = $("#viewer-placeholder");
  const tools = $("#viewer-tools");
  const exportRow = $("#export-row");
  $("#result-job-id").textContent = job ? job.id : "";

  if (!job || job.status !== "completed") {
    viewerEl.style.visibility = "hidden";
    tools.style.display = "none";
    placeholder.style.display = "block";
    placeholder.textContent = !job
      ? "Select a completed job to preview."
      : job.status === "failed" ? `Job failed:\n${job.error}`
      : job.status === "running" ? `Generating… ${job.stage} ${Math.round(job.progress * 100)}%`
      : `Job is ${job.status}.`;
    exportRow.style.display = "none";
    $("#validation-box").style.display = "none";
    if (!job) $("#job-log").textContent = "";
    if (window.studioViewer) window.studioViewer.clear();
    lastPreviewJob = null;
  } else {
    if (lastPreviewJob !== job.id && window.studioViewer) {
      lastPreviewJob = job.id;
      try {
        await window.studioViewer.load(`/api/jobs/${job.id}/preview.glb`);
      } catch (e) {
        placeholder.textContent = `Preview failed: ${e.message || e}`;
      }
    }
    viewerEl.style.visibility = "visible";
    tools.style.display = "flex";
    placeholder.style.display = "none";
    exportRow.style.display = "block";
    renderValidation(job.id);
  }

  if ($("#log-details").open && job) {
    try {
      const res = await fetch(`/api/jobs/${job.id}/log`);
      $("#job-log").textContent = await res.text();
    } catch (_) { /* noop */ }
  }
}

async function renderValidation(jobId) {
  if (lastValidationJob === jobId) return;
  lastValidationJob = jobId;
  const box = $("#validation-box");
  try {
    const v = await api(`/api/jobs/${jobId}/validation`);
    box.style.display = "block";
    $("#validation-verdict").textContent = v.passed ? "✔ print-ready" : "⚠ issues";
    $("#validation-verdict").className = v.passed ? "ok" : "warn";
    const labels = {
      watertight: "Watertight",
      winding_consistent: "Consistent winding",
      positive_volume: "Positive volume",
      no_degenerate_faces: "No degenerate faces",
      no_duplicate_faces: "No duplicate faces",
      single_solid: "Single solid",
    };
    const ul = $("#validation-checks");
    ul.innerHTML = "";
    for (const [key, label] of Object.entries(labels)) {
      const li = document.createElement("li");
      li.className = v.checks[key] ? "ok" : "warn";
      li.textContent = `${v.checks[key] ? "✔" : "✖"} ${label}`;
      ul.appendChild(li);
    }
    const m = v.metrics;
    $("#validation-warnings").textContent =
      `${m.faces.toLocaleString()} faces · ${m.components} shell(s)` +
      (v.warnings.length ? ` — ${v.warnings.join(" ")}` : "");
  } catch (_) {
    box.style.display = "none";
  }
}

/* ============================ exports ============================ */

async function downloadExport(fmt) {
  if (!state.selectedJob) return;
  $("#export-error").textContent = "";
  const size = parseFloat($("#size-mm").value) || 100;
  const faces = parseInt($("#target-faces").value, 10) || 0;
  const url = `/api/jobs/${state.selectedJob}/export/${fmt}?size_mm=${size}&target_faces=${faces}`;
  try {
    const res = await fetch(url);
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch (_) { /* noop */ }
      throw new Error(detail);
    }
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const name = (cd.match(/filename="?([^";]+)"?/) || [])[1] ||
      `model_${state.selectedJob}.${fmt}`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
    if (res.headers.get("X-Mesh-Valid") === "false") {
      $("#export-error").textContent =
        "Exported, but validation flagged issues — see Printability panel.";
    }
  } catch (e) {
    $("#export-error").textContent = `${fmt.toUpperCase()}: ${e.message}`;
  }
}

function setupExports() {
  for (const btn of document.querySelectorAll(".export-buttons button")) {
    btn.addEventListener("click", () => downloadExport(btn.dataset.fmt));
  }
}

/* ============================ boot ============================ */

setupDropzone();
setupExports();
$("#generate-btn").addEventListener("click", createJob);
$("#log-details").addEventListener("toggle", renderResult);
$("#btn-wireframe").addEventListener("click", () =>
  window.studioViewer && window.studioViewer.toggleWireframe());
$("#btn-rotate").addEventListener("click", () =>
  window.studioViewer && window.studioViewer.toggleRotate());

loadHealth();
loadModels().then(refreshJobs);
setInterval(refreshJobs, 1500);
setInterval(loadHealth, 15000);
