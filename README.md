# KnowQ – Rule-Based Document Question Answering System

**Course:** AID201A Artificial Intelligence — Ramaiah University of Applied Sciences

KnowQ is a **fully deterministic, explainable, offline** Document Question Answering system built strictly with Knowledge Representation, Rule-Based Forward Chaining, and Graph Search (BFS & DFS) — with **zero** NLP libraries, embeddings, RAG, LLMs, TF-IDF, stemming, lemmatization, stopword lists, or word-overlap similarity scoring.

## Folder Structure

```text
├── app.py                              # Flask web server & REST APIs
├── kb/
│   ├── extractor.py                    # Regex statement splitter & pattern-to-triple extractor
│   └── knowledge_base.py               # Directed labelled graph + ordered triple store
├── reasoning/
│   ├── rules.py                        # Explicit IF-THEN inference rules
│   ├── inference.py                    # Forward-chaining engine + BFS / DFS graph search
│   └── query_engine.py                 # Regex question templates & deterministic answer generator
├── evaluation/
│   ├── test_questions.json             # 30 benchmark questions (10 Direct, 8 Inferred, 6 Multi-hop, 6 Unanswerable)
│   └── evaluate.py                     # Evaluation metrics, confusion matrix, CSV export
├── sample_docs/
│   └── university_handbook.txt         # Controlled declarative university handbook facts
├── templates/
│   └── index.html                      # Multi-page responsive UI (Light/Dark theme)
├── static/
│   ├── css/style.css                   # Responsive styling & theme tokens
│   └── js/
│       ├── graph.js                    # Offline interactive SVG directed labelled graph
│       └── app.js                      # UI controller
├── tests/
│   └── test_knowq.py                   # Unit & integration tests (unittest)
└── README.md
```

## Implemented Reasoning Methods

1. **Direct Fact Lookup** — queries adjacency dictionaries (`outgoing`, `incoming`) for explicitly extracted triples.
2. **Forward-Chaining IF-THEN Rules**:
   - `R1_TRANSITIVE_IS_A`: `IF (X, is_a, Y) AND (Y, is_a, Z) THEN (X, is_a, Z)`
   - `R2_PROPERTY_INHERITANCE`: `IF (X, is_a, Y) AND (Y, R, Z) THEN (X, R, Z)`
   - `R3_TRANSITIVE_REQUIRES`: `IF (X, requires, Y) AND (Y, requires, Z) THEN (X, requires, Z)`
3. **Graph Search (BFS & DFS Comparison)** — BFS discovers shortest multi-hop paths (e.g., prerequisite chains or `part_of -> located_in`), while DFS runs alongside for node-exploration comparison.
4. **Epistemic Guard** — unsupported questions always return `"The document does not contain this information."`

## Running the App & Tests

```bash
python app.py
```
Then open `http://127.0.0.1:5000` in your browser.

Run all tests:
```bash
python -m unittest discover -s tests -v
```
