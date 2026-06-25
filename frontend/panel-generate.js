// Generate panel — SSE passage generation. Lives in a kept-alive pane, so an
// in-flight EventSource and the progress log survive tab switches.
const Gen = (() => {
  const STEP_ICONS = ["", "⚙️", "📚", "🎯", "📝", "✍️", "🔍", "✨", "🔗", "💾"];
  let currentTopic = "";

  async function start() {
    if (!(await requireKey())) return;
    const btn = document.getElementById("gen_btn");
    btn.disabled = true;
    btn.textContent = "Generating…";

    document.getElementById("empty_state").classList.add("hidden");
    document.getElementById("passage_wrap").classList.add("hidden");

    const log = document.getElementById("progress_log");
    log.innerHTML = "";
    document.getElementById("progress_wrap").classList.remove("hidden");

    const params = new URLSearchParams({
      grammar_level: document.getElementById("grammar_level").value,
      vocab_level:   document.getElementById("vocab_level").value,
      word_count:    document.getElementById("word_count").value,
      domain:        document.getElementById("domain").value,
    });

    const es = new EventSource(`/api/generate?${params}`);

    es.onmessage = (e) => {
      const data = JSON.parse(e.data);
      if (data.error) {
        appendLog(log, null, null, "Error", data.error, true);
        es.close(); resetBtn(btn); return;
      }
      if (data.topic) currentTopic = data.topic;
      appendLog(log, data.step, data.total, data.label, data.detail);
      if (data.step === data.total && data.passage) {
        showPassage(data); es.close(); resetBtn(btn);
      }
    };

    es.onerror = () => {
      appendLog(log, null, null, "Connection lost", "", true);
      es.close(); resetBtn(btn);
    };
  }

  function appendLog(log, step, total, label, detail, isError = false) {
    const row = document.createElement("div");
    const icon = step ? STEP_ICONS[step] || "•" : "•";
    const prefix = step ? `<span class="text-gray-400 select-none">[${step}/${total}]</span> ` : "";
    const labelClass = isError ? "text-red-600 font-medium" : "font-medium";
    const detailHtml = detail ? `<span class="text-gray-500 font-normal"> — ${detail}</span>` : "";
    row.innerHTML = `${prefix}<span class="text-gray-700">${icon} <span class="${labelClass}">${label}</span>${detailHtml}</span>`;
    log.appendChild(row);
    row.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function showPassage(data) {
    document.getElementById("gen_title").textContent = data.topic || "Generated Passage";
    document.getElementById("gen_wc").textContent = data.passage.split(/\s+/).length + " words";

    document.getElementById("gen_badges").innerHTML = [
      levelBadge(data.grammar_level, "Grammar"),
      levelBadge(data.vocab_level, "Vocab"),
      domainBadge(data.domain),
      data.slug ? `<a href="#/reader/${data.slug}"
        class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-blue-600 text-white hover:bg-blue-700 transition-colors ml-1">
        Open in Reader →</a>` : "",
    ].join("");

    const textEl = document.getElementById("gen_text");
    textEl.innerHTML = "";
    data.passage.split(/\n+/).filter(p => p.trim()).forEach(para => {
      const m = para.match(/^([A-H])\.\s*/);
      const p = document.createElement("p");
      if (m) p.innerHTML = `<span class="font-bold text-blue-600 mr-1">${m[1]}.</span>${para.slice(m[0].length)}`;
      else p.textContent = para;
      textEl.appendChild(p);
    });

    document.getElementById("passage_wrap").classList.remove("hidden");
  }

  function resetBtn(btn) {
    btn.disabled = false;
    btn.textContent = "Generate Passage";
  }

  return { init() {}, start };
})();
Router.register("generate", Gen);
