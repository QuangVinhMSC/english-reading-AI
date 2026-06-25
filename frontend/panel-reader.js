// Reader panel — passage + Q&A + explanation sessions. Per-slug; kept alive, so
// returning to the tab preserves answers, sessions, and selection state. Opening a
// different passage resets and reloads.
const Rdr = (() => {
  let slug = null;

  // Per-passage state lives server-side (synced to Drive) instead of localStorage,
  // so answers / score / boosted words survive restarts.
  let passageState = { answers: {}, results: null, boosted_words: [] };
  let _stateTimer  = null;

  let passageText   = "";
  let currentSel    = "";
  let currentContext = "";   // sentence containing the current selection
  let questions     = [];
  let userAnswers   = {};
  let grammarPoints = [];

  // Explanation sessions (update 7)
  let sessions   = [];
  let activeId   = null;
  let sessionSeq = 0;

  // ── Entry: load a passage by slug (no-op if it's already the open one) ───────
  async function load(newSlug) {
    if (!newSlug || newSlug === slug) return;
    slug = newSlug;
    passageState = { answers: {}, results: null, boosted_words: [] };
    passageText = ""; currentSel = ""; currentContext = "";
    questions = []; userAnswers = {}; grammarPoints = [];
    sessions = []; activeId = null; sessionSeq = 0;
    resetUI();
    await loadPassage();
    await loadState();
    await loadQuestions();
    highlightTestedWords();
  }

  function resetUI() {
    document.getElementById("p_title").textContent = "";
    document.getElementById("p_badges").innerHTML = "";
    document.getElementById("p_text").innerHTML = "";
    renderBoostedWords();
    const qaList = document.getElementById("qa_list");
    qaList.classList.add("hidden"); qaList.innerHTML = "";
    document.getElementById("qa_results").classList.add("hidden");
    document.getElementById("qa_results_list").innerHTML = "";
    document.getElementById("grammar_list").innerHTML = "";
    const sb = document.getElementById("submit_btn");
    sb.classList.remove("hidden"); sb.disabled = true; sb.textContent = "Submit";
    document.getElementById("qa_progress").textContent = "Loading…";
    document.getElementById("qa_loading").classList.remove("hidden");
    renderTabs();
    showExpState("idle");
    hidePopup();
  }

  // ── Load passage ──────────────────────────────────────────────────────────
  async function loadPassage() {
    const data = await fetch(`/api/passages/${slug}`).then(r => r.json());
    passageText = data.text;

    document.title = `${data.topic} — IELTS Reader`;
    // Persist the open passage so the Reader tab survives navigation.
    localStorage.setItem("open_reader", JSON.stringify({ slug, topic: data.topic }));
    if (typeof renderReaderTab === "function") renderReaderTab();

    document.getElementById("p_title").textContent = data.topic;
    document.getElementById("p_badges").innerHTML = [
      levelBadge(data.grammar_level, "Grammar"),
      levelBadge(data.vocab_level,   "Vocab"),
      domainBadge(data.domain),
      `<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-gray-100 text-gray-500">${data.word_count} words</span>`,
    ].join("");

    const textEl = document.getElementById("p_text");
    textEl.innerHTML = "";
    data.text.split(/\n+/).filter(p => p.trim()).forEach(para => {
      const m = para.match(/^([A-H])\.\s*/);
      const p = document.createElement("p");
      if (m) p.innerHTML = `<span class="font-bold text-blue-600 mr-1.5">${m[1]}.</span>${para.slice(m[0].length)}`;
      else p.textContent = para;
      textEl.appendChild(p);
    });
  }

  // ── Per-passage state ──────────────────────────────────────────────────────
  async function loadState() {
    try {
      passageState = await fetch(`/api/passages/${slug}/state`).then(r => r.json());
    } catch {
      passageState = { answers: {}, results: null, boosted_words: [] };
    }
    passageState.answers       = passageState.answers || {};
    passageState.boosted_words = passageState.boosted_words || [];
    userAnswers = { ...passageState.answers };
    renderBoostedWords();
  }

  function saveState() {
    passageState.answers = userAnswers;
    fetch(`/api/passages/${slug}/state`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers: userAnswers, results: passageState.results }),
    }).catch(() => {});
  }

  function saveStateDebounced() {
    clearTimeout(_stateTimer);
    _stateTimer = setTimeout(saveState, 600);
  }

  async function loadQuestions() {
    try {
      const data = await fetch(`/api/passages/${slug}/questions`, { method: "POST" }).then(r => r.json());
      if (data.error) {
        const msg = data.need_key
          ? `No API key set. <a href="#/config" class="underline font-medium">Open Config →</a> to add one.`
          : escHtml(data.error);
        document.getElementById("qa_loading").innerHTML =
          `<p class="text-xs text-amber-600 p-4 leading-relaxed">${msg}</p>`;
        return;
      }
      questions = data.questions || [];
      if (passageState.results) { renderResults(passageState.results); fetchGrammar(); return; }
      renderQuestions();
    } catch (err) {
      document.getElementById("qa_loading").innerHTML =
        `<p class="text-xs text-red-400 p-4">Failed to load questions. Please reload.</p>`;
    }
  }

  // ── Render questions ──────────────────────────────────────────────────────
  function renderQuestions() {
    const list = document.getElementById("qa_list");
    list.innerHTML = "";
    questions.forEach(q => {
      const div = document.createElement("div");
      div.className = "space-y-2 pb-4 border-b border-gray-100 last:border-0";
      div.innerHTML = `
        <p class="text-xs font-semibold text-indigo-400 uppercase tracking-wide">${typeLabel(q.type)}</p>
        <p class="text-sm text-gray-800 leading-relaxed">${q.id}. ${q.question}</p>
        <div id="q_input_${q.id}">${renderInput(q)}</div>`;
      list.appendChild(div);
    });
    document.getElementById("qa_loading").classList.add("hidden");
    document.getElementById("qa_list").classList.remove("hidden");
    updateProgress();
  }

  function renderInput(q) {
    const saved = userAnswers[q.id] || "";
    if (q.options) {
      return q.options.map(opt => {
        const isTFNG = ["True", "False", "Not Given"].includes(opt);
        const val    = isTFNG ? opt : opt.charAt(0);
        const checked = saved === val ? "checked" : "";
        return `<label class="flex items-start gap-2 cursor-pointer py-0.5 group">
          <input type="radio" name="q${q.id}" value="${val}" ${checked}
            onchange="Rdr.recordAnswer(${q.id}, this.value)"
            class="mt-0.5 shrink-0 accent-blue-600">
          <span class="text-sm text-gray-700 group-hover:text-gray-900">${opt}</span>
        </label>`;
      }).join("");
    }
    const safeVal = saved.replace(/"/g, "&quot;");
    return `<input type="text" value="${safeVal}" placeholder="Type your answer…"
      oninput="Rdr.recordAnswer(${q.id}, this.value)"
      class="w-full border border-gray-200 rounded-lg px-3 py-1.5 text-sm text-gray-700
             focus:outline-none focus:border-blue-400 transition-colors">`;
  }

  function recordAnswer(qid, val) {
    userAnswers[qid] = val.trim();
    saveStateDebounced();
    updateProgress();
  }

  function updateProgress() {
    const answered = questions.filter(q => userAnswers[q.id] && userAnswers[q.id].trim()).length;
    const total    = questions.length;
    document.getElementById("qa_progress").textContent = `${answered} / ${total} answered`;
    document.getElementById("submit_btn").disabled = answered < total;
  }

  // ── Submit & grade ────────────────────────────────────────────────────────
  async function submitAnswers() {
    if (!(await requireKey())) return;
    const btn = document.getElementById("submit_btn");
    btn.disabled = true; btn.textContent = "Grading…";
    try {
      const result = await fetch(`/api/passages/${slug}/evaluate-answers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answers: userAnswers }),
      }).then(r => r.json());
      passageState.results = result;
      renderResults(result);
      fetchGrammar();
    } catch (err) {
      alert("Grading failed. Please try again.");
      btn.disabled = false; btn.textContent = "Submit";
    }
  }

  // ── Render results ────────────────────────────────────────────────────────
  function renderResults(result) {
    const score = result.percent;
    const circ  = 2 * Math.PI * 15.9;
    const dash  = (score / 100) * circ;
    const color = score >= 80 ? "#22c55e" : score >= 60 ? "#f59e0b" : "#ef4444";
    const label = score >= 80 ? "Excellent!" : score >= 60 ? "Good effort!" : "Keep practising!";

    document.getElementById("qa_score_ring").setAttribute("stroke-dasharray", `${dash.toFixed(1)},${circ.toFixed(1)}`);
    document.getElementById("qa_score_ring").setAttribute("stroke", color);
    document.getElementById("qa_score_num").textContent = `${result.score}/${result.total}`;
    document.getElementById("qa_score_label").style.color = color;
    document.getElementById("qa_score_label").textContent = `${score}% — ${label}`;

    const resList = document.getElementById("qa_results_list");
    resList.innerHTML = result.results.map(r => {
      const q       = questions.find(q => q.id === r.id) || {};
      const border  = r.correct ? "border-green-400" : "border-red-400";
      const icon    = r.correct
        ? `<span class="text-green-600 font-bold mr-1">✓</span>`
        : `<span class="text-red-500 font-bold mr-1">✗</span>`;
      const wrong   = !r.correct ? `
        <p class="text-xs text-red-500 mt-1">Your answer: <em>${r.user_answer || "(none)"}</em></p>
        <p class="text-xs text-green-700">Correct: <strong>${r.correct_answer}</strong></p>` : "";
      const explanationHtml = boldQuote(r.explanation || "", r.quote || "");
      const quoteBlock = (r.quote && !r.explanation.includes(r.quote.slice(0, 20)))
        ? `<p class="text-xs text-gray-600 bg-amber-50 border-l-2 border-amber-300 pl-2 py-1 mt-1 italic leading-relaxed"><strong class="not-italic font-semibold text-amber-800">Evidence:</strong> "…${r.quote}…"</p>`
        : "";
      return `<div class="border-l-2 ${border} pl-3 space-y-1">
        <p class="text-xs font-semibold text-indigo-400 uppercase tracking-wide">${typeLabel(q.type || "")}</p>
        <p class="text-sm text-gray-800 leading-relaxed">${icon}${r.id}. ${q.question || ""}</p>
        ${wrong}
        <p class="text-xs text-gray-500 leading-relaxed bg-gray-50 rounded p-2 mt-1">${explanationHtml}</p>
        ${quoteBlock}
      </div>`;
    }).join("");

    document.getElementById("qa_loading").classList.add("hidden");
    document.getElementById("qa_list").classList.add("hidden");
    document.getElementById("submit_btn").classList.add("hidden");
    document.getElementById("qa_results").classList.remove("hidden");
    document.getElementById("qa_progress").textContent = `${result.score} / ${result.total} correct`;
  }

  function resetQuiz() {
    passageState.results = null;
    userAnswers = {};
    saveState();
    grammarPoints = [];
    document.getElementById("grammar_list").innerHTML = "";
    document.getElementById("qa_results").classList.add("hidden");
    document.getElementById("qa_list").classList.add("hidden");
    document.getElementById("qa_loading").classList.remove("hidden");
    document.getElementById("submit_btn").classList.remove("hidden");
    document.getElementById("submit_btn").textContent = "Submit";
    document.getElementById("submit_btn").disabled = true;
    document.getElementById("qa_progress").textContent = "Loading…";
    renderQuestions();
  }

  function boldQuote(explanation, quote) {
    if (!quote || !explanation) return explanation;
    const words = quote.trim().split(/\s+/);
    for (let len = words.length; len >= 3; len--) {
      const phrase = words.slice(0, len).join(" ");
      const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const re = new RegExp(escaped, "i");
      if (re.test(explanation)) {
        return explanation.replace(re, m => `<strong class="text-gray-800 font-semibold">${m}</strong>`);
      }
    }
    return explanation;
  }

  function typeLabel(type) {
    return {
      main_idea: "Main Idea", detail_comprehension: "Detail", inference: "Inference",
      vocabulary_in_context: "Vocabulary in Context", reference: "Reference",
      cause_and_effect: "Cause & Effect", author_purpose: "Author's Purpose",
      true_false_not_given: "True / False / Not Given", sentence_completion: "Sentence Completion",
      summary_completion: "Summary Completion", short_answer: "Short Answer",
    }[type] || type;
  }

  // ── Text selection → popup ────────────────────────────────────────────────
  const popup = document.getElementById("sel_popup");

  document.addEventListener("mouseup", (e) => {
    if (popup.contains(e.target)) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.toString().trim()) { hidePopup(); return; }

    // Only act on selections inside the reader content. (Naturally limits this
    // global listener to the Reader panel — other panes aren't in #reader_scope.)
    const scope = document.getElementById("reader_scope");
    const node  = sel.anchorNode;
    const el    = node.nodeType === 1 ? node : node.parentElement;
    if (!scope || !scope.contains(node) ||
        (el && el.closest("input, textarea, #exp_followup, #sel_popup"))) {
      hidePopup(); return;
    }

    currentSel = sel.toString().trim();
    currentContext = sentenceAround(sel.getRangeAt(0));

    const isSingleWord = currentSel.split(/\s+/).length === 1;
    const boostBtn = document.getElementById("boost_btn");
    boostBtn.classList.toggle("hidden", !isSingleWord);
    boostBtn.classList.toggle("flex", isSingleWord);

    const rect = sel.getRangeAt(0).getBoundingClientRect();
    const midX = rect.left + rect.width / 2;
    const topY = rect.bottom + 8;
    popup.style.top       = `${Math.min(topY, window.innerHeight - 60)}px`;
    popup.style.left      = `${midX}px`;
    popup.style.transform = "translateX(-50%)";
    popup.classList.remove("hidden");

    const pr = popup.getBoundingClientRect();
    if (pr.left < 8)                           popup.style.left = `${midX + (8 - pr.left)}px`;
    else if (pr.right > window.innerWidth - 8) popup.style.left = `${midX - (pr.right - window.innerWidth + 8)}px`;
  });

  document.addEventListener("mousedown", (e) => {
    if (!popup.contains(e.target)) hidePopup();
  });

  function hidePopup() { popup.classList.add("hidden"); }

  function sentenceAround(range) {
    const startEl = (range.startContainer.nodeType === 1 ? range.startContainer
                     : range.startContainer.parentElement);
    const block = startEl && startEl.closest("p, li, h1, h2, h3, h4, td, div");
    const fullText = (block ? block.textContent : (range.startContainer.textContent || ""));
    if (!fullText) return "";
    const sel = range.toString().trim();
    let at = sel ? fullText.indexOf(sel) : -1;
    let startIdx = at >= 0 ? at : 0;
    let endIdx   = at >= 0 ? at + sel.length : fullText.length;
    let s = startIdx;
    while (s > 0 && !/[.!?]/.test(fullText[s - 1])) s--;
    let e = endIdx;
    while (e < fullText.length && !/[.!?]/.test(fullText[e])) e++;
    if (e < fullText.length) e++;
    return fullText.slice(s, e).trim();
  }

  // ── Explain ───────────────────────────────────────────────────────────────
  async function triggerExplain() {
    hidePopup();
    if (!currentSel) return;
    if (!(await requireKey())) return;

    const isWord = currentSel.split(/\s+/).length === 1;
    const type   = isWord ? "word" : "sentence";
    const key    = type + "|" + currentSel.toLowerCase().trim().replace(/\s+/g, " ");

    const existing = sessions.find(s => s.key === key);
    if (existing) { activateSession(existing.id); return; }

    const selRaw   = currentSel;
    const sentence = currentContext;
    showExpState("loading");
    try {
      const data = await fetch("/api/explain", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: selRaw, passage: passageText, sentence }),
      }).then(r => r.json());
      const sess = createSession({ type, key, data, selRaw, sentence });
      activateSession(sess.id);
    } catch (err) {
      showExpState("error", "Failed to fetch explanation.");
    }
  }

  // ── Session lifecycle ──────────────────────────────────────────────────────
  function createSession({ type, key, data, selRaw, sentence }) {
    const title = type === "word"
      ? (data.headword || selRaw)
      : (selRaw.length > 30 ? selRaw.slice(0, 30) + "…" : selRaw);
    const sess = { id: ++sessionSeq, key, type, title, data, selRaw, sentence, history: [] };
    sessions.push(sess);
    return sess;
  }

  function activateSession(id) {
    activeId = id;
    renderTabs();
    renderSession();
    document.getElementById("exp_idle").classList.add("hidden");
    document.getElementById("exp_loading").classList.add("hidden");
    document.getElementById("exp_content").classList.remove("hidden");
    const input = document.getElementById("exp_followup_input");
    document.getElementById("exp_followup").classList.remove("hidden");
    input.value = "";
    input.focus();
  }

  function closeSession(id, ev) {
    if (ev) ev.stopPropagation();
    const idx = sessions.findIndex(s => s.id === id);
    if (idx === -1) return;
    sessions.splice(idx, 1);
    if (activeId === id) {
      const next = sessions[idx] || sessions[idx - 1];
      if (next) activateSession(next.id);
      else { activeId = null; renderTabs(); showExpState("idle"); }
    } else {
      renderTabs();
    }
  }

  function renderTabs() {
    const bar = document.getElementById("exp_tabs");
    if (!sessions.length) { bar.classList.add("hidden"); bar.innerHTML = ""; return; }
    bar.classList.remove("hidden");
    bar.innerHTML = sessions.map(s => {
      const active = s.id === activeId;
      const cls = active
        ? "bg-gray-50 text-gray-800 font-medium border-b-2 border-b-blue-500"
        : "text-gray-500 hover:bg-gray-50 border-b-2 border-b-transparent";
      return `<div class="flex items-center gap-1.5 px-3 py-2 text-xs border-r border-gray-200
               cursor-pointer whitespace-nowrap max-w-[160px] ${cls}"
               onclick="Rdr.activateSession(${s.id})" title="${escHtml(s.selRaw)}">
          <span class="truncate">${escHtml(s.title)}</span>
          <button onclick="Rdr.closeSession(${s.id}, event)"
            class="shrink-0 w-4 h-4 flex items-center justify-center rounded-full
                   text-gray-400 hover:bg-gray-200 hover:text-gray-700 leading-none">×</button>
        </div>`;
    }).join("");
  }

  function renderSession() {
    const sess = sessions.find(s => s.id === activeId);
    if (!sess) return;
    const el = document.getElementById("exp_content");
    el.innerHTML = cardHtml(sess.data, sess.selRaw) + threadHtml(sess.history);
    const log = document.getElementById("exp_thread");
    if (log) log.scrollTop = log.scrollHeight;
  }

  // ── Follow-up thread ───────────────────────────────────────────────────────
  function threadHtml(history) {
    if (!history.length) return "";
    const bubbles = history.map(m => bubbleHtml(m.role, m.content)).join("");
    return `<div id="exp_thread" class="mt-5 pt-4 border-t border-gray-200 space-y-2">${bubbles}</div>`;
  }

  function bubbleHtml(role, text) {
    const cls = role === "user"
      ? "ml-auto max-w-[85%] bg-blue-600 text-white rounded-lg px-2.5 py-1.5"
      : "mr-auto max-w-[85%] bg-gray-100 text-gray-800 rounded-lg px-2.5 py-1.5 whitespace-pre-wrap";
    return `<div class="${cls} text-sm">${escHtml(text)}</div>`;
  }

  async function sendFollowup(e) {
    e.preventDefault();
    const sess = sessions.find(s => s.id === activeId);
    if (!sess) return;
    const input = document.getElementById("exp_followup_input");
    const text = input.value.trim();
    if (!text) return;
    if (!(await requireKey())) return;
    input.value = "";

    sess.history.push({ role: "user", content: text });
    sess.history.push({ role: "assistant", content: "…" });
    renderSession();
    try {
      const data = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: sess.history.slice(0, -1),
          passage: passageText,
          selection: sess.selRaw,
          explanation: JSON.stringify(sess.data),
        }),
      }).then(r => r.json());
      sess.history[sess.history.length - 1] = { role: "assistant", content: data.reply };
    } catch {
      sess.history[sess.history.length - 1] = { role: "assistant", content: "⚠️ Lỗi kết nối." };
    }
    renderSession();
  }

  function cardHtml(data, sel) {
    if (data.type === "word") {
      const hw = data.headword || data.word || sel;
      const speakWord = data.headword || data.surface || data.word || sel;
      const isRich = data.headword !== undefined || data.sentence_en !== undefined;

      if (isRich) {
        const syns = Array.isArray(data.synonyms) ? data.synonyms : [];
        return `
        <div class="space-y-4 fade-in">
          <div class="flex items-start justify-between gap-3">
            <div>
              <h3 class="text-lg font-bold text-gray-800">${escHtml(hw)}</h3>
              <span class="text-xs text-gray-400 font-mono">${escHtml(data.ipa || "")}</span>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              ${data.pos ? `<span class="text-xs px-2 py-0.5 bg-gray-100 text-gray-500 rounded">${escHtml(data.pos)}</span>` : ""}
              ${cefrChip(data.cefr)}
              <button onclick="Rdr.speak('${esc(speakWord)}')"
                class="w-7 h-7 flex items-center justify-center rounded-full hover:bg-gray-200 transition-colors text-gray-500" title="Listen">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M15.536 8.464a5 5 0 010 7.072M12 6v12m-3.536-9.536a5 5 0 000 7.072"/>
                </svg>
              </button>
            </div>
          </div>
          ${data.sentence_en ? `
          <div class="bg-blue-50 rounded-lg p-3 space-y-2">
            <p class="text-xs font-semibold text-blue-400 uppercase tracking-wide">Nghĩa trong ngữ cảnh</p>
            <p class="text-sm text-gray-700 italic leading-relaxed">${highlightSubstring(data.sentence_en, data.target_en)}</p>
            <p class="text-sm text-blue-900 font-medium leading-relaxed">${highlightSubstring(data.sentence_vi || "", data.target_vi)}</p>
          </div>` : ""}
          ${data.meaning_note ? `
          <div class="bg-amber-50 border border-amber-100 rounded-lg p-3">
            <p class="text-xs font-semibold text-amber-500 uppercase tracking-wide mb-1">Cách hình thành nghĩa</p>
            <p class="text-sm text-amber-900 leading-relaxed">${escHtml(data.meaning_note)}</p>
          </div>` : ""}
          ${syns.length ? `
          <div>
            <p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">Từ đồng nghĩa & cách dùng</p>
            <div class="space-y-2">
              ${syns.map(s => `
                <div class="flex gap-2">
                  <span class="text-sm font-medium text-gray-800 shrink-0">${escHtml(s.word || "")}</span>
                  <span class="text-sm text-gray-500 leading-relaxed">${escHtml(s.note || "")}</span>
                </div>`).join("")}
            </div>
          </div>` : ""}
        </div>`;
      }

      return `
        <div class="space-y-4 fade-in">
          <div class="flex items-start justify-between gap-3">
            <div>
              <h3 class="text-lg font-bold text-gray-800">${escHtml(hw)}</h3>
              <span class="text-xs text-gray-400 font-mono">${escHtml(data.ipa || "")}</span>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              <span class="text-xs px-2 py-0.5 bg-gray-100 text-gray-500 rounded">${escHtml(data.pos || "")}</span>
              <button onclick="Rdr.speak('${esc(speakWord)}')"
                class="w-7 h-7 flex items-center justify-center rounded-full hover:bg-gray-200 transition-colors text-gray-500" title="Listen">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M15.536 8.464a5 5 0 010 7.072M12 6v12m-3.536-9.536a5 5 0 000 7.072"/>
                </svg>
              </button>
            </div>
          </div>
          <div class="bg-blue-50 rounded-lg p-3">
            <p class="text-xs font-semibold text-blue-400 uppercase tracking-wide mb-1">Nghĩa tiếng Việt</p>
            <p class="text-sm text-blue-900 font-medium">${escHtml(data.vietnamese || "")}</p>
          </div>
          ${data.example ? `
          <div>
            <p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">Ví dụ trong bài</p>
            <p class="text-sm text-gray-600 italic leading-relaxed">"${escHtml(data.example)}"</p>
          </div>` : ""}
          ${data.notes ? `
          <div>
            <p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">Ghi chú</p>
            <p class="text-sm text-gray-600 leading-relaxed">${escHtml(data.notes)}</p>
          </div>` : ""}
        </div>`;
    }

    // Non-word: Translation + Grammar only.
    return `
      <div class="space-y-4 fade-in">
        <div class="bg-gray-800 rounded-lg p-3">
          <p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">${data.type === "phrase" ? "Cụm từ" : "Câu"}</p>
          <p class="text-sm text-white leading-relaxed">"${escHtml(data.text || sel)}"</p>
        </div>
        <div class="bg-blue-50 rounded-lg p-3">
          <p class="text-xs font-semibold text-blue-400 uppercase tracking-wide mb-1">Dịch nghĩa</p>
          <p class="text-sm text-blue-900 font-medium leading-relaxed">${escHtml(data.translation || data.vietnamese || "")}</p>
        </div>
        ${field("Giải thích ngữ pháp", data.grammar)}
      </div>`;
  }

  function field(label, value) {
    if (!value) return "";
    return `<div>
      <p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">${label}</p>
      <p class="text-sm text-gray-700 leading-relaxed">${escHtml(value)}</p>
    </div>`;
  }

  function showExpState(state, msg = "") {
    document.getElementById("exp_idle").classList.add("hidden");
    document.getElementById("exp_loading").classList.add("hidden");
    document.getElementById("exp_content").classList.add("hidden");
    document.getElementById("exp_followup").classList.add("hidden");
    if (state === "loading") {
      document.getElementById("exp_loading").classList.remove("hidden");
    } else if (state === "content") {
      document.getElementById("exp_content").classList.remove("hidden");
    } else if (state === "error") {
      const el = document.getElementById("exp_content");
      el.innerHTML = `<p class="text-sm text-red-500">${msg}</p>`;
      el.classList.remove("hidden");
    } else {
      document.getElementById("exp_idle").classList.remove("hidden");
    }
  }

  // ── Listen (Web Speech) ───────────────────────────────────────────────────
  function triggerListen() { hidePopup(); speak(currentSel); }

  function speak(text) {
    if (!window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(text);
    utt.lang = "en-US";
    window.speechSynthesis.speak(utt);
  }

  if (!window.speechSynthesis) {
    document.getElementById("listen_btn").classList.add("hidden");
  }

  function esc(s) { return String(s || "").replace(/'/g, "\\'"); }
  function escHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function highlightSubstring(full, part) {
    const safeFull = escHtml(full);
    if (!part) return safeFull;
    const safePart = escHtml(part);
    const idx = safeFull.toLowerCase().indexOf(safePart.toLowerCase());
    if (idx === -1) return safeFull;
    const match = safeFull.slice(idx, idx + safePart.length);
    return safeFull.slice(0, idx)
      + `<span class="bg-yellow-200 rounded px-0.5">${match}</span>`
      + safeFull.slice(idx + safePart.length);
  }

  function cefrChip(cefr) {
    if (!cefr) return "";
    const band = String(cefr).trim().charAt(0).toUpperCase();
    const colors = { A: "bg-green-100 text-green-700", B: "bg-amber-100 text-amber-700", C: "bg-violet-100 text-violet-700" };
    const cls = colors[band] || "bg-gray-100 text-gray-500";
    return `<span class="text-xs px-2 py-0.5 ${cls} rounded font-medium">${escHtml(cefr)}</span>`;
  }

  // ── Grammar ────────────────────────────────────────────────────────────────
  function fetchGrammar() {
    fetch(`/api/passages/${slug}/grammar`).then(r => r.json())
      .then(data => { grammarPoints = data.grammar_points || []; renderGrammarSection(); })
      .catch(() => {});
  }

  function gCefrBadge(level) {
    const colors = {
      A1: "bg-green-100 text-green-700",  A2: "bg-green-100 text-green-700",
      B1: "bg-blue-100 text-blue-700",    B2: "bg-indigo-100 text-indigo-700",
      C1: "bg-purple-100 text-purple-700", C2: "bg-red-100 text-red-700",
    };
    const cls = colors[level] || "bg-gray-100 text-gray-600";
    return `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-xs font-medium ${cls}">${escHtml(level)}</span>`;
  }

  function grammarDetail(label, content, mono = false, extraClass = "") {
    if (!content) return "";
    return `<details class="border-t border-gray-100">
      <summary class="px-3 py-1.5 text-xs font-semibold text-gray-400 uppercase tracking-wide cursor-pointer hover:bg-gray-50 select-none list-none">${label}</summary>
      <p class="px-3 pb-3 text-xs leading-relaxed ${mono ? "font-mono text-gray-600" : "text-gray-700"} ${extraClass}">${escHtml(content)}</p>
    </details>`;
  }

  function renderGrammarSection() {
    const section = document.getElementById("grammar_section");
    const list    = document.getElementById("grammar_list");
    const badge   = document.getElementById("grammar_count_badge");
    list.innerHTML = "";
    if (!grammarPoints.length) { badge.textContent = ""; return; }
    badge.textContent = `${grammarPoints.length} structure${grammarPoints.length !== 1 ? "s" : ""}`;
    section.setAttribute("open", "");
    grammarPoints.forEach(p => {
      const card = document.createElement("div");
      card.className = "border border-gray-200 rounded-lg overflow-hidden";
      card.innerHTML = `
        <div class="p-3">
          <div class="flex items-center gap-2 mb-1.5">
            ${gCefrBadge(p.level)}
            <span class="text-xs text-gray-400">${escHtml(p.category || "")}</span>
          </div>
          <p class="text-sm font-semibold text-gray-800 mb-2">${escHtml(p.name)}</p>
          ${p.example ? `<p class="text-xs text-amber-800 bg-amber-50 border-l-2 border-amber-300 pl-2 py-1 italic leading-relaxed">"${escHtml(p.example)}"</p>` : ""}
        </div>
        ${grammarDetail("Explanation", p.explanation)}
        ${grammarDetail("Form", p.form, true)}
        ${grammarDetail("When to use", p.when_to_use)}
        ${grammarDetail("Common mistakes", p.common_mistakes, false, "text-red-600")}`;
      list.appendChild(card);
    });
  }

  // ── Boost ─────────────────────────────────────────────────────────────────
  async function triggerBoost() {
    const word = currentSel.trim();
    hidePopup();
    if (!word || word.split(/\s+/).length > 1) return;
    showBoostToast("Boosting…", "gray");
    const data = await fetch("/api/words/boost", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ word, slug }),
    }).then(r => r.json()).catch(() => null);
    if (!data) { showBoostToast("Error", "red"); return; }
    if (data.found) {
      showBoostToast(`↑ ${data.base_form} boosted`, "green");
      if (data.matched && !passageState.boosted_words.includes(data.matched)) {
        passageState.boosted_words.push(data.matched);
        renderBoostedWords();
      }
    } else {
      showBoostToast(`"${escHtml(word)}" not in vocab`, "gray");
    }
  }

  function renderBoostedWords() {
    const el = document.getElementById("boosted_words");
    const words = passageState.boosted_words || [];
    if (!words.length) { el.classList.add("hidden"); el.innerHTML = ""; return; }
    el.classList.remove("hidden");
    el.innerHTML =
      `<p class="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">Boosted words</p>
       <div class="flex flex-wrap gap-1.5">` +
      words.map(w => `<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-green-100 text-green-700">↑ ${escHtml(w)}</span>`).join("") +
      `</div>`;
  }

  function showBoostToast(msg, color = "green") {
    const el = document.getElementById("boost_toast");
    const bg = color === "green" ? "bg-green-600" : color === "red" ? "bg-red-500" : "bg-gray-600";
    el.className = `fixed bottom-6 left-6 z-50 px-4 py-2 rounded-lg shadow-lg text-sm font-medium text-white ${bg}`;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.add("hidden"), 2000);
  }

  // ── Bold tested words ────────────────────────────────────────────────────────
  function highlightTestedWords() {
    const targets = questions.filter(q => q.target_word).map(q => q.target_word);
    if (!targets.length) return;
    const re = new RegExp(`\\b(${targets.map(escapeRe).join("|")})\\b`, "gi");
    document.querySelectorAll("#p_text p").forEach(p => {
      p.innerHTML = p.innerHTML.replace(re, m => `<strong class="font-bold text-gray-900">${m}</strong>`);
    });
  }
  function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

  return {
    init(slugParam) { load(slugParam); },
    show(slugParam) { load(slugParam); },
    submitAnswers, triggerBoost, triggerExplain, triggerListen, sendFollowup,
    resetQuiz, recordAnswer, activateSession, closeSession, speak,
  };
})();
Router.register("reader", Rdr);
