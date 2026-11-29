"""Template-based answer formatting with citations and explainability metadata."""

from typing import Dict, List, Optional


NOT_FOUND_ANSWER = (
    "I could not find sufficient information to answer this question in the current "
    "Knowledge Base. Please upload the relevant official document."
)


def format_indexed_fact_answer(ranked_fact, pq) -> str:
    """Fill a deterministic answer template from a ranked SQLite fact record."""
    f = ranked_fact.fact
    entity = f["entity"]
    attr = f["attribute"]
    val = f["val"]
    if attr and attr.lower() not in ("category / type", "has property"):
        return f"For {entity}, {attr} is {val}."
    return f"{f['source_statement']}"


def build_answer_payload(
    *,
    question: str,
    answer: str,
    qtype: str,
    method: str,
    template_matched: str,
    evidence: List[dict],
    path: List[dict],
    trace: List[str],
    elapsed_ms: float,
    classified_category: str,
    keywords: List[str],
    stopwords_removed: List[str],
    confidence_score: float,
    bfs_dfs_comparison: Optional[dict] = None,
) -> dict:
    """Build standardized answer response with citations, score, and trace."""
    citations = []
    seen_cite = set()
    for ev in evidence:
        doc = ev.get("source_document") or "Knowledge Base"
        page = ev.get("page_number") or 1
        key = (doc, page, ev.get("statement_number", 0))
        if key not in seen_cite:
            seen_cite.add(key)
            citations.append(
                {
                    "source_document": doc,
                    "page_number": page,
                    "statement_number": ev.get("statement_number", 0),
                    "source_statement": ev.get("source_statement", ""),
                }
            )

    supporting_info = [
        f"{ev.get('source_statement', '')} ({ev.get('source_document', 'KB')}, Page {ev.get('page_number', 1)})"
        for ev in evidence
        if ev.get("source_statement")
    ]

    return {
        "question": question,
        "answer": answer,
        "type": qtype,
        "method": method,
        "template_matched": template_matched,
        "classified_category": classified_category,
        "keywords": keywords,
        "stopwords_removed": stopwords_removed,
        "confidence_score": round(confidence_score, 3),
        "supporting_info": supporting_info,
        "citations": citations,
        "evidence": evidence,
        "path": path,
        "bfs_dfs_comparison": bfs_dfs_comparison,
        "reasoning_trace": trace,
        "response_time_ms": round(elapsed_ms, 3),
    }
