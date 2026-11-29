"""Deterministic Question Answering engine for RUAS Student Knowledge Hub.

Combines:
1. Question Preprocessing (string normalization, tokenization, stopword removal, category classification)
2. Direct Fact Lookup
3. Backward-Chaining Goal Proof & Forward-Chaining IF-THEN Rules
4. BFS / DFS Multi-Hop Graph Search
5. SQLite Inverted-Index Ranked Retrieval for uploaded PDF/DOCX/TXT policy records
6. Template-based Answer Generation with source document & page number citations
"""

from dataclasses import dataclass
import re
import time
from typing import Callable, List, Optional

from kb.extractor import normalize_entity
from kb.knowledge_base import KnowledgeBase
from reasoning.answer_generator import (
    NOT_FOUND_ANSWER,
    build_answer_payload,
    format_indexed_fact_answer,
)
from reasoning.inference import (
    FactRecord,
    InferenceStore,
    SearchEdge,
    backward_chain,
    bfs_reachable,
    bfs_search,
    dfs_search,
    forward_chain,
)
from reasoning.question_processor import ProcessedQuestion, process_question
from reasoning.search_engine import search_kb_facts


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
        name="IS_ELIGIBLE_FOR",
        pattern=re.compile(
            r"^is\s+(?:(?:a|an|the)\s+)?(?P<x>.+?)\s+eligible\s+for\s+(?P<y>.+?)\??$",
            re.IGNORECASE,
        ),
        handler_name="_handle_is_eligible",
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
    """Answers questions using KB rules, forward/backward chaining, BFS/DFS, and inverted index."""

    def __init__(self, kb: KnowledgeBase, db=None) -> None:
        self.kb = kb
        self.db = db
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
                        "source_document": base.source_document or self.kb.source_name,
                        "page_number": base.page_number or 1,
                        "category": base.category,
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
                    "source_document": e.source_document or self.kb.source_name,
                    "page_number": e.page_number or 1,
                    "inferred": False,
                }
            )
        return result

    def _not_found(
        self,
        question: str,
        pq: ProcessedQuestion,
        template_name: str,
        trace: List[str],
        t0: float,
    ) -> dict:
        elapsed = (time.perf_counter() - t0) * 1000.0
        trace.append("Result: No verified fact, inference rule, or graph path found in KB.")
        return build_answer_payload(
            question=question,
            answer=NOT_FOUND_ANSWER,
            qtype="Not found",
            method="No matching KB fact or rule",
            template_matched=template_name,
            evidence=[],
            path=[],
            trace=trace,
            elapsed_ms=elapsed,
            classified_category=pq.classified_category,
            keywords=pq.keywords,
            stopwords_removed=pq.stopwords_removed,
            confidence_score=0.0,
        )

    def _respond(
        self,
        question: str,
        pq: ProcessedQuestion,
        answer: str,
        qtype: str,
        method: str,
        template_name: str,
        evidence: List[dict],
        path: List[dict],
        trace: List[str],
        t0: float,
        confidence: float = 1.0,
        bfs_dfs_comparison: Optional[dict] = None,
    ) -> dict:
        elapsed = (time.perf_counter() - t0) * 1000.0
        return build_answer_payload(
            question=question,
            answer=answer,
            qtype=qtype,
            method=method,
            template_matched=template_name,
            evidence=evidence,
            path=path,
            trace=trace,
            elapsed_ms=elapsed,
            classified_category=pq.classified_category,
            keywords=pq.keywords,
            stopwords_removed=pq.stopwords_removed,
            confidence_score=confidence,
            bfs_dfs_comparison=bfs_dfs_comparison,
        )

    def answer(self, question: str) -> dict:
        t0 = time.perf_counter()
        cleaned = re.sub(r"\s+", " ", (question or "").strip())
        pq = process_question(cleaned)

        if not cleaned:
            return self._not_found(question, pq, "NONE", ["Empty question received."], t0)

        base_trace = [
            f"Question preprocessed -> keywords={pq.keywords}, stopwords_removed={pq.stopwords_removed}",
            f"Classified category: {pq.classified_category} (intent={pq.intent})",
        ]

        # 1. Try structured regex templates (Direct, Forward/Backward Chaining, BFS/DFS)
        for tmpl in QUESTION_TEMPLATES:
            m = tmpl.pattern.match(cleaned)
            if m:
                handler: Callable[[str, re.Match, str, ProcessedQuestion, List[str], float], dict] = getattr(
                    self, tmpl.handler_name
                )
                res = handler(cleaned, m, tmpl.name, pq, list(base_trace), t0)
                if res["type"] != "Not found" or tmpl.name != "WHAT_IS_X":
                    return res
                # For general "What is <policy attribute>?", allow inverted-index lookup below
                break

        # 2. Inverted-index ranked retrieval over SQLite facts (for uploaded PDF/DOCX/TXT policies)
        if self.db is not None and pq.keywords:
            ranked = search_kb_facts(self.db, pq, include_placeholders=False, top_k=3)
            if ranked:
                top = ranked[0]
                kw_hits = set(top.matched_keywords)
                coverage = len(kw_hits) / max(len(pq.keywords), 1)
                if top.score >= 0.65 and coverage >= 0.55:
                    f = top.fact
                    trace = list(base_trace) + [
                        f"Inverted-index ranked search matched {len(ranked)} fact(s).",
                        f"Top match score={top.score} ({top.score_breakdown})",
                        f"Source: {f['source_document']} (Page {f['page_number']}, Section '{f['section_heading']}')",
                    ]
                    ans = format_indexed_fact_answer(top, pq)
                    ev = [
                        {
                            "subject": f["subject_display"],
                            "relation": f["relation"],
                            "object": f["object_display"],
                            "source_statement": f["source_statement"],
                            "statement_number": f["statement_number"],
                            "source_document": f["source_document"],
                            "page_number": f["page_number"],
                            "category": f["category"],
                            "inferred": False,
                        }
                    ]
                    return self._respond(
                        cleaned,
                        pq,
                        ans,
                        "Direct",
                        "Inverted-Index Ranked Retrieval",
                        "INVERTED_INDEX_SEARCH",
                        ev,
                        [],
                        trace,
                        t0,
                        confidence=top.score,
                    )

        return self._not_found(
            cleaned,
            pq,
            "UNMATCHED_TEMPLATE",
            base_trace + [f'No verified KB rule or high-confidence index match for "{cleaned}".'],
            t0,
        )

    def _handle_what_is(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (X = '{x}')")
        facts = self.store.query_outgoing(x, "is_a")
        direct = [f for f in facts if not f.inferred]
        inferred = [f for f in facts if f.inferred]

        if direct:
            objs = [self.kb.display(f.object) for f in direct]
            for f in direct:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is {_article(objs[0])} {_format_list(objs)}."
            return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0, 1.0)

        if inferred:
            objs = [self.kb.display(f.object) for f in inferred]
            for f in inferred:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is {_article(objs[0])} {_format_list(objs)}."
            return self._respond(q, pq, ans, "Inferred", f"Forward-chaining: {inferred[0].rule_name}", tmpl, self._evidence_dicts(inferred), [], trace, t0, 0.95)

        return self._not_found(q, pq, tmpl, trace, t0)

    def _handle_who_teaches(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (course = '{x}')")
        facts = [f for f in self.store.query_incoming(x, "teaches") if not f.inferred]
        if not facts:
            return self._not_found(q, pq, tmpl, trace, t0)
        teachers = [self.kb.display(f.subject) for f in facts]
        verb = "teaches" if len(teachers) == 1 else "teach"
        ans = f"{_format_list(teachers)} {verb} {self.kb.display(x)}."
        for f in facts:
            trace.extend(f.derivation_steps())
        return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0, 1.0)

    def _handle_which_courses_teach(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        t = normalize_entity(m.group("t"))
        trace.append(f"Matched template: {tmpl} (teacher = '{t}')")
        facts = [f for f in self.store.query_outgoing(t, "teaches") if not f.inferred]
        if not facts:
            return self._not_found(q, pq, tmpl, trace, t0)
        courses = [self.kb.display(f.object) for f in facts]
        ans = f"{self.kb.display(t)} teaches {_format_list(courses)}."
        for f in facts:
            trace.extend(f.derivation_steps())
        return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0, 1.0)

    def _handle_what_does_require(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (X = '{x}')")
        direct = [f for f in self.store.query_outgoing(x, "requires") if not f.inferred]
        if direct:
            for f in direct:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} requires {_format_list([self.kb.display(f.object) for f in direct])}."
            return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0, 1.0)
        inferred = [f for f in self.store.query_outgoing(x, "requires") if f.inferred]
        if inferred:
            for f in inferred:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} requires {_format_list([self.kb.display(f.object) for f in inferred])}."
            return self._respond(q, pq, ans, "Inferred", f"Forward-chaining: {inferred[0].rule_name}", tmpl, self._evidence_dicts(inferred), [], trace, t0, 0.95)
        return self._not_found(q, pq, tmpl, trace, t0)

    def _handle_what_does_have(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (X = '{x}')")
        facts = self.store.query_outgoing(x, "has")
        if not facts:
            return self._not_found(q, pq, tmpl, trace, t0)
        direct = [f for f in facts if not f.inferred]
        inferred = [f for f in facts if f.inferred]
        for f in facts:
            trace.extend(f.derivation_steps())
        ans = f"{self.kb.display(x)} has {_format_list([self.kb.display(f.object) for f in facts])}."
        if inferred and not direct:
            method, qtype = f"Forward-chaining: {inferred[0].rule_name}", "Inferred"
        elif inferred:
            method, qtype = f"Direct fact lookup + Forward-chaining: {inferred[0].rule_name}", "Inferred"
        else:
            method, qtype = "Direct fact lookup", "Direct"
        return self._respond(q, pq, ans, qtype, method, tmpl, self._evidence_dicts(facts), [], trace, t0, 0.95 if inferred else 1.0)

    def _handle_is_x_a_y(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (X = '{x}', Y = '{y}')")
        proof = backward_chain(self.kb, x, "is_a", y)
        trace.extend(proof.trace)
        if not proof.proved:
            return self._not_found(q, pq, tmpl, trace, t0)
        y_disp = self.kb.display(y)
        ans = f"Yes, {self.kb.display(x)} is {_article(y_disp)} {y_disp}."
        qtype = "Direct" if proof.is_direct else "Inferred"
        method = "Direct fact lookup" if proof.is_direct else f"Backward-chaining: {proof.rule_name}"
        return self._respond(q, pq, ans, qtype, method, tmpl, self._evidence_dicts(proof.evidence), [], trace, t0, 1.0 if proof.is_direct else 0.95)

    def _handle_does_have(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (X = '{x}', Y = '{y}')")
        proof = backward_chain(self.kb, x, "has", y)
        trace.extend(proof.trace)
        if not proof.proved:
            return self._not_found(q, pq, tmpl, trace, t0)
        ans = f"Yes, {self.kb.display(x)} has {self.kb.display(y)}."
        qtype = "Direct" if proof.is_direct else "Inferred"
        method = "Direct fact lookup" if proof.is_direct else f"Backward-chaining: {proof.rule_name}"
        return self._respond(q, pq, ans, qtype, method, tmpl, self._evidence_dicts(proof.evidence), [], trace, t0, 1.0 if proof.is_direct else 0.95)

    def _handle_does_require(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (X = '{x}', Y = '{y}')")
        proof = backward_chain(self.kb, x, "requires", y)
        trace.extend(proof.trace)
        if not proof.proved:
            return self._not_found(q, pq, tmpl, trace, t0)
        ans = f"Yes, {self.kb.display(x)} requires {self.kb.display(y)}."
        qtype = "Direct" if proof.is_direct else "Inferred"
        method = "Direct fact lookup" if proof.is_direct else f"Backward-chaining: {proof.rule_name}"
        return self._respond(q, pq, ans, qtype, method, tmpl, self._evidence_dicts(proof.evidence), [], trace, t0, 1.0 if proof.is_direct else 0.95)

    def _handle_is_eligible(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (X = '{x}', eligibility = '{y}')")
        proof = backward_chain(self.kb, x, "eligible_for", y)
        trace.extend(proof.trace)
        if not proof.proved:
            return self._not_found(q, pq, tmpl, trace, t0)
        ans = f"Yes, {self.kb.display(x)} is eligible for {self.kb.display(y)}."
        qtype = "Direct" if proof.is_direct else "Inferred"
        method = "Direct fact lookup" if proof.is_direct else f"Backward-chaining: {proof.rule_name}"
        return self._respond(q, pq, ans, qtype, method, tmpl, self._evidence_dicts(proof.evidence), [], trace, t0, 1.0 if proof.is_direct else 0.95)

    def _handle_is_part_of(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (X = '{x}', Y = '{y}')")
        fact = self.store.get(x, "part_of", y)
        if fact and not fact.inferred:
            trace.extend(fact.derivation_steps())
            return self._respond(q, pq, f"Yes, {self.kb.display(x)} is part of {self.kb.display(y)}.", "Direct", "Direct fact lookup", tmpl, self._evidence_dicts([fact]), [], trace, t0, 1.0)
        bfs_res = bfs_search(self.kb, x, y, allowed_relations={"part_of"})
        dfs_res = dfs_search(self.kb, x, y, allowed_relations={"part_of"})
        if bfs_res.found:
            comparison = {
                "bfs_path": [e.to_dict(self.kb) for e in bfs_res.path],
                "bfs_nodes_explored": bfs_res.nodes_explored,
                "bfs_visited": [self.kb.display(n) for n in bfs_res.visited_order],
                "dfs_path": [e.to_dict(self.kb) for e in dfs_res.path],
                "dfs_nodes_explored": dfs_res.nodes_explored,
                "dfs_visited": [self.kb.display(n) for n in dfs_res.visited_order],
            }
            return self._respond(
                q,
                pq,
                f"Yes, {self.kb.display(x)} is part of {self.kb.display(y)}.",
                "Multi-hop" if len(bfs_res.path) > 1 else "Direct",
                "BFS Graph Search (with DFS comparison)",
                tmpl,
                self._evidence_from_edges(bfs_res.path),
                [e.to_dict(self.kb) for e in bfs_res.path],
                trace,
                t0,
                0.95,
                bfs_dfs_comparison=comparison,
            )
        return self._not_found(q, pq, tmpl, trace, t0)

    def _handle_list_all(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        y = normalize_entity(m.group("y"))
        trace.append(f"Matched template: {tmpl} (category = '{y}')")
        facts = self.store.query_incoming(y, "is_a")
        if not facts:
            return self._not_found(q, pq, tmpl, trace, t0)
        members = [self.kb.display(f.subject) for f in facts]
        inferred = [f for f in facts if f.inferred]
        for f in facts:
            trace.extend(f.derivation_steps())
        ans = f"All {self.kb.display(y)}: {', '.join(members)}."
        if inferred:
            return self._respond(q, pq, ans, "Inferred", f"Forward-chaining: {inferred[0].rule_name}", tmpl, self._evidence_dicts(facts), [], trace, t0, 0.95)
        return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(facts), [], trace, t0, 1.0)

    def _handle_in_which_semester(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (course = '{x}')")
        facts = self.store.query_outgoing(x, "offered_in")
        if not facts:
            return self._not_found(q, pq, tmpl, trace, t0)
        direct = [f for f in facts if not f.inferred]
        chosen = direct if direct else facts
        semesters = [self.kb.display(f.object) for f in chosen]
        for f in chosen:
            trace.extend(f.derivation_steps())
        ans = f"{self.kb.display(x)} is offered in {_format_list(semesters)}."
        return self._respond(
            q,
            pq,
            ans,
            "Direct" if direct else "Inferred",
            "Direct fact lookup" if direct else f"Forward-chaining: {chosen[0].rule_name}",
            tmpl,
            self._evidence_dicts(chosen),
            [],
            trace,
            t0,
            1.0 if direct else 0.95,
        )

    def _handle_all_prerequisites(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (X = '{x}')")
        reachable, bfs_order, dfs_order = bfs_reachable(self.kb, x, "requires")
        if not reachable:
            return self._not_found(q, pq, tmpl, trace, t0)
        prereq_names = [self.kb.display(node) for node, _ in reachable]
        all_edges: List[SearchEdge] = []
        longest_path: List[SearchEdge] = []
        for _, path in reachable:
            if len(path) >= len(longest_path):
                longest_path = path
            all_edges.extend(path)
        max_hops = len(longest_path)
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
        trace.append(f"BFS traversal: {[self.kb.display(n) for n in bfs_order]}")
        trace.append(f"DFS traversal: {[self.kb.display(n) for n in dfs_order]}")
        ans = f"All prerequisites of {self.kb.display(x)} are {', '.join(prereq_names)}."
        return self._respond(
            q,
            pq,
            ans,
            "Multi-hop" if max_hops >= 2 else "Direct",
            "BFS Graph Search (with DFS comparison)" if max_hops >= 2 else "Direct fact lookup (1-hop BFS)",
            tmpl,
            self._evidence_from_edges(all_edges),
            [e.to_dict(self.kb) for e in longest_path],
            trace,
            t0,
            0.95 if max_hops >= 2 else 1.0,
            bfs_dfs_comparison=comparison,
        )

    def _handle_where_located(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x"))
        trace.append(f"Matched template: {tmpl} (X = '{x}')")
        direct = [f for f in self.store.query_outgoing(x, "located_in") if not f.inferred]
        if direct:
            for f in direct:
                trace.extend(f.derivation_steps())
            ans = f"{self.kb.display(x)} is located in {_format_list([self.kb.display(f.object) for f in direct])}."
            return self._respond(q, pq, ans, "Direct", "Direct fact lookup", tmpl, self._evidence_dicts(direct), [], trace, t0, 1.0)

        best_bfs = None
        best_dfs = None
        for entity in sorted(self.kb.entities):
            if self.kb.get_incoming(entity, "located_in"):
                bfs_res = bfs_search(self.kb, x, entity, allowed_relations={"part_of", "located_in"})
                if bfs_res.found and (best_bfs is None or len(bfs_res.path) < len(best_bfs.path)):
                    best_bfs = bfs_res
                    best_dfs = dfs_search(self.kb, x, entity, allowed_relations={"part_of", "located_in"})

        if best_bfs and best_bfs.found:
            target_node = best_bfs.path[-1].to_node
            comparison = {
                "bfs_path": [e.to_dict(self.kb) for e in best_bfs.path],
                "bfs_nodes_explored": best_bfs.nodes_explored,
                "bfs_visited": [self.kb.display(n) for n in best_bfs.visited_order],
                "dfs_path": [e.to_dict(self.kb) for e in best_dfs.path] if best_dfs else [],
                "dfs_nodes_explored": best_dfs.nodes_explored if best_dfs else 0,
                "dfs_visited": [self.kb.display(n) for n in best_dfs.visited_order] if best_dfs else [],
            }
            trace.append(f"BFS found {len(best_bfs.path)}-hop path via part_of / located_in.")
            return self._respond(
                q,
                pq,
                f"{self.kb.display(x)} is located in {self.kb.display(target_node)}.",
                "Multi-hop" if len(best_bfs.path) >= 2 else "Direct",
                "BFS Graph Search (with DFS comparison)",
                tmpl,
                self._evidence_from_edges(best_bfs.path),
                [e.to_dict(self.kb) for e in best_bfs.path],
                trace,
                t0,
                0.95,
                bfs_dfs_comparison=comparison,
            )
        return self._not_found(q, pq, tmpl, trace, t0)

    def _handle_how_connected(self, q: str, m: re.Match, tmpl: str, pq: ProcessedQuestion, trace: List[str], t0: float) -> dict:
        x = normalize_entity(m.group("x") or m.group("x2"))
        y = normalize_entity(m.group("y") or m.group("y2"))
        trace.append(f"Matched template: {tmpl} (start = '{x}', target = '{y}')")
        bfs_res = bfs_search(self.kb, x, y, undirected=False)
        dfs_res = dfs_search(self.kb, x, y, undirected=False)
        if not bfs_res.found:
            bfs_res = bfs_search(self.kb, x, y, undirected=True)
            dfs_res = dfs_search(self.kb, x, y, undirected=True)
        if not bfs_res.found:
            return self._not_found(q, pq, tmpl, trace, t0)

        chain = " -> ".join(
            [self.kb.display(bfs_res.path[0].from_node)]
            + [f"--({e.relation})--> {self.kb.display(e.to_node)}" for e in bfs_res.path]
        )
        comparison = {
            "bfs_path": [e.to_dict(self.kb) for e in bfs_res.path],
            "bfs_nodes_explored": bfs_res.nodes_explored,
            "bfs_visited": [self.kb.display(n) for n in bfs_res.visited_order],
            "dfs_path": [e.to_dict(self.kb) for e in dfs_res.path],
            "dfs_nodes_explored": dfs_res.nodes_explored,
            "dfs_visited": [self.kb.display(n) for n in dfs_res.visited_order],
        }
        trace.append(f"BFS found {len(bfs_res.path)}-hop path ({bfs_res.nodes_explored} nodes explored).")
        return self._respond(
            q,
            pq,
            f"{self.kb.display(x)} connects to {self.kb.display(y)} via: {chain}.",
            "Multi-hop" if len(bfs_res.path) >= 2 else "Direct",
            "BFS Graph Search (with DFS comparison)",
            tmpl,
            self._evidence_from_edges(bfs_res.path),
            [e.to_dict(self.kb) for e in bfs_res.path],
            trace,
            t0,
            0.95,
            bfs_dfs_comparison=comparison,
        )
