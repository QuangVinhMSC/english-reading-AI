// Library panel — passage grid + preview modal (modal markup lives at body level).
const Lib = (() => {
  async function load() {
    const passages = await fetch("/api/passages").then(r => r.json());
    const grid = document.getElementById("grid");
    grid.innerHTML = "";
    document.getElementById("count").textContent = passages.length
      ? `${passages.length} passage${passages.length !== 1 ? "s" : ""}` : "";

    if (!passages.length) {
      document.getElementById("empty").classList.remove("hidden");
      return;
    }
    document.getElementById("empty").classList.add("hidden");

    passages.forEach(p => {
      const card = document.createElement("div");
      card.className = "bg-white rounded-xl border border-gray-200 p-4 hover:border-blue-300 hover:shadow-sm cursor-pointer transition-all";
      card.innerHTML = `
        <h3 class="font-medium text-gray-800 text-sm leading-snug mb-2">${p.topic}</h3>
        <div class="flex flex-wrap gap-1.5 mb-3">
          ${levelBadge(p.grammar_level, "G")}
          ${levelBadge(p.vocab_level, "V")}
          ${domainBadge(p.domain)}
        </div>
        <div class="flex items-center justify-between mt-1">
          <p class="text-xs text-gray-400">${p.word_count} words</p>
          <div class="flex items-center gap-3">
            <button onclick="Lib.del(event, '${p.slug}', this)"
              class="text-xs text-gray-400 hover:text-red-600 font-medium" title="Delete passage">🗑 Delete</button>
            <a href="#/reader/${p.slug}" onclick="event.stopPropagation()"
              class="text-xs text-blue-600 hover:text-blue-800 font-medium">Open in Reader →</a>
          </div>
        </div>`;
      card.onclick = () => openPassage(p.slug);
      grid.appendChild(card);
    });
  }

  async function openPassage(slug) {
    const data = await fetch(`/api/passages/${slug}`).then(r => r.json());
    document.getElementById("modal_del").onclick = (e) => del(e, slug);
    document.getElementById("modal_title").textContent = data.topic;
    document.getElementById("modal_wc").textContent = data.word_count + " words";
    document.getElementById("modal_badges").innerHTML = [
      levelBadge(data.grammar_level, "Grammar"),
      levelBadge(data.vocab_level, "Vocab"),
      domainBadge(data.domain),
    ].join("");

    const textEl = document.getElementById("modal_text");
    textEl.innerHTML = "";
    data.text.split(/\n+/).filter(p => p.trim()).forEach(para => {
      const m = para.match(/^([A-H])\.\s*/);
      const p = document.createElement("p");
      if (m) p.innerHTML = `<span class="font-bold text-blue-600 mr-1">${m[1]}.</span>${para.slice(m[0].length)}`;
      else p.textContent = para;
      textEl.appendChild(p);
    });

    document.getElementById("modal").classList.remove("hidden");
    document.body.style.overflow = "hidden";
  }

  function closeModal(e) {
    if (e && e.target !== document.getElementById("modal") && e.type !== "click") return;
    document.getElementById("modal").classList.add("hidden");
    document.body.style.overflow = "";
  }

  // Escape closes the modal (no-op when it's already hidden).
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !document.getElementById("modal").classList.contains("hidden")) closeModal();
  });

  async function del(e, slug, btn) {
    if (e) { e.preventDefault(); e.stopPropagation(); }
    if (!confirm("Delete this passage and its questions/answers? This cannot be undone.")) return;
    if (btn) { btn.disabled = true; btn.textContent = "Deleting…"; }
    try {
      const r = await fetch(`/api/passages/${slug}`, { method: "DELETE" });
      if (!r.ok) throw new Error("delete failed");
    } catch (_) {
      alert("Could not delete the passage.");
      if (btn) { btn.disabled = false; btn.textContent = "🗑 Delete"; }
      return;
    }
    // If this passage is the open Reader tab, close it.
    const open = JSON.parse(localStorage.getItem("open_reader") || "null");
    if (open && open.slug === slug) closeReaderTab();
    closeModal();
    load();
  }

  // Refresh on each open so newly generated passages show up (no in-progress
  // state to preserve here).
  return { init() { load(); }, show() { load(); }, openPassage, closeModal, del };
})();
Router.register("library", Lib);
