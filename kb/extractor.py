"""Deterministic regex-based statement splitter and triple extractor.

No NLP libraries, tokenizers, stemmers, lemmatizers, POS taggers, or stopword
lists are used. Normalization performs trimming and case-folding only.
"""

from dataclasses import dataclass
import re
from typing import List, Tuple


def normalize_entity(text: str) -> str:
    """Normalize an entity or relation label by trimming and case-folding only."""
    return re.sub(r"\s+", " ", text.strip()).casefold()


@dataclass(frozen=True)
class ExtractedTriple:
    subject: str
    relation: str
    object: str
    subject_display: str
    object_display: str
    source_statement: str
    statement_number: int
    rule_id: str


@dataclass(frozen=True)
class UnparsedStatement:
    statement_number: int
    text: str


@dataclass(frozen=True)
class ExtractionResult:
    statements: List[Tuple[int, str]]
    triples: List[ExtractedTriple]
    unparsed: List[UnparsedStatement]


# Ordered pattern-to-triple rules. More specific patterns come before general ones.
EXTRACTION_RULES: List[Tuple[str, str, re.Pattern]] = [
    (
        "EXT_OFFERED_IN",
        "offered_in",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+is\s+offered\s+in\s+(?:the\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_LOCATED_IN",
        "located_in",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+is\s+located\s+(?:in|at)\s+(?:the\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_PART_OF_1",
        "part_of",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+is\s+(?:a\s+)?part\s+of\s+(?:the\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_PART_OF_2",
        "part_of",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+belongs\s+to\s+(?:the\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_IS_A_ARTICLE",
        "is_a",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+is\s+(?:a|an)\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_IS_A_DIRECT",
        "is_a",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+is\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_TEACHES",
        "teaches",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+teaches\s+(?:(?:a|an|the)\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_REQUIRES",
        "requires",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+requires\s+(?:(?:a|an|the)\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXT_HAS",
        "has",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+has\s+(?:(?:a|an|the)\s+)?(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
]


def split_statements(text: str) -> List[Tuple[int, str]]:
    """Split raw document text into numbered declarative statements using regex."""
    if not text or not text.strip():
        return []
    raw_chunks = re.split(r"(?<=[.!?])\s+|\r?\n+", text.strip())
    statements: List[Tuple[int, str]] = []
    idx = 1
    for chunk in raw_chunks:
        cleaned = chunk.strip()
        if not cleaned:
            continue
        # Ensure clean display while preserving sentence text
        statements.append((idx, cleaned))
        idx += 1
    return statements


def extract_triples(text: str) -> ExtractionResult:
    """Split text into statements and apply pattern-to-triple rules."""
    statements = split_statements(text)
    triples: List[ExtractedTriple] = []
    unparsed: List[UnparsedStatement] = []

    for stmt_num, stmt_text in statements:
        body = re.sub(r"[.!?]+$", "", stmt_text).strip()
        if not body:
            unparsed.append(UnparsedStatement(statement_number=stmt_num, text=stmt_text))
            continue

        matched = False
        for rule_id, relation, pattern in EXTRACTION_RULES:
            m = pattern.match(body)
            if m:
                subj_disp = re.sub(r"\s+", " ", m.group("subj").strip())
                obj_disp = re.sub(r"\s+", " ", m.group("obj").strip())
                subj_norm = normalize_entity(subj_disp)
                obj_norm = normalize_entity(obj_disp)
                if subj_norm and obj_norm:
                    triples.append(
                        ExtractedTriple(
                            subject=subj_norm,
                            relation=relation,
                            object=obj_norm,
                            subject_display=subj_disp,
                            object_display=obj_disp,
                            source_statement=stmt_text,
                            statement_number=stmt_num,
                            rule_id=rule_id,
                        )
                    )
                    matched = True
                    break

        if not matched:
            unparsed.append(UnparsedStatement(statement_number=stmt_num, text=stmt_text))

    return ExtractionResult(statements=statements, triples=triples, unparsed=unparsed)
