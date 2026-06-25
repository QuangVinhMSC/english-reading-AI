// Config panel — API key, per-feature models, and user-controlled Drive sync.
const Cfg = (() => {
  let cfg = null;
  let modelsCfg = null;

  async function loadConfig() {
    cfg = await fetch("/api/config/state").then((r) => r.json());
    renderKeyState();
    await renderDriveSection();
  }

  function renderKeyState() {
    document.getElementById("key_state").textContent =
      cfg.key_ok ? `Active key: ${cfg.key_masked}` : "No API key set — AI features are disabled.";
    document.getElementById("key_drive_btn").disabled = !cfg.has_remote_env;
  }

  async function confirmKey() {
    const input = document.getElementById("key_input");
    const key = input.value.trim();
    if (!key) return;
    await fetch("/api/config/key", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
    });
    input.value = "";
    // First-time backup: if signed in but Drive is empty, seed it (key included).
    if (cfg.drive_connected && !cfg.drive_has_data) {
      await fetch("/api/drive/upload-initial", { method: "POST" });
    }
    await loadConfig();
  }

  async function loadKeyFromDrive() {
    await fetch("/api/config/key-from-drive", { method: "POST" });
    await loadConfig();
  }

  async function uploadInitial() {
    document.getElementById("drive_data_section").innerHTML = "Uploading local data to Drive…";
    await fetch("/api/drive/upload-initial", { method: "POST" });
    await loadConfig();
  }

  async function syncFromDrive() {
    if (!confirm("This replaces your LOCAL data with the Drive version. Continue?")) return;
    document.getElementById("drive_data_section").innerHTML = "Applying Drive data…";
    await fetch("/api/drive/apply-remote", { method: "POST" });
    await loadConfig();
  }

  // Fresh sign-in where local and Drive differ: keep THIS computer's data and
  // overwrite the Drive backup (clears the compare state).
  async function keepLocal() {
    if (!confirm("Keep this computer's data and overwrite the Drive backup?")) return;
    document.getElementById("drive_data_section").innerHTML = "Uploading local data to Drive…";
    await fetch("/api/drive/upload-initial", { method: "POST" });
    await loadConfig();
  }

  async function signOutDrive() {
    if (!confirm("Sign out of Google Drive? Your local data stays on this computer.")) return;
    await fetch("/api/drive/signout", { method: "POST" });
    await loadConfig();
    if (window.refreshDriveButton) window.refreshDriveButton();
  }

  function signedInHeader() {
    return `<div class="flex items-center justify-between mb-3">
        <span class="text-sm text-green-700">☁ Signed in to Google Drive</span>
        <button onclick="Cfg.signOutDrive()"
          class="text-xs px-2.5 py-1 rounded-md border border-gray-200 text-gray-600 hover:bg-gray-50">
          Sign out / switch account
        </button>
      </div>`;
  }

  async function renderDriveSection() {
    const el = document.getElementById("drive_data_section");
    if (!cfg.drive_connected) {
      el.innerHTML = `Not signed in. Click <strong>Sign in to Drive</strong> (top-right) to back up and sync your data across computers.`;
      return;
    }
    if (!cfg.drive_has_data) {
      el.innerHTML = signedInHeader() + `
        <p class="mb-3 text-gray-600">Your Drive has no backup yet.</p>
        <button onclick="Cfg.uploadInitial()"
          class="text-sm px-4 py-2 rounded-md bg-green-600 text-white hover:bg-green-700">
          Upload local data to Drive
        </button>
        <p class="text-xs text-gray-400 mt-2">Creates your first cloud backup (includes your API key).</p>`;
      return;
    }
    if (cfg.needs_compare) {
      el.innerHTML = signedInHeader() + "Downloading Drive data for comparison…";
      await fetch("/api/drive/pull-temp", { method: "POST" });
      const [local, remote] = await Promise.all([
        fetch("/api/stats?source=local").then((r) => r.json()),
        fetch("/api/stats?source=remote").then((r) => r.json()),
      ]);
      el.innerHTML = signedInHeader() + `
        <p class="mb-3 text-gray-600">This computer and your Drive backup may differ. Choose which to keep:</p>
        <div class="grid grid-cols-2 gap-4">
          ${statsCard("This computer (local)", local)}
          ${statsCard("Google Drive", remote)}
        </div>
        <div class="flex gap-2 mt-4">
          <button onclick="Cfg.syncFromDrive()"
            class="text-sm px-4 py-2 rounded-md bg-amber-600 text-white hover:bg-amber-700">
            Use Drive — replace local
          </button>
          <button onclick="Cfg.keepLocal()"
            class="text-sm px-4 py-2 rounded-md border border-gray-300 text-gray-700 hover:bg-gray-50">
            Keep this computer — overwrite Drive
          </button>
        </div>
        <p class="text-xs text-gray-400 mt-2">Nothing changes until you pick one.</p>`;
      return;
    }
    const local = await fetch("/api/stats?source=local").then((r) => r.json());
    el.innerHTML = signedInHeader() + `
      <p class="mb-3 text-gray-600">Your data is backed up to Drive and stays in sync automatically.</p>
      <div class="max-w-xs">${statsCard("This computer (local)", local)}</div>`;
  }

  // ── AI model selection ──────────────────────────────────────────────────────
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function loadModels() {
    modelsCfg = await fetch("/api/config/models").then((r) => r.json());
    renderModels();
  }

  function renderModels() {
    const avail = modelsCfg.available;
    document.getElementById("models_rows").innerHTML = Object.entries(modelsCfg.labels)
      .map(([role, label]) => {
        const cur = modelsCfg.models[role];
        const choices = avail.includes(cur) ? avail : [cur, ...avail];
        const opts = choices.map((m) =>
          `<option value="${escapeHtml(m)}" ${m === cur ? "selected" : ""}>${escapeHtml(m)}</option>`).join("");
        return `<div class="flex items-center justify-between gap-3">
          <span class="text-gray-600">${escapeHtml(label)}</span>
          <select data-role="${role}"
            class="border border-gray-200 rounded-md px-2 py-1 text-sm font-mono min-w-[190px]
                   focus:outline-none focus:border-blue-400">${opts}</select>
        </div>`;
      }).join("");
    document.getElementById("models_available").value = avail.join(", ");
  }

  async function saveModels() {
    const models = {};
    document.querySelectorAll("#models_rows select").forEach((s) => { models[s.dataset.role] = s.value; });
    const available = document.getElementById("models_available").value
      .split(",").map((s) => s.trim()).filter(Boolean);
    const status = document.getElementById("models_status");
    status.textContent = "Saving…";
    modelsCfg = await fetch("/api/config/models", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ models, available }),
    }).then((r) => r.json());
    renderModels();
    status.textContent = "Saved.";
    setTimeout(() => (status.textContent = ""), 1500);
  }

  return {
    init() { loadConfig(); loadModels(); },
    // Re-check key/Drive state on re-open (e.g. just after Drive sign-in); model
    // selections and the key input keep their in-panel state.
    show() { loadConfig(); },
    confirmKey, loadKeyFromDrive, uploadInitial, syncFromDrive, keepLocal, signOutDrive, saveModels,
  };
})();
Router.register("config", Cfg);
