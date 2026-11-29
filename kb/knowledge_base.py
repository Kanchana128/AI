"""Knowledge Base represented as a directed labelled graph, structured facts, and triple list."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Set, Tuple

from kb.extractor import ExtractionResult, UnparsedStatement, extract_triples, normalize_entity


@dataclass(frozen=True)
class Triple:
    subject: str
    relation: str
    object: str
    source_statement: str
    statement_number: int
    rule_id: str = "BASE"
    source_document: str = "Untitled Document"
    page_number: int = 1
    section_heading: str = "General"
    category: str = "Academic Regulations"
    entity: str = ""
    attribute: str = ""
    val: str = ""
    is_placeholder: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class KnowledgeBase:
    """Directed labelled graph (adjacency dictionaries) plus ordered triple store."""

    def __init__(self, source_name: str = "RUAS Knowledge Base") -> None:
        self.source_name: str = source_name
        self.triples: List[Triple] = []
        self._triple_keys: Set[Tuple[str, str, str, str, int]] = set()
        self.outgoing: Dict[str, List[Triple]] = defaultdict(list)
        self.incoming: Dict[str, List[Triple]] = defaultdict(list)
        self.adj: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
        self.entities: Set[str] = set()
        self.relations: Set[str] = set()
        self.display_names: Dict[str, str] = {}
        self.statements: List[Tuple[int, str]] = []
        self.unparsed: List[UnparsedStatement] = []

    @classmethod
    def from_text(cls, text: str, source_name: str = "Pasted Text") -> "KnowledgeBase":
        kb = cls(source_name=source_name)
        result: ExtractionResult = extract_triples(text)
        kb.statements = result.statements
        kb.unparsed = result.unparsed
        for item in result.triples:
            kb.register_display_name(item.subject, item.subject_display)
            kb.register_display_name(item.object, item.object_display)
            kb.add_triple(
                Triple(
                    subject=item.subject,
                    relation=item.relation,
                    object=item.object,
                    source_statement=item.source_statement,
                    statement_number=item.statement_number,
                    rule_id=item.rule_id,
                    source_document=source_name,
                    page_number=1,
                    entity=item.subject_display,
                    attribute=item.relation,
                    val=item.object_display,
                )
            )
        return kb

    @classmethod
    def from_sqlite_facts(
        cls,
        fact_rows: List[dict],
        source_name: str = "RUAS Knowledge Base",
        total_statements: int = 0,
        unparsed: Optional[List[UnparsedStatement]] = None,
    ) -> "KnowledgeBase":
        """Construct the in-memory Knowledge Graph from SQLite non-placeholder facts."""
        kb = cls(source_name=source_name)
        kb.unparsed = unparsed or []
        stmt_count = 0
        for row in fact_rows:
            if row.get("is_placeholder"):
                continue
            stmt_count += 1
            kb.register_display_name(row["subject"], row["subject_display"])
            kb.register_display_name(row["object"], row["object_display"])
            kb.add_triple(
                Triple(
                    subject=row["subject"],
                    relation=row["relation"],
                    object=row["object"],
                    source_statement=row["source_statement"],
                    statement_number=int(row.get("statement_number", 1)),
                    rule_id=row.get("rule_id", "BASE"),
                    source_document=row.get("source_document", source_name),
                    page_number=int(row.get("page_number", 1)),
                    section_heading=row.get("section_heading", "General"),
                    category=row.get("category", "Academic Regulations"),
                    entity=row.get("entity", row["subject_display"]),
                    attribute=row.get("attribute", row["relation"]),
                    val=row.get("val", row["object_display"]),
                    is_placeholder=bool(row.get("is_placeholder", 0)),
                )
            )
        total = total_statements if total_statements > 0 else stmt_count + len(kb.unparsed)
        kb.statements = [(i + 1, "") for i in range(total)]
        return kb

    def register_display_name(self, norm: str, display: str) -> None:
        if norm not in self.display_names and display:
            self.display_names[norm] = display

    def display(self, norm: str) -> str:
        return self.display_names.get(norm, norm)

    def add_triple(self, triple: Triple) -> bool:
        key = (triple.subject, triple.relation, triple.object, triple.source_document, triple.page_number)
        if key in self._triple_keys:
            return False
        self._triple_keys.add(key)
        self.triples.append(triple)
        self.outgoing[triple.subject].append(triple)
        self.incoming[triple.object].append(triple)
        self.adj[triple.subject][triple.relation].append(triple.object)
        self.entities.add(triple.subject)
        self.entities.add(triple.object)
        self.relations.add(triple.relation)
        return True

    def get_outgoing(self, subject: str, relation: Optional[str] = None) -> List[Triple]:
        subj = normalize_entity(subject)
        edges = self.outgoing.get(subj, [])
        if relation is None:
            return list(edges)
        return [t for t in edges if t.relation == relation]

    def get_incoming(self, obj: str, relation: Optional[str] = None) -> List[Triple]:
        obj_norm = normalize_entity(obj)
        edges = self.incoming.get(obj_norm, [])
        if relation is None:
            return list(edges)
        return [t for t in edges if t.relation == relation]

    def find_triple(self, subject: str, relation: str, obj: str) -> Optional[Triple]:
        s = normalize_entity(subject)
        o = normalize_entity(obj)
        for t in self.outgoing.get(s, []):
            if t.relation == relation and t.object == o:
                return t
        return None

    def stats(self) -> dict:
        total_statements = len(self.statements)
        unparsed_count = len(self.unparsed)
        parsed_count = max(0, total_statements - unparsed_count)
        coverage = round((parsed_count / total_statements) * 100.0, 2) if total_statements > 0 else 0.0
        return {
            "source_name": self.source_name,
            "statements": total_statements,
            "parsed_statements": parsed_count,
            "triples": len(self.triples),
            "entities": len(self.entities),
            "relations": len(self.relations),
            "unparsed": unparsed_count,
            "coverage_percent": coverage,
        }

    def to_triples_list(self) -> List[dict]:
        return [
            {
                "index": idx + 1,
                "subject": t.subject,
                "subject_display": self.display(t.subject),
                "relation": t.relation,
                "object": t.object,
                "object_display": self.display(t.object),
                "source_statement": t.source_statement,
                "statement_number": t.statement_number,
                "source_document": t.source_document,
                "page_number": t.page_number,
                "section_heading": t.section_heading,
                "category": t.category,
                "entity": t.entity or self.display(t.subject),
                "attribute": t.attribute or t.relation,
                "val": t.val or self.display(t.object),
                "rule_id": t.rule_id,
            }
            for idx, t in enumerate(self.triples)
        ]

    def _classify_entity(self, entity: str) -> str:
        """Deterministically classify entity into course, subject, person, place/semester, or concept."""
        is_a_targets = {t.object for t in self.outgoing.get(entity, []) if t.relation == "is_a"}
        out_rels = {t.relation for t in self.outgoing.get(entity, [])}
        in_rels = {t.relation for t in self.incoming.get(entity, [])}

        if "course" in is_a_targets or "offered_in" in out_rels or (
            "teaches" in in_rels and "subject" not in is_a_targets
        ):
            return "course"
        if (
            is_a_targets & {"professor", "faculty member", "teacher", "lecturer", "person"}
            or "teaches" in out_rels
        ):
            return "person"
        if "subject" in is_a_targets or "academic unit" in is_a_targets:
            return "subject"
        if (
            "located_in" in in_rels
            or "offered_in" in in_rels
            or entity.startswith("semester ")
            or entity.startswith("block ")
            or is_a_targets & {"building", "campus", "city", "room", "place"}
        ):
            return "place/semester"
        return "concept"

    def to_graph_data(self) -> dict:
        nodes = []
        for entity in sorted(self.entities):
            out_deg = len(self.outgoing.get(entity, []))
            in_deg = len(self.incoming.get(entity, []))
            categories = [t.object for t in self.outgoing.get(entity, []) if t.relation == "is_a"]
            node_type = self._classify_entity(entity)
            nodes.append(
                {
                    "id": entity,
                    "label": self.display(entity),
                    "node_type": node_type,
                    "category": categories[0] if categories else node_type,
                    "in_degree": in_deg,
                    "out_degree": out_deg,
                }
            )
        edges = [
            {
                "id": f"e{idx + 1}",
                "from": t.subject,
                "to": t.object,
                "label": t.relation,
                "inferred": False,
                "rule_name": "",
                "source_statement": t.source_statement,
                "statement_number": t.statement_number,
                "source_document": t.source_document,
                "page_number": t.page_number,
            }
            for idx, t in enumerate(self.triples)
        ]
        return {"nodes": nodes, "edges": edges, "relations": sorted(self.relations)}
