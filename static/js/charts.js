/* Pure Hand-Drawn Offline Inline SVG Charts for KnowQ */

(function () {
  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function renderDonutChart(container, segments, centerTitle, centerSub) {
    if (!container) return;
    const total = segments.reduce((acc, s) => acc + s.value, 0) || 1;
    const r = 52;
    const cx = 72;
    const cy = 72;
    const circ = 2 * Math.PI * r;
    let offset = 0;

    const circles = segments
      .filter((s) => s.value > 0)
      .map((s) => {
        const len = (s.value / total) * circ;
        const el = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})" />`;
        offset += len;
        return el;
      })
      .join("");

    const legend = segments
      .map(
        (s) => `
      <div style="display:flex;align-items:center;gap:8px;font-size:13px;margin-bottom:6px;">
        <span style="width:11px;height:11px;border-radius:3px;background:${s.color};display:inline-block;flex-shrink:0;"></span>
        <span><strong>${esc(s.label)}</strong>: ${s.value} (${Math.round((s.value / total) * 100)}%)</span>
      </div>`
      )
      .join("");

    container.innerHTML = `
      <svg width="144" height="144" viewBox="0 0 144 144" role="img" aria-label="${esc(centerTitle)}">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--border)" stroke-width="18" />
        ${circles}
        <text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="18" font-weight="800" fill="var(--text)">${esc(centerTitle)}</text>
        <text x="${cx}" y="${cy + 16}" text-anchor="middle" font-size="11" font-weight="600" fill="var(--muted)">${esc(centerSub)}</text>
      </svg>
      <div>${legend}</div>
    `;
  }

  function renderHorizontalBars(container, rows) {
    if (!container) return;
    if (!rows.length) {
      container.innerHTML = `<p class="muted small-note">No relations extracted yet.</p>`;
      return;
    }
    const maxVal = Math.max(...rows.map((r) => r.value), 1);
    const rowH = 32;
    const h = rows.length * rowH + 10;
    const bars = rows
      .map((r, idx) => {
        const y = idx * rowH + 6;
        const barW = Math.max(8, (r.value / maxVal) * 240);
        return `
          <g transform="translate(0,${y})">
            <text x="0" y="16" font-size="12" font-weight="700" fill="var(--text)">${esc(r.label)}</text>
            <rect x="96" y="4" width="240" height="16" rx="8" fill="var(--surface-2)" stroke="var(--border)" stroke-width="1"/>
            <rect x="96" y="4" width="${barW.toFixed(1)}" height="16" rx="8" fill="${r.color || "var(--primary)"}"/>
            <text x="346" y="16" font-size="12" font-weight="700" fill="var(--muted)">${r.value}</text>
          </g>`;
      })
      .join("");

    container.innerHTML = `<svg width="100%" viewBox="0 0 385 ${h}" role="img" aria-label="Relations Breakdown Chart">${bars}</svg>`;
  }

  function renderGroupedAccuracyBars(container, categoryStats) {
    if (!container) return;
    const core = categoryStats.filter((c) => !c.is_limitation_row);
    const colors = {
      Direct: "var(--direct)",
      Inferred: "var(--inferred)",
      "Multi-hop": "var(--multihop)",
      "Not found": "var(--notfound)",
    };
    const w = 440;
    const h = 210;
    const baseLine = 170;
    const colW = w / core.length;

    const bars = core
      .map((c, idx) => {
        const x = idx * colW + colW * 0.24;
        const bw = colW * 0.52;
        const bh = (c.accuracy / 100) * 125;
        const y = baseLine - bh;
        const lbl = c.category === "Not found" ? "Unanswerable" : c.category;
        return `
          <g>
            <rect x="${x.toFixed(1)}" y="45" width="${bw.toFixed(1)}" height="125" rx="8" fill="var(--surface-2)"/>
            <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="8" fill="${colors[c.category] || "var(--primary)"}"/>
            <text x="${(x + bw / 2).toFixed(1)}" y="${Math.max(20, y - 6).toFixed(1)}" text-anchor="middle" font-size="12" font-weight="800" fill="var(--text)">${c.passed}/${c.total} (${c.accuracy}%)</text>
            <text x="${(x + bw / 2).toFixed(1)}" y="${baseLine + 20}" text-anchor="middle" font-size="11.5" font-weight="700" fill="var(--muted)">${esc(lbl)}</text>
          </g>`;
      })
      .join("");

    container.innerHTML = `<svg width="100%" viewBox="0 0 ${w} ${h}" role="img" aria-label="Accuracy by Question Type">${bars}</svg>`;
  }

  function renderConfusionHeatmap(container, cm) {
    if (!container || !cm) return;
    const maxVal = Math.max(...cm.matrix.flat(), 1);
    const rowsHtml = cm.labels
      .map((rowLabel, rIdx) => {
        const cells = cm.matrix[rIdx]
          .map((val, cIdx) => {
            const alpha = val === 0 ? 0 : 0.16 + (val / maxVal) * 0.68;
            const bg =
              val === 0
                ? "transparent"
                : rIdx === cIdx
                ? `rgba(16, 185, 129, ${alpha.toFixed(2)})`
                : `rgba(239, 68, 68, ${alpha.toFixed(2)})`;
            const fw = val > 0 ? "800" : "500";
            return `<td style="background:${bg};font-weight:${fw};">${val}</td>`;
          })
          .join("");
        return `<tr><th>${esc(rowLabel)}</th>${cells}</tr>`;
      })
      .join("");

    container.innerHTML = `
      <table class="cm-heatmap">
        <thead><tr><th>Expected \\ Predicted</th>${cm.labels.map((l) => `<th>${esc(l)}</th>`).join("")}</tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>`;
  }

  function renderLatencyDistribution(container, results) {
    if (!container) return;
    const core = (results || []).filter((r) => !r.known_limitation);
    const buckets = [
      { label: "<0.03 ms", count: 0, color: "var(--direct)" },
      { label: "0.03-0.08 ms", count: 0, color: "var(--inferred)" },
      { label: "0.08-0.15 ms", count: 0, color: "var(--multihop)" },
      { label: ">0.15 ms", count: 0, color: "var(--accent)" },
    ];
    core.forEach((r) => {
      const t = Number(r.response_time_ms) || 0;
      if (t < 0.03) buckets[0].count += 1;
      else if (t < 0.08) buckets[1].count += 1;
      else if (t <= 0.15) buckets[2].count += 1;
      else buckets[3].count += 1;
    });
    renderHorizontalBars(
      container,
      buckets.map((b) => ({ label: b.label, value: b.count, color: b.color }))
    );
  }

  window.KnowQCharts = {
    renderDonutChart,
    renderHorizontalBars,
    renderGroupedAccuracyBars,
    renderConfusionHeatmap,
    renderLatencyDistribution,
  };
})();
