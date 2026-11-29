"""Deterministic string preprocessing, stopword removal, and inverted indexing.

Uses pure Python string operations and a predefined stopword set.
No NLP libraries, embeddings, or learned models are used.
"""

import re
from typing import Dict, List, Set, Tuple

from kb.ruas_taxonomy import RUAS_CATEGORIES

# Predefined stopword list (basic function words removed before keyword matching)
STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
    "could", "did", "do", "does", "for", "from", "had", "has", "have", "he",
    "her", "his", "how", "i", "if", "in", "into", "is", "it", "its", "may",
    "me", "might", "my", "no", "not", "of", "on", "or", "our", "out", "shall",
    "she", "should", "so", "some", "such", "tell", "than", "that", "the",
    "their", "them", "then", "there", "these", "they", "this", "those", "to",
    "us", "was", "we", "were", "what", "when", "where", "which", "who",
    "whom", "whose", "why", "will", "with", "would", "you", "your",
}


def preprocess_text(text: str) -> str:
    """Basic string normalization: trim whitespace and casefold."""
    return re.sub(r"\s+", " ", (text or "").strip()).casefold()


def tokenize(text: str) -> List[str]:
    """Simple alphanumeric tokenization using basic regex splitting."""
    return re.findall(r"[a-z0-9]+", preprocess_text(text))


def extract_keywords(text: str) -> Tuple[List[str], List[str]]:
    """Return (keywords, removed_stopwords) using the predefined STOPWORDS list."""
    tokens = tokenize(text)
    keywords: List[str] = []
    removed: List[str] = []
    seen: Set[str] = set()
    for tok in tokens:
        if tok in STOPWORDS:
            if tok not in removed:
                removed.append(tok)
            continue
        if tok not in seen:
            seen.add(tok)
            keywords.append(tok)
    return keywords, removed


def classify_category(text: str, default_category: str = "Academic Regulations") -> Tuple[str, Dict[str, int]]:
    """Classify text or question into one of the 12 RUAS categories via keyword matching."""
    norm = preprocess_text(text)
    tokens = set(tokenize(text))
    scores: Dict[str, int] = {}

    for cat in RUAS_CATEGORIES:
        cat_name = str(cat["name"])
        cat_kws = list(cat["keywords"])
        score = 0
        for kw in cat_kws:
            if " " in kw:
                if kw in norm:
                    score += 2
            elif kw in tokens:
                score += 1
        if cat_name.casefold() in norm:
            score += 3
        if score > 0:
            scores[cat_name] = score

    if not scores:
        return default_category, {}
    best = max(scores.items(), key=lambda item: (item[1], -len(item[0])))[0]
    return best, scores
