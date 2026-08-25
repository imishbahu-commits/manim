"use strict";

const $ = (sel) => document.querySelector(sel);

function setupUpload() {
  const dz = $("#dropzone");
  const input = $("#file-input");
  dz.addEventListener("click", () => input.click());
  dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") input.click(); });
  $("#browse").addEventListener("click", (e) => { e.stopPropagation(); input.click(); });
  input.addEventListener("change", () => { uploadFiles(Array.from(input.files)); input.value = ""; });
  ["dragenter", "dragover"].forEach((ev) =>
    dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) =>
    dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
  dz.addEventListener("drop", (e) => {
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length) uploadFiles(files);
  });
}

function uploadFiles(files) {
  const list = $("#upload-progress");
  files.forEach((file) => {
    const li = document.createElement("li");
    li.innerHTML = `<div>${file.name} &mdash; ${(file.size / 1048576).toFixed(2)} MB</div><div class="bar"><i></i></div>`;
    list.appendChild(li);
    const bar = li.querySelector(".bar > i");
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("files", file);
    xhr.open("POST", "/api/created");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) bar.style.width = ((e.loaded / e.total) * 100).toFixed(1) + "%";
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        bar.style.width = "100%"; bar.classList.add("done");
        li.querySelector("div").textContent = `${file.name} \u2014 added to the vault`;
        refresh();
      } else {
        bar.classList.add("err");
        let d = xhr.statusText; try { d = JSON.parse(xhr.responseText).detail; } catch (e) {}
        li.querySelector("div").textContent = `${file.name} \u2014 ${d}`;
      }
    };
    xhr.onerror = () => { bar.classList.add("err"); li.querySelector("div").textContent = `${file.name} \u2014 network error`; };
    xhr.send(form);
  });
}

function originLabel(o) {
  if (!o) return "upload";
  if (o === "upload") return "uploaded";
  if (o.startsWith("studio:")) return "from studio: " + o.slice(7);
  return o;
}

async function refresh() {
  const res = await fetch("/api/created");
  const data = await res.json();
  const grid = $("#grid");
  $("#empty").hidden = data.videos.length > 0;
  $("#count").textContent = data.videos.length ? `(${data.videos.length})` : "";
  grid.innerHTML = "";
  data.videos.forEach((v) => {
    const card = document.createElement("figure");
    card.className = "created-card";
    card.innerHTML = `
      <figcaption>
        <span class="cname">${v.filename}</span>
        <span class="badge on">${originLabel(v.origin)}</span>
        ${v.from_clip ? `<span class="badge">from ${v.from_clip}</span>` : ""}
      </figcaption>
      <video src="/created-media/${v.id}/${encodeURIComponent(v.source_name)}" controls playsinline preload="metadata"></video>
      <div class="created-foot">
        <span class="dim">${(v.size_bytes / 1048576).toFixed(2)} MB</span>
        <button class="del" data-id="${v.id}">Remove</button>
      </div>`;
    card.querySelector(".del").addEventListener("click", async () => {
      if (!confirm(`Remove ${v.filename} from the vault?`)) return;
      await fetch(`/api/created/${v.id}`, { method: "DELETE" });
      refresh();
    });
    grid.appendChild(card);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupUpload();
  refresh();
});
