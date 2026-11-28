"""Comprehensive unittest suite for KnowQ."""

import io
from pathlib import Path
import unittest

from app import app
from evaluation.evaluate import evaluation_to_csv, run_evaluation
from kb.extractor import extract_triples, normalize_entity, split_statements
from kb.knowledge_base import KnowledgeBase
from reasoning.inference import bfs_search, dfs_search, forward_chain
from reasoning.query_engine import NOT_FOUND_ANSWER, QueryEngine

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "sample_docs" / "university_handbook.txt"
MESSY_PATH = Path(__file__).resolve().parent.parent / "sample_docs" / "messy_notes.txt"


class TestExtractorAndKB(unittest.TestCase):
    def test_normalization_trim_and_casefold_only(self) -> None:
        self.assertEqual(normalize_entity("  Dr Padma  "), "dr padma")
        self.assertEqual(normalize_entity("AID201A"), "aid201a")

    def test_statement_splitting_and_unparsed_reporting(self) -> None:
        doc = (
            "AID201A is a course.\n"
            "Students enjoy attending this lecture very much.\n"
            "Dr Padma teaches AID201A."
        )
        stmts = split_statements(doc)
        self.assertEqual(len(stmts), 3)
        res = extract_triples(doc)
        self.assertEqual(len(res.triples), 2)
        self.assertEqual(len(res.unparsed), 1)
        self.assertEqual(res.unparsed[0].statement_number, 2)
        self.assertIn("Students enjoy", res.unparsed[0].text)

    def test_messy_notes_has_unparsed_and_sub_100_coverage(self) -> None:
        kb = KnowledgeBase.from_text(
            MESSY_PATH.read_text(encoding="utf-8"), source_name="messy_notes.txt"
        )
        stats = kb.stats()
        self.assertEqual(stats["statements"], 25)
        self.assertEqual(stats["unparsed"], 6)
        self.assertLess(stats["coverage_percent"], 100.0)
        self.assertEqual(stats["coverage_percent"], 76.0)

    def test_all_seven_relations_and_node_types(self) -> None:
        doc = (
            "AID201A is a course. "
            "Dr Padma teaches AID201A. "
            "AID201A requires Programming. "
            "AID201A is offered in semester 3. "
            "AID201A is part of Computer Science. "
            "Computer Science is located in Block B. "
            "A course has a syllabus."
        )
        kb = KnowledgeBase.from_text(doc, source_name="test.txt")
        self.assertEqual(len(kb.triples), 7)
        self.assertEqual(
            kb.relations,
            {"is_a", "teaches", "requires", "offered_in", "part_of", "located_in", "has"},
        )
        self.assertIsNotNone(kb.find_triple("aid201a", "requires", "programming"))
        graph = kb.to_graph_data()
        node_types = {n["id"]: n["node_type"] for n in graph["nodes"]}
        self.assertEqual(node_types["aid201a"], "course")
        self.assertEqual(node_types["dr padma"], "person")
        self.assertEqual(node_types["block b"], "place/semester")
        self.assertEqual(node_types["semester 3"], "place/semester")


class TestInferenceAndSearch(unittest.TestCase):
    def setUp(self) -> None:
        self.kb = KnowledgeBase.from_text(
            SAMPLE_PATH.read_text(encoding="utf-8"), source_name="university_handbook.txt"
        )
        self.store = forward_chain(self.kb)

    def test_transitive_is_a(self) -> None:
        fact = self.store.get("aid201a", "is_a", "academic unit")
        self.assertIsNotNone(fact)
        self.assertTrue(fact.inferred)
        self.assertEqual(fact.rule_name, "Transitive is_a")
        base_ev = fact.flatten_base_evidence()
        self.assertEqual(len(base_ev), 3)

    def test_property_inheritance_via_is_a(self) -> None:
        fact = self.store.get("aid201a", "has", "exam")
        self.assertIsNotNone(fact)
        self.assertTrue(fact.inferred)
        self.assertEqual(fact.rule_name, "Property inheritance via is_a")

    def test_transitive_requires(self) -> None:
        fact = self.store.get("deep learning", "requires", "logic")
        self.assertIsNotNone(fact)
        self.assertTrue(fact.inferred)
        self.assertEqual(fact.rule_name, "Transitive requires")

    def test_bfs_and_dfs_comparison(self) -> None:
        bfs_res = bfs_search(self.kb, "aid201a", "ramaiah university", allowed_relations={"part_of"})
        dfs_res = dfs_search(self.kb, "aid201a", "ramaiah university", allowed_relations={"part_of"})
        self.assertTrue(bfs_res.found)
        self.assertTrue(dfs_res.found)
        self.assertEqual(len(bfs_res.path), 2)
        self.assertEqual(bfs_res.path[-1].to_node, "ramaiah university")


class TestQueryEngineAndEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        self.kb = KnowledgeBase.from_text(
            SAMPLE_PATH.read_text(encoding="utf-8"), source_name="university_handbook.txt"
        )
        self.engine = QueryEngine(self.kb)

    def test_required_question_templates(self) -> None:
        q1 = self.engine.answer("What is AID201A?")
        self.assertEqual(q1["type"], "Direct")
        self.assertIn("course", q1["answer"].lower())

        q2 = self.engine.answer("Who teaches AID201A?")
        self.assertEqual(q2["type"], "Direct")
        self.assertIn("dr padma", q2["answer"].lower())

        q3 = self.engine.answer("What does AID201A require?")
        self.assertEqual(q3["type"], "Direct")
        self.assertIn("programming", q3["answer"].lower())

        q4 = self.engine.answer("Is AID201A a subject?")
        self.assertEqual(q4["type"], "Inferred")
        self.assertIn("yes", q4["answer"].lower())

        q5 = self.engine.answer("List all subject")
        self.assertEqual(q5["type"], "Inferred")
        self.assertIn("aid201a", q5["answer"].lower())
        self.assertIn("mathematics", q5["answer"].lower())

        q6 = self.engine.answer("What are all prerequisites of AID201A?")
        self.assertEqual(q6["type"], "Multi-hop")
        self.assertGreaterEqual(len(q6["path"]), 2)
        self.assertIsNotNone(q6["bfs_dfs_comparison"])

        q7 = self.engine.answer("In which semester is AID201A offered?")
        self.assertEqual(q7["type"], "Direct")
        self.assertIn("semester 3", q7["answer"].lower())

        q8 = self.engine.answer("Which courses does Dr Padma teach?")
        self.assertEqual(q8["type"], "Direct")
        self.assertIn("aid201a", q8["answer"].lower())
        self.assertIn("machine learning", q8["answer"].lower())

    def test_unanswerable_and_paraphrase_never_guess(self) -> None:
        res = self.engine.answer("Who teaches Quantum Computing?")
        self.assertEqual(res["type"], "Not found")
        self.assertEqual(res["answer"], NOT_FOUND_ANSWER)

        para = self.engine.answer("Who instructs AID201A?")
        self.assertEqual(para["type"], "Not found")
        self.assertEqual(para["answer"], NOT_FOUND_ANSWER)

    def test_evaluation_with_known_limitation_row(self) -> None:
        report = run_evaluation(self.kb)
        metrics = report["metrics"]
        self.assertEqual(metrics["total_questions"], 30)
        self.assertEqual(metrics["passed_questions"], 30)
        self.assertEqual(metrics["accuracy_percent"], 100.0)
        self.assertEqual(metrics["known_limitation_total"], 6)
        self.assertEqual(metrics["known_limitation_passed"], 0)
        self.assertEqual(metrics["known_limitation_safe_rejected"], 6)
        self.assertEqual(len(report["results"]), 36)
        limitation_rows = [c for c in report["category_stats"] if c["category"] == "known_limitation"]
        self.assertEqual(len(limitation_rows), 1)
        csv_output = evaluation_to_csv(report)
        self.assertIn("known_limitation", csv_output)


class TestFlaskAppRoutes(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app.test_client()

    def test_pages_render(self) -> None:
        for route in ["/", "/upload", "/kb", "/ask", "/evaluate", "/justification"]:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200)

    def test_upload_txt_and_load_messy_sample(self) -> None:
        content = b"CS101 is a course.\nDr Alice teaches CS101.\n"
        resp = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(content), "mini.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["stats"]["triples"], 2)

        messy = self.client.post("/api/load-sample", json={"sample": "messy_notes.txt"})
        self.assertEqual(messy.status_code, 200)
        self.assertEqual(messy.get_json()["stats"]["unparsed"], 6)

        restore = self.client.post("/api/load-sample", json={"sample": "university_handbook.txt"})
        self.assertEqual(restore.status_code, 200)

    def test_evaluate_endpoints(self) -> None:
        eval_resp = self.client.post("/api/evaluate")
        self.assertEqual(eval_resp.status_code, 200)
        self.assertEqual(eval_resp.get_json()["metrics"]["accuracy_percent"], 100.0)

        csv_resp = self.client.get("/api/evaluate/csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.content_type)


if __name__ == "__main__":
    unittest.main()
