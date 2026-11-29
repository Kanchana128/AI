"""Flask application entry point for RUAS Student Knowledge Hub (KnowQ)."""

from pathlib import Path
from typing import Dict, List, Optional

from flask import Flask, Response, jsonify, render_template, request

from database.db import DatabaseManager
from evaluation.evaluate import evaluation_to_csv, run_evaluation
from kb.document_processor import process_document_bytes, process_document_text
from kb.extractor import UnparsedStatement
from kb.knowledge_base import KnowledgeBase
from kb.ruas_taxonomy import CATEGORY_NAMES
from reasoning.question_processor import process_question
from reasoning.query_engine import QueryEngine
from reasoning.rules import list_rules
from reasoning.search_engine import search_kb_facts

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DOC_PATH = BASE_DIR / "sample_docs" / "university_handbook.txt"
MESSY_DOC_PATH = BASE_DIR / "sample_docs" / "messy_notes.txt"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB PDF/DOCX/TXT limit


class AppState:
    """SQLite-backed state for RUAS Student Knowledge Hub."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db = DatabaseManager(db_path)
        self.last_evaluation: dict = {}
        self.last_unparsed: List[UnparsedStatement] = []
        self.active_source_name: str = "university_handbook.txt"
        self.active_total_statements: int = 0
        self._bootstrap_initial_data()
        self.kb: KnowledgeBase = self._sync_kb_from_db()
        self.engine: QueryEngine = QueryEngine(self.kb, db=self.db)

    def _bootstrap_initial_data(self) -> None:
        self.db.ensure_placeholders_seeded()
        docs = self.db.list_documents()
        verified_docs = [d for d in docs if d["file_type"] != "system"]
        if not verified_docs and SAMPLE_DOC_PATH.exists():
            text = SAMPLE_DOC_PATH.read_text(encoding="utf-8")
            processed = process_document_text(
                text,
                filename="university_handbook.txt",
                file_type="txt",
                override_category="Academic Regulations",
            )
            self.db.save_document(
                filename=processed.filename,
                file_type=processed.file_type,
                category=processed.category,
                raw_text=processed.raw_text,
                total_pages=processed.total_pages,
                total_statements=processed.total_statements,
                parsed_statements=processed.parsed_statements,
                unparsed_statements=processed.unparsed_statements,
                is_verified_official=True,
                facts=processed.facts,
                replace_same_filename=True,
            )

    def _sync_kb_from_db(self) -> KnowledgeBase:
        facts = self.db.get_all_facts(include_placeholders=False)
        docs = [d for d in self.db.list_documents() if d["file_type"] != "system"]
        if docs:
            latest = docs[0]
            self.active_source_name = latest["filename"]
            total_stmts = sum(int(d["total_statements"]) for d in docs)
        else:
            self.active_source_name = "RUAS Knowledge Hub"
            total_stmts = 0

        kb = KnowledgeBase.from_sqlite_facts(
            facts,
            source_name=self.active_source_name,
            total_statements=self.active_total_statements or total_stmts,
            unparsed=self.last_unparsed,
        )
        return kb

    def refresh_engine(self) -> None:
        self.kb = self._sync_kb_from_db()
        self.engine = QueryEngine(self.kb, db=self.db)

    def set_single_sample(self, text: str, source_name: str) -> dict:
        """Load a sample document cleanly (replacing other user docs for deterministic evaluation)."""
        for d in self.db.list_documents():
            if d["file_type"] != "system":
                self.db.delete_document(int(d["id"]))
        processed = process_document_text(text, filename=source_name, file_type="txt")
        self.last_unparsed = [
            UnparsedStatement(statement_number=u["statement_number"], text=u["text"])
            for u in processed.unparsed
        ]
        self.active_total_statements = processed.total_statements
        self.db.save_document(
            filename=processed.filename,
            file_type=processed.file_type,
            category=processed.category,
            raw_text=processed.raw_text,
            total_pages=processed.total_pages,
            total_statements=processed.total_statements,
            parsed_statements=processed.parsed_statements,
            unparsed_statements=processed.unparsed_statements,
            is_verified_official=True,
            facts=processed.facts,
            replace_same_filename=True,
        )
        self.refresh_engine()
        return self.kb_payload()

    def add_or_replace_document(self, processed, is_verified: bool, replace_existing: bool = True) -> dict:
        self.last_unparsed = [
            UnparsedStatement(statement_number=u["statement_number"], text=u["text"])
            for u in processed.unparsed
        ]
        self.active_total_statements = processed.total_statements
        doc_id = self.db.save_document(
            filename=processed.filename,
            file_type=processed.file_type,
            category=processed.category,
            raw_text=processed.raw_text,
            total_pages=processed.total_pages,
            total_statements=processed.total_statements,
            parsed_statements=processed.parsed_statements,
            unparsed_statements=processed.unparsed_statements,
            is_verified_official=is_verified,
            facts=processed.facts,
            replace_same_filename=replace_existing,
        )
        self.refresh_engine()
        payload = self.kb_payload()
        payload["uploaded_document_id"] = doc_id
        return payload

    def kb_payload(self) -> dict:
        inferred = [
            {
                "subject": self.kb.display(f.subject),
                "subject_id": f.subject,
                "relation": f.relation,
                "object": self.kb.display(f.object),
                "object_id": f.object,
                "rule_id": f.rule_id,
                "rule_name": f.rule_name,
                "derivation": f.derivation_steps(),
            }
            for f in self.engine.store.inferred_facts()
        ]
        graph = self.kb.to_graph_data()
        graph["inferred_edges"] = [
            {
                "id": f"inf{idx + 1}",
                "from": f.subject,
                "to": f.object,
                "label": f.relation,
                "inferred": True,
                "rule_name": f.rule_name,
                "source_statement": f"Inferred via {f.rule_name}",
                "statement_number": 0,
            }
            for idx, f in enumerate(self.engine.store.inferred_facts())
        ]
        return {
            "stats": self.kb.stats(),
            "triples": self.kb.to_triples_list(),
            "inferred_triples": inferred,
            "unparsed": [
                {"statement_number": u.statement_number, "text": u.text}
                for u in self.kb.unparsed
            ],
            "graph": graph,
            "rules": list_rules(),
            "categories": self.db.get_categories_summary(),
            "documents": self.db.list_documents(),
            "index_stats": self.db.get_index_stats(),
        }


STATE = AppState()


def _render_page(page: str):
    sample_text = SAMPLE_DOC_PATH.read_text(encoding="utf-8") if SAMPLE_DOC_PATH.exists() else ""
    return render_template(
        "index.html",
        active_page=page,
        initial_kb=STATE.kb_payload(),
        sample_text=sample_text,
        ruas_categories=CATEGORY_NAMES,
    )


@app.route("/")
@app.route("/upload")
def page_upload():
    return _render_page("upload")


@app.route("/kb")
def page_kb():
    return _render_page("kb")


@app.route("/ask")
def page_ask():
    return _render_page("ask")


@app.route("/evaluate")
def page_evaluate():
    return _render_page("evaluate")


@app.route("/justification")
def page_justification():
    return _render_page("justification")


@app.route("/api/kb", methods=["GET"])
def api_get_kb():
    return jsonify(STATE.kb_payload())


@app.route("/api/categories", methods=["GET"])
def api_categories():
    return jsonify({"categories": STATE.db.get_categories_summary()})


@app.route("/api/documents", methods=["GET"])
def api_list_documents():
    return jsonify({"documents": STATE.db.list_documents(), "index_stats": STATE.db.get_index_stats()})


@app.route("/api/documents/<int:doc_id>", methods=["PUT"])
def api_update_document(doc_id: int):
    payload: Dict = request.get_json(silent=True) or {}
    existing = STATE.db.get_document(doc_id)
    if not existing:
        return jsonify({"error": "Document not found."}), 404

    new_text = payload.get("text", existing["raw_text"])
    new_filename = payload.get("filename", existing["filename"])
    new_category = payload.get("category", existing["category"])
    is_verified = payload.get("is_verified_official", bool(existing["is_verified_official"]))

    if not new_text.strip():
        return jsonify({"error": "Document content cannot be empty."}), 400

    processed = process_document_text(
        new_text,
        filename=new_filename,
        file_type=existing["file_type"],
        override_category=new_category,
    )
    STATE.last_unparsed = [
        UnparsedStatement(statement_number=u["statement_number"], text=u["text"])
        for u in processed.unparsed
    ]
    STATE.active_total_statements = processed.total_statements
    STATE.db.update_document(
        doc_id=doc_id,
        filename=new_filename,
        category=processed.category,
        raw_text=processed.raw_text,
        total_pages=processed.total_pages,
        total_statements=processed.total_statements,
        parsed_statements=processed.parsed_statements,
        unparsed_statements=processed.unparsed_statements,
        is_verified_official=bool(is_verified),
        facts=processed.facts,
    )
    STATE.refresh_engine()
    return jsonify(STATE.kb_payload())


@app.route("/api/documents/<int:doc_id>", methods=["DELETE"])
def api_delete_document(doc_id: int):
    existing = STATE.db.get_document(doc_id)
    if not existing:
        return jsonify({"error": "Document not found."}), 404
    if existing["file_type"] == "system":
        return jsonify({"error": "System placeholders cannot be deleted directly."}), 400
    STATE.db.delete_document(doc_id)
    STATE.active_total_statements = 0
    STATE.last_unparsed = []
    STATE.refresh_engine()
    return jsonify(STATE.kb_payload())


@app.route("/api/upload", methods=["POST"])
def api_upload():
    category = request.form.get("category") or "Auto-detect"
    is_verified = str(request.form.get("is_verified_official", "true")).lower() in ("true", "1", "yes", "on")

    if "file" in request.files and request.files["file"].filename:
        uploaded = request.files["file"]
        filename = uploaded.filename or "document.txt"
        lower = filename.lower()
        if not (lower.endswith(".txt") or lower.endswith(".pdf") or lower.endswith(".docx")):
            return jsonify({"error": "Only .pdf, .docx, and .txt files are supported."}), 400
        raw_bytes = uploaded.read()
        if not raw_bytes:
            return jsonify({"error": "Uploaded file is empty."}), 400
        try:
            processed = process_document_bytes(raw_bytes, filename, override_category=category)
        except Exception as exc:
            return jsonify({"error": f"Failed to extract text from {filename}: {exc}"}), 400
        if not processed.raw_text.strip():
            return jsonify({"error": f"No extractable text found in {filename}."}), 400
        return jsonify(STATE.add_or_replace_document(processed, is_verified=is_verified))

    payload: Dict = request.get_json(silent=True) or {}
    text = payload.get("text", "") or request.form.get("text", "")
    source_name = payload.get("source_name", "Pasted Text")
    category = payload.get("category", category)
    is_verified = bool(payload.get("is_verified_official", True))

    if not text.strip():
        return jsonify({"error": "Document text is empty. Paste statements or upload a PDF, DOCX, or TXT file."}), 400

    processed = process_document_text(text, filename=source_name, file_type="txt", override_category=category)
    return jsonify(STATE.add_or_replace_document(processed, is_verified=is_verified))


@app.route("/api/load-sample", methods=["POST"])
def api_load_sample():
    payload = request.get_json(silent=True) or {}
    sample_name = payload.get("sample", "university_handbook.txt")
    if sample_name == "messy_notes.txt":
        target = MESSY_DOC_PATH
        source_name = "messy_notes.txt"
    else:
        target = SAMPLE_DOC_PATH
        source_name = "university_handbook.txt"

    if not target.exists():
        return jsonify({"error": f"Sample file {source_name} not found."}), 404
    text = target.read_text(encoding="utf-8")
    payload_data = STATE.set_single_sample(text, source_name)
    payload_data["raw_text"] = text
    return jsonify(payload_data)


@app.route("/api/search", methods=["GET"])
def api_search():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "").strip() or None
    include_ph = request.args.get("include_placeholders", "true").lower() == "true"
    pq = process_question(q)
    ranked = search_kb_facts(STATE.db, pq, category_override=cat, include_placeholders=include_ph, top_k=20)
    return jsonify(
        {
            "query": q,
            "keywords": pq.keywords,
            "classified_category": pq.classified_category,
            "results": [
                {
                    **r.fact,
                    "match_score": r.score,
                    "matched_keywords": r.matched_keywords,
                    "score_breakdown": r.score_breakdown,
                }
                for r in ranked
            ],
        }
    )


@app.route("/api/ask", methods=["POST"])
def api_ask():
    payload = request.get_json(silent=True) or {}
    question = payload.get("question", "")
    result = STATE.engine.answer(question)
    STATE.db.log_search(
        question=question,
        classified_category=result.get("classified_category", "Academic Regulations"),
        answer_type=result.get("type", "Not found"),
        matched_count=len(result.get("evidence", [])),
        confidence_score=float(result.get("confidence_score", 0.0)),
        response_time_ms=float(result.get("response_time_ms", 0.0)),
    )
    return jsonify(result)


@app.route("/api/history", methods=["GET", "DELETE"])
def api_history():
    if request.method == "DELETE":
        STATE.db.clear_search_history()
        return jsonify({"history": []})
    return jsonify({"history": STATE.db.get_search_history()})


@app.route("/api/evaluate", methods=["POST", "GET"])
def api_evaluate():
    payload = request.get_json(silent=True) or {}
    use_current = bool(payload.get("use_current_kb", False))
    kb_to_eval = STATE.kb if use_current else None
    report = run_evaluation(kb=kb_to_eval)
    STATE.last_evaluation = report
    return jsonify(report)


@app.route("/api/evaluate/csv", methods=["GET"])
def api_evaluate_csv():
    report = STATE.last_evaluation or run_evaluation()
    csv_text = evaluation_to_csv(report)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=knowq_evaluation_report.csv"},
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
