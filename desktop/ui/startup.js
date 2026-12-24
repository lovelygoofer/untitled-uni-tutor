// Startup page of the desktop app (#54): waits for the local backend, then opens the
// app it serves. Only this bundled page can call these two Tauri commands.
"use strict";

const invoke = window.__TAURI__.core.invoke;
const $ = (id) => document.getElementById(id);
let timer;

async function poll() {
  let status;
  try {
    status = await invoke("backend_status");
  } catch (error) {
    status = { state: "failed", message: String(error) };
  }
  $("message").textContent = status.message || "Starting Untitled Uni Tutor…";
  if (status.state === "ready" && status.url) {
    window.location.replace(status.url);
    return;
  }
  const failed = status.state === "failed";
  document.body.classList.toggle("failed", failed);
  $("failure").hidden = !failed;
  $("data-dir").textContent = status.data_dir || "unknown";
  $("log-file").textContent = status.log_file || "unknown";
  timer = setTimeout(poll, failed ? 1000 : 150);
}

$("retry").addEventListener("click", async () => {
  clearTimeout(timer);
  await invoke("retry_backend");
  poll();
});

poll();
