"""Rule-based question preprocessing, tokenization, stopword removal, and classification."""

from dataclasses import dataclass
from typing import Dict, List

from kb.indexer import classify_category, extract_keywords, preprocess_text, tokenize


@dataclass(frozen=True)
class ProcessedQuestion:
    raw: str
    normalized: str
    tokens: List[str]
    keywords: List[str]
    stopwords_removed: List[str]
    classified_category: str
    category_scores: Dict[str, int]
    intent: str


def detect_intent(normalized: str) -> str:
    """Classify question intent using deterministic keyword/prefix rules."""
    if normalized.startswith("is ") or normalized.startswith("does ") or "eligible" in normalized:
        return "verification_or_eligibility"
    if "prerequisite" in normalized or "connected" in normalized or "path" in normalized:
        return "multi_hop_search"
    if "deadline" in normalized or "last date" in normalized:
        return "deadline_lookup"
    if "minimum" in normalized or "maximum" in normalized or "percentage" in normalized:
        return "threshold_rule"
    if normalized.startswith("list all"):
        return "category_listing"
    if normalized.startswith("what is ") or normalized.startswith("who ") or normalized.startswith("where "):
        return "direct_fact_lookup"
    return "keyword_fact_retrieval"


def process_question(question: str) -> ProcessedQuestion:
    """Preprocess question, remove predefined stopwords, extract keywords, and classify."""
    norm = preprocess_text(question)
    tokens = tokenize(norm)
    keywords, removed = extract_keywords(norm)
    category, cat_scores = classify_category(norm)
    intent = detect_intent(norm)
    return ProcessedQuestion(
        raw=question,
        normalized=norm,
        tokens=tokens,
        keywords=keywords,
        stopwords_removed=removed,
        classified_category=category,
        category_scores=cat_scores,
        intent=intent,
    )
