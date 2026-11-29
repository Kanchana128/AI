/* Client-side deterministic KnowQ adapter for static Netlify hosting.
   Mirrors kb/extractor.py, kb/knowledge_base.py, reasoning/rules.py,
   reasoning/inference.py, reasoning/query_engine.py, and evaluation/evaluate.py
   using pure vanilla JS (zero NLP, zero RAG, zero external libraries). */

(function () {
  if (!window.KNOWQ_STATIC_MODE) return;

  const NOT_FOUND_ANSWER = "I could not find sufficient information to answer this question in the current Knowledge Base. Please upload the relevant official document.";
  const INHERITABLE_RELATIONS = ["has", "requires", "offered_in", "part_of", "located_in"];
  const CATEGORIES = ["Direct", "Inferred", "Multi-hop", "Not found"];

  const RULES = {
    R1_TRANSITIVE_IS_A: {
      rule_id: "R1_TRANSITIVE_IS_A",
      name: "Transitive is_a",
      formula: "IF (X, is_a, Y) AND (Y, is_a, Z) THEN (X, is_a, Z)",
      description: "Taxonomic transitivity: if X is a kind of Y and Y is a kind of Z, then X is a kind of Z.",
    },
    R2_PROPERTY_INHERITANCE: {
      rule_id: "R2_PROPERTY_INHERITANCE",
      name: "Property inheritance via is_a",
      formula: "IF (X, is_a, Y) AND (Y, R, Z) [R in {has, requires, offered_in, part_of, located_in}] THEN (X, R, Z)",
      description: "Class inheritance: an instance or subclass X inherits properties of its superclass Y.",
    },
    R3_TRANSITIVE_REQUIRES: {
      rule_id: "R3_TRANSITIVE_REQUIRES",
      name: "Transitive requires",
      formula: "IF (X, requires, Y) AND (Y, requires, Z) THEN (X, requires, Z)",
      description: "Prerequisite transitivity: if X requires Y and Y requires Z, then X transitively requires Z.",
    },
  };

  function normalizeEntity(text) {
    return String(text || "").trim().replace(/\s+/g, " ").toLowerCase();
  }

  function article(word) {
    return word && "aeiou".includes(word[0].toLowerCase()) ? "an" : "a";
  }

  function formatList(items) {
    if (!items.length) return "";
    if (items.length === 1) return items[0];
    if (items.length === 2) return `${items[0]} and ${items[1]}`;
    return `${items.slice(0, -1).join(", ")}, and ${items[items.length - 1]}`;
  }

  // ---------------- Extractor ----------------
  const EXTRACTION_RULES = [
    ["EXT_OFFERED_IN", "offered_in", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+offered\s+in\s+(?:the\s+)?(.+)$/i],
    ["EXT_LOCATED_IN", "located_in", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+located\s+(?:in|at)\s+(?:the\s+)?(.+)$/i],
    ["EXT_PART_OF_1", "part_of", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+(?:a\s+)?part\s+of\s+(?:the\s+)?(.+)$/i],
    ["EXT_PART_OF_2", "part_of", /^(?:(?:a|an|the)\s+)?(.+?)\s+belongs\s+to\s+(?:the\s+)?(.+)$/i],
    ["EXT_IS_A_ARTICLE", "is_a", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+(?:a|an)\s+(.+)$/i],
    ["EXT_IS_A_DIRECT", "is_a", /^(?:(?:a|an|the)\s+)?(.+?)\s+is\s+(.+)$/i],
    ["EXT_TEACHES", "teaches", /^(?:(?:a|an|the)\s+)?(.+?)\s+teaches\s+(?:(?:a|an|the)\s+)?(.+)$/i],
    ["EXT_REQUIRES", "requires", /^(?:(?:a|an|the)\s+)?(.+?)\s+requires\s+(?:(?:a|an|the)\s+)?(.+)$/i],
    ["EXT_HAS", "has", /^(?:(?:a|an|the)\s+)?(.+?)\s+has\s+(?:(?:a|an|the)\s+)?(.+)$/i],
  ];

  function splitStatements(text) {
    if (!text || !text.trim()) return [];
    const chunks = text.trim().split(/(?<=[.!?])\s+|\r?\n+/);
    const statements = [];
    let idx = 1;
    for (const chunk of chunks) {
      const cleaned = chunk.trim();
      if (!cleaned) continue;
      statements.push([idx, cleaned]);
      idx += 1;
    }
    return statements;
  }

  function extractTriples(text) {
    const statements = splitStatements(text);
    const triples = [];
    const unparsed = [];
    for (const [stmtNum, stmtText] of statements) {
      const body = stmtText.replace(/[.!?]+$/, "").trim();
      if (!body) {
        unparsed.push({ statement_number: stmtNum, text: stmtText });
        continue;
      }
      let matched = false;
      for (const [ruleId, relation, re] of EXTRACTION_RULES) {
        const m = body.match(re);
        if (m) {
          const subjDisp = m[1].trim().replace(/\s+/g, " ");
          const objDisp = m[2].trim().replace(/\s+/g, " ");
          const subjNorm = normalizeEntity(subjDisp);
          const objNorm = normalizeEntity(objDisp);
          if (subjNorm && objNorm) {
            triples.push({
              subject: subjNorm,
              relation,
              object: objNorm,
              subject_display: subjDisp,
              object_display: objDisp,
              source_statement: stmtText,
              statement_number: stmtNum,
              rule_id: ruleId,
            });
            matched = true;
            break;
          }
        }
      }
      if (!matched) unparsed.push({ statement_number: stmtNum, text: stmtText });
    }
    return { statements, triples, unparsed };
  }

  // ---------------- Knowledge Base ----------------
  function createKB(text, sourceName) {
    const res = extractTriples(text);
    const kb = {
      source_name: sourceName,
      triples: [],
      tripleKeys: new Set(),
      outgoing: new Map(),
      incoming: new Map(),
      entities: new Set(),
      relations: new Set(),
      displayNames: new Map(),
      statements: res.statements,
      unparsed: res.unparsed,
    };

    kb.display = (norm) => kb.displayNames.get(norm) || norm;

    for (const item of res.triples) {
      if (!kb.displayNames.has(item.subject)) kb.displayNames.set(item.subject, item.subject_display);
      if (!kb.displayNames.has(item.object)) kb.displayNames.set(item.object, item.object_display);
      const key = `${item.subject}|${item.relation}|${item.object}`;
      if (kb.tripleKeys.has(key)) continue;
      kb.tripleKeys.add(key);
      const t = {
        subject: item.subject,
        relation: item.relation,
        object: item.object,
        source_statement: item.source_statement,
        statement_number: item.statement_number,
        rule_id: item.rule_id,
      };
      kb.triples.push(t);
      if (!kb.outgoing.has(t.subject)) kb.outgoing.set(t.subject, []);
      kb.outgoing.get(t.subject).push(t);
      if (!kb.incoming.has(t.object)) kb.incoming.set(t.object, []);
      kb.incoming.get(t.object).push(t);
      kb.entities.add(t.subject);
      kb.entities.add(t.object);
      kb.relations.add(t.relation);
    }
    return kb;
  }

  function classifyEntity(kb, entity) {
    const out = kb.outgoing.get(entity) || [];
    const inc = kb.incoming.get(entity) || [];
    const isATargets = new Set(out.filter((t) => t.relation === "is_a").map((t) => t.object));
    const outRels = new Set(out.map((t) => t.relation));
    const inRels = new Set(inc.map((t) => t.relation));

    if (isATargets.has("course") || outRels.has("offered_in") || (inRels.has("teaches") && !isATargets.has("subject"))) {
      return "course";
    }
    if (["professor", "faculty member", "teacher", "lecturer", "person"].some((x) => isATargets.has(x)) || outRels.has("teaches")) {
      return "person";
    }
    if (isATargets.has("subject") || isATargets.has("academic unit")) {
      return "subject";
    }
    if (
      inRels.has("located_in") ||
      inRels.has("offered_in") ||
      entity.startsWith("semester ") ||
      entity.startsWith("block ") ||
      ["building", "campus", "city", "room", "place"].some((x) => isATargets.has(x))
    ) {
      return "place/semester";
    }
    return "concept";
  }

  // ---------------- Forward Chaining ----------------
  function forwardChain(kb, maxIterations = 20) {
    const factsByKey = new Map();
    const allFacts = [];
    const bySubjRel = new Map();
    const byRelObj = new Map();

    function addFact(fact) {
      const key = `${fact.subject}|${fact.relation}|${fact.object}`;
      if (factsByKey.has(key)) return false;
      fact.key = key;
      factsByKey.set(key, fact);
      allFacts.push(fact);
      const srKey = `${fact.subject}|${fact.relation}`;
      if (!bySubjRel.has(srKey)) bySubjRel.set(srKey, []);
      bySubjRel.get(srKey).push(fact);
      const roKey = `${fact.relation}|${fact.object}`;
      if (!byRelObj.has(roKey)) byRelObj.set(roKey, []);
      byRelObj.get(roKey).push(fact);
      return true;
    }

    for (const t of kb.triples) {
      addFact({
        subject: t.subject,
        relation: t.relation,
        object: t.object,
        inferred: false,
        rule_id: "BASE",
        rule_name: "Direct fact lookup",
        source_statement: t.source_statement,
        statement_number: t.statement_number,
        premises: [],
      });
    }

    for (let iter = 1; iter <= maxIterations; iter++) {
      const snapshot = [...allFacts];
      const bySubj = new Map();
      for (const f of snapshot) {
        if (!bySubj.has(f.subject)) bySubj.set(f.subject, []);
        bySubj.get(f.subject).push(f);
      }
      const pending = [];
      for (const f1 of snapshot) {
        if (f1.relation === "is_a") {
          for (const f2 of bySubj.get(f1.object) || []) {
            if (f2.relation === "is_a" && f1.subject !== f2.object) {
              pending.push({
                subject: f1.subject,
                relation: "is_a",
                object: f2.object,
                inferred: true,
                rule_id: RULES.R1_TRANSITIVE_IS_A.rule_id,
                rule_name: RULES.R1_TRANSITIVE_IS_A.name,
                premises: [f1, f2],
              });
            }
            if (INHERITABLE_RELATIONS.includes(f2.relation) && f1.subject !== f2.object) {
              pending.push({
                subject: f1.subject,
                relation: f2.relation,
                object: f2.object,
                inferred: true,
                rule_id: RULES.R2_PROPERTY_INHERITANCE.rule_id,
                rule_name: RULES.R2_PROPERTY_INHERITANCE.name,
                premises: [f1, f2],
              });
            }
          }
        }
        if (f1.relation === "requires") {
          for (const f2 of bySubj.get(f1.object) || []) {
            if (f2.relation === "requires" && f1.subject !== f2.object) {
              pending.push({
                subject: f1.subject,
                relation: "requires",
                object: f2.object,
                inferred: true,
                rule_id: RULES.R3_TRANSITIVE_REQUIRES.rule_id,
                rule_name: RULES.R3_TRANSITIVE_REQUIRES.name,
                premises: [f1, f2],
              });
            }
          }
        }
      }
      let added = false;
      for (const nf of pending) {
        if (addFact(nf)) added = true;
      }
      if (!added) break;
    }

    return {
      allFacts,
      get: (s, r, o) => factsByKey.get(`${normalizeEntity(s)}|${r}|${normalizeEntity(o)}`) || null,
      queryOutgoing: (s, r) => [...(bySubjRel.get(`${normalizeEntity(s)}|${r}`) || [])],
      queryIncoming: (o, r) => [...(byRelObj.get(`${r}|${normalizeEntity(o)}`) || [])],
      inferredFacts: () => allFacts.filter((f) => f.inferred),
    };
  }

  function flattenBaseEvidence(fact) {
    const seen = new Set();
    const out = [];
    function walk(f) {
      if (!f.inferred) {
        if (!seen.has(f.key)) {
          seen.add(f.key);
          out.push(f);
        }
      } else {
        for (const p of f.premises) walk(p);
      }
    }
    walk(fact);
    return out;
  }

  function derivationSteps(fact) {
    const steps = [];
    const visited = new Set();
    function walk(f) {
      if (visited.has(f.key)) return;
      visited.add(f.key);
      if (!f.inferred) {
        steps.push(`[Base #${f.statement_number}] (${f.subject}, ${f.relation}, ${f.object}) <- "${f.source_statement}"`);
      } else {
        for (const p of f.premises) walk(p);
        const prem = f.premises.map((p) => `(${p.subject}, ${p.relation}, ${p.object})`).join(" AND ");
        steps.push(`[${f.rule_name}] ${prem} => (${f.subject}, ${f.relation}, ${f.object})`);
      }
    }
    walk(fact);
    return steps;
  }

  // ---------------- Graph Search (BFS / DFS) ----------------
  function neighbors(kb, node, allowedRelations, undirected) {
    const edges = [];
    for (const t of kb.outgoing.get(node) || []) {
      if (!allowedRelations || allowedRelations.has(t.relation)) {
        edges.push({
          from_node: t.subject,
          relation: t.relation,
          to_node: t.object,
          direction: "forward",
          source_statement: t.source_statement,
          statement_number: t.statement_number,
        });
      }
    }
    if (undirected) {
      for (const t of kb.incoming.get(node) || []) {
        if (!allowedRelations || allowedRelations.has(t.relation)) {
          edges.push({
            from_node: t.object,
            relation: t.relation,
            to_node: t.subject,
            direction: "reverse",
            source_statement: t.source_statement,
            statement_number: t.statement_number,
          });
        }
      }
    }
    return edges;
  }

  function bfsSearch(kb, start, target, allowedRelations = null, undirected = false) {
    const s = normalizeEntity(start);
    const t = normalizeEntity(target);
    if (!kb.entities.has(s) || !kb.entities.has(t)) return { algorithm: "BFS", found: false, path: [], nodes_explored: 0, visited_order: [] };
    if (s === t) return { algorithm: "BFS", found: true, path: [], nodes_explored: 1, visited_order: [s] };

    const queue = [[s, []]];
    const visited = new Set([s]);
    const visitedOrder = [];
    while (queue.length) {
      const [curr, path] = queue.shift();
      visitedOrder.push(curr);
      for (const edge of neighbors(kb, curr, allowedRelations, undirected)) {
        if (visited.has(edge.to_node)) continue;
        const nextPath = [...path, edge];
        if (edge.to_node === t) {
          visitedOrder.push(edge.to_node);
          return { algorithm: "BFS", found: true, path: nextPath, nodes_explored: visitedOrder.length, visited_order: visitedOrder };
        }
        visited.add(edge.to_node);
        queue.push([edge.to_node, nextPath]);
      }
    }
    return { algorithm: "BFS", found: false, path: [], nodes_explored: visitedOrder.length, visited_order: visitedOrder };
  }

  function dfsSearch(kb, start, target, allowedRelations = null, undirected = false) {
    const s = normalizeEntity(start);
    const t = normalizeEntity(target);
    if (!kb.entities.has(s) || !kb.entities.has(t)) return { algorithm: "DFS", found: false, path: [], nodes_explored: 0, visited_order: [] };
    if (s === t) return { algorithm: "DFS", found: true, path: [], nodes_explored: 1, visited_order: [s] };

    const stack = [[s, []]];
    const visited = new Set();
    const visitedOrder = [];
    while (stack.length) {
      const [curr, path] = stack.pop();
      if (visited.has(curr)) continue;
      visited.add(curr);
      visitedOrder.push(curr);
      if (curr === t) return { algorithm: "DFS", found: true, path, nodes_explored: visitedOrder.length, visited_order: visitedOrder };
      const nbrs = neighbors(kb, curr, allowedRelations, undirected);
      for (let i = nbrs.length - 1; i >= 0; i--) {
        if (!visited.has(nbrs[i].to_node)) stack.push([nbrs[i].to_node, [...path, nbrs[i]]]);
      }
    }
    return { algorithm: "DFS", found: false, path: [], nodes_explored: visitedOrder.length, visited_order: visitedOrder };
  }

  function bfsReachable(kb, start, relation) {
    const s = normalizeEntity(start);
    if (!kb.entities.has(s)) return { results: [], bfsOrder: [], dfsOrder: [] };
    const allowed = new Set([relation]);
    const queue = [[s, []]];
    const visitedBfs = new Set([s]);
    const bfsOrder = [];
    const results = [];
    while (queue.length) {
      const [curr, path] = queue.shift();
      bfsOrder.push(curr);
      for (const edge of neighbors(kb, curr, allowed, false)) {
        if (visitedBfs.has(edge.to_node)) continue;
        visitedBfs.add(edge.to_node);
        const nextPath = [...path, edge];
        results.push([edge.to_node, nextPath]);
        queue.push([edge.to_node, nextPath]);
      }
    }
    const stack = [s];
    const visitedDfs = new Set();
    const dfsOrder = [];
    while (stack.length) {
      const curr = stack.pop();
      if (visitedDfs.has(curr)) continue;
      visitedDfs.add(curr);
      dfsOrder.push(curr);
      const nbrs = neighbors(kb, curr, allowed, false);
      for (let i = nbrs.length - 1; i >= 0; i--) {
        if (!visitedDfs.has(nbrs[i].to_node)) stack.push(nbrs[i].to_node);
      }
    }
    return { results, bfsOrder, dfsOrder };
  }

  // ---------------- Query Engine ----------------
  function edgeToDict(kb, e) {
    return {
      from: kb.display(e.from_node),
      from_norm: e.from_node,
      relation: e.relation,
      to: kb.display(e.to_node),
      to_norm: e.to_node,
      direction: e.direction,
      source_statement: e.source_statement,
      statement_number: e.statement_number,
    };
  }

  function createEngine(kb) {
    const store = forwardChain(kb);

    function evFromFacts(facts) {
      const seen = new Set();
      const out = [];
      for (const fact of facts) {
        for (const b of flattenBaseEvidence(fact)) {
          if (seen.has(b.key)) continue;
          seen.add(b.key);
          out.push({
            subject: kb.display(b.subject),
            relation: b.relation,
            object: kb.display(b.object),
            source_statement: b.source_statement,
            statement_number: b.statement_number,
            inferred: false,
          });
        }
      }
      return out;
    }

    function evFromEdges(edges) {
      const seen = new Set();
      const out = [];
      for (const e of edges) {
        const k = `${e.from_node}|${e.relation}|${e.to_node}|${e.statement_number}`;
        if (seen.has(k)) continue;
        seen.add(k);
        const [subj, obj] = e.direction === "forward" ? [e.from_node, e.to_node] : [e.to_node, e.from_node];
        out.push({
          subject: kb.display(subj),
          relation: e.relation,
          object: kb.display(obj),
          source_statement: e.source_statement,
          statement_number: e.statement_number,
          inferred: false,
        });
      }
      return out;
    }

    function buildRes(q, ans, type, method, tmpl, evidence, path, trace, t0, cmp = null) {
      return {
        question: q,
        answer: ans,
        type,
        method,
        template_matched: tmpl,
        evidence,
        path,
        bfs_dfs_comparison: cmp,
        reasoning_trace: trace,
        response_time_ms: Number((performance.now() - t0).toFixed(3)),
      };
    }

    function notFound(q, tmpl, trace, t0) {
      trace.push("Result: No matching fact, inference rule, or graph path found in KB.");
      return buildRes(q, NOT_FOUND_ANSWER, "Not found", "No matching KB fact or rule", tmpl, [], [], trace, t0, null);
    }

    const templates = [
      ["ALL_PREREQUISITES", /^what\s+are\s+all\s+(?:the\s+)?prerequisites\s+(?:of|for)\s+(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (X = '${x}')`];
        const { results, bfsOrder, dfsOrder } = bfsReachable(kb, x, "requires");
        if (!results.length) return notFound(q, tmpl, trace, t0);
        const names = results.map(([n]) => kb.display(n));
        const allEdges = [];
        let longestPath = [];
        for (const [, p] of results) {
          if (p.length >= longestPath.length) longestPath = p;
          allEdges.push(...p);
        }
        const deepest = longestPath.length ? longestPath[longestPath.length - 1].to_node : x;
        const dfsDeep = dfsSearch(kb, x, deepest, new Set(["requires"]));
        const cmp = {
          bfs_path: longestPath.map((e) => edgeToDict(kb, e)),
          bfs_nodes_explored: bfsOrder.length,
          bfs_visited: bfsOrder.map((n) => kb.display(n)),
          dfs_path: dfsDeep.path.map((e) => edgeToDict(kb, e)),
          dfs_nodes_explored: dfsOrder.length,
          dfs_visited: dfsOrder.map((n) => kb.display(n)),
        };
        const maxHops = longestPath.length;
        return buildRes(
          q,
          `All prerequisites of ${kb.display(x)} are ${names.join(", ")}.`,
          maxHops >= 2 ? "Multi-hop" : "Direct",
          maxHops >= 2 ? "BFS Graph Search (with DFS comparison)" : "Direct fact lookup (1-hop BFS)",
          tmpl,
          evFromEdges(allEdges),
          longestPath.map((e) => edgeToDict(kb, e)),
          trace,
          t0,
          cmp
        );
      }],
      ["IN_WHICH_SEMESTER", /^in\s+which\s+semester\s+is\s+(.+?)\s+offered\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (course = '${x}')`];
        const facts = store.queryOutgoing(x, "offered_in");
        if (!facts.length) return notFound(q, tmpl, trace, t0);
        const direct = facts.filter((f) => !f.inferred);
        const chosen = direct.length ? direct : facts;
        const sems = chosen.map((f) => kb.display(f.object));
        chosen.forEach((f) => trace.push(...derivationSteps(f)));
        return buildRes(
          q,
          `${kb.display(x)} is offered in ${formatList(sems)}.`,
          direct.length ? "Direct" : "Inferred",
          direct.length ? "Direct fact lookup" : `Forward-chaining: ${chosen[0].rule_name}`,
          tmpl,
          evFromFacts(chosen),
          [],
          trace,
          t0
        );
      }],
      ["WHICH_COURSES_TEACH", /^which\s+courses\s+does\s+(.+?)\s+teach\??$/i, (q, m, tmpl, t0) => {
        const t = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (teacher = '${t}')`];
        const facts = store.queryOutgoing(t, "teaches").filter((f) => !f.inferred);
        if (!facts.length) return notFound(q, tmpl, trace, t0);
        facts.forEach((f) => trace.push(...derivationSteps(f)));
        return buildRes(q, `${kb.display(t)} teaches ${formatList(facts.map((f) => kb.display(f.object)))}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts(facts), [], trace, t0);
      }],
      ["WHO_TEACHES", /^who\s+teaches\s+(?:the\s+course\s+)?(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (course = '${x}')`];
        const facts = store.queryIncoming(x, "teaches").filter((f) => !f.inferred);
        if (!facts.length) return notFound(q, tmpl, trace, t0);
        const teachers = facts.map((f) => kb.display(f.subject));
        facts.forEach((f) => trace.push(...derivationSteps(f)));
        return buildRes(q, `${formatList(teachers)} ${teachers.length === 1 ? "teaches" : "teach"} ${kb.display(x)}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts(facts), [], trace, t0);
      }],
      ["WHAT_DOES_REQUIRE", /^what\s+does\s+(.+?)\s+require\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (X = '${x}')`];
        const direct = store.queryOutgoing(x, "requires").filter((f) => !f.inferred);
        if (direct.length) {
          direct.forEach((f) => trace.push(...derivationSteps(f)));
          return buildRes(q, `${kb.display(x)} requires ${formatList(direct.map((f) => kb.display(f.object)))}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts(direct), [], trace, t0);
        }
        const inf = store.queryOutgoing(x, "requires").filter((f) => f.inferred);
        if (inf.length) {
          inf.forEach((f) => trace.push(...derivationSteps(f)));
          return buildRes(q, `${kb.display(x)} requires ${formatList(inf.map((f) => kb.display(f.object)))}.`, "Inferred", `Forward-chaining: ${inf[0].rule_name}`, tmpl, evFromFacts(inf), [], trace, t0);
        }
        return notFound(q, tmpl, trace, t0);
      }],
      ["WHAT_DOES_HAVE", /^what\s+does\s+(.+?)\s+have\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (X = '${x}')`];
        const facts = store.queryOutgoing(x, "has");
        if (!facts.length) return notFound(q, tmpl, trace, t0);
        const direct = facts.filter((f) => !f.inferred);
        const inf = facts.filter((f) => f.inferred);
        facts.forEach((f) => trace.push(...derivationSteps(f)));
        const ans = `${kb.display(x)} has ${formatList(facts.map((f) => kb.display(f.object)))}.`;
        const qtype = inf.length ? "Inferred" : "Direct";
        const method = inf.length ? (direct.length ? `Direct fact lookup + Forward-chaining: ${inf[0].rule_name}` : `Forward-chaining: ${inf[0].rule_name}`) : "Direct fact lookup";
        return buildRes(q, ans, qtype, method, tmpl, evFromFacts(facts), [], trace, t0);
      }],
      ["LIST_ALL_Y", /^list\s+all\s+(.+?)\??$/i, (q, m, tmpl, t0) => {
        const y = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (category = '${y}')`];
        const facts = store.queryIncoming(y, "is_a");
        if (!facts.length) return notFound(q, tmpl, trace, t0);
        const inf = facts.filter((f) => f.inferred);
        facts.forEach((f) => trace.push(...derivationSteps(f)));
        return buildRes(
          q,
          `All ${kb.display(y)}: ${facts.map((f) => kb.display(f.subject)).join(", ")}.`,
          inf.length ? "Inferred" : "Direct",
          inf.length ? `Forward-chaining: ${inf[0].rule_name}` : "Direct fact lookup",
          tmpl,
          evFromFacts(facts),
          [],
          trace,
          t0
        );
      }],
      ["WHERE_LOCATED", /^where\s+is\s+(?:the\s+)?(.+?)\s+located\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (X = '${x}')`];
        const direct = store.queryOutgoing(x, "located_in").filter((f) => !f.inferred);
        if (direct.length) {
          direct.forEach((f) => trace.push(...derivationSteps(f)));
          return buildRes(q, `${kb.display(x)} is located in ${formatList(direct.map((f) => kb.display(f.object)))}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts(direct), [], trace, t0);
        }
        let bestBfs = null;
        let bestDfs = null;
        const allowed = new Set(["part_of", "located_in"]);
        for (const ent of Array.from(kb.entities).sort()) {
          if ((kb.incoming.get(ent) || []).some((t) => t.relation === "located_in")) {
            const b = bfsSearch(kb, x, ent, allowed);
            if (b.found && (!bestBfs || b.path.length < bestBfs.path.length)) {
              bestBfs = b;
              bestDfs = dfsSearch(kb, x, ent, allowed);
            }
          }
        }
        if (bestBfs && bestBfs.found) {
          const target = bestBfs.path[bestBfs.path.length - 1].to_node;
          const cmp = {
            bfs_path: bestBfs.path.map((e) => edgeToDict(kb, e)),
            bfs_nodes_explored: bestBfs.nodes_explored,
            bfs_visited: bestBfs.visited_order.map((n) => kb.display(n)),
            dfs_path: bestDfs.path.map((e) => edgeToDict(kb, e)),
            dfs_nodes_explored: bestDfs.nodes_explored,
            dfs_visited: bestDfs.visited_order.map((n) => kb.display(n)),
          };
          return buildRes(
            q,
            `${kb.display(x)} is located in ${kb.display(target)}.`,
            bestBfs.path.length >= 2 ? "Multi-hop" : "Direct",
            "BFS Graph Search (with DFS comparison)",
            tmpl,
            evFromEdges(bestBfs.path),
            bestBfs.path.map((e) => edgeToDict(kb, e)),
            trace,
            t0,
            cmp
          );
        }
        return notFound(q, tmpl, trace, t0);
      }],
      ["HOW_CONNECTED", /^(?:how\s+is\s+(.+?)\s+(?:connected|related)\s+to\s+(.+?)|(?:find|trace|what\s+is)\s+(?:the\s+)?path\s+(?:from|between)\s+(.+?)\s+(?:to|and)\s+(.+?))\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1] || m[3]);
        const y = normalizeEntity(m[2] || m[4]);
        const trace = [`Matched template: ${tmpl} (start = '${x}', target = '${y}')`];
        let bfsRes = bfsSearch(kb, x, y, null, false);
        let dfsRes = dfsSearch(kb, x, y, null, false);
        if (!bfsRes.found) {
          bfsRes = bfsSearch(kb, x, y, null, true);
          dfsRes = dfsSearch(kb, x, y, null, true);
        }
        if (!bfsRes.found) return notFound(q, tmpl, trace, t0);
        const chain = [kb.display(bfsRes.path[0].from_node), ...bfsRes.path.map((e) => `--(${e.relation})--> ${kb.display(e.to_node)}`)].join(" -> ");
        const cmp = {
          bfs_path: bfsRes.path.map((e) => edgeToDict(kb, e)),
          bfs_nodes_explored: bfsRes.nodes_explored,
          bfs_visited: bfsRes.visited_order.map((n) => kb.display(n)),
          dfs_path: dfsRes.path.map((e) => edgeToDict(kb, e)),
          dfs_nodes_explored: dfsRes.nodes_explored,
          dfs_visited: dfsRes.visited_order.map((n) => kb.display(n)),
        };
        return buildRes(
          q,
          `${kb.display(x)} connects to ${kb.display(y)} via: ${chain}.`,
          bfsRes.path.length >= 2 ? "Multi-hop" : "Direct",
          "BFS Graph Search (with DFS comparison)",
          tmpl,
          evFromEdges(bfsRes.path),
          bfsRes.path.map((e) => edgeToDict(kb, e)),
          trace,
          t0,
          cmp
        );
      }],
      ["DOES_X_REQUIRE_Y", /^does\s+(.+?)\s+require\s+(?:(?:a|an|the)\s+)?(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const y = normalizeEntity(m[2]);
        const trace = [`Matched template: ${tmpl} (X = '${x}', Y = '${y}')`];
        const fact = store.get(x, "requires", y);
        if (!fact) return notFound(q, tmpl, trace, t0);
        trace.push(...derivationSteps(fact));
        return buildRes(q, `Yes, ${kb.display(x)} requires ${kb.display(y)}.`, fact.inferred ? "Inferred" : "Direct", fact.inferred ? `Forward-chaining: ${fact.rule_name}` : "Direct fact lookup", tmpl, evFromFacts([fact]), [], trace, t0);
      }],
      ["DOES_X_HAVE_Y", /^does\s+(.+?)\s+have\s+(?:(?:a|an|the)\s+)?(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const y = normalizeEntity(m[2]);
        const trace = [`Matched template: ${tmpl} (X = '${x}', Y = '${y}')`];
        const fact = store.get(x, "has", y);
        if (!fact) return notFound(q, tmpl, trace, t0);
        trace.push(...derivationSteps(fact));
        return buildRes(q, `Yes, ${kb.display(x)} has ${kb.display(y)}.`, fact.inferred ? "Inferred" : "Direct", fact.inferred ? `Forward-chaining: ${fact.rule_name}` : "Direct fact lookup", tmpl, evFromFacts([fact]), [], trace, t0);
      }],
      ["IS_X_PART_OF_Y", /^is\s+(.+?)\s+(?:a\s+)?part\s+of\s+(?:the\s+)?(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const y = normalizeEntity(m[2]);
        const trace = [`Matched template: ${tmpl} (X = '${x}', Y = '${y}')`];
        const fact = store.get(x, "part_of", y);
        if (fact && !fact.inferred) {
          trace.push(...derivationSteps(fact));
          return buildRes(q, `Yes, ${kb.display(x)} is part of ${kb.display(y)}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts([fact]), [], trace, t0);
        }
        const bfsRes = bfsSearch(kb, x, y, new Set(["part_of"]));
        const dfsRes = dfsSearch(kb, x, y, new Set(["part_of"]));
        if (bfsRes.found) {
          const cmp = {
            bfs_path: bfsRes.path.map((e) => edgeToDict(kb, e)),
            bfs_nodes_explored: bfsRes.nodes_explored,
            bfs_visited: bfsRes.visited_order.map((n) => kb.display(n)),
            dfs_path: dfsRes.path.map((e) => edgeToDict(kb, e)),
            dfs_nodes_explored: dfsRes.nodes_explored,
            dfs_visited: dfsRes.visited_order.map((n) => kb.display(n)),
          };
          return buildRes(q, `Yes, ${kb.display(x)} is part of ${kb.display(y)}.`, bfsRes.path.length > 1 ? "Multi-hop" : "Direct", "BFS Graph Search (with DFS comparison)", tmpl, evFromEdges(bfsRes.path), bfsRes.path.map((e) => edgeToDict(kb, e)), trace, t0, cmp);
        }
        return notFound(q, tmpl, trace, t0);
      }],
      ["IS_X_A_Y", /^is\s+(?:(?:a|an|the)\s+)?(.+?)\s+(?:a|an)\s+(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const y = normalizeEntity(m[2]);
        const trace = [`Matched template: ${tmpl} (X = '${x}', Y = '${y}')`];
        const fact = store.get(x, "is_a", y);
        if (!fact) return notFound(q, tmpl, trace, t0);
        trace.push(...derivationSteps(fact));
        const yDisp = kb.display(y);
        return buildRes(q, `Yes, ${kb.display(x)} is ${article(yDisp)} ${yDisp}.`, fact.inferred ? "Inferred" : "Direct", fact.inferred ? `Forward-chaining: ${fact.rule_name}` : "Direct fact lookup", tmpl, evFromFacts([fact]), [], trace, t0);
      }],
      ["WHAT_IS_X", /^what\s+is\s+(?:(?:a|an|the)\s+)?(.+?)\??$/i, (q, m, tmpl, t0) => {
        const x = normalizeEntity(m[1]);
        const trace = [`Matched template: ${tmpl} (X = '${x}')`];
        const facts = store.queryOutgoing(x, "is_a");
        const direct = facts.filter((f) => !f.inferred);
        const inf = facts.filter((f) => f.inferred);
        if (direct.length) {
          direct.forEach((f) => trace.push(...derivationSteps(f)));
          const objs = direct.map((f) => kb.display(f.object));
          return buildRes(q, `${kb.display(x)} is ${article(objs[0])} ${formatList(objs)}.`, "Direct", "Direct fact lookup", tmpl, evFromFacts(direct), [], trace, t0);
        }
        if (inf.length) {
          inf.forEach((f) => trace.push(...derivationSteps(f)));
          const objs = inf.map((f) => kb.display(f.object));
          return buildRes(q, `${kb.display(x)} is ${article(objs[0])} ${formatList(objs)}.`, "Inferred", `Forward-chaining: ${inf[0].rule_name}`, tmpl, evFromFacts(inf), [], trace, t0);
        }
        return notFound(q, tmpl, trace, t0);
      }],
    ];

    return {
      store,
      answer(question) {
        const t0 = performance.now();
        const cleaned = String(question || "").trim().replace(/\s+/g, " ");
        if (!cleaned) return notFound(question, "NONE", ["Empty question received."], t0);
        for (const [name, re, fn] of templates) {
          const m = cleaned.match(re);
          if (m) return fn(cleaned, m, name, t0);
        }
        return notFound(cleaned, "UNMATCHED_TEMPLATE", [`Question "${cleaned}" did not match any supported deterministic question template.`], t0);
      },
    };
  }

  function buildPayload(kb) {
    const engine = createEngine(kb);
    const total = kb.statements.length;
    const unp = kb.unparsed.length;
    const parsed = total - unp;
    const coverage = total > 0 ? Number(((parsed / total) * 100).toFixed(2)) : 0;

    const nodes = Array.from(kb.entities).sort().map((ent) => {
      const out = kb.outgoing.get(ent) || [];
      const inc = kb.incoming.get(ent) || [];
      const cats = out.filter((t) => t.relation === "is_a").map((t) => t.object);
      const nt = classifyEntity(kb, ent);
      return { id: ent, label: kb.display(ent), node_type: nt, category: cats[0] || nt, in_degree: inc.length, out_degree: out.length };
    });

    const edges = kb.triples.map((t, idx) => ({
      id: `e${idx + 1}`,
      from: t.subject,
      to: t.object,
      label: t.relation,
      inferred: false,
      rule_name: "",
      source_statement: t.source_statement,
      statement_number: t.statement_number,
    }));

    const infFacts = engine.store.inferredFacts();
    const inferredTriples = infFacts.map((f) => ({
      subject: kb.display(f.subject),
      subject_id: f.subject,
      relation: f.relation,
      object: kb.display(f.object),
      object_id: f.object,
      rule_id: f.rule_id,
      rule_name: f.rule_name,
      derivation: derivationSteps(f),
    }));
    const inferredEdges = infFacts.map((f, idx) => ({
      id: `inf${idx + 1}`,
      from: f.subject,
      to: f.object,
      label: f.relation,
      inferred: true,
      rule_name: f.rule_name,
      source_statement: `Inferred via ${f.rule_name}`,
      statement_number: 0,
    }));

    return {
      stats: {
        source_name: kb.source_name,
        statements: total,
        parsed_statements: parsed,
        triples: kb.triples.length,
        entities: kb.entities.size,
        relations: kb.relations.size,
        unparsed: unp,
        coverage_percent: coverage,
      },
      triples: kb.triples.map((t, idx) => ({
        index: idx + 1,
        subject: t.subject,
        subject_display: kb.display(t.subject),
        relation: t.relation,
        object: t.object,
        object_display: kb.display(t.object),
        source_statement: t.source_statement,
        statement_number: t.statement_number,
        rule_id: t.rule_id,
      })),
      inferred_triples: inferredTriples,
      unparsed: kb.unparsed,
      graph: { nodes, edges, inferred_edges: inferredEdges, relations: Array.from(kb.relations).sort() },
      rules: Object.values(RULES),
    };
  }

  // ---------------- Active Static State & Fetch Intercept ----------------
  const initialDataEl = document.getElementById("initial-kb-data");
  let samplesCache = null;
  let lastEvalReport = null;
  let activeKB = null;
  let activeEngine = null;

  if (initialDataEl) {
    const init = JSON.parse(initialDataEl.textContent);
    const reconstructedText = init.triples.map((t) => t.source_statement).join("\n");
    activeKB = createKB(reconstructedText, init.stats.source_name);
    activeEngine = createEngine(activeKB);
  }

  const origFetch = window.fetch.bind(window);
  function jsonResp(obj, status = 200) {
    return new Response(JSON.stringify(obj), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }

  window.fetch = async function (url, opts = {}) {
    const path = typeof url === "string" ? url : url.url;

    if (path === "/api/upload") {
      let text = "";
      let sourceName = "Pasted Text";
      if (opts.body instanceof FormData) {
        const file = opts.body.get("file");
        if (!file || !file.name.toLowerCase().endsWith(".txt")) {
          return jsonResp({ error: "Only .txt files are supported." }, 400);
        }
        text = await file.text();
        sourceName = file.name;
      } else {
        const body = JSON.parse(opts.body || "{}");
        text = body.text || "";
        sourceName = body.source_name || "Pasted Text";
      }
      if (!text.trim()) {
        return jsonResp({ error: "Document text is empty. Paste statements or upload a .txt file." }, 400);
      }
      activeKB = createKB(text, sourceName);
      activeEngine = createEngine(activeKB);
      return jsonResp(buildPayload(activeKB));
    }

    if (path === "/api/load-sample") {
      if (!samplesCache) {
        samplesCache = await origFetch("/data/samples.json").then((r) => r.json());
      }
      const body = JSON.parse(opts.body || "{}");
      const sampleName = body.sample === "messy_notes.txt" ? "messy_notes.txt" : "university_handbook.txt";
      const text = samplesCache[sampleName] || "";
      activeKB = createKB(text, sampleName);
      activeEngine = createEngine(activeKB);
      const payload = buildPayload(activeKB);
      payload.raw_text = text;
      return jsonResp(payload);
    }

    if (path === "/api/ask") {
      const body = JSON.parse(opts.body || "{}");
      return jsonResp(activeEngine.answer(body.question || ""));
    }

    if (path === "/api/evaluate") {
      lastEvalReport = await origFetch("/data/default_eval.json").then((r) => r.json());
      return jsonResp(lastEvalReport);
    }

    if (path === "/api/documents") {
      return jsonResp({ documents: [], index_stats: { documents: 1, verified_facts: activeKB.triples.length, placeholder_facts: 0, keywords: activeKB.entities.length, inverted_index_entries: activeKB.triples.length } });
    }

    if (path === "/api/categories") {
      return jsonResp({ categories: [] });
    }

    if (path === "/api/history") {
      return jsonResp({ history: [] });
    }

    return origFetch(url, opts);
  };

  // Client-side CSV export on Netlify
  document.addEventListener("DOMContentLoaded", () => {
    const csvLink = document.getElementById("btn-download-csv");
    if (csvLink) {
      csvLink.addEventListener("click", async (e) => {
        e.preventDefault();
        const report = lastEvalReport || (await origFetch("/data/default_eval.json").then((r) => r.json()));
        const rows = [
          ["ID", "Group", "Question", "Expected Type", "Predicted Type", "Expected Answer", "Predicted Answer", "Method / Rule", "Response Time (ms)", "Status"],
          ...report.results.map((r) => [
            r.id,
            r.known_limitation ? "known_limitation" : "core",
            r.question,
            r.expected_type,
            r.predicted_type,
            r.expected_answer,
            r.predicted_answer,
            r.method,
            r.response_time_ms,
            r.known_limitation && !r.passed ? "KNOWN_LIMITATION_FAIL" : r.passed ? "PASS" : "FAIL",
          ]),
        ];
        const csv = rows.map((row) => row.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
        const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "knowq_evaluation_report.csv";
        a.click();
        URL.revokeObjectURL(a.href);
      });
    }
  });
})();
