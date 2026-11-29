/* KnowQ Interactive Knowledge Platform Layer (Zero NLP / Zero RAG)
   Builds real Knowledge Articles, Tags, Analytics, Daily Knowledge,
   Interactive Reader, Dynamic Quiz, and Personal Space directly from kbState. */

(function () {
  const LS_BOOKMARKS = "knowq-bookmarks-v1";
  const LS_HISTORY = "knowq-history-v1";
  const LS_NOTES = "knowq-notes-v1";
  const LS_REACTIONS = "knowq-reactions-v1";
  const LS_SEARCHES = "knowq-recent-searches-v1";
  const LS_FONT_SIZE = "knowq-reader-fontsize-v1";

  let currentKB = null;
  let articles = [];
  let articlesById = new Map();
  let activeCategoryFilter = "all";
  let activeTagFilter = "";
  let activeArticleId = null;
  let dailyIndexOffset = 0;
  let quizQuestions = [];
  let quizSubmitted = false;

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveJSON(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch {
      /* ignore quota errors */
    }
  }

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function highlightText(text, query) {
    const safe = esc(text);
    const q = (query || "").trim();
    if (!q) return safe;
    const escapedRe = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return safe.replace(new RegExp(`(${escapedRe})`, "gi"), "<mark>$1</mark>");
  }

  function formatRelLabel(rel) {
    const map = {
      is_a: "Is a",
      teaches: "Teaches",
      requires: "Requires",
      offered_in: "Offered in",
      part_of: "Part of",
      located_in: "Located in",
      has: "Has",
    };
    return map[rel] || rel;
  }

  // ---------------- Build Real Articles from Active KB ----------------
  function buildArticlesFromKB(kbData) {
    currentKB = kbData;
    if (!kbData || !kbData.graph || !kbData.graph.nodes) {
      articles = [];
      articlesById = new Map();
      return;
    }

    const nodes = kbData.graph.nodes || [];
    const baseTriples = kbData.triples || [];
    const inferredTriples = kbData.inferred_triples || [];
    const reactions = loadJSON(LS_REACTIONS, {});
    const history = loadJSON(LS_HISTORY, []);
    const viewCountMap = {};
    history.forEach((h) => {
      viewCountMap[h.id] = (viewCountMap[h.id] || 0) + 1;
    });

    articles = nodes.map((node) => {
      const id = node.id;
      const title = node.label;
      const category = node.node_type || "concept";

      const outgoing = baseTriples.filter((t) => t.subject === id);
      const incoming = baseTriples.filter((t) => t.object === id);
      const inferred = inferredTriples.filter(
        (t) => (t.subject_id || t.subject.toLowerCase()) === id
      );

      // Compute transitive prerequisite chain (BFS over requires)
      const prereqChain = [];
      const visitedReq = new Set([id]);
      const q = [id];
      while (q.length) {
        const curr = q.shift();
        baseTriples
          .filter((t) => t.subject === curr && t.relation === "requires")
          .forEach((t) => {
            if (!visitedReq.has(t.object)) {
              visitedReq.add(t.object);
              prereqChain.push(t.object_display);
              q.push(t.object);
            }
          });
      }

      const tagSet = new Set([category]);
      outgoing.forEach((t) => {
        tagSet.add(t.relation);
        if (t.relation === "is_a" || t.relation === "offered_in") tagSet.add(t.object);
      });
      incoming.forEach((t) => tagSet.add(t.relation));

      const relatedIds = new Set();
      outgoing.forEach((t) => relatedIds.add(t.object));
      incoming.forEach((t) => relatedIds.add(t.subject));

      const maxStmt = Math.max(
        0,
        ...outgoing.map((t) => t.statement_number || 0),
        ...incoming.map((t) => t.statement_number || 0)
      );

      const summaryParts = [];
      const isAFacts = outgoing.filter((t) => t.relation === "is_a").map((t) => t.object_display);
      if (isAFacts.length) summaryParts.push(`${title} is classified as ${isAFacts.join(", ")}.`);
      const taughtBy = incoming.filter((t) => t.relation === "teaches").map((t) => t.subject_display);
      if (taughtBy.length) summaryParts.push(`Taught by ${taughtBy.join(", ")}.`);
      const teaches = outgoing.filter((t) => t.relation === "teaches").map((t) => t.object_display);
      if (teaches.length) summaryParts.push(`Teaches ${teaches.join(", ")}.`);
      const offered = outgoing.filter((t) => t.relation === "offered_in").map((t) => t.object_display);
      if (offered.length) summaryParts.push(`Offered in ${offered.join(", ")}.`);
      const located = outgoing.filter((t) => t.relation === "located_in").map((t) => t.object_display);
      if (located.length) summaryParts.push(`Located in ${located.join(", ")}.`);
      if (!summaryParts.length) {
        summaryParts.push(
          `${title} appears in ${outgoing.length + incoming.length} verified statement(s) in ${kbData.stats.source_name}.`
        );
      }

      const searchBlob = [
        title,
        category,
        ...Array.from(tagSet),
        ...outgoing.map((t) => t.source_statement),
        ...incoming.map((t) => t.source_statement),
        ...inferred.map((t) => `${t.subject} ${t.relation} ${t.object} ${t.rule_name}`),
      ]
        .join(" ")
        .toLowerCase();

      const wordCount = searchBlob.split(/\s+/).filter(Boolean).length;
      const readMinutes = Math.max(1, Math.ceil(wordCount / 140));
      const react = reactions[id] || { likes: 0, dislikes: 0 };
      const views = viewCountMap[id] || 0;
      const connectivity = outgoing.length + incoming.length + inferred.length;

      return {
        id,
        title,
        category,
        tags: Array.from(tagSet),
        summary: summaryParts.join(" "),
        outgoing,
        incoming,
        inferred,
        prereqChain,
        relatedIds: Array.from(relatedIds),
        maxStmt,
        readMinutes,
        connectivity,
        views,
        likes: react.likes || 0,
        popularityScore: connectivity * 2 + views * 3 + (react.likes || 0) * 2,
        searchBlob,
      };
    });

    articles.sort((a, b) => a.title.localeCompare(b.title));
    articlesById = new Map(articles.map((a) => [a.id, a]));
  }

  // ---------------- Search & Filtering ----------------
  function searchArticles(query, category = "all", tag = "") {
    const q = (query || "").trim().toLowerCase();
    return articles.filter((a) => {
      if (category && category !== "all" && a.category !== category) return false;
      if (tag && !a.tags.includes(tag)) return false;
      if (!q) return true;
      return (
        a.title.toLowerCase().includes(q) ||
        a.tags.some((t) => t.toLowerCase().includes(q)) ||
        a.searchBlob.includes(q)
      );
    });
  }

  function recordSearchKeyword(kw) {
    const clean = (kw || "").trim();
    if (!clean || clean.length < 2) return;
    let list = loadJSON(LS_SEARCHES, []);
    list = [clean, ...list.filter((x) => x.toLowerCase() !== clean.toLowerCase())].slice(0, 8);
    saveJSON(LS_SEARCHES, list);
    renderRecentSearches();
  }

  function renderRecentSearches() {
    const wrap = document.getElementById("recent-searches-wrap");
    if (!wrap) return;
    const list = loadJSON(LS_SEARCHES, []);
    if (!list.length) {
      wrap.innerHTML = `<span class="muted small-note">No recent searches yet.</span>`;
      return;
    }
    wrap.innerHTML = list
      .map(
        (kw) =>
          `<button type="button" class="tag-pill recent-search-chip" data-kw="${esc(kw)}">${esc(kw)}</button>`
      )
      .join("");
    wrap.querySelectorAll(".recent-search-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById("home-search-input");
        if (inp) {
          inp.value = btn.dataset.kw;
          inp.dispatchEvent(new Event("input"));
          inp.focus();
        }
      });
    });
  }

  // ---------------- Daily Knowledge ----------------
  function renderDailyKnowledge() {
    const box = document.getElementById("daily-knowledge-card");
    if (!box || !articles.length) return;
    const now = new Date();
    const dayIdx = Math.floor(now.getTime() / 86400000);
    const featured = articles[(dayIdx + dailyIndexOffset) % articles.length];

    box.innerHTML = `
      <div class="card-toolbar" style="margin-bottom:8px;">
        <span class="badge badge-inferred">Daily Knowledge &middot; ${esc(featured.category)}</span>
        <button type="button" id="btn-next-daily" class="btn btn-ghost btn-sm">Next Entry</button>
      </div>
      <h3>${esc(featured.title)}</h3>
      <p class="muted small-note" style="margin-bottom:12px;">${esc(featured.summary)}</p>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
        <span class="muted small-note">${featured.outgoing.length + featured.incoming.length} direct facts &middot; ${featured.inferred.length} inferred &middot; ${featured.readMinutes} min read</span>
        <button type="button" class="btn btn-teal btn-sm" data-open-article="${esc(featured.id)}">Read Full Article &rarr;</button>
      </div>
    `;

    document.getElementById("btn-next-daily")?.addEventListener("click", () => {
      dailyIndexOffset += 1;
      renderDailyKnowledge();
    });
    box.querySelector("[data-open-article]")?.addEventListener("click", (e) => {
      openArticleReader(e.currentTarget.dataset.openArticle);
    });
  }

  // ---------------- Home Analytics & Popular / Recent ----------------
  function renderHomeDashboard() {
    renderDailyKnowledge();
    renderRecentSearches();

    // Popular articles (most connected + user views)
    const popEl = document.getElementById("home-popular-list");
    if (popEl) {
      const top = [...articles].sort((a, b) => b.popularityScore - a.popularityScore).slice(0, 5);
      popEl.innerHTML = top.length
        ? top
            .map(
              (a) => `
          <button type="button" class="article-row-btn" data-open-article="${esc(a.id)}">
            <div>
              <strong>${esc(a.title)}</strong>
              <div class="muted small-note">${esc(a.category)} &middot; ${a.connectivity} linked facts${a.views ? ` &middot; ${a.views} views` : ""}</div>
            </div>
            <span class="badge badge-rel">${a.readMinutes} min</span>
          </button>`
            )
            .join("")
        : `<p class="muted small-note">No articles available.</p>`;
    }

    // Recently updated articles (highest statement_number in active document)
    const recEl = document.getElementById("home-recent-list");
    if (recEl) {
      const recent = [...articles].sort((a, b) => b.maxStmt - a.maxStmt).slice(0, 5);
      recEl.innerHTML = recent.length
        ? recent
            .map(
              (a) => `
          <button type="button" class="article-row-btn" data-open-article="${esc(a.id)}">
            <div>
              <strong>${esc(a.title)}</strong>
              <div class="muted small-note">Updated at Statement #${a.maxStmt} &middot; ${esc(a.category)}</div>
            </div>
            <span class="badge badge-direct">#${a.maxStmt}</span>
          </button>`
            )
            .join("")
        : `<p class="muted small-note">No statements parsed yet.</p>`;
    }

    // Analytics counters + Category distribution chart
    const setTxt = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.textContent = v;
    };
    const catCounts = {};
    articles.forEach((a) => {
      catCounts[a.category] = (catCounts[a.category] || 0) + 1;
    });
    setTxt("dash-total-articles", articles.length);
    setTxt("dash-total-categories", Object.keys(catCounts).length);

    if (window.KnowQCharts) {
      const catColors = {
        course: "var(--node-course)",
        subject: "var(--node-subject)",
        person: "var(--node-person)",
        "place/semester": "var(--node-place)",
        concept: "var(--node-concept)",
      };
      const rows = Object.entries(catCounts)
        .sort((a, b) => b[1] - a[1])
        .map(([label, value]) => ({ label, value, color: catColors[label] || "var(--primary)" }));
      window.KnowQCharts.renderHorizontalBars(document.getElementById("home-category-chart"), rows);
    }

    document.querySelectorAll("[data-open-article]").forEach((btn) => {
      btn.addEventListener("click", () => openArticleReader(btn.dataset.openArticle));
    });
  }

  // ---------------- Explore by Tags & Article Directory (KB Page) ----------------
  function renderTagsAndArticles() {
    const tagBar = document.getElementById("kb-tags-bar");
    const catBar = document.getElementById("kb-cat-filter-bar");
    const grid = document.getElementById("kb-articles-grid");
    const searchInput = document.getElementById("kb-article-search");
    if (!grid) return;

    const query = searchInput ? searchInput.value : "";
    const categories = ["all", ...Array.from(new Set(articles.map((a) => a.category)))];

    if (catBar) {
      catBar.innerHTML = categories
        .map(
          (cat) =>
            `<button type="button" class="tag-pill ${activeCategoryFilter === cat ? "active" : ""}" data-cat-filter="${esc(cat)}">${cat === "all" ? "All Categories" : esc(cat)}</button>`
        )
        .join("");
      catBar.querySelectorAll("[data-cat-filter]").forEach((b) => {
        b.addEventListener("click", () => {
          activeCategoryFilter = b.dataset.catFilter;
          renderTagsAndArticles();
        });
      });
    }

    if (tagBar) {
      const tagFreq = {};
      articles.forEach((a) => a.tags.forEach((t) => (tagFreq[t] = (tagFreq[t] || 0) + 1)));
      const topTags = Object.entries(tagFreq)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 14);
      tagBar.innerHTML =
        `<button type="button" class="tag-pill ${activeTagFilter === "" ? "active" : ""}" data-tag-filter="">All Tags</button>` +
        topTags
          .map(
            ([tag, cnt]) =>
              `<button type="button" class="tag-pill ${activeTagFilter === tag ? "active" : ""}" data-tag-filter="${esc(tag)}">#${esc(tag)} (${cnt})</button>`
          )
          .join("");
      tagBar.querySelectorAll("[data-tag-filter]").forEach((b) => {
        b.addEventListener("click", () => {
          activeTagFilter = b.dataset.tagFilter;
          renderTagsAndArticles();
        });
      });
    }

    const matches = searchArticles(query, activeCategoryFilter, activeTagFilter);
    const bookmarks = new Set(loadJSON(LS_BOOKMARKS, []));

    if (!matches.length) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column:1 / -1;">
          <p><strong>No knowledge articles matched "${esc(query)}".</strong></p>
          <p class="muted small-note">Try clearing filters or searching for <code>AID201A</code>, <code>course</code>, <code>Dr Padma</code>, or <code>requires</code>.</p>
          <button type="button" id="btn-reset-article-filters" class="btn btn-secondary btn-sm" style="margin-top:8px;">Reset Filters</button>
        </div>`;
      document.getElementById("btn-reset-article-filters")?.addEventListener("click", () => {
        activeCategoryFilter = "all";
        activeTagFilter = "";
        if (searchInput) searchInput.value = "";
        renderTagsAndArticles();
      });
      return;
    }

    grid.innerHTML = matches
      .map((a) => {
        const isSaved = bookmarks.has(a.id);
        return `
        <article class="article-card">
          <div class="card-toolbar" style="margin-bottom:6px;">
            <span class="badge badge-inferred">${esc(a.category)}</span>
            <span class="muted small-note">${a.readMinutes} min read${isSaved ? " &middot; Saved" : ""}</span>
          </div>
          <h3>${highlightText(a.title, query)}</h3>
          <p class="muted small-note" style="flex:1;">${highlightText(a.summary, query)}</p>
          <div class="tag-row" style="margin:10px 0;">
            ${a.tags.slice(0, 4).map((t) => `<span class="badge badge-rel">#${highlightText(t, query)}</span>`).join("")}
          </div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:auto;">
            <span class="muted small-note">${a.outgoing.length + a.incoming.length} facts &middot; ${a.inferred.length} inferred</span>
            <button type="button" class="btn btn-primary btn-sm" data-open-article="${esc(a.id)}">Read Article</button>
          </div>
        </article>`;
      })
      .join("");

    grid.querySelectorAll("[data-open-article]").forEach((btn) => {
      btn.addEventListener("click", () => openArticleReader(btn.dataset.openArticle));
    });
  }

  // ---------------- Interactive Article Reader ----------------
  function openArticleReader(articleId) {
    const art = articlesById.get(articleId);
    const modal = document.getElementById("article-reader-modal");
    if (!art || !modal) return;
    activeArticleId = articleId;

    // Record real reading history in localStorage
    const hist = loadJSON(LS_HISTORY, []);
    const updatedHist = [
      { id: art.id, title: art.title, category: art.category, viewedAt: new Date().toLocaleString() },
      ...hist.filter((h) => h.id !== art.id),
    ].slice(0, 20);
    saveJSON(LS_HISTORY, updatedHist);
    art.views = updatedHist.filter((h) => h.id === art.id).length;

    const titleEl = document.getElementById("reader-title");
    const metaEl = document.getElementById("reader-meta");
    const bodyEl = document.getElementById("reader-body");
    const tocEl = document.getElementById("reader-toc");
    const progressEl = document.getElementById("reader-progress-bar");
    const scrollBox = document.getElementById("reader-scroll-area");

    if (titleEl) titleEl.textContent = art.title;
    if (metaEl) {
      metaEl.innerHTML = `
        <span class="badge badge-inferred">${esc(art.category)}</span>
        <span class="muted small-note">${art.readMinutes} min read &middot; Last updated Stmt #${art.maxStmt || 1}</span>
      `;
    }

    const savedFont = Number(localStorage.getItem(LS_FONT_SIZE) || 15);
    if (bodyEl) bodyEl.style.fontSize = `${savedFont}px`;

    const sections = [
      { id: "sec-overview", label: "Overview" },
      { id: "sec-direct", label: `Direct Facts (${art.outgoing.length + art.incoming.length})` },
      { id: "sec-inferred", label: `Inferred Properties (${art.inferred.length})` },
      { id: "sec-prereqs", label: `Prerequisite Chain (${art.prereqChain.length})` },
      { id: "sec-related", label: `Related Articles (${art.relatedIds.length})` },
      { id: "sec-notes", label: "Personal Notes" },
    ];

    if (tocEl) {
      tocEl.innerHTML =
        `<div class="muted small-note" style="font-weight:700;margin-bottom:8px;">TABLE OF CONTENTS</div>` +
        sections
          .map((s) => `<a href="#${s.id}" class="toc-link" data-toc="${s.id}">${esc(s.label)}</a>`)
          .join("");
      tocEl.querySelectorAll(".toc-link").forEach((a) => {
        a.addEventListener("click", (e) => {
          e.preventDefault();
          document.getElementById(a.dataset.toc)?.scrollIntoView({ behavior: "smooth" });
        });
      });
    }

    const notes = loadJSON(LS_NOTES, {});
    const noteText = notes[art.id] || "";
    const directOutHtml = art.outgoing.length
      ? art.outgoing
          .map(
            (t) =>
              `<li><span class="badge badge-rel">${esc(formatRelLabel(t.relation))}</span> <strong>${esc(t.object_display)}</strong> <span class="muted small-note">(Stmt #${t.statement_number}: "${esc(t.source_statement)}")</span></li>`
          )
          .join("")
      : `<li class="muted">No outgoing base facts.</li>`;

    const directInHtml = art.incoming.length
      ? art.incoming
          .map(
            (t) =>
              `<li><strong>${esc(t.subject_display)}</strong> <span class="badge badge-rel">${esc(formatRelLabel(t.relation))}</span> ${esc(art.title)} <span class="muted small-note">(Stmt #${t.statement_number}: "${esc(t.source_statement)}")</span></li>`
          )
          .join("")
      : `<li class="muted">No incoming base facts.</li>`;

    const infHtml = art.inferred.length
      ? art.inferred
          .map(
            (f) =>
              `<li><span class="badge badge-inferred">${esc(f.rule_name)}</span> <code>${esc(f.relation)}</code> &rarr; <strong>${esc(f.object)}</strong></li>`
          )
          .join("")
      : `<li class="muted">No forward-chained inferences derived for this entry.</li>`;

    const prereqHtml = art.prereqChain.length
      ? `<p>Transitive prerequisites discovered via BFS: <strong>${art.prereqChain.map(esc).join(" &rarr; ")}</strong></p>`
      : `<p class="muted">No prerequisites recorded.</p>`;

    const relatedHtml = art.relatedIds.length
      ? art.relatedIds
          .map((rid) => {
            const relArt = articlesById.get(rid);
            if (!relArt) return "";
            return `<button type="button" class="tag-pill" data-open-article="${esc(rid)}">${esc(relArt.title)} (${esc(relArt.category)})</button>`;
          })
          .join("")
      : `<span class="muted small-note">No connected articles.</span>`;

    if (bodyEl) {
      bodyEl.innerHTML = `
        <section id="sec-overview" class="reader-section">
          <h3>Overview</h3>
          <p>${esc(art.summary)}</p>
          <div class="tag-row">${art.tags.map((t) => `<span class="badge badge-rel">#${esc(t)}</span>`).join("")}</div>
        </section>

        <section id="sec-direct" class="reader-section">
          <h3>Direct Facts from Document</h3>
          <h4>Outgoing Statements</h4>
          <ul class="reader-fact-list">${directOutHtml}</ul>
          <h4 style="margin-top:12px;">Incoming References</h4>
          <ul class="reader-fact-list">${directInHtml}</ul>
        </section>

        <section id="sec-inferred" class="reader-section">
          <h3>Forward-Chained Inferred Properties</h3>
          <ul class="reader-fact-list">${infHtml}</ul>
        </section>

        <section id="sec-prereqs" class="reader-section">
          <h3>Prerequisite &amp; Dependency Path</h3>
          ${prereqHtml}
        </section>

        <section id="sec-related" class="reader-section">
          <h3>Related Knowledge Articles</h3>
          <div class="tag-row">${relatedHtml}</div>
        </section>

        <section id="sec-notes" class="reader-section">
          <h3>Personal Study Note</h3>
          <textarea id="reader-note-input" rows="3" placeholder="Write a personal study note for ${esc(art.title)}...">${esc(noteText)}</textarea>
          <div style="margin-top:8px;display:flex;gap:8px;">
            <button type="button" id="btn-save-reader-note" class="btn btn-primary btn-sm">Save Note</button>
          </div>
        </section>
      `;

      bodyEl.querySelectorAll("[data-open-article]").forEach((btn) => {
        btn.addEventListener("click", () => openArticleReader(btn.dataset.openArticle));
      });

      document.getElementById("btn-save-reader-note")?.addEventListener("click", () => {
        const val = document.getElementById("reader-note-input")?.value.trim() || "";
        const allNotes = loadJSON(LS_NOTES, {});
        if (val) allNotes[art.id] = val;
        else delete allNotes[art.id];
        saveJSON(LS_NOTES, allNotes);
        renderPersonalSpace();
        window.KnowQToast?.("Personal note saved.", "ok");
      });
    }

    updateReaderToolbarState();
    modal.classList.remove("hidden");
    if (scrollBox) {
      scrollBox.scrollTop = 0;
      if (progressEl) progressEl.style.width = "0%";
    }
    renderPersonalSpace();
    renderHomeDashboard();
  }

  function updateReaderToolbarState() {
    if (!activeArticleId) return;
    const bookmarks = new Set(loadJSON(LS_BOOKMARKS, []));
    const bmBtn = document.getElementById("btn-reader-bookmark");
    if (bmBtn) bmBtn.textContent = bookmarks.has(activeArticleId) ? "Bookmarked" : "Bookmark";

    const reactions = loadJSON(LS_REACTIONS, {});
    const rec = reactions[activeArticleId] || { likes: 0, dislikes: 0 };
    const likeBtn = document.getElementById("btn-reader-like");
    const dislikeBtn = document.getElementById("btn-reader-dislike");
    if (likeBtn) likeBtn.textContent = `Helpful (${rec.likes})`;
    if (dislikeBtn) dislikeBtn.textContent = `Not helpful (${rec.dislikes})`;
  }

  function bindReaderControls() {
    const modal = document.getElementById("article-reader-modal");
    const scrollBox = document.getElementById("reader-scroll-area");
    const progressEl = document.getElementById("reader-progress-bar");
    const bodyEl = document.getElementById("reader-body");

    document.getElementById("btn-close-reader")?.addEventListener("click", () => {
      modal?.classList.add("hidden");
    });

    modal?.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.add("hidden");
    });

    scrollBox?.addEventListener("scroll", () => {
      if (!progressEl) return;
      const max = scrollBox.scrollHeight - scrollBox.clientHeight;
      const pct = max > 0 ? Math.min(100, Math.round((scrollBox.scrollTop / max) * 100)) : 100;
      progressEl.style.width = `${pct}%`;
    });

    document.getElementById("btn-reader-bookmark")?.addEventListener("click", () => {
      if (!activeArticleId) return;
      let list = loadJSON(LS_BOOKMARKS, []);
      if (list.includes(activeArticleId)) {
        list = list.filter((x) => x !== activeArticleId);
        window.KnowQToast?.("Removed from saved articles.", "warn");
      } else {
        list = [activeArticleId, ...list];
        window.KnowQToast?.("Article bookmarked to Personal Knowledge Space.", "ok");
      }
      saveJSON(LS_BOOKMARKS, list);
      updateReaderToolbarState();
      renderPersonalSpace();
      renderTagsAndArticles();
    });

    document.getElementById("btn-reader-copy")?.addEventListener("click", async () => {
      if (!activeArticleId) return;
      const url = `${window.location.origin}/kb#article=${encodeURIComponent(activeArticleId)}`;
      try {
        await navigator.clipboard.writeText(url);
        window.KnowQToast?.("Article link copied to clipboard.", "ok");
      } catch {
        window.KnowQToast?.(`Share link: #article=${activeArticleId}`, "ok");
      }
    });

    document.getElementById("btn-reader-like")?.addEventListener("click", () => {
      if (!activeArticleId) return;
      const reactions = loadJSON(LS_REACTIONS, {});
      const cur = reactions[activeArticleId] || { likes: 0, dislikes: 0 };
      cur.likes += 1;
      reactions[activeArticleId] = cur;
      saveJSON(LS_REACTIONS, reactions);
      updateReaderToolbarState();
      renderHomeDashboard();
    });

    document.getElementById("btn-reader-dislike")?.addEventListener("click", () => {
      if (!activeArticleId) return;
      const reactions = loadJSON(LS_REACTIONS, {});
      const cur = reactions[activeArticleId] || { likes: 0, dislikes: 0 };
      cur.dislikes += 1;
      reactions[activeArticleId] = cur;
      saveJSON(LS_REACTIONS, reactions);
      updateReaderToolbarState();
    });

    const changeFont = (delta) => {
      const cur = Number(localStorage.getItem(LS_FONT_SIZE) || 15);
      const next = delta === 0 ? 15 : Math.min(20, Math.max(13, cur + delta));
      localStorage.setItem(LS_FONT_SIZE, String(next));
      if (bodyEl) bodyEl.style.fontSize = `${next}px`;
    };
    document.getElementById("btn-font-dec")?.addEventListener("click", () => changeFont(-1));
    document.getElementById("btn-font-reset")?.addEventListener("click", () => changeFont(0));
    document.getElementById("btn-font-inc")?.addEventListener("click", () => changeFont(1));
  }

  // ---------------- Dynamic KB Quiz Generator ----------------
  function generateQuiz() {
    const container = document.getElementById("quiz-container");
    const resultBanner = document.getElementById("quiz-result-banner");
    if (!container || !currentKB) return;
    if (resultBanner) resultBanner.classList.add("hidden");
    quizSubmitted = false;

    const triples = currentKB.triples || [];
    const candidates = [];

    // Generate deterministic multiple-choice questions strictly from real KB triples
    const teachers = triples.filter((t) => t.relation === "teaches");
    const allProfNames = Array.from(new Set(teachers.map((t) => t.subject_display)));
    teachers.forEach((t) => {
      if (allProfNames.length >= 2) {
        const distractors = allProfNames.filter((p) => p !== t.subject_display).slice(0, 3);
        candidates.push({
          prompt: `Who teaches ${t.object_display}?`,
          correct: t.subject_display,
          options: [t.subject_display, ...distractors].sort(),
          citation: `Stmt #${t.statement_number}: "${t.source_statement}"`,
        });
      }
    });

    const sems = triples.filter((t) => t.relation === "offered_in");
    const allSems = Array.from(new Set(sems.map((t) => t.object_display)));
    sems.forEach((t) => {
      if (allSems.length >= 2) {
        const distractors = allSems.filter((s) => s !== t.object_display).slice(0, 3);
        candidates.push({
          prompt: `In which semester is ${t.object_display ? t.subject_display : ""} offered?`,
          correct: t.object_display,
          options: [t.object_display, ...distractors].sort(),
          citation: `Stmt #${t.statement_number}: "${t.source_statement}"`,
        });
      }
    });

    const reqs = triples.filter((t) => t.relation === "requires");
    const allSubjects = Array.from(new Set(reqs.map((t) => t.object_display)));
    reqs.forEach((t) => {
      if (allSubjects.length >= 2) {
        const distractors = allSubjects.filter((s) => s !== t.object_display).slice(0, 3);
        candidates.push({
          prompt: `Which prerequisite is directly required by ${t.subject_display}?`,
          correct: t.object_display,
          options: [t.object_display, ...distractors].sort(),
          citation: `Stmt #${t.statement_number}: "${t.source_statement}"`,
        });
      }
    });

    // Shuffle deterministically or pick varied subset
    const shuffled = [...candidates].sort(() => Math.random() - 0.5);
    quizQuestions = shuffled.slice(0, Math.min(5, shuffled.length));

    if (!quizQuestions.length) {
      container.innerHTML = `<div class="empty-state"><p>Load a document with teaching, semester, or prerequisite facts to generate a quiz.</p></div>`;
      return;
    }

    container.innerHTML =
      quizQuestions
        .map(
          (q, idx) => `
      <div class="quiz-q-card" data-qidx="${idx}">
        <div style="font-weight:700;margin-bottom:8px;">Q${idx + 1}. ${esc(q.prompt)}</div>
        <div class="quiz-options">
          ${q.options
            .map(
              (opt) => `
            <label class="quiz-opt">
              <input type="radio" name="quiz_q_${idx}" value="${esc(opt)}" />
              <span>${esc(opt)}</span>
            </label>`
            )
            .join("")}
        </div>
        <div class="quiz-feedback hidden"></div>
      </div>`
        )
        .join("") +
      `<div style="display:flex;gap:10px;margin-top:12px;">
        <button type="button" id="btn-submit-quiz" class="btn btn-primary">Submit Quiz</button>
        <button type="button" id="btn-retry-quiz" class="btn btn-secondary">New Questions</button>
      </div>`;

    document.getElementById("btn-submit-quiz")?.addEventListener("click", scoreQuiz);
    document.getElementById("btn-retry-quiz")?.addEventListener("click", generateQuiz);
  }

  function scoreQuiz() {
    if (quizSubmitted || !quizQuestions.length) return;
    let score = 0;
    let unanswered = 0;

    quizQuestions.forEach((q, idx) => {
      const checked = document.querySelector(`input[name="quiz_q_${idx}"]:checked`);
      if (!checked) unanswered += 1;
    });

    if (unanswered > 0) {
      window.KnowQToast?.(`Please answer all ${quizQuestions.length} questions before submitting.`, "warn");
      return;
    }

    quizSubmitted = true;
    quizQuestions.forEach((q, idx) => {
      const checked = document.querySelector(`input[name="quiz_q_${idx}"]:checked`);
      const card = document.querySelector(`.quiz-q-card[data-qidx="${idx}"]`);
      const fb = card?.querySelector(".quiz-feedback");
      const val = checked ? checked.value : "";
      const isRight = val === q.correct;
      if (isRight) score += 1;
      if (fb) {
        fb.classList.remove("hidden");
        fb.innerHTML = isRight
          ? `<span class="badge badge-direct">Correct</span> <span class="muted small-note">${esc(q.citation)}</span>`
          : `<span class="badge badge-notfound">Incorrect</span> <span class="small-note">Answer: <strong>${esc(q.correct)}</strong> (${esc(q.citation)})</span>`;
      }
    });

    const banner = document.getElementById("quiz-result-banner");
    if (banner) {
      banner.classList.remove("hidden");
      const pct = Math.round((score / quizQuestions.length) * 100);
      banner.innerHTML = `<strong>Score: ${score} / ${quizQuestions.length} (${pct}%)</strong> &mdash; Computed directly from Knowledge Base source statements.`;
    }
  }

  // ---------------- Personal Knowledge Space ----------------
  function renderPersonalSpace() {
    const bmWrap = document.getElementById("space-bookmarks-list");
    const histWrap = document.getElementById("space-history-list");
    const notesWrap = document.getElementById("space-notes-list");

    const bookmarks = loadJSON(LS_BOOKMARKS, []);
    if (bmWrap) {
      bmWrap.innerHTML = bookmarks.length
        ? bookmarks
            .map((id) => {
              const a = articlesById.get(id);
              const label = a ? a.title : id;
              return `
              <div class="space-item">
                <button type="button" class="link-btn" data-open-article="${esc(id)}"><strong>${esc(label)}</strong></button>
                <button type="button" class="btn btn-ghost btn-sm" data-rm-bm="${esc(id)}">Remove</button>
              </div>`;
            })
            .join("")
        : `<p class="muted small-note">No saved articles yet. Open any article and click <strong>Bookmark</strong>.</p>`;
      bmWrap.querySelectorAll("[data-open-article]").forEach((b) =>
        b.addEventListener("click", () => openArticleReader(b.dataset.openArticle))
      );
      bmWrap.querySelectorAll("[data-rm-bm]").forEach((b) =>
        b.addEventListener("click", () => {
          const next = loadJSON(LS_BOOKMARKS, []).filter((x) => x !== b.dataset.rmBm);
          saveJSON(LS_BOOKMARKS, next);
          renderPersonalSpace();
          renderTagsAndArticles();
        })
      );
    }

    const hist = loadJSON(LS_HISTORY, []);
    if (histWrap) {
      histWrap.innerHTML = hist.length
        ? hist
            .slice(0, 10)
            .map(
              (h) => `
            <div class="space-item">
              <button type="button" class="link-btn" data-open-article="${esc(h.id)}"><strong>${esc(h.title)}</strong> <span class="badge badge-rel">${esc(h.category)}</span></button>
              <span class="muted small-note">${esc(h.viewedAt)}</span>
            </div>`
            )
            .join("")
        : `<p class="muted small-note">No reading history yet.</p>`;
      histWrap.querySelectorAll("[data-open-article]").forEach((b) =>
        b.addEventListener("click", () => openArticleReader(b.dataset.openArticle))
      );
    }

    const notes = loadJSON(LS_NOTES, {});
    const entries = Object.entries(notes);
    if (notesWrap) {
      notesWrap.innerHTML = entries.length
        ? entries
            .map(([id, text]) => {
              const a = articlesById.get(id);
              return `
              <div class="method-card" style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px;">
                  <button type="button" class="link-btn" data-open-article="${esc(id)}"><strong>${esc(a ? a.title : id)}</strong></button>
                  <button type="button" class="btn btn-ghost btn-sm" data-del-note="${esc(id)}">Delete</button>
                </div>
                <p class="small-note">${esc(text)}</p>
              </div>`;
            })
            .join("")
        : `<p class="muted small-note">No personal notes yet. Add a note inside any article or below.</p>`;
      notesWrap.querySelectorAll("[data-open-article]").forEach((b) =>
        b.addEventListener("click", () => openArticleReader(b.dataset.openArticle))
      );
      notesWrap.querySelectorAll("[data-del-note]").forEach((b) =>
        b.addEventListener("click", () => {
          const all = loadJSON(LS_NOTES, {});
          delete all[b.dataset.delNote];
          saveJSON(LS_NOTES, all);
          renderPersonalSpace();
        })
      );
    }
  }

  // ---------------- Bind Search Suggestions & Standalone Note Form ----------------
  document.addEventListener("DOMContentLoaded", () => {
    bindReaderControls();

    const homeInput = document.getElementById("home-search-input");
    const homeResults = document.getElementById("home-search-results");
    const homeCatSel = document.getElementById("home-search-category");

    function updateHomeLiveSearch() {
      if (!homeInput || !homeResults) return;
      const q = homeInput.value.trim();
      const cat = homeCatSel ? homeCatSel.value : "all";
      if (!q && cat === "all") {
        homeResults.classList.add("hidden");
        homeResults.innerHTML = "";
        return;
      }
      const matches = searchArticles(q, cat, "").slice(0, 6);
      homeResults.classList.remove("hidden");
      if (!matches.length) {
        homeResults.innerHTML = `
          <div class="muted small-note">
            No matching articles for <strong>"${esc(q)}"</strong>. Try <code>AID201A</code>, <code>Dr Padma</code>, <code>course</code>, or click <strong>Ask KnowQ</strong>.
          </div>`;
        return;
      }
      homeResults.innerHTML = matches
        .map(
          (a) => `
        <div class="home-search-item">
          <div>
            <strong>${highlightText(a.title, q)}</strong>
            <span class="badge badge-inferred" style="margin-left:6px;">${esc(a.category)}</span>
            <div class="muted small-note">${highlightText(a.summary, q)}</div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" data-open-article="${esc(a.id)}">Read</button>
        </div>`
        )
        .join("");
      homeResults.querySelectorAll("[data-open-article]").forEach((btn) =>
        btn.addEventListener("click", () => {
          recordSearchKeyword(q);
          openArticleReader(btn.dataset.openArticle);
        })
      );
    }

    homeInput?.addEventListener("input", updateHomeLiveSearch);
    homeCatSel?.addEventListener("change", updateHomeLiveSearch);
    document.getElementById("home-search-form")?.addEventListener("submit", () => {
      if (homeInput?.value.trim()) recordSearchKeyword(homeInput.value.trim());
    });

    document.getElementById("kb-article-search")?.addEventListener("input", renderTagsAndArticles);

    document.getElementById("space-quick-note-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const sel = document.getElementById("space-note-topic");
      const txt = document.getElementById("space-note-text");
      if (!sel || !txt || !txt.value.trim()) {
        window.KnowQToast?.("Please enter note text.", "warn");
        return;
      }
      const all = loadJSON(LS_NOTES, {});
      all[sel.value] = txt.value.trim();
      saveJSON(LS_NOTES, all);
      txt.value = "";
      renderPersonalSpace();
      window.KnowQToast?.("Study note saved to Personal Knowledge Space.", "ok");
    });

    document.getElementById("btn-clear-history")?.addEventListener("click", () => {
      saveJSON(LS_HISTORY, []);
      renderPersonalSpace();
      renderHomeDashboard();
      window.KnowQToast?.("Reading history cleared.", "ok");
    });

    // Deep link support: #article=<id>
    if (window.location.hash.startsWith("#article=")) {
      const targetId = decodeURIComponent(window.location.hash.replace("#article=", ""));
      setTimeout(() => openArticleReader(targetId), 120);
    }
  });

  window.KnowQPlatform = {
    refresh(kbData) {
      buildArticlesFromKB(kbData);
      renderHomeDashboard();
      renderTagsAndArticles();
      generateQuiz();
      renderPersonalSpace();
      const topicSel = document.getElementById("space-note-topic");
      if (topicSel) {
        topicSel.innerHTML = articles
          .map((a) => `<option value="${esc(a.id)}">${esc(a.title)} (${esc(a.category)})</option>`)
          .join("");
      }
    },
    openArticle(id) {
      openArticleReader(id);
    },
    filterByCategory(cat) {
      activeCategoryFilter = cat || "all";
      activeTagFilter = "";
      renderTagsAndArticles();
    },
  };
})();
