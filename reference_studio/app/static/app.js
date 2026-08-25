"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

let current = null; // selected clip record

// ---------------------------------------------------------------- health

async function checkHealth() {
  const el = $("#health");
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    el.textContent = "ffmpeg: " + data.ffmpeg.split("/").pop();
    el.className = "health ok";
  } catch (err) {
    el.textContent = "server unreachable: " + err;
    el.className = "health bad";
  }
}

// ---------------------------------------------------------------- upload

function setupUpload() {
  const dz = $("#dropzone");
  const input = $("#file-input");
  dz.addEventListener("click", () => input.click());
  dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") input.click(); });
  $("#browse").addEventListener("click", (e) => { e.stopPropagation(); input.click(); });
  input.addEventListener("change", () => { uploadFiles(Array.from(input.files)); input.value = ""; });

  ["dragenter", "dragover"].forEach((ev) =>
    dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); })
  );
  ["dragleave", "drop"].forEach((ev) =>
    dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); })
  );
  dz.addEventListener("drop", (e) => {
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length) uploadFiles(files);
  });
}

function uploadFiles(files) {
  const list = $("#upload-progress");
  files.forEach((file) => {
    const li = document.createElement("li");
    li.innerHTML = `<div>${file.name} &mdash; ${(file.size / 1048576).toFixed(2)} MB</div>
                    <div class="bar"><i></i></div>`;
    list.appendChild(li);
    const bar = li.querySelector(".bar > i");

    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("files", file);
    xhr.open("POST", "/api/videos");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) bar.style.width = ((e.loaded / e.total) * 100).toFixed(1) + "%";
    };
    xhr.onload = async () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        bar.style.width = "100%";
        bar.classList.add("done");
        const data = JSON.parse(xhr.responseText);
        li.querySelector("div").textContent = `${file.name} \u2014 uploaded`;
        await refreshClips();
        if (data.videos && data.videos.length === 1) selectClip(data.videos[0].id);
      } else {
        bar.classList.add("err");
        li.querySelector("div").textContent = `${file.name} \u2014 ${errMsg(xhr)}`;
      }
    };
    xhr.onerror = () => {
      bar.classList.add("err");
      li.querySelector("div").textContent = `${file.name} \u2014 network error`;
    };
    xhr.send(form);
  });
}

function errMsg(xhr) {
  try { return JSON.parse(xhr.responseText).detail || xhr.statusText; }
  catch (e) { return xhr.statusText; }
}

// ---------------------------------------------------------------- clips

async function refreshClips() {
  const res = await fetch("/api/videos");
  const data = await res.json();
  renderClips(data.videos);
}

function renderClips(videos) {
  const list = $("#clip-list");
  $("#clip-empty").hidden = videos.length > 0;
  list.innerHTML = "";
  videos.forEach((v) => {
    const li = document.createElement("li");
    li.className = "clip" + (current && current.id === v.id ? " selected" : "");
    li.dataset.id = v.id;
    const thumb = v.has_analysis
      ? `<img loading="lazy" src="/media/${v.id}/contact_sheet.png" alt="">`
      : `<div class="noimg">no analysis</div>`;
    const badges = [
      ["analysis", v.has_analysis],
      ["spec", v.has_spec],
      ["preview", v.has_preview],
      ["compare", v.has_compare],
      ["scene", !!v.scene_slug],
    ]
      .map(([label, on]) => `<span class="badge${on ? " on" : ""}">${label}</span>`)
      .join("");
    li.innerHTML = `${thumb}
      <div>
        <div class="name">${v.filename}</div>
        <div class="sub">${(v.size_bytes / 1048576).toFixed(2)} MB &middot; ${v.uploaded_at}</div>
        <div class="badges">${badges}</div>
      </div>
      <div class="sub">${v.status}</div>`;
    li.addEventListener("click", () => selectClip(v.id));
    list.appendChild(li);
  });
}

// ---------------------------------------------------------------- workspace

async function selectClip(id) {
  const res = await fetch(`/api/videos/${id}`);
  if (!res.ok) return;
  current = await res.json();
  $("#workspace").hidden = false;
  $("#ws-name").textContent = current.filename;
  $$(".clip").forEach((el) => el.classList.toggle("selected", el.dataset.id === id));
  setStatus("");

  const a = current.analysis;
  const meta = $("#ws-meta");
  if (a) {
    meta.innerHTML = [
      ["duration", a.meta.duration.toFixed(2) + "s"],
      ["resolution", `${a.meta.width}\u00d7${a.meta.height}`],
      ["fps", a.meta.fps],
      ["shots", a.shots.length],
      ["sampled", a.sampling.samples],
      ["palette", a.palette.slice(0, 6).map((c) => `<span class="badge" style="background:${c};color:#111;border:0">${c}</span>`).join(" ")],
    ].map(([k, v]) => `<span>${k}: <b>${v}</b></span>`).join("");
  } else {
    meta.innerHTML = "<span>not analysed yet</span>";
  }

  renderStoryboard();
  if (current.spec) $("#spec-editor").value = JSON.stringify(current.spec, null, 2);
  await loadBrief().catch(() => {});
  await loadScene().catch(() => {});

  const refUrl = `/media/${id}/${encodeURIComponent(current.source_name)}`;
  $("#ref-video").src = refUrl;
  $("#prev-video").src = current.has_preview ? `/api/videos/${id}/preview.mp4` : "";
  $("#cmp-video").src = current.has_compare ? `/api/videos/${id}/compare.mp4` : "";

  // Always-visible players at the top of the workspace, so videos are on
  // screen the moment a clip is selected -- no tab required.
  $("#p-ref").src = refUrl;
  $("#fig-prev").hidden = !current.has_preview;
  $("#p-prev").src = current.has_preview ? `/api/videos/${id}/preview.mp4` : "";
  $("#fig-cmp").hidden = !current.has_compare;
  $("#p-cmp").src = current.has_compare ? `/api/videos/${id}/compare.mp4` : "";
}

function setStatus(text, kind = "") {
  const el = $("#ws-status");
  el.textContent = text;
  el.className = "status" + (kind ? " " + kind : "");
}

function renderStoryboard() {
  const boards = $("#boards");
  const id = current.id;
  if (!current.has_analysis) {
    boards.innerHTML = '<p class="hint">Run <b>Analyse</b> to sample frames and detect shots.</p>';
    $("#shot-table").innerHTML = "";
    $("#frame-strip").innerHTML = "";
    return;
  }
  boards.innerHTML = `
    <figure><figcaption>Every sampled frame, with timecodes</figcaption>
      <img src="/media/${id}/contact_sheet.png" alt="contact sheet"></figure>
    <figure><figcaption>One thumbnail per detected shot</figcaption>
      <img src="/media/${id}/shot_strip.png" alt="shot strip"></figure>
    <figure><figcaption>Motion (blue) and brightness (grey) over time</figcaption>
      <img src="/media/${id}/activity.png" alt="activity"></figure>`;

  const shots = current.analysis.shots;
  const rows = shots
    .map(
      (s) => `<tr>
        <td>${s.index}</td>
        <td>${s.t0.toFixed(2)}s</td>
        <td>${s.t1.toFixed(2)}s</td>
        <td>${(s.t1 - s.t0).toFixed(2)}s</td>
        <td>${s.transition}</td>
        <td>${s.motion.kind}</td>
        <td>${s.brightness.toFixed(2)}</td>
        <td class="swatches">${s.palette.slice(0, 4).map((c) => `<span style="background:${c}"></span>`).join("")}</td>
        <td><img src="/media/${id}/${s.thumb}" style="height:38px;border-radius:4px;vertical-align:middle"></td>
      </tr>`
    )
    .join("");
  $("#shot-table").innerHTML = `
    <table><thead><tr><th>#</th><th>in</th><th>out</th><th>len</th><th>starts</th>
    <th>motion</th><th>bright</th><th>colours</th><th>thumb</th></tr></thead>
    <tbody>${rows}</tbody></table>`;

  fetch(`/api/videos/${id}/frames`)
    .then((r) => r.json())
    .then((data) => {
      $("#frame-strip").innerHTML = data.frames
        .map((f) => `<img loading="lazy" title="${f.t}s" src="/media/${id}/${f.path}" alt="${f.t}s">`)
        .join("");
    });
}

async function loadBrief() {
  if (!current.has_analysis) return;
  const res = await fetch(`/api/videos/${current.id}/brief`);
  if (res.ok) $("#brief-text").textContent = await res.text();
}

async function loadScene() {
  if (!current.scene_slug) { $("#scene-text").textContent = ""; return; }
  const res = await fetch(`/api/scenes`);
  if (!res.ok) return;
  const data = await res.json();
  const match = data.scenes.find((s) => s.slug === current.scene_slug);
  if (!match) return;
  const text = await (await fetch(`/api/videos/${current.id}/scene.py`)).text();
  $("#scene-text").textContent = text;
}

// ---------------------------------------------------------------- actions

async function runAction(action) {
  const id = current.id;
  const buttons = $$(".actions button");
  buttons.forEach((b) => (b.disabled = true));
  setStatus(`${action} running\u2026`, "busy");
  try {
    if (action === "analyze") {
      setStatus("analysing \u2014 decoding frames, detecting shots, measuring motion\u2026", "busy");
      const res = await fetch(`/api/videos/${id}/analyze`, { method: "POST" });
      const data = await ok(res);
      setStatus(`analysed in ${data.elapsed_seconds}s \u2014 ${data.analysis.shots.length} shots found`, "ok");
    } else if (action === "draft") {
      const res = await fetch(`/api/videos/${id}/spec/draft`, { method: "POST" });
      const spec = await ok(res);
      $("#spec-editor").value = JSON.stringify(spec, null, 2);
      setStatus(`draft spec written: ${spec.cues.length} cues over ${spec.duration}s`, "ok");
    } else if (action === "preview") {
      setStatus("rendering the approximation preview\u2026", "busy");
      const res = await fetch(`/api/videos/${id}/preview`, { method: "POST" });
      const data = await ok(res);
      setStatus(
        `preview: ${data.frames} frames @ ${data.fps}fps, ${data.duration}s, ` +
          `${(data.bytes / 1048576).toFixed(2)} MB in ${data.elapsed_seconds}s`,
        "ok"
      );
      $("#prev-video").src = `/api/videos/${id}/preview.mp4?t=${Date.now()}`;
      switchTab("compare");
    } else if (action === "scene") {
      const res = await fetch(`/api/videos/${id}/scene`, { method: "POST" });
      const data = await ok(res);
      $("#scene-text").textContent = data.source;
      setStatus(`scene written to ${data.path}`, "ok");
      switchTab("scene");
    } else if (action === "compare") {
      setStatus("building the side-by-side\u2026", "busy");
      const res = await fetch(`/api/videos/${id}/compare`, { method: "POST" });
      await ok(res);
      $("#cmp-video").src = `/api/videos/${id}/compare.mp4?t=${Date.now()}`;
      setStatus("comparison ready", "ok");
      switchTab("compare");
    } else if (action === "publish") {
      setStatus("publishing rendered videos to the Created vault\u2026", "busy");
      const res = await fetch(`/api/videos/${id}/publish`, { method: "POST" });
      const data = await ok(res);
      setStatus(
        `published ${data.videos.length} video${data.videos.length === 1 ? "" : "s"} to Created`,
        "ok"
      );
    } else if (action === "delete") {
      if (!confirm(`Delete ${current.filename} and its artefacts?`)) return;
      await ok(await fetch(`/api/videos/${id}`, { method: "DELETE" }));
      current = null;
      $("#workspace").hidden = true;
      setStatus("");
      await refreshClips();
      return;
    }
    await refreshClips();
    await selectClip(id);
  } catch (err) {
    setStatus(String(err), "err");
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

async function ok(res) {
  const text = await res.text();
  if (!res.ok) {
    let detail = text;
    try { detail = JSON.parse(text).detail; } catch (e) { /* keep raw */ }
    throw new Error(detail);
  }
  return text ? JSON.parse(text) : {};
}

async function saveSpec() {
  const msg = $("#spec-msg");
  msg.className = "msg";
  try {
    const body = $("#spec-editor").value;
    JSON.parse(body); // fail locally first, with a nicer message
    const res = await fetch(`/api/videos/${current.id}/spec`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body,
    });
    const data = await ok(res);
    msg.textContent = `saved \u2014 ${data.cues} cues, ${data.duration}s`;
    msg.className = "msg ok";
    current.spec = JSON.parse(body);
  } catch (err) {
    msg.textContent = String(err.message || err);
    msg.className = "msg err";
  }
}

// ---------------------------------------------------------------- tabs

function switchTab(name) {
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  $$(".pane").forEach((p) => p.classList.toggle("active", p.id === `pane-${name}`));
}

function setupTabs() {
  $$(".tab").forEach((t) => t.addEventListener("click", () => switchTab(t.dataset.tab)));
}

// ---------------------------------------------------------------- boot

document.addEventListener("DOMContentLoaded", () => {
  checkHealth();
  setupUpload();
  setupTabs();
  $$(".actions button").forEach((b) => b.addEventListener("click", () => runAction(b.dataset.act)));
  $("#save-spec").addEventListener("click", saveSpec);
  refreshClips();
});
