"""Flask application entry point for KnowQ – Rule-Based Document QA System."""

from pathlib import Path
from typing import Dict

from flask import Flask, Response, jsonify, render_template, request

from evaluation.evaluate import evaluation_to_csv, run_evaluation
from kb.knowledge_base import KnowledgeBase
from reasoning.inference import forward_chain
from reasoning.query_engine import QueryEngine
from reasoning.rules import list_rules

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DOC_PATH = BASE_DIR / "sample_docs" / "university_handbook.txt"
MESSY_DOC_PATH = BASE_DIR / "sample_docs" / "messy_notes.txt"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB .txt limit


class AppState:
    """In-memory deterministic state for the active Knowledge Base."""

    def __init__(self) -> None:
        self.kb: KnowledgeBase = self._load_default_kb()
        self.engine: QueryEngine = QueryEngine(self.kb)
        self.last_evaluation: dict = {}

    def _load_default_kb(self) -> KnowledgeBase:
        if SAMPLE_DOC_PATH.exists():
            text = SAMPLE_DOC_PATH.read_text(encoding="utf-8")
            return KnowledgeBase.from_text(text, source_name="university_handbook.txt")
        return KnowledgeBase.from_text("", source_name="Empty")

    def set_document(self, text: str, source_name: str) -> dict:
        self.kb = KnowledgeBase.from_text(text, source_name=source_name)
        self.engine = QueryEngine(self.kb)
        return self.kb_payload()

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
        inferred_edges = [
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
        graph["inferred_edges"] = inferred_edges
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
        }


STATE = AppState()


def _render_page(page: str):
    sample_text = SAMPLE_DOC_PATH.read_text(encoding="utf-8") if SAMPLE_DOC_PATH.exists() else ""
    return render_template(
        "index.html",
        active_page=page,
        initial_kb=STATE.kb_payload(),
        sample_text=sample_text,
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


@app.route("/api/upload", methods=["POST"])
def api_upload():
    text = ""
    source_name = "Pasted Text"

    if "file" in request.files and request.files["file"].filename:
        uploaded = request.files["file"]
        filename = uploaded.filename or "document.txt"
        if not filename.lower().endswith(".txt"):
            return jsonify({"error": "Only .txt files are supported."}), 400
        raw_bytes = uploaded.read()
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1")
        source_name = filename
    else:
        payload: Dict = request.get_json(silent=True) or {}
        text = payload.get("text", "") or request.form.get("text", "")
        source_name = payload.get("source_name", "Pasted Text")

    if not text.strip():
        return jsonify({"error": "Document text is empty. Paste statements or upload a .txt file."}), 400

    return jsonify(STATE.set_document(text, source_name))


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
    payload_data = STATE.set_document(text, source_name)
    payload_data["raw_text"] = text
    return jsonify(payload_data)


@app.route("/api/ask", methods=["POST"])
def api_ask():
    payload = request.get_json(silent=True) or {}
    question = payload.get("question", "")
    result = STATE.engine.answer(question)
    return jsonify(result)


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
