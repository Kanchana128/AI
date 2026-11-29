"""Inverted-index search and transparent rule-based fact ranking."""

from dataclasses import dataclass
from typing import List, Optional

from database.db import DatabaseManager
from kb.indexer import tokenize
from reasoning.question_processor import ProcessedQuestion


@dataclass(frozen=True)
class RankedFact:
    fact: dict
    score: float
    matched_keywords: List[str]
    score_breakdown: str


def search_kb_facts(
    db: DatabaseManager,
    pq: ProcessedQuestion,
    category_override: Optional[str] = None,
    include_placeholders: bool = False,
    top_k: int = 5,
) -> List[RankedFact]:
    """Query SQLite inverted index and rank facts using a transparent scoring formula."""
    if not pq.keywords:
        return []

    # First search within classified category; if nothing verified, search across all categories
    target_cat = category_override or (pq.classified_category if pq.category_scores else None)
    candidates = db.query_inverted_index(pq.keywords, category=target_cat)
    if target_cat and not any(not c.get("is_placeholder") for c in candidates):
        candidates = db.query_inverted_index(pq.keywords, category=None)

    ranked: List[RankedFact] = []
    kw_set = set(pq.keywords)

    for row in candidates:
        if row.get("is_placeholder") and not include_placeholders:
            continue

        entity_tokens = set(tokenize(row["entity"]))
        attr_tokens = set(tokenize(row["attribute"]))
        val_tokens = set(tokenize(row["val"]))
        body_tokens = set(tokenize(row["source_statement"]))

        entity_hits = kw_set & entity_tokens
        attr_hits = kw_set & attr_tokens
        val_hits = kw_set & val_tokens
        body_hits = kw_set & body_tokens
        all_hits = sorted(entity_hits | attr_hits | val_hits | body_hits)

        if not all_hits:
            continue

        # Require meaningful specificity so generic single-word overlap doesn't guess
        coverage_ratio = len(all_hits) / max(len(kw_set), 1)
        entity_bonus = 0.35 if entity_hits else 0.0
        attr_bonus = 0.20 if attr_hits else 0.0
        cat_bonus = 0.15 if pq.category_scores and row["category"] == pq.classified_category else 0.0
        verified_bonus = 0.05 if row.get("is_verified_official") else 0.0

        # Score in [0, 1.0]
        raw_score = (0.45 * coverage_ratio) + entity_bonus + attr_bonus + cat_bonus + verified_bonus
        score = round(min(1.0, raw_score), 3)

        # Guard against weak 1-keyword incidental matches on multi-keyword queries
        if len(kw_set) >= 3 and len(all_hits) < 2 and not entity_hits:
            continue
        if len(kw_set) == 2 and len(all_hits) < 2 and not (entity_hits and attr_hits):
            continue

        breakdown = (
            f"coverage={len(all_hits)}/{len(kw_set)} ({coverage_ratio:.2f}), "
            f"entity_hits={sorted(entity_hits)}, attr_hits={sorted(attr_hits)}, "
            f"cat_match={row['category'] == pq.classified_category}"
        )
        ranked.append(
            RankedFact(
                fact=row,
                score=score,
                matched_keywords=all_hits,
                score_breakdown=breakdown,
            )
        )

    ranked.sort(key=lambda r: (-r.score, -len(r.matched_keywords), r.fact["id"]))
    return ranked[:top_k]
