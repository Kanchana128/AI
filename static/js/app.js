/* KnowQ SaaS Dashboard Controller (100% Offline, Vanilla JS) */

(function () {
  const initialDataEl = document.getElementById("initial-kb-data");
  let kbState = initialDataEl ? JSON.parse(initialDataEl.textContent) : null;
  let evalReport = null;
  let sortState = { key: "index", asc: true };

  const PAGE_TITLES = {
    home: "Home Dashboard",
    upload: "Upload & Fact Extraction",
    kb: "Knowledge Base & Graph",
    ask: "Ask Questions",
    evaluate: "Evaluation Benchmark",
    justification: "Justification & Technique Explainer",
  };

  const graph = new window.KnowQGraph({
    svgId: "kb-graph-svg",
    filtersId: "graph-relation-filters",
    legendSvgId: "fixed-relation-legend-svg",
    inspectorId: "node-inspector",
    searchId: "graph-search",
    inferredToggleId: "toggle-inferred-edges",
    zoomInId: "graph-zoom-in",
    zoomOutId: "graph-zoom-out",
    fitId: "graph-fit-btn",
    fullscreenId: "graph-fullscreen-btn",
    cardId: "kb-graph-card",
  });

  // ---------------- Utilities ----------------
  function esc(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(message, variant = "ok") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = `toast ${variant}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3200);
  }

  // ---------------- Theme & Animations Toggles ----------------
  const themeBtn = document.getElementById("theme-toggle");
  const themeIcon = document.getElementById("theme-icon");
  const animBtn = document.getElementById("anim-toggle");
  const animIcon = document.getElementById("anim-icon");
  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  function animationsEnabled() {
    return document.documentElement.getAttribute("data-animations") !== "off" && !reducedMotionQuery.matches;
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("knowq-theme", theme);
    if (themeIcon) themeIcon.textContent = theme === "dark" ? "Light Mode" : "Dark Mode";
  }

  function applyAnimations(state) {
    document.documentElement.setAttribute("data-animations", state);
    localStorage.setItem("knowq-animations", state);
    if (animIcon) animIcon.textContent = state === "off" ? "Animations: Off" : "Animations: On";
  }

  applyTheme(localStorage.getItem("knowq-theme") || "light");
  applyAnimations(localStorage.getItem("knowq-animations") || (reducedMotionQuery.matches ? "off" : "on"));

  themeBtn?.addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
    if (kbState) {
      graph.renderGraph();
      renderUploadCharts();
    }
    if (evalReport) renderEvalCharts(evalReport);
  });

  animBtn?.addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-animations") === "off" ? "on" : "off";
    applyAnimations(next);
    showToast(`Animations turned ${next}.`, "ok");
  });

  // ---------------- Sidebar, Mobile Drawer & Navigation ----------------
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const hamburger = document.getElementById("hamburger-btn");
  const topbarTitle = document.getElementById("topbar-page-title");

  function closeMobileMenu() {
    sidebar?.classList.remove("open");
    backdrop?.classList.remove("open");
  }

  hamburger?.addEventListener("click", () => {
    sidebar?.classList.toggle("open");
    backdrop?.classList.toggle("open");
  });
  backdrop?.addEventListener("click", closeMobileMenu);

  function showPage(page, pushState = true) {
    const targetPage = PAGE_TITLES[page] ? page : "home";
    document.querySelectorAll(".page-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `page-${targetPage}`);
    });
    document.querySelectorAll(".nav-link").forEach((a) => {
      a.classList.toggle("active", a.dataset.page === targetPage);
    });
    if (topbarTitle) topbarTitle.textContent = PAGE_TITLES[targetPage];

    if (pushState) {
      const url = targetPage === "home" ? "/" : `/${targetPage}`;
      window.history.pushState({ page: targetPage }, "", url);
    }
    closeMobileMenu();

    if (targetPage === "kb" && kbState) {
      graph.setData(kbState.graph, kbState.inferred_triples, { animate: true });
    } else if (targetPage === "home") {
      animateHowItWorks();
    }
  }

  document.querySelectorAll(".nav-link, .nav-jump").forEach((link) => {
    link.addEventListener("click", (e) => {
      const page = link.dataset.page;
      if (page) {
        e.preventDefault();
        showPage(page);
      }
    });
  });

  window.addEventListener("popstate", () => {
    const p = window.location.pathname.replace("/", "") || "home";
    showPage(p, false);
  });

  // Keyboard shortcuts: '/' focuses search/question; 'g' then 'k' jumps to Graph
  let lastKey = "";
  let lastKeyTime = 0;
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    const isTyping = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (isTyping) return;

    if (e.key === "/") {
      e.preventDefault();
      const activeSec = document.querySelector(".page-section.active");
      const target =
        activeSec?.querySelector("#graph-search, #kb-table-search, #question-input, #doc-textarea") ||
        document.getElementById("question-input");
      target?.focus();
    } else if (e.key.toLowerCase() === "g") {
      lastKey = "g";
      lastKeyTime = Date.now();
    } else if (e.key.toLowerCase() === "k" && lastKey === "g" && Date.now() - lastKeyTime < 1000) {
      e.preventDefault();
      showPage("kb");
      lastKey = "";
    }
  });

  // ---------------- Animations Helpers ----------------
  function animateCounter(el, target, suffix = "", duration = 520) {
    if (!el) return;
    const numericTarget = Number(target) || 0;
    if (!animationsEnabled()) {
      el.textContent = numericTarget + suffix;
      return;
    }
    const isFloat = !Number.isInteger(numericTarget);
    const start = performance.now();
    function step(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const val = numericTarget * eased;
      el.textContent = (isFloat ? val.toFixed(1) : Math.round(val)) + suffix;
      if (t < 1) requestAnimationFrame(step);
      else el.textContent = numericTarget + suffix;
    }
    requestAnimationFrame(step);
  }

  function animateHowItWorks() {
    const cards = Array.from(document.querySelectorAll("#home-how-grid .how-card"));
    if (!cards.length) return;
    cards.forEach((c) => c.classList.remove("lit"));
    if (!animationsEnabled()) {
      cards.forEach((c) => c.classList.add("lit"));
      return;
    }
    cards.forEach((c, idx) => {
      setTimeout(() => c.classList.add("lit"), idx * 190);
    });
  }

  function playBuildPipeline(stats) {
    const pipeWrap = document.getElementById("build-pipeline");
    const pipeFill = document.getElementById("build-pipe-fill");
    if (!pipeWrap || !pipeFill) return;
    const steps = Array.from(pipeWrap.querySelectorAll(".pipe-step"));
    steps.forEach((s) => s.classList.remove("active", "done"));

    if (!animationsEnabled()) {
      steps.forEach((s) => s.classList.add("done"));
      pipeFill.style.width = "100%";
    } else {
      pipeFill.style.width = "0%";
      [0, 180, 360, 540].forEach((delay, idx) => {
        setTimeout(() => {
          if (idx > 0) {
            steps[idx - 1].classList.remove("active");
            steps[idx - 1].classList.add("done");
          }
          steps[idx].classList.add("active");
          pipeFill.style.width = `${(idx + 1) * 25}%`;
          if (idx === steps.length - 1) {
            setTimeout(() => {
              steps[idx].classList.remove("active");
              steps[idx].classList.add("done");
            }, 200);
          }
        }, delay);
      });
    }

    animateCounter(document.getElementById("up-stat-stmts"), stats.statements);
    animateCounter(document.getElementById("up-stat-triples"), stats.triples);
    animateCounter(document.getElementById("up-stat-entities"), stats.entities);
    animateCounter(document.getElementById("up-stat-unparsed"), stats.unparsed);
    animateCounter(document.getElementById("up-stat-coverage"), stats.coverage_percent, "%");
    animateCounter(document.getElementById("up-stat-relations"), stats.relations);
  }

  // ---------------- Line-Numbered Editor ----------------
  const docTextarea = document.getElementById("doc-textarea");
  const lineNumEl = document.getElementById("line-numbers");

  function updateLineNumbers() {
    if (!docTextarea || !lineNumEl) return;
    const lines = docTextarea.value.split("\n").length || 1;
    lineNumEl.textContent = Array.from({ length: lines }, (_, i) => i + 1).join("\n");
  }
  docTextarea?.addEventListener("input", updateLineNumbers);
  docTextarea?.addEventListener("scroll", () => {
    if (lineNumEl) lineNumEl.scrollTop = docTextarea.scrollTop;
  });
  updateLineNumbers();

  // ---------------- Knowledge Base Rendering ----------------
  function renderUploadCharts() {
    if (!kbState || !window.KnowQCharts) return;
    const s = kbState.stats;
    const parsed = Math.max(0, s.statements - s.unparsed);
    window.KnowQCharts.renderDonutChart(
      document.getElementById("upload-donut-chart"),
      [
        { label: "Parsed", value: parsed, color: "var(--direct)" },
        { label: "Unparsed", value: s.unparsed, color: "var(--warn)" },
      ],
      `${s.coverage_percent}%`,
      "Coverage"
    );

    const counts = {};
    kbState.triples.forEach((t) => {
      counts[t.relation] = (counts[t.relation] || 0) + 1;
    });
    const relColors = {
      requires: "var(--edge-requires)",
      is_a: "var(--edge-is-a)",
      teaches: "var(--edge-teaches)",
      offered_in: "var(--edge-offered-in)",
      part_of: "var(--edge-part-of)",
      located_in: "var(--edge-located-in)",
      has: "var(--edge-has)",
    };
    const relRows = Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .map(([rel, val]) => ({ label: rel, value: val, color: relColors[rel] || "var(--primary)" }));
    window.KnowQCharts.renderHorizontalBars(document.getElementById("upload-rel-chart"), relRows);
  }

  function renderStatementMapping() {
    const tbody = document.getElementById("upload-mapping-tbody");
    const emptyState = document.getElementById("upload-empty-state");
    const mapWrap = document.getElementById("upload-mapping-wrap");
    if (!tbody || !kbState) return;

    if (!kbState.triples.length) {
      emptyState?.classList.remove("hidden");
      mapWrap?.classList.add("hidden");
      return;
    }
    emptyState?.classList.add("hidden");
    mapWrap?.classList.remove("hidden");

    tbody.innerHTML = kbState.triples
      .map(
        (t) => `
      <tr>
        <td>#${t.statement_number}</td>
        <td>${esc(t.source_statement)}</td>
        <td><span class="badge badge-rel">${esc(t.rule_id)}</span></td>
        <td>
          <span class="badge badge-plain chip-subj">${esc(t.subject_display)}</span>
          <span class="badge badge-plain chip-rel">${esc(t.relation)}</span>
          <span class="badge badge-plain chip-obj">${esc(t.object_display)}</span>
        </td>
      </tr>`
      )
      .join("");
  }

  function renderKB(data, options = {}) {
    kbState = data;
    const s = data.stats;

    const pillLabel = document.getElementById("active-doc-label");
    if (pillLabel) pillLabel.textContent = `${s.source_name} (${s.triples})`;

    const homeDoc = document.getElementById("home-stat-doc");
    if (homeDoc) homeDoc.textContent = s.source_name;

    const mapStats = {
      "home-stat-stmts": s.statements,
      "home-stat-triples": s.triples,
      "home-stat-entities": s.entities,
      "home-stat-relations": s.relations,
      "home-stat-coverage": `${s.coverage_percent}%`,
      "up-stat-stmts": s.statements,
      "up-stat-triples": s.triples,
      "up-stat-entities": s.entities,
      "up-stat-unparsed": s.unparsed,
      "up-stat-coverage": `${s.coverage_percent}%`,
      "up-stat-relations": s.relations,
      "kb-stat-statements": s.statements,
      "kb-stat-triples": s.triples,
      "kb-stat-entities": s.entities,
      "kb-stat-relations": s.relations,
      "kb-stat-unparsed": s.unparsed,
      "kb-stat-coverage": `${s.coverage_percent}%`,
      "count-base": data.triples.length,
      "count-inferred": data.inferred_triples.length,
      "count-unparsed": data.unparsed.length,
    };
    Object.entries(mapStats).forEach(([id, val]) => {
      const el = document.getElementById(id);
      if (el) el.textContent = val;
    });

    if (options.animateBuild) playBuildPipeline(s);

    const relSelect = document.getElementById("kb-relation-filter");
    if (relSelect) {
      const cur = relSelect.value;
      relSelect.innerHTML = `<option value="">All Relations</option>`;
      (data.graph.relations || []).forEach((rel) => {
        const opt = document.createElement("option");
        opt.value = rel;
        opt.textContent = rel;
        relSelect.appendChild(opt);
      });
      relSelect.value = cur;
    }

    renderUploadCharts();
    renderStatementMapping();
    renderTables();
    renderUnparsed(Boolean(options.animateBuild));
    renderRules();
    graph.setData(data.graph, data.inferred_triples, { animate: Boolean(options.animateGraph) });
  }

  function renderTables() {
    if (!kbState) return;
    const relFilter = (document.getElementById("kb-relation-filter")?.value || "").toLowerCase();
    const search = (document.getElementById("kb-table-search")?.value || "").trim().toLowerCase();

    const baseBody = document.getElementById("triples-tbody");
    if (baseBody) {
      const filtered = kbState.triples
        .filter((t) => {
          const matchRel = !relFilter || t.relation.toLowerCase() === relFilter;
          const matchText =
            !search ||
            t.subject_display.toLowerCase().includes(search) ||
            t.object_display.toLowerCase().includes(search) ||
            t.source_statement.toLowerCase().includes(search);
          return matchRel && matchText;
        })
        .sort((a, b) => {
          const k = sortState.key;
          const av = a[k];
          const bv = b[k];
          const cmp =
            typeof av === "number" && typeof bv === "number"
              ? av - bv
              : String(av).localeCompare(String(bv));
          return sortState.asc ? cmp : -cmp;
        });

      baseBody.innerHTML = filtered
        .map(
          (t) => `
        <tr>
          <td>${t.index}</td>
          <td><strong>${esc(t.subject_display)}</strong></td>
          <td><span class="badge badge-rel">${esc(t.relation)}</span></td>
          <td><strong>${esc(t.object_display)}</strong></td>
          <td>${esc(t.source_statement)}</td>
          <td>#${t.statement_number}</td>
        </tr>`
        )
        .join("");
    }

    const infBody = document.getElementById("inferred-tbody");
    if (infBody) {
      const filteredInf = kbState.inferred_triples.filter((t) => {
        const matchRel = !relFilter || t.relation.toLowerCase() === relFilter;
        const matchText =
          !search ||
          t.subject.toLowerCase().includes(search) ||
          t.object.toLowerCase().includes(search) ||
          t.rule_name.toLowerCase().includes(search);
        return matchRel && matchText;
      });
      infBody.innerHTML = filteredInf
        .map(
          (t, i) => `
        <tr>
          <td>${i + 1}</td>
          <td><strong>${esc(t.subject)}</strong></td>
          <td><span class="badge badge-rel">${esc(t.relation)}</span></td>
          <td><strong>${esc(t.object)}</strong></td>
          <td><span class="badge badge-inferred">${esc(t.rule_name)}</span></td>
          <td>${t.derivation.map((d) => `<div>${esc(d)}</div>`).join("")}</td>
        </tr>`
        )
        .join("");
    }
  }

  document.querySelectorAll(".sortable-th").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (sortState.key === key) sortState.asc = !sortState.asc;
      else {
        sortState.key = key;
        sortState.asc = true;
      }
      renderTables();
    });
  });

  function renderUnparsedInto(container, animateItems, isUploadCard) {
    if (!container || !kbState) return;
    if (!kbState.unparsed.length) {
      container.innerHTML = `<div style="padding:10px 12px;border-radius:10px;background:var(--direct-bg);color:var(--direct-fg);border:1px solid var(--direct);font-size:13px;font-weight:600;">0 unparsed statements &mdash; 100% of statements matched extraction rules.</div>`;
      return;
    }
    if (isUploadCard) {
      container.innerHTML = `
        <ul class="unparsed-amber-list">
          ${kbState.unparsed
            .map(
              (u, idx) =>
                `<li class="unparsed-amber-item" style="animation-delay:${animateItems && animationsEnabled() ? idx * 85 : 0}ms"><strong>Stmt #${u.statement_number}:</strong> ${esc(u.text)}</li>`
            )
            .join("")}
        </ul>`;
      return;
    }
    container.innerHTML = `
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Stmt #</th><th>Unparsed Statement</th><th>Reason</th></tr></thead>
          <tbody>
            ${kbState.unparsed
              .map(
                (u) =>
                  `<tr><td>#${u.statement_number}</td><td>${esc(u.text)}</td><td><span class="badge badge-limitation">No pattern rule matched</span></td></tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  function renderUnparsed(animateItems = false) {
    renderUnparsedInto(document.getElementById("unparsed-container"), animateItems, false);
    renderUnparsedInto(document.getElementById("upload-unparsed-container"), animateItems, true);
  }

  function renderRules() {
    const container = document.getElementById("rules-container");
    if (!container || !kbState) return;
    container.innerHTML = (kbState.rules || [])
      .map(
        (r) => `
      <div class="method-card" style="margin-bottom:0;">
        <h4>${esc(r.name)}</h4>
        <code style="display:block;margin:8px 0;">${esc(r.formula)}</code>
        <p class="muted small-note">${esc(r.description)}</p>
      </div>`
      )
      .join("");
  }

  document.querySelectorAll(".subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.kbtab;
      document.querySelectorAll(".subtab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".kbtab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`kbtab-${target}`)?.classList.add("active");
    });
  });
  document.getElementById("kb-relation-filter")?.addEventListener("change", renderTables);
  document.getElementById("kb-table-search")?.addEventListener("input", renderTables);

  // ---------------- Upload & Sample Loading ----------------
  const fileInput = document.getElementById("file-input");
  const fileLabel = document.getElementById("selected-file-name");
  const dropzone = document.getElementById("dropzone");

  fileInput?.addEventListener("change", () => {
    fileLabel.textContent = fileInput.files.length ? fileInput.files[0].name : "No file selected";
  });

  if (dropzone) {
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer.files.length) {
        fileInput.files = e.dataTransfer.files;
        fileLabel.textContent = e.dataTransfer.files[0].name;
      }
    });
  }

  document.getElementById("btn-clear-text")?.addEventListener("click", () => {
    if (docTextarea) docTextarea.value = "";
    if (fileInput) fileInput.value = "";
    if (fileLabel) fileLabel.textContent = "No file selected";
    updateLineNumbers();
    document.getElementById("upload-empty-state")?.classList.remove("hidden");
    document.getElementById("upload-mapping-wrap")?.classList.add("hidden");
    showToast("Editor cleared. Paste text or load a sample.", "warn");
  });

  document.getElementById("upload-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      let res;
      if (fileInput && fileInput.files.length) {
        const fd = new FormData();
        fd.append("file", fileInput.files[0]);
        res = await fetch("/api/upload", { method: "POST", body: fd });
      } else {
        res = await fetch("/api/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: docTextarea.value, source_name: "Pasted Text" }),
        });
      }
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Failed to build Knowledge Base.", "err");
        return;
      }
      renderKB(data, { animateBuild: true });
      showToast(`Built KB: ${data.stats.triples} triples, ${data.stats.unparsed} unparsed.`, "ok");
    } catch (err) {
      showToast("Error communicating with Flask backend.", "err");
    }
  });

  async function loadSampleDoc(sampleName, switchToAsk = false) {
    const res = await fetch("/api/load-sample", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sample: sampleName }),
    });
    const data = await res.json();
    if (res.ok) {
      if (docTextarea && data.raw_text) {
        docTextarea.value = data.raw_text;
        updateLineNumbers();
      }
      if (fileInput) fileInput.value = "";
      if (fileLabel) fileLabel.textContent = "No file selected";
      renderKB(data, { animateBuild: true });
      showToast(`Loaded ${data.stats.source_name} (${data.stats.triples} triples, ${data.stats.coverage_percent}% coverage).`, "ok");
      if (switchToAsk) showPage("ask");
    }
  }

  document.getElementById("btn-load-sample")?.addEventListener("click", () => loadSampleDoc("university_handbook.txt"));
  document.getElementById("btn-load-messy")?.addEventListener("click", () => loadSampleDoc("messy_notes.txt"));
  document.getElementById("empty-load-btn")?.addEventListener("click", () => loadSampleDoc("university_handbook.txt"));
  document.getElementById("home-load-sample")?.addEventListener("click", () => loadSampleDoc("university_handbook.txt", true));
  document.getElementById("btn-replay-how")?.addEventListener("click", animateHowItWorks);

  // ---------------- Ask Questions + Live Reasoning Panel + Replay ----------------
  const chatMessages = document.getElementById("chat-messages");
  const askForm = document.getElementById("ask-form");
  const qInput = document.getElementById("question-input");
  const rpTypeBadge = document.getElementById("rp-type-badge");
  const rpContent = document.getElementById("rp-content");
  const rpGraphBox = document.getElementById("rp-graph-box");
  const rpMiniSvg = document.getElementById("rp-mini-svg");
  const rpVisitedCounter = document.getElementById("rp-visited-counter");

  function badgeClassForType(t) {
    if (t === "Direct") return "badge-direct";
    if (t === "Inferred") return "badge-inferred";
    if (t === "Multi-hop") return "badge-multihop";
    return "badge-notfound";
  }

  function typeText(el, fullText) {
    if (!animationsEnabled()) {
      el.textContent = fullText;
      chatMessages.scrollTop = chatMessages.scrollHeight;
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      const len = fullText.length;
      const stepSize = len > 110 ? 3 : len > 50 ? 2 : 1;
      let idx = 0;
      el.textContent = "";
      const timer = setInterval(() => {
        idx = Math.min(len, idx + stepSize);
        el.textContent = fullText.slice(0, idx);
        chatMessages.scrollTop = chatMessages.scrollHeight;
        if (idx >= len) {
          clearInterval(timer);
          resolve();
        }
      }, 14);
    });
  }

  function buildTimelineSteps(res) {
    const evText = (res.evidence || []).length
      ? res.evidence.map((ev) => `(${ev.subject}, ${ev.relation}, ${ev.object}) [Stmt #${ev.statement_number}]`).join("; ")
      : "None (no supporting triples in KB)";
    return [
      { title: "1. Matched question template", detail: res.template_matched || "NONE" },
      { title: "2. Method or rule chosen", detail: `${res.method} (${res.type})` },
      { title: "3. Evidence triples", detail: evText },
      { title: "4. Final answer", detail: res.answer },
    ];
  }

  function renderMiniSearchIntoPanel(res) {
    const cmp = res.bfs_dfs_comparison;
    if (!cmp || !cmp.bfs_visited || !cmp.bfs_visited.length || !rpMiniSvg || !rpGraphBox) {
      rpGraphBox?.classList.add("hidden");
      return null;
    }
    rpGraphBox.classList.remove("hidden");
    const visited = cmp.bfs_visited;
    const pathEdges = res.path || [];
    const NS = "http://www.w3.org/2000/svg";
    rpMiniSvg.innerHTML = "";

    const nodeList = [];
    const seen = new Set();
    visited.forEach((n) => {
      if (!seen.has(n)) { seen.add(n); nodeList.push(n); }
    });
    pathEdges.forEach((e) => {
      if (!seen.has(e.from)) { seen.add(e.from); nodeList.push(e.from); }
      if (!seen.has(e.to)) { seen.add(e.to); nodeList.push(e.to); }
    });

    const pos = {};
    const stepX = nodeList.length > 1 ? 360 / (nodeList.length - 1) : 0;
    nodeList.forEach((n, i) => {
      pos[n] = { x: nodeList.length === 1 ? 220 : 40 + i * stepX, y: i % 2 === 0 ? 74 : 138 };
    });

    const allEdges = [...(res.evidence || []).map((ev) => ({ from: ev.subject, to: ev.object }))];
    pathEdges.forEach((pe) => {
      if (!allEdges.some((x) => x.from === pe.from && x.to === pe.to)) allEdges.push(pe);
    });

    const edgeEls = [];
    allEdges.forEach((e) => {
      const p1 = pos[e.from];
      const p2 = pos[e.to];
      if (!p1 || !p2) return;
      const line = document.createElementNS(NS, "line");
      line.setAttribute("x1", p1.x);
      line.setAttribute("y1", p1.y);
      line.setAttribute("x2", p2.x);
      line.setAttribute("y2", p2.y);
      line.setAttribute("stroke", "var(--muted)");
      line.setAttribute("stroke-width", "2");
      rpMiniSvg.appendChild(line);
      edgeEls.push({ edge: e, el: line });
    });

    const nodeEls = {};
    nodeList.forEach((name) => {
      const p = pos[name];
      const g = document.createElementNS(NS, "g");
      g.setAttribute("transform", `translate(${p.x},${p.y})`);
      const c = document.createElementNS(NS, "circle");
      c.setAttribute("r", "13");
      c.setAttribute("fill", "var(--muted)");
      c.setAttribute("stroke", "var(--surface)");
      c.setAttribute("stroke-width", "2");
      g.appendChild(c);
      const t = document.createElementNS(NS, "text");
      t.setAttribute("y", "26");
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("font-size", "9.5");
      t.setAttribute("font-weight", "700");
      t.setAttribute("fill", "var(--text)");
      t.textContent = name;
      g.appendChild(t);
      rpMiniSvg.appendChild(g);
      nodeEls[name] = c;
    });

    if (rpVisitedCounter) rpVisitedCounter.textContent = `Nodes visited: ${visited.length}`;
    return { visited, pathEdges, nodeEls, edgeEls };
  }

  function updateReasoningPanel(res) {
    if (!rpContent || !rpTypeBadge) return;
    rpTypeBadge.className = `badge ${badgeClassForType(res.type)}`;
    rpTypeBadge.textContent = `${res.type} · ${res.response_time_ms} ms`;

    const steps = buildTimelineSteps(res);
    rpContent.innerHTML = `
      <div class="timeline-list" style="border-top:none;padding-top:0;margin-top:0;">
        ${steps
          .map(
            (s, i) => `
          <div class="timeline-step done-step" data-rp-step="${i}">
            <span class="step-num">${i + 1}</span>
            <div><strong>${esc(s.title.slice(3))}</strong><div class="muted small-note">${esc(s.detail)}</div></div>
          </div>`
          )
          .join("")}
      </div>
    `;
    return renderMiniSearchIntoPanel(res);
  }

  async function runReplay(bubble, res) {
    updateReasoningPanel(res);
    const miniGraph = renderMiniSearchIntoPanel(res);
    const bubbleSteps = Array.from(bubble.querySelectorAll(".timeline-step"));
    const panelSteps = Array.from(rpContent.querySelectorAll(".timeline-step"));
    const replayBtn = bubble.querySelector(".replay-btn");
    if (replayBtn) {
      replayBtn.disabled = true;
      replayBtn.textContent = "Replaying...";
    }

    if (miniGraph) {
      Object.values(miniGraph.nodeEls).forEach((c) => {
        c.classList.remove("mini-node-visited", "mini-node-path");
        c.setAttribute("fill", "var(--muted)");
      });
      miniGraph.edgeEls.forEach(({ el }) => {
        el.setAttribute("stroke", "var(--muted)");
        el.setAttribute("stroke-width", "2");
      });
      if (rpVisitedCounter) rpVisitedCounter.textContent = `Nodes visited: 0 / ${miniGraph.visited.length}`;
    }

    [...bubbleSteps, ...panelSteps].forEach((el) => {
      el.classList.remove("active-step", "done-step");
      el.classList.add("dimmed");
    });

    const sleep = (ms) => new Promise((r) => setTimeout(r, animationsEnabled() ? ms : 0));
    for (let i = 0; i < bubbleSteps.length; i++) {
      if (i > 0) {
        [bubbleSteps[i - 1], panelSteps[i - 1]].forEach((el) => {
          el?.classList.remove("active-step");
          el?.classList.add("done-step");
        });
      }
      [bubbleSteps[i], panelSteps[i]].forEach((el) => {
        el?.classList.remove("dimmed");
        el?.classList.add("active-step");
      });
      await sleep(550);
    }
    if (bubbleSteps.length) {
      const last = bubbleSteps.length - 1;
      [bubbleSteps[last], panelSteps[last]].forEach((el) => {
        el?.classList.remove("active-step");
        el?.classList.add("done-step");
      });
    }

    if (miniGraph) {
      let count = 0;
      for (const n of miniGraph.visited) {
        count += 1;
        miniGraph.nodeEls[n]?.classList.add("mini-node-visited");
        if (rpVisitedCounter) rpVisitedCounter.textContent = `Nodes visited: ${count} / ${miniGraph.visited.length}`;
        await sleep(350);
      }
      for (const pe of miniGraph.pathEdges) {
        const match = miniGraph.edgeEls.find(
          (x) => (x.edge.from === pe.from && x.edge.to === pe.to) || (x.edge.from === pe.to && x.edge.to === pe.from)
        );
        if (match) {
          match.el.setAttribute("stroke", "var(--direct)");
          match.el.setAttribute("stroke-width", "4");
        }
        [pe.from, pe.to].forEach((nodeName) => {
          miniGraph.nodeEls[nodeName]?.classList.remove("mini-node-visited");
          miniGraph.nodeEls[nodeName]?.classList.add("mini-node-path");
        });
        await sleep(380);
      }
    }

    if (replayBtn) {
      replayBtn.disabled = false;
      replayBtn.textContent = "Replay reasoning";
    }
  }

  async function submitQuestion(q) {
    if (!q.trim()) return;
    const userDiv = document.createElement("div");
    userDiv.className = "chat-msg user";
    userDiv.innerHTML = `<div class="chat-bubble"><p>${esc(q)}</p></div>`;
    chatMessages.appendChild(userDiv);

    const botDiv = document.createElement("div");
    botDiv.className = "chat-msg bot";
    botDiv.innerHTML = `<div class="chat-bubble"><p class="muted"><strong>Thinking</strong><span class="thinking-dots"><span></span><span></span><span></span></span></p></div>`;
    chatMessages.appendChild(botDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    const minWait = new Promise((r) => setTimeout(r, animationsEnabled() ? 220 : 0));
    const [res] = await Promise.all([
      fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      }).then((r) => r.json()),
      minWait,
    ]);

    const steps = buildTimelineSteps(res);
    botDiv.innerHTML = `
      <div class="chat-bubble">
        <div class="answer-text-lg typed-answer"></div>
        <div class="answer-meta">
          <span class="badge ${badgeClassForType(res.type)}">${esc(res.type)}</span>
          <span class="badge badge-rel">${esc(res.method)}</span>
          <span class="muted">${res.response_time_ms} ms</span>
          <button type="button" class="btn btn-secondary btn-sm replay-btn">Replay reasoning</button>
        </div>
        <div class="timeline-list">
          ${steps
            .map(
              (s, i) => `
            <div class="timeline-step done-step">
              <span class="step-num">${i + 1}</span>
              <div><strong>${esc(s.title)}</strong><div class="muted">${esc(s.detail)}</div></div>
            </div>`
            )
            .join("")}
        </div>
      </div>
    `;

    botDiv.querySelector(".replay-btn")?.addEventListener("click", () => runReplay(botDiv, res));
    updateReasoningPanel(res);
    await typeText(botDiv.querySelector(".typed-answer"), res.answer);
    if (res.bfs_dfs_comparison && animationsEnabled()) {
      runReplay(botDiv, res);
    }
  }

  askForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = qInput.value;
    qInput.value = "";
    submitQuestion(q);
  });

  document.querySelectorAll(".q-chip").forEach((chip) => {
    chip.addEventListener("click", () => submitQuestion(chip.dataset.q));
  });

  document.getElementById("btn-clear-chat")?.addEventListener("click", () => {
    chatMessages.innerHTML = `<div class="chat-msg bot"><div class="chat-bubble"><div class="answer-text-lg">Conversation cleared.</div><p class="muted small-note">Ask another question about the active Knowledge Base.</p></div></div>`;
  });

  // ---------------- Evaluation Benchmark ----------------
  const runEvalBtn = document.getElementById("btn-run-eval");
  const evalEmpty = document.getElementById("eval-empty");
  const evalSkeleton = document.getElementById("eval-skeleton");
  const evalWrap = document.getElementById("eval-results-wrap");
  const evalProgressWrap = document.getElementById("eval-progress-wrap");
  const evalProgressFill = document.getElementById("eval-progress-fill");
  const evalProgressPct = document.getElementById("eval-progress-pct");
  const evalProgressText = document.getElementById("eval-progress-text");

  function renderEvalCharts(report) {
    if (!window.KnowQCharts) return;
    window.KnowQCharts.renderGroupedAccuracyBars(
      document.getElementById("eval-grouped-chart"),
      report.category_stats
    );
    const m = report.metrics;
    const failed = m.total_questions - m.passed_questions;
    window.KnowQCharts.renderDonutChart(
      document.getElementById("eval-donut-chart"),
      [
        { label: "Passed", value: m.passed_questions, color: "var(--direct)" },
        { label: "Failed", value: failed, color: "var(--notfound)" },
      ],
      `${m.accuracy_percent}%`,
      "Pass Rate"
    );
    window.KnowQCharts.renderConfusionHeatmap(
      document.getElementById("eval-confusion-wrap"),
      report.confusion_matrix
    );
    window.KnowQCharts.renderLatencyDistribution(
      document.getElementById("eval-latency-chart"),
      report.results
    );
  }

  function renderCoreEvalRows() {
    if (!evalReport) return;
    const statusF = document.getElementById("eval-filter-status")?.value || "all";
    const typeF = document.getElementById("eval-filter-type")?.value || "";
    const tbody = document.getElementById("eval-tbody");
    const core = evalReport.results.filter((r) => {
      if (r.known_limitation) return false;
      if (statusF === "passed" && !r.passed) return false;
      if (statusF === "failed" && r.passed) return false;
      if (typeF && r.expected_type !== typeF) return false;
      return true;
    });

    tbody.innerHTML = core
      .map(
        (r) => `
      <tr style="animation:fadeSlideIn 220ms ease;">
        <td>${r.id}</td>
        <td>${esc(r.question)}</td>
        <td class="muted">${esc(r.expected_answer)}</td>
        <td>${esc(r.predicted_answer)}</td>
        <td><span class="badge ${badgeClassForType(r.predicted_type)}">${esc(r.predicted_type)}</span></td>
        <td>${esc(r.method)}</td>
        <td>${r.response_time_ms}</td>
        <td><span class="badge ${r.passed ? "badge-direct" : "badge-notfound"}">${r.passed ? "Pass" : "Fail"}</span></td>
      </tr>`
      )
      .join("");
  }

  function renderLimitationRows() {
    if (!evalReport) return;
    const lims = evalReport.results.filter((r) => r.known_limitation);
    const tbody = document.getElementById("eval-limitation-tbody");
    const badge = document.getElementById("eval-limitation-badge");
    const m = evalReport.metrics;
    if (badge) badge.textContent = `${m.known_limitation_passed} / ${m.known_limitation_total} answered (${m.known_limitation_safe_rejected} safely rejected)`;
    if (tbody) {
      tbody.innerHTML = lims
        .map(
          (r) => `
        <tr>
          <td>${r.id}</td>
          <td><strong>${esc(r.question)}</strong></td>
          <td>${esc(r.predicted_answer)}</td>
          <td><span class="badge badge-limitation">${esc(r.limitation_reason)}</span></td>
        </tr>`
        )
        .join("");
    }
  }

  runEvalBtn?.addEventListener("click", async () => {
    runEvalBtn.disabled = true;
    evalEmpty?.classList.add("hidden");
    evalSkeleton?.classList.remove("hidden");
    evalProgressWrap?.classList.remove("hidden");
    evalWrap?.classList.add("hidden");

    const res = await fetch("/api/evaluate", { method: "POST" });
    const report = await res.json();
    evalReport = report;

    evalSkeleton?.classList.add("hidden");
    evalWrap?.classList.remove("hidden");

    const m = report.metrics;
    const homeEvalEl = document.getElementById("home-stat-eval");
    if (homeEvalEl) homeEvalEl.textContent = `${m.accuracy_percent}%`;

    const grid = document.getElementById("eval-metrics-grid");
    grid.innerHTML = `
      <div class="stat-box"><span class="stat-val stat-green" id="ev-acc">0%</span><span class="stat-lbl">Accuracy (${m.passed_questions}/${m.total_questions})</span></div>
      <div class="stat-box"><span class="stat-val stat-indigo" id="ev-prec">0%</span><span class="stat-lbl">Precision</span></div>
      <div class="stat-box"><span class="stat-val stat-blue" id="ev-rec">0%</span><span class="stat-lbl">Recall</span></div>
      <div class="stat-box"><span class="stat-val stat-purple" id="ev-f1">0%</span><span class="stat-lbl">F1 Score</span></div>
      <div class="stat-box"><span class="stat-val stat-teal" id="ev-unans">0%</span><span class="stat-lbl">Unanswerable Rate</span></div>
      <div class="stat-box"><span class="stat-val stat-cyan" id="ev-time">0 ms</span><span class="stat-lbl">Avg Response Time</span></div>
      <div class="stat-box"><span class="stat-val stat-amber" id="ev-cov">0%</span><span class="stat-lbl">KB Coverage</span></div>
    `;

    animateCounter(document.getElementById("ev-acc"), m.accuracy_percent, "%");
    animateCounter(document.getElementById("ev-prec"), m.precision_percent, "%");
    animateCounter(document.getElementById("ev-rec"), m.recall_percent, "%");
    animateCounter(document.getElementById("ev-f1"), m.f1_percent, "%");
    animateCounter(document.getElementById("ev-unans"), m.unanswerable_detection_percent, "%");
    animateCounter(document.getElementById("ev-time"), m.avg_response_time_ms, " ms");
    animateCounter(document.getElementById("ev-cov"), m.coverage_percent, "%");

    renderEvalCharts(report);
    renderLimitationRows();

    // Stream core rows ticking in cleanly with live progress bar
    const tbody = document.getElementById("eval-tbody");
    const core = report.results.filter((r) => !r.known_limitation);
    tbody.innerHTML = "";
    const stepMs = animationsEnabled() ? 22 : 0;

    for (let i = 0; i < core.length; i++) {
      const r = core[i];
      const pct = Math.round(((i + 1) / core.length) * 100);
      if (evalProgressFill) evalProgressFill.style.width = `${pct}%`;
      if (evalProgressPct) evalProgressPct.textContent = `${pct}%`;
      if (evalProgressText) evalProgressText.textContent = `Evaluated ${i + 1} / ${core.length} core questions`;

      const tr = document.createElement("tr");
      tr.style.animation = "fadeSlideIn 180ms ease";
      tr.innerHTML = `
        <td>${r.id}</td>
        <td>${esc(r.question)}</td>
        <td class="muted">${esc(r.expected_answer)}</td>
        <td>${esc(r.predicted_answer)}</td>
        <td><span class="badge ${badgeClassForType(r.predicted_type)}">${esc(r.predicted_type)}</span></td>
        <td>${esc(r.method)}</td>
        <td>${r.response_time_ms}</td>
        <td><span class="badge ${r.passed ? "badge-direct" : "badge-notfound"}">${r.passed ? "Pass" : "Fail"}</span></td>
      `;
      tbody.appendChild(tr);
      if (stepMs > 0) await new Promise((resFn) => setTimeout(resFn, stepMs));
    }

    runEvalBtn.disabled = false;
    showToast(`Evaluation complete: ${m.accuracy_percent}% core accuracy (${m.passed_questions}/${m.total_questions}).`, "ok");
  });

  document.getElementById("eval-filter-status")?.addEventListener("change", renderCoreEvalRows);
  document.getElementById("eval-filter-type")?.addEventListener("change", renderCoreEvalRows);
  document.getElementById("btn-print-report")?.addEventListener("click", () => window.print());
  document.getElementById("btn-print-just")?.addEventListener("click", () => window.print());

  // ---------------- Interactive Technique Explainer ----------------
  const EXPLAIN_EXT_RULES = [
    ["EXT_OFFERED_IN", "offered_in", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+offered\s+in\s+(?:the\s+)?(.+)$/i],
    ["EXT_LOCATED_IN", "located_in", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+located\s+(?:in|at)\s+(?:the\s+)?(.+)$/i],
    ["EXT_PART_OF", "part_of", /^(?:(?:a|an|the)\s+)?(.+?)\s+(?:is\s+(?:a\s+)?part\s+of|belongs\s+to)\s+(?:the\s+)?(.+)$/i],
    ["EXT_IS_A", "is_a", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+(?:(?:a|an)\s+)?(.+)$/i],
    ["EXT_TEACHES", "teaches", /^(?:(?:a|an|the)\s+)?(.+?)\s+teaches\s+(?:(?:a|an|the)\s+)?(.+)$/i],
    ["EXT_REQUIRES", "requires", /^(?:(?:a|an|the)\s+)?(.+?)\s+requires\s+(?:(?:a|an|the)\s+)?(.+)$/i],
    ["EXT_HAS", "has", /^(?:(?:a|an|the)\s+)?(.+?)\s+has\s+(?:(?:a|an|the)\s+)?(.+)$/i],
  ];

  const EXPLAIN_Q_RULES = [
    ["ALL_PREREQUISITES", "Multi-hop BFS/DFS", /^what\s+are\s+all\s+(?:the\s+)?prerequisites\s+(?:of|for)\s+(.+?)\??$/i],
    ["WHO_TEACHES", "Direct Fact Lookup", /^who\s+teaches\s+(.+?)\??$/i],
    ["IS_X_A_Y", "Direct or Transitive is_a", /^is\s+(?:(?:a|an|the)\s+)?(.+?)\s+(?:a|an)\s+(.+?)\??$/i],
    ["WHAT_DOES_HAVE", "Direct or Property Inheritance", /^what\s+does\s+(.+?)\s+have\??$/i],
    ["WHAT_IS_X", "Direct or Inferred is_a", /^what\s+is\s+(?:(?:a|an|the)\s+)?(.+?)\??$/i],
  ];

  function updateFactExplainer() {
    const inp = document.getElementById("explainer-fact-input");
    const out = document.getElementById("explainer-fact-out");
    if (!inp || !out) return;
    const raw = inp.value.trim().replace(/[.!?]+$/, "");
    for (const [ruleId, rel, re] of EXPLAIN_EXT_RULES) {
      const m = raw.match(re);
      if (m) {
        const s = m[1].trim().toLowerCase();
        const o = m[2].trim().toLowerCase();
        out.innerHTML = `
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="badge badge-rel">${ruleId}</span>
            <span class="badge badge-plain chip-subj">${esc(s)}</span>
            <span class="badge badge-plain chip-rel">${esc(rel)}</span>
            <span class="badge badge-plain chip-obj">${esc(o)}</span>
          </div>`;
        return;
      }
    }
    out.innerHTML = `<span class="badge badge-limitation">Unparsed: no deterministic extraction pattern matched</span>`;
  }

  function updateQExplainer() {
    const sel = document.getElementById("explainer-q-select");
    const out = document.getElementById("explainer-q-out");
    if (!sel || !out) return;
    const q = sel.value.trim();
    for (const [tmpl, engine, re] of EXPLAIN_Q_RULES) {
      if (re.test(q)) {
        out.innerHTML = `<span class="badge badge-inferred">${tmpl}</span> <span class="badge badge-rel">${engine}</span>`;
        return;
      }
    }
    out.innerHTML = `<span class="badge badge-notfound">UNMATCHED_TEMPLATE &rarr; returns "The document does not contain this information."</span>`;
  }

  document.getElementById("explainer-fact-input")?.addEventListener("input", updateFactExplainer);
  document.getElementById("explainer-q-select")?.addEventListener("change", updateQExplainer);
  updateFactExplainer();
  updateQExplainer();

  // ---------------- Boot ----------------
  if (kbState) {
    renderKB(kbState, { animateGraph: true });
  }
  const initPath = window.location.pathname.replace("/", "") || "home";
  showPage(initPath, false);
})();
