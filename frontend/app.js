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

// Mark active nav link
(function () {
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  document.querySelectorAll("nav a").forEach((a) => {
    const href = a.getAttribute("href").replace(/\/$/, "") || "/";
    if (href === path) {
      a.classList.add("text-blue-600", "font-semibold");
      a.classList.remove("text-gray-500");
    }
  });
})();

// ── Persistent (closable) Reader tab ────────────────────────────────────────
function renderReaderTab() {
  const slot = document.getElementById("reader_tab_slot");
  if (!slot) return;
  const open = JSON.parse(localStorage.getItem("open_reader") || "null");
  if (!open) { slot.innerHTML = ""; return; }
  const active = location.pathname === `/reader/${open.slug}`;
  slot.innerHTML = `
    <span class="mx-1 text-gray-200">|</span>
    <span class="inline-flex items-center gap-1.5 text-sm rounded-md px-2 py-0.5
      ${active ? "bg-blue-50 text-blue-700" : "text-gray-500 hover:text-gray-800"}">
      <a href="/reader/${open.slug}" class="truncate max-w-[12rem]">📖 ${open.topic}</a>
      <button onclick="closeReaderTab(event)" class="text-gray-400 hover:text-red-500">✕</button>
    </span>`;
}

function closeReaderTab(e) {
  if (e) { e.preventDefault(); e.stopPropagation(); }
  localStorage.removeItem("open_reader");
  if (location.pathname.startsWith("/reader/")) location.href = "/passages";
  else renderReaderTab();
}

document.addEventListener("DOMContentLoaded", renderReaderTab);
