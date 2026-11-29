# RUAS Student Knowledge Hub (KnowQ)

**Course:** AID201A Artificial Intelligence — Ramaiah University of Applied Sciences (RUAS)

RUAS Student Knowledge Hub is an AI-based, **zero-NLP, zero-RAG** Document Question Answering and Knowledge Representation system. Students and faculty can upload `.pdf`, `.docx`, or `.txt` documents, organize verified university rules across **12 RUAS Knowledge Categories**, inspect the directed Knowledge Graph, and ask questions answered strictly via classical AI techniques.

## Strict AI Constraints (No NLP / No RAG)

This system contains **zero** Large Language Models, LangChain, LlamaIndex, vector databases, embedding models, semantic similarity search, or external AI APIs. Instead, it implements classical symbolic AI:

1. **Knowledge Representation**: Directed labelled graph (`outgoing` / `incoming` adjacency dicts) + Entity-Attribute-Value (`entity`, `attribute`, `val`) & triple representation persisted in SQLite.
2. **Multi-Format Document Ingestion**: Regex + section-heading extraction across `.pdf` (`pdfplumber`), `.docx` (`python-docx`), and `.txt` / pasted text with page-number tracking and duplicate replacement.
3. **Rule-Based Preprocessing & Question Classification**: Lowercasing, punctuation cleanup, deterministic tokenization, predefined stopword removal (`kb/indexer.py`), and keyword-triggered classification across 12 RUAS categories.
4. **Inverted Indexing & Fact Scoring**: Token-level `keyword_dictionary` and weighted `inverted_index` (`entity: 3.0`, `attribute: 2.5`, `value: 2.0`, `category: 1.5`, `section: 1.5`, `body: 1.0`).
5. **Symbolic Reasoning**:
   - **Forward Chaining**: `R1_TRANSITIVE_IS_A`, `R2_PROPERTY_INHERITANCE`, `R3_TRANSITIVE_REQUIRES`
   - **Backward Chaining**: `R4_BACKWARD_GOAL_PROOF` (goal-driven proof verification for `Is X a Y?`, `Does X require Y?`, etc.)
   - **Graph Search (BFS / DFS Comparison)**: Multi-hop path discovery across `requires` and `part_of -> located_in` chains
6. **Template-Based Answer Generation & Epistemic Guard**: Deterministic replies with source document + page citations, or the exact fallback:
   > *"I could not find sufficient information to answer this question in the current Knowledge Base. Please upload the relevant official document."*

## 12 RUAS Knowledge Categories

1. Academic Regulations
2. Attendance Requirements
3. Examination Guidelines
4. Internal Assessments
5. Assignment Guidelines
6. Academic Calendar
7. Library Regulations
8. Placement Guidelines
9. Internship Information
10. Scholarship Information
11. Campus Facilities
12. Student Services

Unverified policies are stored strictly as marked **placeholder** entries and never invented.

## Folder Structure

```text
├── app.py                              # Flask backend & REST APIs (Upload, CRUD, Search, Ask, Eval)
├── database/
│   └── db.py                           # DatabaseManager & SQLite schema (ruas_kb.db)
├── kb/
│   ├── document_processor.py           # PDF (pdfplumber), DOCX (python-docx), TXT extractor
│   ├── extractor.py                    # Regex triple extractor & normalization
│   ├── indexer.py                      # Tokenizer, stopword filter & category classifier
│   ├── knowledge_base.py               # Graph store & SQLite hydration
│   └── ruas_taxonomy.py                # 12 RUAS categories & unverified placeholders
├── reasoning/
│   ├── answer_generator.py             # Template formatter, citations & NOT_FOUND guard
│   ├── inference.py                    # Forward chaining, backward chaining, BFS/DFS
│   ├── query_engine.py                 # Hybrid symbolic QA router
│   ├── question_processor.py           # Intent detection, stopword stripping & category classifier
│   ├── rules.py                        # Explicit IF-THEN & backward/routing rules
│   └── search_engine.py                # SQLite inverted-index search & ranking
├── evaluation/
│   ├── test_questions.json             # 30 core benchmark questions + 6 known limitations
│   └── evaluate.py                     # Metrics, confusion matrix, diagnostic lists, CSV export
├── templates/index.html                # Preserved Notion/GitBook/Slab multi-view UI
├── static/                             # CSS, SVG graph visualizer, charts, and frontend JS
└── tests/test_knowq.py                 # Unit & integration test suite (unittest)
```

## SQLite Database Schema (`database/ruas_kb.db`)

- `categories(id, name, description, display_order)`
- `documents(id, filename, file_type, category, raw_text, total_pages, total_statements, parsed_statements, unparsed_statements, is_verified_official, is_placeholder, created_at, updated_at)`
- `facts(id, document_id, category, entity, attribute, val, subject, relation, object, subject_display, object_display, source_statement, statement_number, page_number, section_heading, rule_id, is_placeholder)`
- `keyword_dictionary(keyword, fact_freq)`
- `inverted_index(keyword, fact_id, weight, field)`
- `rules(rule_id, name, description, formula, priority)`
- `search_history(id, question, classified_category, answer_type, matched_count, confidence_score, response_time_ms, created_at)`

## Installation & Running

1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the Flask server:
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.
3. Run unit & integration tests:
   ```bash
   python -m unittest discover -s tests -v
   ```
4. Build static Netlify bundle (optional):
   ```bash
   python build_netlify.py
   ```
