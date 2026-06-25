// Stats panel — coverage donuts + per-CEFR/domain tables.
const Stats = (() => {
  const CIRC = 2 * Math.PI * 15.9;

  function fillDonut(ringId, pctId, appeared, total) {
    const pct = total ? Math.round(appeared / total * 100) : 0;
    const dash = (pct / 100) * CIRC;
    document.getElementById(ringId).setAttribute("stroke-dasharray", `${dash.toFixed(1)},${CIRC.toFixed(1)}`);
    document.getElementById(pctId).textContent = `${pct}%`;
  }

  function weightBar(w) {
    const pct = Math.min(100, Math.round(w / 1.25 * 100));
    const color = w >= 0.8 ? "bg-green-400" : w >= 0.5 ? "bg-yellow-400" : "bg-red-400";
    return `<div class="flex items-center gap-2 justify-end">
      <div class="w-14 bg-gray-100 rounded-full h-1.5 overflow-hidden">
        <div class="${color} h-1.5 rounded-full" style="width:${pct}%"></div>
      </div>
      <span class="w-10 text-right tabular-nums">${w}</span>
    </div>`;
  }

  function appearedBar(pct) {
    const color = pct >= 60 ? "bg-green-400" : pct >= 30 ? "bg-yellow-400" : "bg-red-400";
    return `<div class="flex items-center gap-2 justify-end">
      <div class="w-14 bg-gray-100 rounded-full h-1.5 overflow-hidden">
        <div class="${color} h-1.5 rounded-full" style="width:${pct}%"></div>
      </div>
      <span class="w-9 text-right tabular-nums text-gray-500">${pct}%</span>
    </div>`;
  }

  function fillTable(tbodyId, rows, cols) {
    const tb = document.getElementById(tbodyId);
    tb.innerHTML = "";
    rows.forEach(r => {
      const tr = document.createElement("tr");
      tr.className = "border-b border-gray-50 last:border-0";
      tr.innerHTML = cols.map((c, i) => {
        const val = r[c];
        const align = i === 0 ? "text-left" : "text-right";
        const content = c === "avg_weight"   ? weightBar(val)
                      : c === "appeared_pct" ? appearedBar(val)
                      : val;
        return `<td class="py-1.5 ${align} text-gray-700">${content}</td>`;
      }).join("");
      tb.appendChild(tr);
    });
  }

  async function load() {
    const data = await fetch("/api/stats").then(r => r.json());
    const s = data.summary;
    fillDonut("vocab_ring",   "vocab_pct",   s.vocab_appeared,   s.vocab_total);
    fillDonut("grammar_ring", "grammar_pct", s.grammar_appeared, s.grammar_total);
    document.getElementById("vocab_appeared").textContent   = s.vocab_appeared.toLocaleString();
    document.getElementById("vocab_not_yet").textContent    = (s.vocab_total - s.vocab_appeared).toLocaleString();
    document.getElementById("grammar_appeared").textContent = s.grammar_appeared;
    document.getElementById("grammar_not_yet").textContent  = s.grammar_total - s.grammar_appeared;

    fillTable("words_cefr",    data.words.by_cefr,    ["cefr",   "count", "appeared_pct", "avg_weight"]);
    fillTable("words_domain",  data.words.by_domain,  ["domain", "count", "appeared_pct", "avg_weight"]);
    fillTable("grammar_cefr",  data.grammar.by_cefr,  ["cefr",   "count", "appeared_pct", "avg_weight"]);
    fillTable("newwords_cefr", data.newwords.by_cefr, ["cefr",   "count"]);

    document.getElementById("newwords_total").innerHTML =
      `<td class="pt-2 text-gray-500">Total</td><td class="pt-2 text-right text-gray-500">${data.newwords.total}</td>`;
  }

  // Re-fetch each time Stats is opened so coverage reflects recent activity.
  return { init() { load(); }, show() { load(); } };
})();
Router.register("stats", Stats);
