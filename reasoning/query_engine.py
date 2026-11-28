"""Template-driven deterministic Question Answering engine for KnowQ.

Supports:
a) Direct fact lookup
b) Forward-chaining IF-THEN rules (Transitive is_a, Property inheritance via is_a, Transitive requires)
c) BFS (and DFS for comparison) graph search for multi-hop questions, returning the path.
"""

from dataclasses import dataclass
import re
import time
from typing import Callable, Dict, List, Optional, Tuple

from kb.extractor import normalize_entity
from kb.knowledge_base import KnowledgeBase
from reasoning.inference import (
    FactRecord,
    InferenceStore,
    SearchEdge,
    bfs_reachable,
    bfs_search,
    dfs_search,
    forward_chain,
)

NOT_FOUND_ANSWER = "The document does not contain this information."


@dataclass(frozen=True)
class QuestionTemplate:
    name: str
    pattern: re.Pattern
    handler_name: str


QUESTION_TEMPLATES: List[QuestionTemplate] = [
    QuestionTemplate(
        name="ALL_PREREQUISITES",
        pattern=re.compile(
            r"^what\s+are\s+all\s+(?:the\s+)?prerequisites\s+(?:of|for)\s+(?P<x>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_all_prerequisites",
    ),
    QuestionTemplate(
        name="IN_WHICH_SEMESTER",
        pattern=re.compile(
            r"^in\s+which\s+semester\s+is\s+(?P<x>.+?)\s+offered\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_in_which_semester",
    ),
    QuestionTemplate(
        name="WHICH_COURSES_TEACH",
        pattern=re.compile(
            r"^which\s+courses\s+does\s+(?P<t>.+?)\s+teach\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_which_courses_teach",
    ),
    QuestionTemplate(
        name="WHO_TEACHES",
        pattern=re.compile(
            r"^who\s+teaches\s+(?:the\s+course\s+)?(?P<x>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_who_teaches",
    ),
    QuestionTemplate(
        name="WHAT_DOES_REQUIRE",
        pattern=re.compile(
            r"^what\s+does\s+(?P<x>.+?)\s+require\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_what_does_require",
    ),
    QuestionTemplate(
        name="WHAT_DOES_HAVE",
        pattern=re.compile(
            r"^what\s+does\s+(?P<x>.+?)\s+have\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_what_does_have",
    ),
    QuestionTemplate(
        name="LIST_ALL_Y",
        pattern=re.compile(
            r"^list\s+all\s+(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_list_all",
    ),
    QuestionTemplate(
        name="WHERE_LOCATED",
        pattern=re.compile(
            r"^where\s+is\s+(?:the\s+)?(?P<x>.+?)\s+located\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_where_located",
    ),
    QuestionTemplate(
        name="HOW_CONNECTED",
        pattern=re.compile(
            r"^(?:how\s+is\s+(?P<x>.+?)\s+(?:connected|related)\s+to\s+(?P<y>.+?)|"
            r"(?:find|trace|what\s+is)\s+(?:the\s+)?path\s+(?:from|between)\s+(?P<x2>.+?)\s+(?:to|and)\s+(?P<y2>.+?))\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_how_connected",
    ),
    QuestionTemplate(
        name="DOES_X_REQUIRE_Y",
        pattern=re.compile(
            r"^does\s+(?P<x>.+?)\s+require\s+(?:(?:a|an|the)\s+)?(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_does_require",
    ),
    QuestionTemplate(
        name="DOES_X_HAVE_Y",
        pattern=re.compile(
            r"^does\s+(?P<x>.+?)\s+have\s+(?:(?:a|an|the)\s+)?(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_does_have",
    ),
    QuestionTemplate(
        name="IS_X_PART_OF_Y",
        pattern=re.compile(
            r"^is\s+(?P<x>.+?)\s+(?:a\s+)?part\s+of\s+(?:the\s+)?(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_is_part_of",
    ),
    QuestionTemplate(
        name="IS_X_A_Y",
        pattern=re.compile(
            r"^is\s+(?:(?:a|an|the)\s+)?(?P<x>.+?)\s+(?:a|an)\s+(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_is_x_a_y",
    ),
    QuestionTemplate(
        name="WHAT_IS_X",
        pattern=re.compile(
            r"^what\s+is\s+(?:(?:a|an|the)\s+)?(?P<x>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_what_is",
    ),
]


def _article(word: str) -> str:
    return "an" if word and word[0].lower() in "aeiou" else "a"


def _format_list(items: List[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


class QueryEngine:
    """Answers structured questions strictly using the KB, forward chaining, and graph search."""

    def __init__(self, kb: KnowledgeBase) -> None:
        self.kb = kb
        self.store: InferenceStore = forward_chain(kb)

    def _evidence_dicts(self, facts: List[FactRecord]) -> List[dict]:
        seen = set()
        result: List[dict] = []
        for fact in facts:
            for base in fact.flatten_base_evidence():
                if base.key in seen:
                    continue
                seen.add(base.key)
                result.append(
                    {
                        "subject": self.kb.display(base.subject),
                        "relation": base.relation,
                        "object": self.kb.display(base.object),
                        "source_statement": base.source_statement,
                        "statement_number": base.statement_number,
                        "inferred": False,
                    }
                )
        return result

    def _evidence_from_edges(self, edges: List[SearchEdge]) -> List[dict]:
        seen = set()
        result: List[dict] = []
        for e in edges:
            key = (e.from_node, e.relation, e.to_node, e.statement_number)
            if key in seen:
                continue
            seen.add(key)
            subj, obj = (
                (e.from_node, e.to_node)
                if e.direction == "forward"
                else (e.to_node, e.from_node)
            )
            result.append(
                {
                    "subject": self.kb.display(subj),
                    "relation": e.relation,
                    "object": self.kb.display(obj),
                    "source_statement": e.source_statement,
                    "statement_number": e.statement_number,
                    "inferred": False,
                }
            )
        return result

    def _not_found(
        self,
        question: str,
        template_name: str,
        trace: List[str],
        start_time: float,
    ) -> dict:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        trace.append("Result: No matching fact, inference rule, or graph path found in KB.")
        return {
            "question": question,
            "answer": NOT_FOUND_ANSWER,
            "type": "Not found",
            "method": "No matching KB fact or rule",
            "template_matched": template_name,
            "evidence": [],
            "path": [],
            "bfs_dfs_comparison": None,
            "reasoning_trace": trace,
            "response_time_ms": elapsed_ms,
        }

    def _build_response(
        self,
        question: str,
        answer: str,
        qtype: str,
        method: str,
        template_name: str,
        evidence: List[dict],
        path: List[dict],
        trace: List[str],
        start_time: float,
        bfs_dfs_comparison: Optional[dict] = None,
    ) -> dict:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        return {
            "question": question,
            "answer": answer,
            "type": qtype,
            "method": method,
            "template_matched": template_name,
            "evidence": evidence,
            "path": path,
            "bfs_dfs_comparison": bfs_dfs_comparison,
            "reasoning_trace": trace,
            "response_time_ms": elapsed_ms,
        }

    def answer(self, question: str) -> dict:
        start_time = time.perf_counter()
        cleaned = re.sub(r"\s+", " ", (question or "").strip())
        if not cleaned:
            return self._not_found(
                question,
                "NONE",
                ["Empty question received."],
                start_time,
            )

        for tmpl in QUESTION_TEMPLATES:
            m = tmpl.pattern.match(cleaned)
            if m:
                handler: Callable[[str, re.Match, str, float], dict] = getattr(
                    self, tmpl.handler_name
                )
                return handler(cleaned, m, tmpl.name, start_time)

        return self._not_found(
            cleaned,
            "UNMATCHED_TEMPLATE",
            [f'Question "{cleaned}" did not match any supported deterministic question template.'],
            start_time,
        )

    def _handle_what_is(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x_raw = m.group("x").strip()
        x = normalize_entity(x_raw)
        trace = [f"Matched template: {tmpl} (X = '{x}')"]

        facts = self.store.query_outgoing(x, "is_a")
        direct = [f for f in facts if not f.inferred]
        inferred = [f for f in facts if f.inferred]

        if direct:
            objs = [self.kb.display(f.object) for f in direct]
            trace.append(f"Direct fact lookup found {len(direct)} is_a triple(s) for '{x}'.")
            for f in direct:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is {_article(objs[0])} {_format_list(objs)}."
            return self._build_response(
                q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0
            )

        if inferred:
            objs = [self.kb.display(f.object) for f in inferred]
            trace.append(f"Forward-chaining derived {len(inferred)} is_a triple(s) for '{x}'.")
            for f in inferred:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is {_article(objs[0])} {_format_list(objs)}."
            return self._build_response(
                q,
                ans,
                "Inferred",
                f"Forward-chaining: {inferred[0].rule_name}",
                tmpl,
                self._evidence_dicts(inferred),
                [],
                trace,
                t0,
            )

        return self._not_found(q, tmpl, trace, t0)

    def _handle_who_teaches(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (course = '{x}')"]
        facts = [f for f in self.store.query_incoming(x, "teaches") if not f.inferred]
        if not facts:
            return self._not_found(q, tmpl, trace, t0)

        teachers = [self.kb.display(f.subject) for f in facts]
        verb = "teaches" if len(teachers) == 1 else "teach"
        ans = f"{_format_list(teachers)} {verb} {self.kb.display(x)}."
        for f in facts:
            trace.extend(f.derivation_steps())
        return self._build_response(
            q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0
        )

    def _handle_which_courses_teach(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        t = normalize_entity(m.group("t"))
        trace = [f"Matched template: {tmpl} (teacher = '{t}')"]
        facts = [f for f in self.store.query_outgoing(t, "teaches") if not f.inferred]
        if not facts:
            return self._not_found(q, tmpl, trace, t0)

        courses = [self.kb.display(f.object) for f in facts]
        ans = f"{self.kb.display(t)} teaches {_format_list(courses)}."
        for f in facts:
            trace.extend(f.derivation_steps())
        return self._build_response(
            q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0
        )

    def _handle_what_does_require(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (X = '{x}')"]
        direct = [f for f in self.store.query_outgoing(x, "requires") if not f.inferred]
        if direct:
            reqs = [self.kb.display(f.object) for f in direct]
            ans = f"{self.kb.display(x)} requires {_format_list(reqs)}."
            for f in direct:
                trace.extend(f.derivation_steps())
            return self._build_response(
                q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0
            )
        inferred = [f for f in self.store.query_outgoing(x, "requires") if f.inferred]
        if inferred:
            reqs = [self.kb.display(f.object) for f in inferred]
            ans = f"{self.kb.display(x)} requires {_format_list(reqs)}."
            for f in inferred:
                trace.extend(f.derivation_steps())
            return self._build_response(
                q,
                ans,
                "Inferred",
                f"Forward-chaining: {inferred[0].rule_name}",
                tmpl,
                self._evidence_dicts(inferred),
                [],
                trace,
                t0,
            )
        return self._not_found(q, tmpl, trace, t0)

    def _handle_what_does_have(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (X = '{x}')"]
        facts = self.store.query_outgoing(x, "has")
        if not facts:
            return self._not_found(q, tmpl, trace, t0)

        direct = [f for f in facts if not f.inferred]
        inferred = [f for f in facts if f.inferred]
        items = [self.kb.display(f.object) for f in facts]
        ans = f"{self.kb.display(x)} has {_format_list(items)}."
        for f in facts:
            trace.extend(f.derivation_steps())

        if inferred and not direct:
            method = f"Forward-chaining: {inferred[0].rule_name}"
            qtype = "Inferred"
        elif inferred:
            method = f"Direct fact lookup + Forward-chaining: {inferred[0].rule_name}"
            qtype = "Inferred"
        else:
            method = "Direct fact lookup"
            qtype = "Direct"

        return self._build_response(
            q, ans, qtype, method, tmpl, self._evidence_dicts(facts), [], trace, t0
        )

    def _handle_is_x_a_y(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace = [f"Matched template: {tmpl} (X = '{x}', Y = '{y}')"]
        fact = self.store.get(x, "is_a", y)
        if not fact:
            return self._not_found(q, tmpl, trace, t0)

        y_disp = self.kb.display(y)
        ans = f"Yes, {self.kb.display(x)} is {_article(y_disp)} {y_disp}."
        trace.extend(fact.derivation_steps())
        if fact.inferred:
            return self._build_response(
                q,
                ans,
                "Inferred",
                f"Forward-chaining: {fact.rule_name}",
                tmpl,
                self._evidence_dicts([fact]),
                [],
                trace,
                t0,
            )
        return self._build_response(
            q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts([fact]), [], trace, t0
        )

    def _handle_does_have(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace = [f"Matched template: {tmpl} (X = '{x}', Y = '{y}')"]
        fact = self.store.get(x, "has", y)
        if not fact:
            return self._not_found(q, tmpl, trace, t0)

        ans = f"Yes, {self.kb.display(x)} has {self.kb.display(y)}."
        trace.extend(fact.derivation_steps())
        qtype = "Inferred" if fact.inferred else "Direct"
        method = f"Forward-chaining: {fact.rule_name}" if fact.inferred else "Direct fact lookup"
        return self._build_response(
            q, ans, qtype, method, tmpl, self._evidence_dicts([fact]), [], trace, t0
        )

    def _handle_does_require(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace = [f"Matched template: {tmpl} (X = '{x}', Y = '{y}')"]
        fact = self.store.get(x, "requires", y)
        if not fact:
            return self._not_found(q, tmpl, trace, t0)

        ans = f"Yes, {self.kb.display(x)} requires {self.kb.display(y)}."
        trace.extend(fact.derivation_steps())
        qtype = "Inferred" if fact.inferred else "Direct"
        method = f"Forward-chaining: {fact.rule_name}" if fact.inferred else "Direct fact lookup"
        return self._build_response(
            q, ans, qtype, method, tmpl, self._evidence_dicts([fact]), [], trace, t0
        )

    def _handle_is_part_of(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace = [f"Matched template: {tmpl} (X = '{x}', Y = '{y}')"]
        fact = self.store.get(x, "part_of", y)
        if fact and not fact.inferred:
            ans = f"Yes, {self.kb.display(x)} is part of {self.kb.display(y)}."
            trace.extend(fact.derivation_steps())
            return self._build_response(
                q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts([fact]), [], trace, t0
            )

        bfs_res = bfs_search(self.kb, x, y, allowed_relations={"part_of"})
        dfs_res = dfs_search(self.kb, x, y, allowed_relations={"part_of"})
        if bfs_res.found:
            path_dicts = [e.to_dict(self.kb) for e in bfs_res.path]
            ans = f"Yes, {self.kb.display(x)} is part of {self.kb.display(y)}."
            trace.append(
                f"BFS found {len(bfs_res.path)}-hop part_of path (explored {bfs_res.nodes_explored} nodes); "
                f"DFS found {len(dfs_res.path)}-hop path (explored {dfs_res.nodes_explored} nodes)."
            )
            comparison = {
                "bfs_path": [e.to_dict(self.kb) for e in bfs_res.path],
                "bfs_nodes_explored": bfs_res.nodes_explored,
                "bfs_visited": [self.kb.display(n) for n in bfs_res.visited_order],
                "dfs_path": [e.to_dict(self.kb) for e in dfs_res.path],
                "dfs_nodes_explored": dfs_res.nodes_explored,
                "dfs_visited": [self.kb.display(n) for n in dfs_res.visited_order],
            }
            return self._build_response(
                q,
                ans,
                "Multi-hop" if len(bfs_res.path) > 1 else "Direct",
                "BFS Graph Search (with DFS comparison)",
                tmpl,
                self._evidence_from_edges(bfs_res.path),
                path_dicts,
                trace,
                t0,
                bfs_dfs_comparison=comparison,
            )

        return self._not_found(q, tmpl, trace, t0)

    def _handle_list_all(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        y = normalize_entity(m.group("y"))
        trace = [f"Matched template: {tmpl} (category = '{y}')"]
        facts = self.store.query_incoming(y, "is_a")
        if not facts:
            return self._not_found(q, tmpl, trace, t0)

        members = [self.kb.display(f.subject) for f in facts]
        inferred = [f for f in facts if f.inferred]
        for f in facts:
            trace.extend(f.derivation_steps())

        ans = f"All {self.kb.display(y)}: {', '.join(members)}."
        if inferred:
            return self._build_response(
                q,
                ans,
                "Inferred",
                f"Forward-chaining: {inferred[0].rule_name}",
                tmpl,
                self._evidence_dicts(facts),
                [],
                trace,
                t0,
            )
        return self._build_response(
            q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0
        )

    def _handle_in_which_semester(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (course = '{x}')"]
        facts = self.store.query_outgoing(x, "offered_in")
        if not facts:
            return self._not_found(q, tmpl, trace, t0)

        direct = [f for f in facts if not f.inferred]
        chosen = direct if direct else facts
        semesters = [self.kb.display(f.object) for f in chosen]
        for f in chosen:
            trace.extend(f.derivation_steps())
        ans = f"{self.kb.display(x)} is offered in {_format_list(semesters)}."
        if direct:
            return self._build_response(
                q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0
            )
        return self._build_response(
            q,
            ans,
            "Inferred",
            f"Forward-chaining: {chosen[0].rule_name}",
            tmpl,
            self._evidence_dicts(chosen),
            [],
            trace,
            t0,
        )

    def _handle_all_prerequisites(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (X = '{x}')"]
        reachable, bfs_order, dfs_order = bfs_reachable(self.kb, x, "requires")
        if not reachable:
            return self._not_found(q, tmpl, trace, t0)

        prereq_names = [self.kb.display(node) for node, _ in reachable]
        all_edges: List[SearchEdge] = []
        max_hops = 0
        longest_path: List[SearchEdge] = []
        for _, path in reachable:
            if len(path) >= max_hops:
                max_hops = len(path)
                longest_path = path
            for e in path:
                all_edges.append(e)

        ans = f"All prerequisites of {self.kb.display(x)} are {', '.join(prereq_names)}."
        trace.append(
            f"BFS traversed 'requires' edges from '{x}' in order: {[self.kb.display(n) for n in bfs_order]}."
        )
        trace.append(
            f"DFS traversal order for comparison: {[self.kb.display(n) for n in dfs_order]}."
        )
        for node, path in reachable:
            chain = " -> ".join(
                [self.kb.display(path[0].from_node)]
                + [f"[{e.relation}] {self.kb.display(e.to_node)}" for e in path]
            )
            trace.append(f"  {len(path)}-hop path to {self.kb.display(node)}: {chain}")

        # Build DFS path to the deepest node for comparison
        deepest_target = longest_path[-1].to_node if longest_path else x
        dfs_deep = dfs_search(self.kb, x, deepest_target, allowed_relations={"requires"})
        comparison = {
            "bfs_path": [e.to_dict(self.kb) for e in longest_path],
            "bfs_nodes_explored": len(bfs_order),
            "bfs_visited": [self.kb.display(n) for n in bfs_order],
            "dfs_path": [e.to_dict(self.kb) for e in dfs_deep.path],
            "dfs_nodes_explored": len(dfs_order),
            "dfs_visited": [self.kb.display(n) for n in dfs_order],
        }

        qtype = "Multi-hop" if max_hops >= 2 else "Direct"
        method = (
            "BFS Graph Search (with DFS comparison)"
            if max_hops >= 2
            else "Direct fact lookup (1-hop BFS)"
        )
        return self._build_response(
            q,
            ans,
            qtype,
            method,
            tmpl,
            self._evidence_from_edges(all_edges),
            [e.to_dict(self.kb) for e in longest_path],
            trace,
            t0,
            bfs_dfs_comparison=comparison,
        )

    def _handle_where_located(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace = [f"Matched template: {tmpl} (X = '{x}')"]
        direct = [f for f in self.store.query_outgoing(x, "located_in") if not f.inferred]
        if direct:
            locs = [self.kb.display(f.object) for f in direct]
            for f in direct:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is located in {_format_list(locs)}."
            return self._build_response(
                q, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0
            )

        # Multi-hop: follow part_of* then located_in using BFS and compare with DFS
        best_bfs = None
        best_dfs = None
        for entity in sorted(self.kb.entities):
            if self.kb.get_incoming(entity, "located_in"):
                bfs_res = bfs_search(
                    self.kb, x, entity, allowed_relations={"part_of", "located_in"}
                )
                if bfs_res.found:
                    if best_bfs is None or len(bfs_res.path) < len(best_bfs.path):
                        best_bfs = bfs_res
                        best_dfs = dfs_search(
                            self.kb, x, entity, allowed_relations={"part_of", "located_in"}
                        )

        if best_bfs and best_bfs.found:
            target_node = best_bfs.path[-1].to_node
            ans = f"{self.kb.display(x)} is located in {self.kb.display(target_node)}."
            trace.append(
                f"BFS multi-hop search found {len(best_bfs.path)}-hop path via part_of / located_in "
                f"(explored {best_bfs.nodes_explored} nodes)."
            )
            if best_dfs:
                trace.append(
                    f"DFS comparison explored {best_dfs.nodes_explored} nodes "
                    f"(path length {len(best_dfs.path)})."
                )
            comparison = {
                "bfs_path": [e.to_dict(self.kb) for e in best_bfs.path],
                "bfs_nodes_explored": best_bfs.nodes_explored,
                "bfs_visited": [self.kb.display(n) for n in best_bfs.visited_order],
                "dfs_path": [e.to_dict(self.kb) for e in best_dfs.path] if best_dfs else [],
                "dfs_nodes_explored": best_dfs.nodes_explored if best_dfs else 0,
                "dfs_visited": [self.kb.display(n) for n in best_dfs.visited_order] if best_dfs else [],
            }
            return self._build_response(
                q,
                ans,
                "Multi-hop" if len(best_bfs.path) >= 2 else "Direct",
                "BFS Graph Search (with DFS comparison)",
                tmpl,
                self._evidence_from_edges(best_bfs.path),
                [e.to_dict(self.kb) for e in best_bfs.path],
                trace,
                t0,
                bfs_dfs_comparison=comparison,
            )

        return self._not_found(q, tmpl, trace, t0)

    def _handle_how_connected(self, q: str, m: re.Match, tmpl: str, t0: float) -> dict:
        x_raw = m.group("x") or m.group("x2")
        y_raw = m.group("y") or m.group("y2")
        x = normalize_entity(x_raw)
        y = normalize_entity(y_raw)
        trace = [f"Matched template: {tmpl} (start = '{x}', target = '{y}')"]

        bfs_res = bfs_search(self.kb, x, y, undirected=False)
        dfs_res = dfs_search(self.kb, x, y, undirected=False)
        mode = "directed"
        if not bfs_res.found:
            bfs_res = bfs_search(self.kb, x, y, undirected=True)
            dfs_res = dfs_search(self.kb, x, y, undirected=True)
            mode = "undirected"

        if not bfs_res.found:
            return self._not_found(q, tmpl, trace, t0)

        chain = " -> ".join(
            [self.kb.display(bfs_res.path[0].from_node)]
            + [f"--({e.relation})--> {self.kb.display(e.to_node)}" for e in bfs_res.path]
        )
        ans = f"{self.kb.display(x)} connects to {self.kb.display(y)} via: {chain}."
        trace.append(
            f"BFS ({mode}) found shortest {len(bfs_res.path)}-hop path after exploring "
            f"{bfs_res.nodes_explored} node(s)."
        )
        trace.append(
            f"DFS ({mode}) found {len(dfs_res.path)}-hop path after exploring "
            f"{dfs_res.nodes_explored} node(s)."
        )
        comparison = {
            "bfs_path": [e.to_dict(self.kb) for e in bfs_res.path],
            "bfs_nodes_explored": bfs_res.nodes_explored,
            "bfs_visited": [self.kb.display(n) for n in bfs_res.visited_order],
            "dfs_path": [e.to_dict(self.kb) for e in dfs_res.path],
            "dfs_nodes_explored": dfs_res.nodes_explored,
            "dfs_visited": [self.kb.display(n) for n in dfs_res.visited_order],
        }
        qtype = "Multi-hop" if len(bfs_res.path) >= 2 else "Direct"
        return self._build_response(
            q,
            ans,
            qtype,
            "BFS Graph Search (with DFS comparison)",
            tmpl,
            self._evidence_from_edges(bfs_res.path),
            [e.to_dict(self.kb) for e in bfs_res.path],
            trace,
            t0,
            bfs_dfs_comparison=comparison,
        )
