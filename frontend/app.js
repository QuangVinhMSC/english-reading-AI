// ── Shared helpers (used by panels) ─────────────────────────────────────────
const LEVEL_LABELS = { lv1: "B1+", lv2: "B2−", lv3: "B2", lv4: "B2+", lv5: "C1" };

const CEFR_COLORS = {
  A1: "bg-green-100 text-green-700",
  A2: "bg-green-100 text-green-700",
  B1: "bg-blue-100 text-blue-700",
  B2: "bg-indigo-100 text-indigo-700",
  C1: "bg-purple-100 text-purple-700",
  C2: "bg-red-100 text-red-700",
};

function badge(text, colorClass) {
  return `<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ${colorClass}">${text}</span>`;
}

function levelBadge(lv, prefix) {
  const label = LEVEL_LABELS[lv] || lv;
  return badge(`${prefix}: ${lv} — ${label}`, "bg-gray-100 text-gray-600");
}

function cefrBadge(cefr) {
  return badge(cefr, CEFR_COLORS[cefr] || "bg-gray-100 text-gray-600");
}

function domainBadge(domain) {
  return badge(domain, "bg-orange-100 text-orange-700");
}

// ── SPA router ───────────────────────────────────────────────────────────────
// One never-reloaded document with <section id="pane-*"> panels. Switching just
// shows/hides, so each panel's state (in-flight SSE, scroll, form values, JS vars)
// survives. Routing is hash-based: #/generate #/library #/stats #/config
// #/reader/<slug>. Panels register a module with optional init(param)/show(param);
// init runs once (lazy), show runs on later visits.
const VALID_ROUTES = ["generate", "library", "stats", "config", "reader"];
const _panels = {};
const _inited = {};

const Router = {
  register(name, mod) { _panels[name] = mod; },
  go(path) {
    const target = "#" + (path.startsWith("/") ? path : "/" + path);
    if (location.hash === target) _route(); else location.hash = target;
  },
  start() {
    window.addEventListener("hashchange", _route);
    _route();
  },
  current: "generate",
};
window.Router = Router;

function _parseHash() {
  let h = (location.hash || "").replace(/^#/, "");
  if (!h) {
    // First load / deep link: derive the route from the server path.
    const p = location.pathname.replace(/\/+$/, "");
    if (p === "/passages") h = "/library";
    else if (p === "/stats") h = "/stats";
    else if (p === "/config") h = "/config";
    else if (p.startsWith("/reader/")) h = "/reader/" + p.slice("/reader/".length);
    else h = "/generate";
  }
  const parts = h.replace(/^\//, "").split("/");
  return { name: parts[0] || "generate", param: decodeURIComponent(parts.slice(1).join("/")) };
}

function _route() {
  let { name, param } = _parseHash();
  if (!VALID_ROUTES.includes(name)) name = "generate";
  Router.current = name;

  VALID_ROUTES.forEach((n) => {
    const pane = document.getElementById("pane-" + n);
    if (pane) pane.classList.toggle("hidden", n !== name);
  });

  document.querySelectorAll("[data-route]").forEach((a) => {
    const on = a.getAttribute("data-route") === name;
    a.classList.toggle("text-blue-600", on);
    a.classList.toggle("font-semibold", on);
    a.classList.toggle("text-gray-500", !on);
  });

  const mod = _panels[name];
  if (mod) {
    if (!_inited[name]) { _inited[name] = true; if (mod.init) mod.init(param); }
    else if (mod.show) mod.show(param);
  }
  renderReaderTab();
}

// ── Persistent (closable) Reader tab ────────────────────────────────────────
function renderReaderTab() {
  const slot = document.getElementById("reader_tab_slot");
  if (!slot) return;
  const open = JSON.parse(localStorage.getItem("open_reader") || "null");
  if (!open) { slot.innerHTML = ""; return; }
  const active = Router.current === "reader" && location.hash.startsWith("#/reader/" + open.slug);
  slot.innerHTML = `
    <span class="mx-1 text-gray-200">|</span>
    <span class="inline-flex items-center gap-1.5 text-sm rounded-md px-2 py-0.5
      ${active ? "bg-blue-50 text-blue-700" : "text-gray-500 hover:text-gray-800"}">
      <a href="#/reader/${open.slug}" class="truncate max-w-[12rem]">📖 ${open.topic}</a>
      <button onclick="closeReaderTab(event)" class="text-gray-400 hover:text-red-500">✕</button>
    </span>`;
}

function closeReaderTab(e) {
  if (e) { e.preventDefault(); e.stopPropagation(); }
  localStorage.removeItem("open_reader");
  if (Router.current === "reader") Router.go("/library");
  else renderReaderTab();
}

// ── Sign in to Drive button (in the shell nav) ──────────────────────────────────
async function refreshDriveButton() {
  const btn = document.getElementById("drive_btn");
  if (!btn || btn.dataset.busy === "1") return;
  let connected = false;
  try { connected = (await fetch("/api/drive/state").then((r) => r.json())).connected; } catch (_) {}
  if (connected) {
    btn.textContent = "☁ Drive ✓";
    btn.className = "text-sm px-2.5 py-1 rounded-md border border-green-200 bg-green-50 text-green-700 hover:bg-green-100";
    btn.title = "Signed in to Google Drive — open Config to sync";
  } else {
    btn.textContent = "☁ Sign in to Drive";
    btn.className = "text-sm px-2.5 py-1 rounded-md border border-gray-200 text-gray-600 hover:bg-gray-50";
    btn.title = "Sign in to back up & sync your data (and API key)";
  }
}
window.refreshDriveButton = refreshDriveButton;

async function onDriveClick() {
  const btn = document.getElementById("drive_btn");
  if (!btn) return;
  // Already signed in → just go to Config (compare/sync there).
  try {
    if ((await fetch("/api/drive/state").then((r) => r.json())).connected) {
      Router.go("/config"); return;
    }
  } catch (_) {}
  btn.dataset.busy = "1";
  btn.textContent = "☁ Opening sign-in…";
  btn.disabled = true;
  try { await fetch("/api/drive/signin", { method: "POST" }); } catch (_) {}
  // OAuth runs in the background (status pill shows progress). When connected,
  // go to the Config tab as the spec requires.
  let n = 0;
  const t = setInterval(async () => {
    let connected = false;
    try { connected = (await fetch("/api/drive/state").then((r) => r.json())).connected; } catch (_) {}
    if (connected) { clearInterval(t); btn.dataset.busy = "0"; btn.disabled = false; refreshDriveButton(); Router.go("/config"); }
    else if (++n > 90) { clearInterval(t); btn.dataset.busy = "0"; btn.disabled = false; refreshDriveButton(); }
  }, 2000);
}
window.onDriveClick = onDriveClick;

// ── Guard for AI actions: send the user to the Config panel when no key is set ──
async function requireKey() {
  try {
    if ((await fetch("/api/status").then((r) => r.json())).key_ok) return true;
  } catch (_) {}
  Router.go("/config");
  return false;
}

// ── Shared stats card (donuts) — used by the Config comparison ──────────────────
function _donut(pct, color) {
  const C = 2 * Math.PI * 15.9;
  const dash = (pct / 100) * C;
  return `<svg width="60" height="60" viewBox="0 0 36 36" style="transform:rotate(-90deg)">
    <circle cx="18" cy="18" r="15.9" fill="none" stroke="#e5e7eb" stroke-width="3"/>
    <circle cx="18" cy="18" r="15.9" fill="none" stroke="${color}" stroke-width="3"
      stroke-linecap="round" stroke-dasharray="${dash.toFixed(1)},${C.toFixed(1)}"/>
  </svg>`;
}

function statsCard(title, s) {
  const sm = (s && s.summary) || {};
  const vp = sm.vocab_total ? Math.round((sm.vocab_appeared / sm.vocab_total) * 100) : 0;
  const gp = sm.grammar_total ? Math.round((sm.grammar_appeared / sm.grammar_total) * 100) : 0;
  const cell = (pct, color, label, a, tot) => `
    <div class="text-center">
      <div class="relative inline-block">${_donut(pct, color)}
        <span class="absolute inset-0 flex items-center justify-center text-xs font-bold text-gray-700">${pct}%</span>
      </div>
      <p class="text-xs text-gray-500 mt-1">${label}</p>
      <p class="text-xs text-gray-700 tabular-nums">${(a || 0).toLocaleString()} / ${(tot || 0).toLocaleString()}</p>
    </div>`;
  return `<div class="border border-gray-200 rounded-lg p-4">
    <h3 class="font-semibold text-gray-700 text-sm mb-3">${title}</h3>
    <div class="flex gap-6 justify-center">
      ${cell(vp, "#6366f1", "Vocab seen", sm.vocab_appeared, sm.vocab_total)}
      ${cell(gp, "#10b981", "Grammar seen", sm.grammar_appeared, sm.grammar_total)}
    </div>
    <p class="text-xs text-gray-400 mt-3 text-center">New words: ${((s && s.newwords) || {}).total || 0}</p>
  </div>`;
}

// ── Desktop app glue: liveness socket (close-to-quit) + status from backend ──
(function () {
  // A WebSocket is the liveness signal: it stays open while the tab is merely
  // hidden/throttled (so the server won't quit on us), but drops the instant the
  // tab/browser is closed (so the server can shut itself down). Auto-reconnect so a
  // page reload re-establishes it.
  function connectAlive() {
    let ws;
    try {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/alive`);
    } catch (_) {
      setTimeout(connectAlive, 2000);
      return;
    }
    ws.onclose = () => setTimeout(connectAlive, 1000);
  }
  connectAlive();

  function els() {
    let pill = document.getElementById("app_status_pill");
    if (!pill) {
      pill = document.createElement("div");
      pill.id = "app_status_pill";
      pill.className = "fixed bottom-3 left-3 z-50 hidden items-center gap-2 px-3 py-1.5 " +
                       "rounded-lg shadow-lg bg-gray-900 text-white text-xs";
      document.body.appendChild(pill);
    }
    let banner = document.getElementById("app_key_banner");
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "app_key_banner";
      // Small pill at the bottom-right (out of the way of the nav/buttons) that
      // routes to Config. The status pill lives bottom-left, so they don't overlap.
      banner.className = "fixed bottom-3 right-3 z-50 hidden items-center gap-2 px-3 py-1.5 " +
                         "rounded-lg shadow-lg bg-red-600 text-white text-xs cursor-pointer";
      banner.onclick = () => { Router.go("/config"); };
      document.body.appendChild(banner);
    }
    return { pill, banner };
  }

  async function pollStatus() {
    try {
      const s = await fetch("/api/status").then((r) => r.json());
      const { pill, banner } = els();
      // Hide on the Config panel itself (you're already where you'd fix it).
      const onConfig = Router.current === "config";
      if (s.key_ok === false && !onConfig) {
        banner.innerHTML = `<span>⚠</span><span>No API key — set one up →</span>`;
        banner.title = s.key_help || "OpenAI API key not set.";
        banner.classList.remove("hidden");
        banner.classList.add("flex");
      } else {
        banner.classList.add("hidden");
        banner.classList.remove("flex");
      }
      const active = /syncing|downloading|uploading|starting|shutting/i.test(s.status || "");
      if (active) {
        pill.innerHTML =
          `<span class="w-2 h-2 rounded-full bg-green-400 animate-pulse"></span><span>${s.status}</span>`;
        pill.classList.remove("hidden");
        pill.classList.add("flex");
      } else {
        pill.classList.add("hidden");
        pill.classList.remove("flex");
      }
    } catch (_) {}
  }
  document.addEventListener("DOMContentLoaded", () => { els(); pollStatus(); refreshDriveButton(); });
  setInterval(pollStatus, 3000);
})();
