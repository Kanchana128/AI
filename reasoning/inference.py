"""Forward-chaining rule inference and BFS/DFS graph search for KnowQ."""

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
    premises: Tuple["FactRecord", ...] = ()

    @property
    def key(self) -> Tuple[str, str, str]:
        return (self.subject, self.relation, self.object)

    def flatten_base_evidence(self) -> List["FactRecord"]:
        """Recursively collect unique base KB facts supporting this fact."""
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
        """Return human-readable derivation steps from base facts up to this fact."""
        steps: List[str] = []
        visited: Set[Tuple[str, str, str]] = set()

        def _walk(fact: FactRecord) -> None:
            if fact.key in visited:
                return
            visited.add(fact.key)
            if not fact.inferred:
                steps.append(
                    f"[Base #{fact.statement_number}] ({fact.subject}, {fact.relation}, {fact.object}) "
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
                premises=(),
            )
        )

    r1 = RULES["R1_TRANSITIVE_IS_A"]
    r2 = RULES["R2_PROPERTY_INHERITANCE"]
    r3 = RULES["R3_TRANSITIVE_REQUIRES"]

    for iteration in range(1, max_iterations + 1):
        new_facts: List[FactRecord] = []
        snapshot = list(store.all_facts)

        # Index snapshot for deterministic rule matching
        is_a_facts = [f for f in snapshot if f.relation == "is_a"]
        requires_facts = [f for f in snapshot if f.relation == "requires"]
        by_subj: Dict[str, List[FactRecord]] = defaultdict(list)
        for f in snapshot:
            by_subj[f.subject].append(f)

        # R1: IF (X, is_a, Y) AND (Y, is_a, Z) THEN (X, is_a, Z)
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

        # R2: IF (X, is_a, Y) AND (Y, R, Z) THEN (X, R, Z)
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

        # R3: IF (X, requires, Y) AND (Y, requires, Z) THEN (X, requires, Z)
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
class SearchEdge:
    from_node: str
    relation: str
    to_node: str
    direction: str  # "forward" or "reverse"
    source_statement: str
    statement_number: int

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
    """Breadth-First Search returning the shortest path and exploration metrics."""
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
    """Depth-First Search for comparison against BFS."""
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
        # Reverse so first neighbor in KB order is popped first
        for edge in reversed(neighbors):
            if edge.to_node not in visited:
                stack.append((edge.to_node, path + [edge]))

    return SearchResult("DFS", False, [], len(visited_order), visited_order)


def bfs_reachable(
    kb: KnowledgeBase, start: str, relation: str
) -> Tuple[List[Tuple[str, List[SearchEdge]]], List[str], List[str]]:
    """Find all reachable targets from start along a single relation via BFS and compare with DFS."""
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

    # DFS traversal for comparison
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
