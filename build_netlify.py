"""Build a standalone static Netlify bundle in ./dist using Python stdlib only.

Does not modify or break the Flask backend; reuses the exact KB, reasoning,
and evaluation modules to precompute initial static payloads and sample texts.
"""

import json
from pathlib import Path
import re
import shutil

from evaluation.evaluate import load_test_questions, run_evaluation
from kb.knowledge_base import KnowledgeBase
from kb.ruas_taxonomy import RUAS_CATEGORIES
from reasoning.query_engine import QueryEngine
from reasoning.rules import list_rules

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
SAMPLE_PATH = ROOT / "sample_docs" / "university_handbook.txt"
MESSY_PATH = ROOT / "sample_docs" / "messy_notes.txt"
TEMPLATE_PATH = ROOT / "templates" / "index.html"


def build_kb_payload(kb: KnowledgeBase) -> dict:
    engine = QueryEngine(kb)
    inferred = [
        {
            "subject": kb.display(f.subject),
            "subject_id": f.subject,
            "relation": f.relation,
            "object": kb.display(f.object),
            "object_id": f.object,
            "rule_id": f.rule_id,
            "rule_name": f.rule_name,
            "derivation": f.derivation_steps(),
        }
        for f in engine.store.inferred_facts()
    ]
    graph = kb.to_graph_data()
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
        for idx, f in enumerate(engine.store.inferred_facts())
    ]
    return {
        "stats": kb.stats(),
        "triples": kb.to_triples_list(),
        "inferred_triples": inferred,
        "unparsed": [
            {"statement_number": u.statement_number, "text": u.text}
            for u in kb.unparsed
        ],
        "graph": graph,
        "rules": list_rules(),
        "categories": [
            {
                "name": c["name"],
                "description": c["description"],
                "display_order": idx,
                "verified_facts": 0,
                "placeholder_facts": 0,
            }
            for idx, c in enumerate(RUAS_CATEGORIES, 1)
        ],
        "documents": [
            {
                "id": 1,
                "filename": kb.source_name,
                "file_type": "txt",
                "category": "Academic Regulations",
                "page_count": 1,
                "fact_count": len(kb.triples),
                "is_verified_official": True,
                "is_placeholder": False,
                "raw_text": "",
            }
        ],
        "index_stats": {
            "documents": 1,
            "verified_facts": len(kb.triples),
            "placeholder_facts": 0,
            "keywords": len(kb.entities),
            "inverted_index_entries": len(kb.triples),
        },
    }


def html_escape_textarea(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_static_html(initial_kb: dict, sample_text: str) -> str:
    raw = TEMPLATE_PATH.read_text(encoding="utf-8")

    # Strip Jinja variable setup line
    raw = re.sub(r"\{%\s*set\s+current_view\s*=.*?%\}\r?\n?", "", raw)

    # Resolve url_for('static', filename='...') -> /static/...
    raw = re.sub(
        r"\{\{\s*url_for\('static',\s*filename='([^']+)'\)\s*\}\}",
        r"/static/\1",
        raw,
    )

    # Active page defaults to 'home' on static index.html (app.js handles SPA paths)
    raw = raw.replace("{% if current_view == 'home' %}active{% endif %}", "active")
    raw = re.sub(r"\{%\s*if\s+current_view\s*==\s*'[^']+'\s*%\}active\{%\s*endif\s*%\}", "", raw)

    # Replace template scalar expressions with initial handbook values
    stats = initial_kb["stats"]
    replacements = {
        "{{ initial_kb.stats.source_name }}": stats["source_name"],
        "{{ initial_kb.stats.triples }}": str(stats["triples"]),
        "{{ initial_kb.stats.statements }}": str(stats["statements"]),
        "{{ initial_kb.stats.entities }}": str(stats["entities"]),
        "{{ initial_kb.stats.unparsed }}": str(stats["unparsed"]),
        "{{ initial_kb.stats.coverage_percent }}": str(stats["coverage_percent"]),
        "{{ initial_kb.stats.relations }}": str(stats["relations"]),
        "{{ initial_kb.triples|length }}": str(len(initial_kb["triples"])),
        "{{ initial_kb.inferred_triples|length }}": str(len(initial_kb["inferred_triples"])),
        "{{ initial_kb.unparsed|length }}": str(len(initial_kb["unparsed"])),
        "{{ sample_text }}": html_escape_textarea(sample_text),
        "{{ initial_kb | tojson }}": json.dumps(initial_kb),
    }
    for key, val in replacements.items():
        raw = raw.replace(key, val)

    # Inject static-mode bootstrap + client adapter right before charts.js
    adapter_tag = (
        '<script>window.KNOWQ_STATIC_MODE = true;</script>\n'
        '  <script src="/static/js/netlify_adapter.js?v=7"></script>\n  '
    )
    raw = re.sub(
        r'<script src="/static/js/charts\.js(?:\?v=\d+)?"></script>',
        adapter_tag + r'<script src="/static/js/charts.js?v=7"></script>',
        raw,
    )
    return raw


def main() -> None:
    DIST.mkdir(parents=True, exist_ok=True)

    # Copy static assets safely (dirs_exist_ok avoids Windows/OneDrive rmtree locks)
    shutil.copytree(ROOT / "static", DIST / "static", dirs_exist_ok=True)

    # Build initial KB and export static JSON datasets
    sample_text = SAMPLE_PATH.read_text(encoding="utf-8")
    messy_text = MESSY_PATH.read_text(encoding="utf-8")
    handbook_kb = KnowledgeBase.from_text(sample_text, source_name="university_handbook.txt")
    initial_payload = build_kb_payload(handbook_kb)
    test_questions = load_test_questions()
    eval_report = run_evaluation(handbook_kb)

    data_dir = DIST / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "samples.json").write_text(
        json.dumps(
            {
                "university_handbook.txt": sample_text,
                "messy_notes.txt": messy_text,
            }
        ),
        encoding="utf-8",
    )
    (data_dir / "test_questions.json").write_text(
        json.dumps(test_questions), encoding="utf-8"
    )
    (data_dir / "default_eval.json").write_text(
        json.dumps(eval_report), encoding="utf-8"
    )

    # Write static index.html
    html = render_static_html(initial_payload, sample_text)
    (DIST / "index.html").write_text(html, encoding="utf-8")
    print(f"Built Netlify static bundle in {DIST} ({len(html)} bytes index.html)")


if __name__ == "__main__":
    main()
