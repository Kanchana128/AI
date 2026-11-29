"""Deterministic evaluation harness for RUAS Student Knowledge Hub."""

import csv
import io
import json
from pathlib import Path
from typing import Dict, List, Optional

from kb.extractor import normalize_entity
from kb.knowledge_base import KnowledgeBase
from reasoning.answer_generator import NOT_FOUND_ANSWER
from reasoning.query_engine import QueryEngine

CATEGORIES = ["Direct", "Inferred", "Multi-hop", "Not found"]


def load_test_questions(path: Optional[str] = None) -> List[dict]:
    if path is None:
        path = str(Path(__file__).resolve().parent / "test_questions.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _is_answer_correct(predicted_answer: str, expected_item: dict) -> bool:
    norm_pred = normalize_entity(predicted_answer)
    if expected_item["expected_type"] == "Not found":
        return predicted_answer.strip() == NOT_FOUND_ANSWER
    terms = expected_item.get("expected_terms") or [expected_item["expected_answer"]]
    return all(normalize_entity(term) in norm_pred for term in terms)


def run_evaluation(
    kb: Optional[KnowledgeBase] = None,
    questions_path: Optional[str] = None,
) -> dict:
    """Run core benchmark + separate known_limitation paraphrased questions."""
    if kb is None:
        sample_path = (
            Path(__file__).resolve().parent.parent
            / "sample_docs"
            / "university_handbook.txt"
        )
        text = sample_path.read_text(encoding="utf-8")
        kb = KnowledgeBase.from_text(text, source_name="university_handbook.txt")

    questions = load_test_questions(questions_path)
    engine = QueryEngine(kb)

    results: List[dict] = []
    confusion: Dict[str, Dict[str, int]] = {
        exp: {pred: 0 for pred in CATEGORIES} for exp in CATEGORIES
    }
    by_category: Dict[str, Dict[str, int]] = {
        cat: {"total": 0, "passed": 0} for cat in CATEGORIES
    }

    core_total = 0
    core_passed = 0
    core_incorrect = 0
    core_unanswered = 0
    core_time_ms = 0.0
    tp_answerable = 0
    fp_answerable = 0
    fn_answerable = 0
    tn_unanswerable = 0
    total_unanswerable = 0

    limitation_total = 0
    limitation_passed = 0
    limitation_safe_reject = 0

    for item in questions:
        is_limitation = bool(item.get("known_limitation", False))
        res = engine.answer(item["question"])
        pred_type = res["type"]
        exp_type = item["expected_type"]
        answer_ok = _is_answer_correct(res["answer"], item)
        type_ok = pred_type == exp_type
        passed = answer_ok and type_ok

        if is_limitation:
            limitation_total += 1
            if passed:
                limitation_passed += 1
            if pred_type == "Not found" and res["answer"] == NOT_FOUND_ANSWER:
                limitation_safe_reject += 1
        else:
            core_total += 1
            core_time_ms += res["response_time_ms"]
            if passed:
                core_passed += 1
            elif pred_type == "Not found":
                core_unanswered += 1
            else:
                core_incorrect += 1

            by_category[exp_type]["total"] += 1
            if passed:
                by_category[exp_type]["passed"] += 1

            if exp_type in confusion and pred_type in confusion[exp_type]:
                confusion[exp_type][pred_type] += 1

            if exp_type == "Not found":
                total_unanswerable += 1
                if pred_type == "Not found" and res["answer"] == NOT_FOUND_ANSWER:
                    tn_unanswerable += 1
                else:
                    fp_answerable += 1
            else:
                if pred_type == "Not found":
                    fn_answerable += 1
                elif answer_ok:
                    tp_answerable += 1
                else:
                    fp_answerable += 1

        results.append(
            {
                "id": item["id"],
                "question": item["question"],
                "expected_type": exp_type,
                "predicted_type": pred_type,
                "expected_answer": item["expected_answer"],
                "predicted_answer": res["answer"],
                "method": res["method"],
                "response_time_ms": res["response_time_ms"],
                "answer_ok": answer_ok,
                "type_ok": type_ok,
                "passed": passed,
                "known_limitation": is_limitation,
                "limitation_reason": item.get("limitation_reason", ""),
            }
        )

    accuracy = round((core_passed / core_total) * 100.0, 2) if core_total else 0.0
    precision = (
        round((tp_answerable / (tp_answerable + fp_answerable)) * 100.0, 2)
        if (tp_answerable + fp_answerable)
        else 0.0
    )
    recall = (
        round((tp_answerable / (tp_answerable + fn_answerable)) * 100.0, 2)
        if (tp_answerable + fn_answerable)
        else 0.0
    )
    f1 = (
        round((2 * precision * recall) / (precision + recall), 2)
        if (precision + recall)
        else 0.0
    )
    unanswerable_rate = (
        round((tn_unanswerable / total_unanswerable) * 100.0, 2)
        if total_unanswerable
        else 0.0
    )
    avg_time_ms = round(core_time_ms / core_total, 3) if core_total else 0.0
    kb_stats = kb.stats()

    category_stats = [
        {
            "category": cat,
            "total": by_category[cat]["total"],
            "passed": by_category[cat]["passed"],
            "accuracy": round(
                (by_category[cat]["passed"] / by_category[cat]["total"]) * 100.0, 2
            )
            if by_category[cat]["total"]
            else 0.0,
            "is_limitation_row": False,
        }
        for cat in CATEGORIES
    ]

    limitation_accuracy = (
        round((limitation_passed / limitation_total) * 100.0, 2)
        if limitation_total
        else 0.0
    )
    if limitation_total:
        category_stats.append(
            {
                "category": "known_limitation",
                "total": limitation_total,
                "passed": limitation_passed,
                "safe_rejected": limitation_safe_reject,
                "accuracy": limitation_accuracy,
                "is_limitation_row": True,
            }
        )

    return {
        "metrics": {
            "total_questions": core_total,
            "passed_questions": core_passed,
            "incorrect_questions": core_incorrect,
            "unanswered_questions": core_unanswered,
            "accuracy_percent": accuracy,
            "precision_percent": precision,
            "recall_percent": recall,
            "f1_percent": f1,
            "unanswerable_detection_percent": unanswerable_rate,
            "avg_response_time_ms": avg_time_ms,
            "coverage_percent": kb_stats["coverage_percent"],
            "kb_source": kb_stats["source_name"],
            "known_limitation_total": limitation_total,
            "known_limitation_passed": limitation_passed,
            "known_limitation_safe_rejected": limitation_safe_reject,
        },
        "category_stats": category_stats,
        "confusion_matrix": {
            "labels": CATEGORIES,
            "matrix": [
                [confusion[exp][pred] for pred in CATEGORIES] for exp in CATEGORIES
            ],
        },
        "incorrect_questions": [
            r for r in results if not r.get("known_limitation") and not r["passed"]
        ],
        "unanswered_questions": [
            r
            for r in results
            if not r.get("known_limitation")
            and r["expected_type"] != "Not found"
            and r["predicted_type"] == "Not found"
        ],
        "results": results,
    }


def evaluation_to_csv(eval_report: dict) -> str:
    """Serialize evaluation results and summary metrics to CSV using stdlib csv."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Group",
            "Question",
            "Expected Type",
            "Predicted Type",
            "Expected Answer",
            "Predicted Answer",
            "Method / Rule",
            "Response Time (ms)",
            "Status",
        ]
    )
    for row in eval_report["results"]:
        group = "known_limitation" if row.get("known_limitation") else "core"
        status = (
            "KNOWN_LIMITATION_FAIL"
            if row.get("known_limitation") and not row["passed"]
            else ("PASS" if row["passed"] else "FAIL")
        )
        writer.writerow(
            [
                row["id"],
                group,
                row["question"],
                row["expected_type"],
                row["predicted_type"],
                row["expected_answer"],
                row["predicted_answer"],
                row["method"],
                row["response_time_ms"],
                status,
            ]
        )
    writer.writerow([])
    writer.writerow(["Summary Metric", "Value"])
    for key, val in eval_report["metrics"].items():
        writer.writerow([key, val])
    return buf.getvalue()
