/* Pure-JS Offline Interactive Directed Labelled Graph Renderer (SVG) */

(function () {
  function cssVar(name, fallback) {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }

  function colorForRel(rel) {
    const map = {
      requires: cssVar("--edge-requires", "#F59E0B"),
      is_a: cssVar("--edge-is-a", "#3B82F6"),
      teaches: cssVar("--edge-teaches", "#10B981"),
      offered_in: cssVar("--edge-offered-in", "#8B5CF6"),
      part_of: cssVar("--edge-part-of", "#06B6D4"),
      located_in: cssVar("--edge-located-in", "#EC4899"),
      has: cssVar("--edge-has", "#64748B"),
    };
    return map[rel] || cssVar("--edge-default", "#64748B");
  }

  function colorForNodeType(nodeType) {
    const map = {
      course: cssVar("--node-course", "#4F46E5"),
      subject: cssVar("--node-subject", "#14B8A6"),
      person: cssVar("--node-person", "#F97316"),
      "place/semester": cssVar("--node-place", "#EC4899"),
      concept: cssVar("--node-concept", "#64748B"),
    };
    return map[nodeType] || map.concept;
  }

  class KnowQGraph {
    constructor(opts) {
      this.svg = document.getElementById(opts.svgId);
      this.filtersEl = document.getElementById(opts.filtersId);
      this.legendSvg = document.getElementById(opts.legendSvgId);
      this.inspectorEl = document.getElementById(opts.inspectorId);
      this.searchEl = document.getElementById(opts.searchId);
      this.inferredToggle = document.getElementById(opts.inferredToggleId);
      this.zoomInBtn = document.getElementById(opts.zoomInId);
      this.zoomOutBtn = document.getElementById(opts.zoomOutId);
      this.fitBtn = document.getElementById(opts.fitId);
      this.fullscreenBtn = document.getElementById(opts.fullscreenId);
      this.cardEl = document.getElementById(opts.cardId);

      this.data = { nodes: [], edges: [], inferred_edges: [], relations: [] };
      this.activeRelations = new Set();
      this.showInferred = false;
      this.positions = {};
      this.selectedNode = null;
      this.hoveredNode = null;
      this.hoveredEdgeId = null;
      this.selectedEdgeId = null;
      this.searchQuery = "";
      this.view = { x: 0, y: 0, scale: 1 };
      this.dragNode = null;
      this.panning = null;
      this.settleFrame = null;

      this._bindEvents();
    }

    _bindEvents() {
      if (!this.svg) return;

      this.svg.addEventListener("wheel", (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.1 : 0.9;
        this.view.scale = Math.min(2.8, Math.max(0.35, this.view.scale * factor));
        this._applyTransform();
      });

      this.svg.addEventListener("mousedown", (e) => {
        if (e.target === this.svg) {
          this.panning = { startX: e.clientX - this.view.x, startY: e.clientY - this.view.y };
        }
      });

      window.addEventListener("mousemove", (e) => {
        if (this.dragNode) {
          const pt = this._clientToWorld(e.clientX, e.clientY);
          this.positions[this.dragNode] = pt;
          this.renderGraph();
        } else if (this.panning) {
          this.view.x = e.clientX - this.panning.startX;
          this.view.y = e.clientY - this.panning.startY;
          this._applyTransform();
        }
      });

      window.addEventListener("mouseup", () => {
        this.dragNode = null;
        this.panning = null;
      });

      this.searchEl?.addEventListener("input", () => {
        this.searchQuery = this.searchEl.value.trim().toLowerCase();
        this.renderGraph();
      });

      this.inferredToggle?.addEventListener("change", () => {
        this.showInferred = Boolean(this.inferredToggle.checked);
        this.renderGraph();
      });

      this.zoomInBtn?.addEventListener("click", () => {
        this.view.scale = Math.min(2.8, this.view.scale * 1.18);
        this._applyTransform();
      });

      this.zoomOutBtn?.addEventListener("click", () => {
        this.view.scale = Math.max(0.35, this.view.scale * 0.85);
        this._applyTransform();
      });

      this.fitBtn?.addEventListener("click", () => {
        this.fitToScreen();
      });

      this.fullscreenBtn?.addEventListener("click", () => {
        if (!this.cardEl) return;
        const isFs = this.cardEl.classList.toggle("is-fullscreen");
        this.fullscreenBtn.textContent = isFs ? "Exit Fullscreen" : "Fullscreen";
        setTimeout(() => this.fitToScreen(), 60);
      });
    }

    fitToScreen() {
      const nodes = this.data.nodes || [];
      if (!nodes.length || !this.svg) return;
      const xs = nodes.map((n) => (this.positions[n.id] ? this.positions[n.id].x : 0));
      const ys = nodes.map((n) => (this.positions[n.id] ? this.positions[n.id].y : 0));
      const minX = Math.min(...xs) - 70;
      const maxX = Math.max(...xs) + 70;
      const minY = Math.min(...ys) - 55;
      const maxY = Math.max(...ys) + 55;
      const gw = Math.max(maxX - minX, 1);
      const gh = Math.max(maxY - minY, 1);
      const sw = this.svg.clientWidth || 840;
      const sh = this.svg.clientHeight || 580;
      const scale = Math.min(1.3, Math.max(0.4, Math.min(sw / gw, sh / gh) * 0.92));
      this.view.scale = scale;
      this.view.x = (sw - gw * scale) / 2 - minX * scale;
      this.view.y = (sh - gh * scale) / 2 - minY * scale;
      this._applyTransform();
    }

    _clientToWorld(clientX, clientY) {
      const rect = this.svg.getBoundingClientRect();
      return {
        x: (clientX - rect.left - this.view.x) / this.view.scale,
        y: (clientY - rect.top - this.view.y) / this.view.scale,
      };
    }

    setData(graphData, inferredTriples, options = {}) {
      this.data = graphData || { nodes: [], edges: [], inferred_edges: [], relations: [] };
      this.inferredTriples = inferredTriples || [];
      this.activeRelations = new Set(this.data.relations || []);
      this.selectedNode = null;
      this.selectedEdgeId = null;
      this.hoveredNode = null;
      this.hoveredEdgeId = null;
      this.view = { x: 0, y: 0, scale: 1 };
      this._layoutNodes();
      this._renderFilters();
      this._renderFixedSvgLegend();
      this._renderInspector(null);

      const animOn =
        document.documentElement.getAttribute("data-animations") !== "off" &&
        !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (options.animate !== false && animOn) {
        this.playEntranceSettle();
      } else {
        this.renderGraph();
        this.fitToScreen();
      }
    }

    playEntranceSettle() {
      if (this.settleFrame) {
        cancelAnimationFrame(this.settleFrame);
        this.settleFrame = null;
      }
      const nodes = this.data.nodes || [];
      if (!nodes.length) {
        this.renderGraph();
        return;
      }
      const targetPos = {};
      const width = Math.max((this.svg && this.svg.clientWidth) || 880, 760);
      const cx = width / 2;
      const cy = 290;
      nodes.forEach((n) => {
        const p = this.positions[n.id];
        targetPos[n.id] = { x: p.x, y: p.y };
        this.positions[n.id] = {
          x: cx + (p.x - cx) * 0.55,
          y: cy + (p.y - cy) * 0.55,
        };
      });

      const totalSteps = 26;
      let step = 0;
      const tick = () => {
        step += 1;
        const t = Math.min(1, step / totalSteps);
        const ease = 1 - Math.pow(1 - t, 3);
        nodes.forEach((n) => {
          const cur = this.positions[n.id];
          const tgt = targetPos[n.id];
          cur.x = cur.x + (tgt.x - cur.x) * (0.24 + 0.35 * ease);
          cur.y = cur.y + (tgt.y - cur.y) * (0.24 + 0.35 * ease);
        });
        this.renderGraph({ progressiveFactor: ease });
        if (step < totalSteps) {
          this.settleFrame = requestAnimationFrame(tick);
        } else {
          this.positions = targetPos;
          this.settleFrame = null;
          this.renderGraph();
          this.fitToScreen();
        }
      };
      this.settleFrame = requestAnimationFrame(tick);
    }

    _layoutNodes() {
      const nodes = this.data.nodes || [];
      const width = Math.max((this.svg && this.svg.clientWidth) || 920, 820);
      const height = 580;
      const cx = width / 2;
      const cy = height / 2;
      const n = nodes.length || 1;
      const r = Math.max(240, Math.min(width, height) * 0.58);

      const sorted = [...nodes].sort((a, b) =>
        (a.node_type + a.id).localeCompare(b.node_type + b.id)
      );

      this.positions = {};
      sorted.forEach((node, i) => {
        const angle = (2 * Math.PI * i) / n - Math.PI / 2;
        this.positions[node.id] = {
          x: cx + r * Math.cos(angle),
          y: cy + r * Math.sin(angle),
        };
      });

      // Collision-aware repulsion + spring attraction so no two nodes or labels overlap
      const edges = this.data.edges || [];
      const collisionRadius = 86;
      const minSep = collisionRadius * 2;
      for (let iter = 0; iter < 180; iter++) {
        for (let i = 0; i < sorted.length; i++) {
          for (let j = i + 1; j < sorted.length; j++) {
            const a = this.positions[sorted[i].id];
            const b = this.positions[sorted[j].id];
            const dx = b.x - a.x;
            const dy = b.y - a.y;
            const dist = Math.hypot(dx, dy) || 0.01;
            if (dist < minSep) {
              const force = ((minSep - dist) / dist) * 0.42;
              a.x -= dx * force;
              a.y -= dy * force;
              b.x += dx * force;
              b.y += dy * force;
            }
          }
        }
        edges.forEach((e) => {
          const a = this.positions[e.from];
          const b = this.positions[e.to];
          if (!a || !b) return;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const dist = Math.hypot(dx, dy) || 0.01;
          const ideal = 200;
          const pull = ((dist - ideal) / dist) * 0.03;
          a.x += dx * pull;
          a.y += dy * pull;
          b.x -= dx * pull;
          b.y -= dy * pull;
        });
        sorted.forEach((node) => {
          const p = this.positions[node.id];
          p.x += (cx - p.x) * 0.01;
          p.y += (cy - p.y) * 0.01;
        });
      }
    }

    _renderFilters() {
      if (!this.filtersEl) return;
      this.filtersEl.innerHTML = `<span class="legend-title">Relations:</span>`;
      (this.data.relations || []).forEach((rel) => {
        const label = document.createElement("label");
        label.className = "rel-check";

        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = this.activeRelations.has(rel);
        cb.addEventListener("change", () => {
          if (cb.checked) this.activeRelations.add(rel);
          else this.activeRelations.delete(rel);
          this.renderGraph();
        });

        const dot = document.createElement("span");
        dot.className = "rel-dot";
        dot.style.background = colorForRel(rel);

        const txt = document.createElement("span");
        txt.textContent = rel;

        label.appendChild(cb);
        label.appendChild(dot);
        label.appendChild(txt);
        this.filtersEl.appendChild(label);
      });
    }

    _renderFixedSvgLegend() {
      if (!this.legendSvg) return;
      const items = ["requires", "is_a", "teaches", "offered_in", "part_of", "located_in", "has"];
      const step = 114;
      const svgContent = items
        .map((rel, i) => {
          const x = 8 + i * step;
          const c = colorForRel(rel);
          return `
            <g transform="translate(${x}, 10)">
              <line x1="0" y1="7" x2="22" y2="7" stroke="${c}" stroke-width="3" stroke-linecap="round"/>
              <polygon points="20,3 27,7 20,11" fill="${c}"/>
              <text x="32" y="11" font-size="11.5" font-weight="700" fill="var(--text)">${rel}</text>
            </g>`;
        })
        .join("");
      this.legendSvg.innerHTML = svgContent;
    }

    _applyTransform() {
      const vp = this.svg?.querySelector("#graph-viewport");
      if (vp) {
        vp.setAttribute(
          "transform",
          `translate(${this.view.x},${this.view.y}) scale(${this.view.scale})`
        );
      }
    }

    _shouldShowEdgeLabel(edge, focusNode) {
      if (this.hoveredEdgeId === edge.id || this.selectedEdgeId === edge.id) return true;
      if (focusNode && (edge.from === focusNode || edge.to === focusNode)) return true;
      return false;
    }

    renderGraph(renderOpts = {}) {
      if (!this.svg) return;
      const NS = "http://www.w3.org/2000/svg";
      this.svg.innerHTML = "";
      const prog = typeof renderOpts.progressiveFactor === "number" ? renderOpts.progressiveFactor : 1;

      const defs = document.createElementNS(NS, "defs");
      (this.data.relations || []).forEach((rel) => {
        const marker = document.createElementNS(NS, "marker");
        marker.setAttribute("id", `arrow-${rel}`);
        marker.setAttribute("viewBox", "0 0 10 10");
        marker.setAttribute("refX", "22");
        marker.setAttribute("refY", "5");
        marker.setAttribute("markerWidth", "6");
        marker.setAttribute("markerHeight", "6");
        marker.setAttribute("orient", "auto-start-reverse");
        const path = document.createElementNS(NS, "path");
        path.setAttribute("d", "M 0 1 L 10 5 L 0 9 z");
        path.setAttribute("fill", colorForRel(rel));
        marker.appendChild(path);
        defs.appendChild(marker);
      });
      this.svg.appendChild(defs);

      const vp = document.createElementNS(NS, "g");
      vp.setAttribute("id", "graph-viewport");
      vp.setAttribute(
        "transform",
        `translate(${this.view.x},${this.view.y}) scale(${this.view.scale})`
      );
      this.svg.appendChild(vp);

      const baseEdges = (this.data.edges || []).filter((e) => this.activeRelations.has(e.label));
      const inferredEdges = this.showInferred
        ? (this.data.inferred_edges || []).filter((e) => this.activeRelations.has(e.label))
        : [];
      const visibleEdges = [...baseEdges, ...inferredEdges];

      const focusNode = this.hoveredNode || this.selectedNode;
      const connectedToFocus = new Set();
      if (focusNode) {
        connectedToFocus.add(focusNode);
        visibleEdges.forEach((e) => {
          if (e.from === focusNode || e.to === focusNode) {
            connectedToFocus.add(e.from);
            connectedToFocus.add(e.to);
          }
        });
      }

      const edgeLimit = Math.ceil(visibleEdges.length * Math.min(1, prog * 1.15));
      visibleEdges.slice(0, edgeLimit).forEach((e) => {
        const p1 = this.positions[e.from];
        const p2 = this.positions[e.to];
        if (!p1 || !p2) return;

        const isFocused =
          (focusNode && (e.from === focusNode || e.to === focusNode)) ||
          this.hoveredEdgeId === e.id ||
          this.selectedEdgeId === e.id;
        const dim = focusNode && !isFocused;

        const g = document.createElementNS(NS, "g");
        g.setAttribute("class", "graph-edge-group");
        g.setAttribute("data-edge-id", e.id);
        g.setAttribute("data-from", e.from);
        g.setAttribute("data-to", e.to);
        g.setAttribute("data-inferred", e.inferred ? "1" : "0");
        g.setAttribute("opacity", dim ? "0.14" : e.inferred ? "0.82" : "0.9");
        g.style.cursor = "pointer";

        const mx = (p1.x + p2.x) / 2;
        const my = (p1.y + p2.y) / 2;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const len = Math.hypot(dx, dy) || 1;
        const offset = e.inferred ? 24 : 0;
        const cx = mx - (dy / len) * offset;
        const cy = my + (dx / len) * offset;

        const pathEl = document.createElementNS(NS, "path");
        const dStr = e.inferred
          ? `M ${p1.x} ${p1.y} Q ${cx} ${cy} ${p2.x} ${p2.y}`
          : `M ${p1.x} ${p1.y} L ${p2.x} ${p2.y}`;
        pathEl.setAttribute("d", dStr);
        pathEl.setAttribute("fill", "none");
        pathEl.setAttribute("stroke", colorForRel(e.label));
        pathEl.setAttribute("stroke-width", isFocused ? "2.6" : "1.6");
        if (e.inferred) pathEl.setAttribute("class", "edge-inferred-dash");
        pathEl.setAttribute("marker-end", `url(#arrow-${e.label})`);
        g.appendChild(pathEl);

        const hitPath = document.createElementNS(NS, "path");
        hitPath.setAttribute("d", dStr);
        hitPath.setAttribute("fill", "none");
        hitPath.setAttribute("stroke", "transparent");
        hitPath.setAttribute("stroke-width", "12");
        g.appendChild(hitPath);

        const lx = e.inferred ? (p1.x + 2 * cx + p2.x) / 4 : mx;
        const ly = e.inferred ? (p1.y + 2 * cy + p2.y) / 4 : my;
        const labelText = e.inferred ? `${e.label} (inferred)` : e.label;

        const lblGroup = document.createElementNS(NS, "g");
        lblGroup.setAttribute("class", "edge-label-group");
        lblGroup.style.pointerEvents = "none";
        lblGroup.style.transition = "opacity 180ms ease";
        lblGroup.style.opacity = this._shouldShowEdgeLabel(e, focusNode) ? "1" : "0";

        const approxW = labelText.length * 6.3 + 12;
        const pillBg = document.createElementNS(NS, "rect");
        pillBg.setAttribute("x", lx - approxW / 2);
        pillBg.setAttribute("y", ly - 15);
        pillBg.setAttribute("width", approxW);
        pillBg.setAttribute("height", 16);
        pillBg.setAttribute("rx", 4);
        pillBg.setAttribute("fill", "var(--surface)");
        pillBg.setAttribute("stroke", colorForRel(e.label));
        pillBg.setAttribute("stroke-width", "1");
        lblGroup.appendChild(pillBg);

        const lbl = document.createElementNS(NS, "text");
        lbl.setAttribute("x", lx);
        lbl.setAttribute("y", ly - 3.5);
        lbl.setAttribute("text-anchor", "middle");
        lbl.setAttribute("font-size", "10");
        lbl.setAttribute("font-weight", "700");
        lbl.setAttribute("fill", colorForRel(e.label));
        lbl.textContent = labelText;
        lblGroup.appendChild(lbl);
        g.appendChild(lblGroup);

        const title = document.createElementNS(NS, "title");
        title.textContent = e.inferred
          ? `[Inferred: ${e.rule_name}] ${e.from} -> ${e.label} -> ${e.to}`
          : `[Stmt #${e.statement_number}] ${e.source_statement}`;
        g.appendChild(title);

        g.addEventListener("mouseenter", () => {
          this.hoveredEdgeId = e.id;
          this._updateHoverFocus();
        });
        g.addEventListener("mouseleave", () => {
          this.hoveredEdgeId = null;
          this._updateHoverFocus();
        });
        g.addEventListener("mousedown", (ev) => {
          ev.stopPropagation();
          this.selectedEdgeId = this.selectedEdgeId === e.id ? null : e.id;
          this._updateHoverFocus();
        });

        vp.appendChild(g);
      });

      const allNodes = this.data.nodes || [];
      const nodeLimit = Math.ceil(allNodes.length * Math.min(1, prog * 1.25));
      allNodes.slice(0, nodeLimit).forEach((node) => {
        const pos = this.positions[node.id];
        if (!pos) return;
        const isSelected = this.selectedNode === node.id;
        const isHovered = this.hoveredNode === node.id;
        const matchesSearch =
          this.searchQuery && node.label.toLowerCase().includes(this.searchQuery);
        const dim =
          (focusNode && !connectedToFocus.has(node.id)) ||
          (this.searchQuery && !matchesSearch);

        const g = document.createElementNS(NS, "g");
        g.setAttribute("class", "graph-node-group");
        g.setAttribute("data-node-id", node.id);
        g.setAttribute("transform", `translate(${pos.x},${pos.y})`);
        g.setAttribute("opacity", dim ? "0.16" : "1");
        g.style.cursor = "pointer";

        const circle = document.createElementNS(NS, "circle");
        circle.setAttribute("r", isSelected || isHovered || matchesSearch ? "17" : "14");
        circle.setAttribute("fill", colorForNodeType(node.node_type));
        circle.setAttribute(
          "stroke",
          isSelected
            ? cssVar("--node-selected-stroke", "#0F172A")
            : matchesSearch
            ? cssVar("--warn", "#F59E0B")
            : cssVar("--node-stroke", "#FFFFFF")
        );
        circle.setAttribute("stroke-width", isSelected || matchesSearch ? "3.5" : "2.4");
        g.appendChild(circle);

        const text = document.createElementNS(NS, "text");
        text.setAttribute("y", "30");
        text.setAttribute("text-anchor", "middle");
        text.setAttribute("font-size", "11.5");
        text.setAttribute("font-weight", "700");
        text.setAttribute("fill", "currentColor");
        text.textContent = node.label;
        g.appendChild(text);

        const title = document.createElementNS(NS, "title");
        title.textContent = `${node.label} (${node.node_type})`;
        g.appendChild(title);

        g.addEventListener("mouseenter", () => {
          if (!this.dragNode) {
            this.hoveredNode = node.id;
            this._updateHoverFocus();
          }
        });
        g.addEventListener("mouseleave", () => {
          if (!this.dragNode) {
            this.hoveredNode = null;
            this._updateHoverFocus();
          }
        });
        g.addEventListener("mousedown", (ev) => {
          ev.stopPropagation();
          this.dragNode = node.id;
          this.selectedNode = node.id;
          this.selectedEdgeId = null;
          this._renderInspector(node.id);
          this._updateHoverFocus();
        });
        g.addEventListener("dblclick", (ev) => {
          ev.stopPropagation();
          if (window.KnowQPlatform) window.KnowQPlatform.openArticle(node.id);
        });

        vp.appendChild(g);
      });
    }

    _updateHoverFocus() {
      if (!this.svg) return;
      const focusNode = this.hoveredNode || this.selectedNode;
      const edgeGroups = Array.from(this.svg.querySelectorAll(".graph-edge-group"));
      const connected = new Set();
      if (focusNode) {
        connected.add(focusNode);
        edgeGroups.forEach((eg) => {
          const fr = eg.getAttribute("data-from");
          const to = eg.getAttribute("data-to");
          if (fr === focusNode || to === focusNode) {
            connected.add(fr);
            connected.add(to);
          }
        });
      }

      edgeGroups.forEach((eg) => {
        const eid = eg.getAttribute("data-edge-id");
        const fr = eg.getAttribute("data-from");
        const to = eg.getAttribute("data-to");
        const inf = eg.getAttribute("data-inferred") === "1";
        const isFocused =
          (focusNode && (fr === focusNode || to === focusNode)) ||
          this.hoveredEdgeId === eid ||
          this.selectedEdgeId === eid;
        const dim = focusNode && !isFocused;
        eg.setAttribute("opacity", dim ? "0.14" : inf ? "0.82" : "0.9");

        const lbl = eg.querySelector(".edge-label-group");
        if (lbl) {
          lbl.style.opacity =
            this.hoveredEdgeId === eid ||
            this.selectedEdgeId === eid ||
            (focusNode && (fr === focusNode || to === focusNode))
              ? "1"
              : "0";
        }
      });

      this.svg.querySelectorAll(".graph-node-group").forEach((ng) => {
        const nid = ng.getAttribute("data-node-id");
        const matchesSearch =
          this.searchQuery && nid.toLowerCase().includes(this.searchQuery);
        const dim =
          (focusNode && !connected.has(nid)) || (this.searchQuery && !matchesSearch);
        ng.setAttribute("opacity", dim ? "0.16" : "1");
      });
    }

    _renderInspector(nodeId) {
      if (!this.inspectorEl) return;
      if (!nodeId) {
        this.inspectorEl.innerHTML = `
          <h3>Node Inspector</h3>
          <p class="muted small-note">Click any node in the graph to inspect its type, outgoing/incoming facts, inferred facts, and source statements.</p>
        `;
        return;
      }
      const node = (this.data.nodes || []).find((n) => n.id === nodeId);
      const label = node ? node.label : nodeId;
      const out = (this.data.edges || []).filter((e) => e.from === nodeId);
      const inc = (this.data.edges || []).filter((e) => e.to === nodeId);
      const labelMap = {};
      (this.data.nodes || []).forEach((n) => (labelMap[n.id] = n.label));
      const inf = (this.inferredTriples || []).filter(
        (t) => (t.subject_id || t.subject.toLowerCase()) === nodeId
      );

      this.inspectorEl.innerHTML = `
        <h3>${label}</h3>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
          <span class="badge badge-rel">${node ? node.node_type : "concept"}</span>
          <button type="button" id="insp-open-article-btn" class="btn btn-primary btn-sm">Read Full Article</button>
        </div>
        <strong>Outgoing Facts (${out.length})</strong>
        <ul class="insp-list">
          ${out.map((e) => `<li><code>${e.label}</code> &rarr; <strong>${labelMap[e.to] || e.to}</strong><br><span class="muted">Stmt #${e.statement_number}: ${e.source_statement}</span></li>`).join("") || "<li>None</li>"}
        </ul>
        <strong>Incoming Facts (${inc.length})</strong>
        <ul class="insp-list">
          ${inc.map((e) => `<li><strong>${labelMap[e.from] || e.from}</strong> &rarr; <code>${e.label}</code><br><span class="muted">Stmt #${e.statement_number}: ${e.source_statement}</span></li>`).join("") || "<li>None</li>"}
        </ul>
        <strong>Inferred Facts (${inf.length})</strong>
        <ul class="insp-list">
          ${inf.map((t) => `<li><code>${t.relation}</code> &rarr; <strong>${t.object}</strong><br><span class="muted">${t.rule_name}</span></li>`).join("") || "<li>None</li>"}
        </ul>
      `;
      document.getElementById("insp-open-article-btn")?.addEventListener("click", () => {
        if (window.KnowQPlatform) window.KnowQPlatform.openArticle(nodeId);
      });
    }
  }

  window.KnowQGraph = KnowQGraph;
})();
