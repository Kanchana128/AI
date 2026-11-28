"""Explicit IF-THEN forward-chaining inference rules for KnowQ."""

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class InferenceRule:
    rule_id: str
    name: str
    formula: str
    description: str


INHERITABLE_RELATIONS = ("has", "requires", "offered_in", "part_of", "located_in")

RULES: Dict[str, InferenceRule] = {
    "R1_TRANSITIVE_IS_A": InferenceRule(
        rule_id="R1_TRANSITIVE_IS_A",
        name="Transitive is_a",
        formula="IF (X, is_a, Y) AND (Y, is_a, Z) THEN (X, is_a, Z)",
        description="Taxonomic transitivity: if X is a kind of Y and Y is a kind of Z, then X is a kind of Z.",
    ),
    "R2_PROPERTY_INHERITANCE": InferenceRule(
        rule_id="R2_PROPERTY_INHERITANCE",
        name="Property inheritance via is_a",
        formula=(
            "IF (X, is_a, Y) AND (Y, R, Z) "
            "[R in {has, requires, offered_in, part_of, located_in}] "
            "THEN (X, R, Z)"
        ),
        description="Class inheritance: an instance or subclass X inherits properties of its superclass Y.",
    ),
    "R3_TRANSITIVE_REQUIRES": InferenceRule(
        rule_id="R3_TRANSITIVE_REQUIRES",
        name="Transitive requires",
        formula="IF (X, requires, Y) AND (Y, requires, Z) THEN (X, requires, Z)",
        description="Prerequisite transitivity: if X requires Y and Y requires Z, then X transitively requires Z.",
    ),
}


def list_rules() -> List[dict]:
    return [
        {
            "rule_id": r.rule_id,
            "name": r.name,
            "formula": r.formula,
            "description": r.description,
        }
        for r in RULES.values()
    ]
