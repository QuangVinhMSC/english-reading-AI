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
