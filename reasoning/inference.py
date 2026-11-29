"""Forward-chaining, backward-chaining, and BFS/DFS graph search for RUAS Knowledge Hub."""

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from kb.extractor import normalize_entity
from kb.knowledge_base import KnowledgeBase
from reasoning.rules import INHERITABLE_RELATIONS, RULES


@dataclass(frozen=True)
class FactRecord:
    subject: str
    relation: str
    object: str
    inferred: bool
    rule_id: str
    rule_name: str
    rule_formula: str
    source_statement: str = ""
    statement_number: int = 0
    source_document: str = ""
    page_number: int = 1
    category: str = "Academic Regulations"
    premises: Tuple["FactRecord", ...] = ()

    @property
    def key(self) -> Tuple[str, str, str]:
        return (self.subject, self.relation, self.object)

    def flatten_base_evidence(self) -> List["FactRecord"]:
        seen: Set[Tuple[str, str, str]] = set()
        ordered: List[FactRecord] = []

        def _walk(fact: FactRecord) -> None:
            if not fact.inferred:
                if fact.key not in seen:
                    seen.add(fact.key)
                    ordered.append(fact)
            else:
                for p in fact.premises:
                    _walk(p)

        _walk(self)
        return ordered

    def derivation_steps(self) -> List[str]:
        steps: List[str] = []
        visited: Set[Tuple[str, str, str]] = set()

        def _walk(fact: FactRecord) -> None:
            if fact.key in visited:
                return
            visited.add(fact.key)
            if not fact.inferred:
                doc_tag = f"{fact.source_document} p.{fact.page_number} " if fact.source_document else ""
                steps.append(
                    f"[Base {doc_tag}#{fact.statement_number}] ({fact.subject}, {fact.relation}, {fact.object}) "
                    f'<- "{fact.source_statement}"'
                )
            else:
                for p in fact.premises:
                    _walk(p)
                premise_txt = " AND ".join(
                    f"({p.subject}, {p.relation}, {p.object})" for p in fact.premises
                )
                steps.append(
                    f"[{fact.rule_name}] {premise_txt} => ({fact.subject}, {fact.relation}, {fact.object})"
                )

        _walk(self)
        return steps


class InferenceStore:
    """Holds all base + forward-chained inferred facts and provenance."""

    def __init__(self, kb: KnowledgeBase) -> None:
        self.kb = kb
        self.facts_by_key: Dict[Tuple[str, str, str], FactRecord] = {}
        self.all_facts: List[FactRecord] = []
        self.by_subj_rel: Dict[Tuple[str, str], List[FactRecord]] = defaultdict(list)
        self.by_rel_obj: Dict[Tuple[str, str], List[FactRecord]] = defaultdict(list)
        self.iterations: int = 0

    def add_fact(self, fact: FactRecord) -> bool:
        if fact.key in self.facts_by_key:
            return False
        self.facts_by_key[fact.key] = fact
        self.all_facts.append(fact)
        self.by_subj_rel[(fact.subject, fact.relation)].append(fact)
        self.by_rel_obj[(fact.relation, fact.object)].append(fact)
        return True

    def get(self, subject: str, relation: str, obj: str) -> Optional[FactRecord]:
        return self.facts_by_key.get(
            (normalize_entity(subject), relation, normalize_entity(obj))
        )

    def query_outgoing(self, subject: str, relation: str) -> List[FactRecord]:
        return list(self.by_subj_rel.get((normalize_entity(subject), relation), []))

    def query_incoming(self, obj: str, relation: str) -> List[FactRecord]:
        return list(self.by_rel_obj.get((relation, normalize_entity(obj)), []))

    def inferred_facts(self) -> List[FactRecord]:
        return [f for f in self.all_facts if f.inferred]


def forward_chain(kb: KnowledgeBase, max_iterations: int = 20) -> InferenceStore:
    """Execute deterministic forward-chaining over the KB to a fixed point."""
    store = InferenceStore(kb)
    for t in kb.triples:
        store.add_fact(
            FactRecord(
                subject=t.subject,
                relation=t.relation,
                object=t.object,
                inferred=False,
                rule_id="BASE",
                rule_name="Direct fact lookup",
                rule_formula="Direct KB assertion",
                source_statement=t.source_statement,
                statement_number=t.statement_number,
                source_document=t.source_document,
                page_number=t.page_number,
                category=t.category,
                premises=(),
            )
        )

    r1 = RULES["R1_TRANSITIVE_IS_A"]
    r2 = RULES["R2_PROPERTY_INHERITANCE"]
    r3 = RULES["R3_TRANSITIVE_REQUIRES"]

    for iteration in range(1, max_iterations + 1):
        new_facts: List[FactRecord] = []
        snapshot = list(store.all_facts)
        is_a_facts = [f for f in snapshot if f.relation == "is_a"]
        requires_facts = [f for f in snapshot if f.relation == "requires"]
        by_subj: Dict[str, List[FactRecord]] = defaultdict(list)
        for f in snapshot:
            by_subj[f.subject].append(f)

        for f1 in is_a_facts:
            for f2 in by_subj.get(f1.object, []):
                if f2.relation == "is_a" and f1.subject != f2.object:
                    new_facts.append(
                        FactRecord(
                            subject=f1.subject,
                            relation="is_a",
                            object=f2.object,
                            inferred=True,
                            rule_id=r1.rule_id,
                            rule_name=r1.name,
                            rule_formula=r1.formula,
                            premises=(f1, f2),
                        )
                    )

        for f1 in is_a_facts:
            for f2 in by_subj.get(f1.object, []):
                if f2.relation in INHERITABLE_RELATIONS and f1.subject != f2.object:
                    new_facts.append(
                        FactRecord(
                            subject=f1.subject,
                            relation=f2.relation,
                            object=f2.object,
                            inferred=True,
                            rule_id=r2.rule_id,
                            rule_name=r2.name,
                            rule_formula=r2.formula,
                            premises=(f1, f2),
                        )
                    )

        for f1 in requires_facts:
            for f2 in by_subj.get(f1.object, []):
                if f2.relation == "requires" and f1.subject != f2.object:
                    new_facts.append(
                        FactRecord(
                            subject=f1.subject,
                            relation="requires",
                            object=f2.object,
                            inferred=True,
                            rule_id=r3.rule_id,
                            rule_name=r3.name,
                            rule_formula=r3.formula,
                            premises=(f1, f2),
                        )
                    )

        added_any = False
        for nf in new_facts:
            if store.add_fact(nf):
                added_any = True

        store.iterations = iteration
        if not added_any:
            break

    return store


@dataclass(frozen=True)
class BackwardProof:
    proved: bool
    is_direct: bool
    evidence: List[FactRecord]
    trace: List[str]
    rule_name: str


def backward_chain(kb: KnowledgeBase, subject: str, relation: str, goal_obj: str) -> BackwardProof:
    """Goal-driven backward chaining from goal (X, R, Z) back to base KB triples."""
    s = normalize_entity(subject)
    g = normalize_entity(goal_obj)
    visited: Set[Tuple[str, str, str]] = set()
    trace: List[str] = [f"Backward-chaining goal: PROVE ({s}, {relation}, {g})"]

    def _to_record(t) -> FactRecord:
        return FactRecord(
            subject=t.subject,
            relation=t.relation,
            object=t.object,
            inferred=False,
            rule_id="BASE",
            rule_name="Direct fact lookup",
            rule_formula="Direct KB assertion",
            source_statement=t.source_statement,
            statement_number=t.statement_number,
            source_document=t.source_document,
            page_number=t.page_number,
            category=t.category,
        )

    def _prove(curr: str, rel: str, target: str, depth: int) -> Optional[Tuple[List[FactRecord], str]]:
        state = (curr, rel, target)
        if state in visited or depth > 10:
            return None
        visited.add(state)

        direct = kb.find_triple(curr, rel, target)
        if direct:
            trace.append(
                f"  Subgoal ({curr}, {rel}, {target}) matched Base Fact #{direct.statement_number} ({direct.source_document} p.{direct.page_number})."
            )
            return [_to_record(direct)], "Direct fact lookup"

        # Transitive rule over same relation (is_a or requires)
        if rel in ("is_a", "requires"):
            for edge in kb.get_outgoing(curr, rel):
                trace.append(f"  Trying subgoal: ({edge.object}, {rel}, {target}) via ({curr}, {rel}, {edge.object})")
                sub = _prove(edge.object, rel, target, depth + 1)
                if sub:
                    ev, _ = sub
                    rule_lbl = "Transitive is_a" if rel == "is_a" else "Transitive requires"
                    return [_to_record(edge)] + ev, rule_lbl

        # Property inheritance via is_a
        if rel in INHERITABLE_RELATIONS:
            for cls_edge in kb.get_outgoing(curr, "is_a"):
                trace.append(
                    f"  Trying inherited subgoal: ({cls_edge.object}, {rel}, {target}) via ({curr}, is_a, {cls_edge.object})"
                )
                sub = _prove(cls_edge.object, rel, target, depth + 1)
                if sub:
                    ev, _ = sub
                    return [_to_record(cls_edge)] + ev, "Property inheritance via is_a"

        return None

    direct_only = kb.find_triple(s, relation, g)
    if direct_only:
        trace.append(f"Goal directly satisfied by Base Fact #{direct_only.statement_number}.")
        return BackwardProof(True, True, [_to_record(direct_only)], trace, "Direct fact lookup")

    res = _prove(s, relation, g, 0)
    if res:
        ev, rule_lbl = res
        trace.append(f"Goal PROVED via backward chaining ({rule_lbl}).")
        return BackwardProof(True, False, ev, trace, rule_lbl)

    trace.append(f"Goal ({s}, {relation}, {g}) could not be proved from KB facts.")
    return BackwardProof(False, False, [], trace, "Unproved")


@dataclass(frozen=True)
class SearchEdge:
    from_node: str
    relation: str
    to_node: str
    direction: str
    source_statement: str
    statement_number: int
    source_document: str = ""
    page_number: int = 1

    def to_dict(self, kb: Optional[KnowledgeBase] = None) -> dict:
        return {
            "from": kb.display(self.from_node) if kb else self.from_node,
            "from_norm": self.from_node,
            "relation": self.relation,
            "to": kb.display(self.to_node) if kb else self.to_node,
            "to_norm": self.to_node,
            "direction": self.direction,
            "source_statement": self.source_statement,
            "statement_number": self.statement_number,
            "source_document": self.source_document,
            "page_number": self.page_number,
        }


@dataclass(frozen=True)
class SearchResult:
    algorithm: str
    found: bool
    path: List[SearchEdge]
    nodes_explored: int
    visited_order: List[str]


def _neighbors(
    kb: KnowledgeBase,
    node: str,
    allowed_relations: Optional[Set[str]] = None,
    undirected: bool = False,
) -> List[SearchEdge]:
    edges: List[SearchEdge] = []
    for t in kb.outgoing.get(node, []):
        if allowed_relations is None or t.relation in allowed_relations:
            edges.append(
                SearchEdge(
                    from_node=t.subject,
                    relation=t.relation,
                    to_node=t.object,
                    direction="forward",
                    source_statement=t.source_statement,
                    statement_number=t.statement_number,
                    source_document=t.source_document,
                    page_number=t.page_number,
                )
            )
    if undirected:
        for t in kb.incoming.get(node, []):
            if allowed_relations is None or t.relation in allowed_relations:
                edges.append(
                    SearchEdge(
                        from_node=t.object,
                        relation=t.relation,
                        to_node=t.subject,
                        direction="reverse",
                        source_statement=t.source_statement,
                        statement_number=t.statement_number,
                        source_document=t.source_document,
                        page_number=t.page_number,
                    )
                )
    return edges


def bfs_search(
    kb: KnowledgeBase,
    start: str,
    target: str,
    allowed_relations: Optional[Set[str]] = None,
    undirected: bool = False,
) -> SearchResult:
    s = normalize_entity(start)
    t = normalize_entity(target)
    if s not in kb.entities or t not in kb.entities:
        return SearchResult("BFS", False, [], 0, [])
    if s == t:
        return SearchResult("BFS", True, [], 1, [s])

    queue: deque = deque([(s, [])])
    visited: Set[str] = {s}
    visited_order: List[str] = []

    while queue:
        curr, path = queue.popleft()
        visited_order.append(curr)
        for edge in _neighbors(kb, curr, allowed_relations, undirected):
            nxt = edge.to_node
            if nxt in visited:
                continue
            new_path = path + [edge]
            if nxt == t:
                visited_order.append(nxt)
                return SearchResult("BFS", True, new_path, len(visited_order), visited_order)
            visited.add(nxt)
            queue.append((nxt, new_path))

    return SearchResult("BFS", False, [], len(visited_order), visited_order)


def dfs_search(
    kb: KnowledgeBase,
    start: str,
    target: str,
    allowed_relations: Optional[Set[str]] = None,
    undirected: bool = False,
) -> SearchResult:
    s = normalize_entity(start)
    t = normalize_entity(target)
    if s not in kb.entities or t not in kb.entities:
        return SearchResult("DFS", False, [], 0, [])
    if s == t:
        return SearchResult("DFS", True, [], 1, [s])

    stack: List[Tuple[str, List[SearchEdge]]] = [(s, [])]
    visited: Set[str] = set()
    visited_order: List[str] = []

    while stack:
        curr, path = stack.pop()
        if curr in visited:
            continue
        visited.add(curr)
        visited_order.append(curr)
        if curr == t:
            return SearchResult("DFS", True, path, len(visited_order), visited_order)

        neighbors = _neighbors(kb, curr, allowed_relations, undirected)
        for edge in reversed(neighbors):
            if edge.to_node not in visited:
                stack.append((edge.to_node, path + [edge]))

    return SearchResult("DFS", False, [], len(visited_order), visited_order)


def bfs_reachable(
    kb: KnowledgeBase, start: str, relation: str
) -> Tuple[List[Tuple[str, List[SearchEdge]]], List[str], List[str]]:
    s = normalize_entity(start)
    if s not in kb.entities:
        return [], [], []

    allowed = {relation}
    queue: deque = deque([(s, [])])
    visited_bfs: Set[str] = {s}
    bfs_order: List[str] = []
    results: List[Tuple[str, List[SearchEdge]]] = []

    while queue:
        curr, path = queue.popleft()
        bfs_order.append(curr)
        for edge in _neighbors(kb, curr, allowed, undirected=False):
            nxt = edge.to_node
            if nxt in visited_bfs:
                continue
            visited_bfs.add(nxt)
            new_path = path + [edge]
            results.append((nxt, new_path))
            queue.append((nxt, new_path))

    stack: List[str] = [s]
    visited_dfs: Set[str] = set()
    dfs_order: List[str] = []
    while stack:
        curr = stack.pop()
        if curr in visited_dfs:
            continue
        visited_dfs.add(curr)
        dfs_order.append(curr)
        for edge in reversed(_neighbors(kb, curr, allowed, undirected=False)):
            if edge.to_node not in visited_dfs:
                stack.append(edge.to_node)

    return results, bfs_order, dfs_order
