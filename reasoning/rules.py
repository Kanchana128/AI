"""Explicit IF-THEN forward-chaining, backward-chaining, and category routing rules."""

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class InferenceRule:
    rule_id: str
    name: str
    formula: str
    description: str
    rule_type: str = "forward_chaining"


INHERITABLE_RELATIONS = ("has", "requires", "offered_in", "part_of", "located_in")

RULES: Dict[str, InferenceRule] = {
    "R1_TRANSITIVE_IS_A": InferenceRule(
        rule_id="R1_TRANSITIVE_IS_A",
        name="Transitive is_a",
        formula="IF (X, is_a, Y) AND (Y, is_a, Z) THEN (X, is_a, Z)",
        description="Forward-chaining taxonomic transitivity across class hierarchies.",
        rule_type="forward_chaining",
    ),
    "R2_PROPERTY_INHERITANCE": InferenceRule(
        rule_id="R2_PROPERTY_INHERITANCE",
        name="Property inheritance via is_a",
        formula=(
            "IF (X, is_a, Y) AND (Y, R, Z) "
            "[R in {has, requires, offered_in, part_of, located_in}] "
            "THEN (X, R, Z)"
        ),
        description="Forward-chaining inheritance of properties from parent classes.",
        rule_type="forward_chaining",
    ),
    "R3_TRANSITIVE_REQUIRES": InferenceRule(
        rule_id="R3_TRANSITIVE_REQUIRES",
        name="Transitive requires",
        formula="IF (X, requires, Y) AND (Y, requires, Z) THEN (X, requires, Z)",
        description="Forward-chaining prerequisite closure across course dependencies.",
        rule_type="forward_chaining",
    ),
    "R4_BACKWARD_GOAL_PROOF": InferenceRule(
        rule_id="R4_BACKWARD_GOAL_PROOF",
        name="Backward-chaining goal verification",
        formula="GOAL (X, R, Z) IF BaseFact(X, R, Z) OR EXISTS Y: (X, is_a|R, Y) AND PROVE(Y, R, Z)",
        description="Goal-driven backward chaining to verify eligibility, taxonomy, or prerequisite conditions.",
        rule_type="backward_chaining",
    ),
    "R5_CATEGORY_ROUTING": InferenceRule(
        rule_id="R5_CATEGORY_ROUTING",
        name="Category-aware inverted-index routing",
        formula="IF question contains category keywords(C) THEN prioritize facts in category(C)",
        description="Routes keyword search and scoring toward the classified RUAS Knowledge Hub category.",
        rule_type="category_routing",
    ),
}


def list_rules() -> List[dict]:
    return [
        {
            "rule_id": r.rule_id,
            "name": r.name,
            "rule_type": r.rule_type,
            "formula": r.formula,
            "description": r.description,
        }
        for r in RULES.values()
    ]
