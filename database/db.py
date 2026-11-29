"""SQLite relational persistence for RUAS Student Knowledge Hub.

Stores documents, categories, structured facts (with entity/attribute/value,
triple relations, source document, page number, and section heading),
keyword dictionary, inverted index, rule database, and search history.
"""

from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Dict, Iterator, List, Optional, Tuple

from kb.indexer import extract_keywords
from kb.ruas_taxonomy import PLACEHOLDER_FACTS, RUAS_CATEGORIES
from reasoning.rules import RULES

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "ruas_kb.db"


class DatabaseManager:
    """Thread-safe SQLite manager for Knowledge Base storage and inverted indexing."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    description TEXT NOT NULL,
                    display_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    category TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    total_pages INTEGER NOT NULL DEFAULT 1,
                    total_statements INTEGER NOT NULL DEFAULT 0,
                    parsed_statements INTEGER NOT NULL DEFAULT 0,
                    unparsed_statements INTEGER NOT NULL DEFAULT 0,
                    is_verified_official INTEGER NOT NULL DEFAULT 0,
                    uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    entity TEXT NOT NULL,
                    attribute TEXT NOT NULL,
                    val TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    object TEXT NOT NULL,
                    subject_display TEXT NOT NULL,
                    object_display TEXT NOT NULL,
                    source_statement TEXT NOT NULL,
                    statement_number INTEGER NOT NULL DEFAULT 1,
                    page_number INTEGER NOT NULL DEFAULT 1,
                    section_heading TEXT NOT NULL DEFAULT 'General',
                    rule_id TEXT NOT NULL DEFAULT 'BASE',
                    is_placeholder INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    UNIQUE(document_id, subject, relation, object, page_number)
                );

                CREATE TABLE IF NOT EXISTS keyword_dictionary (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    keyword TEXT UNIQUE NOT NULL,
                    fact_freq INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS inverted_index (
                    keyword TEXT NOT NULL,
                    fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                    weight REAL NOT NULL DEFAULT 1.0,
                    field TEXT NOT NULL DEFAULT 'body',
                    PRIMARY KEY (keyword, fact_id, field)
                );

                CREATE TABLE IF NOT EXISTS rules (
                    rule_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    formula TEXT NOT NULL,
                    description TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS search_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    classified_category TEXT NOT NULL,
                    answer_type TEXT NOT NULL,
                    matched_count INTEGER NOT NULL DEFAULT 0,
                    confidence_score REAL NOT NULL DEFAULT 0.0,
                    response_time_ms REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )

            # Seed 12 RUAS categories
            for idx, cat in enumerate(RUAS_CATEGORIES, start=1):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO categories (name, description, display_order)
                    VALUES (?, ?, ?)
                    """,
                    (str(cat["name"]), str(cat["description"]), idx),
                )

            # Seed Rule Database
            for rule in RULES.values():
                conn.execute(
                    """
                    INSERT OR REPLACE INTO rules (rule_id, name, rule_type, formula, description)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        rule.rule_id,
                        rule.name,
                        getattr(rule, "rule_type", "forward_chaining"),
                        rule.formula,
                        rule.description,
                    ),
                )

    def ensure_placeholders_seeded(self) -> None:
        """Seed clearly marked placeholders once for missing official RUAS policies."""
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM documents WHERE filename = 'System Placeholders (Awaiting Official Docs)'"
            ).fetchone()
            if existing:
                return

            cur = conn.execute(
                """
                INSERT INTO documents (
                    filename, file_type, category, raw_text,
                    total_pages, total_statements, parsed_statements, unparsed_statements,
                    is_verified_official
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "System Placeholders (Awaiting Official Docs)",
                    "system",
                    "Academic Regulations",
                    "\n".join(f"{e} - {a}: {v}" for _, e, a, v in PLACEHOLDER_FACTS),
                    1,
                    len(PLACEHOLDER_FACTS),
                    len(PLACEHOLDER_FACTS),
                    0,
                    0,
                ),
            )
            doc_id = cur.lastrowid
            for idx, (cat, entity, attr, val) in enumerate(PLACEHOLDER_FACTS, start=1):
                subj_norm = entity.strip().casefold()
                obj_norm = val.strip().casefold()
                conn.execute(
                    """
                    INSERT OR IGNORE INTO facts (
                        document_id, category, entity, attribute, val,
                        subject, relation, object, subject_display, object_display,
                        source_statement, statement_number, page_number,
                        section_heading, rule_id, is_placeholder
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        cat,
                        entity,
                        attr,
                        val,
                        subj_norm,
                        "placeholder_policy",
                        obj_norm,
                        entity,
                        val,
                        f"{entity} - {attr}: {val}",
                        idx,
                        1,
                        cat,
                        "PLACEHOLDER",
                        1,
                    ),
                )
        self.rebuild_inverted_index()

    def save_document(
        self,
        filename: str,
        file_type: str,
        category: str,
        raw_text: str,
        total_pages: int,
        total_statements: int,
        parsed_statements: int,
        unparsed_statements: int,
        is_verified_official: bool,
        facts: List[dict],
        replace_same_filename: bool = False,
    ) -> int:
        with self._connect() as conn:
            if replace_same_filename:
                conn.execute("DELETE FROM documents WHERE filename = ?", (filename,))

            cur = conn.execute(
                """
                INSERT INTO documents (
                    filename, file_type, category, raw_text,
                    total_pages, total_statements, parsed_statements, unparsed_statements,
                    is_verified_official
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    file_type,
                    category,
                    raw_text,
                    total_pages,
                    total_statements,
                    parsed_statements,
                    unparsed_statements,
                    1 if is_verified_official else 0,
                ),
            )
            doc_id = int(cur.lastrowid)
            self._insert_facts(conn, doc_id, facts)

            # If verified facts were uploaded for a category, mark placeholders in that category superseded
            if is_verified_official and facts:
                covered_cats = {f["category"] for f in facts}
                for c in covered_cats:
                    conn.execute(
                        "DELETE FROM facts WHERE is_placeholder = 1 AND category = ?",
                        (c,),
                    )

        self.rebuild_inverted_index()
        return doc_id

    def update_document(
        self,
        doc_id: int,
        filename: Optional[str],
        category: Optional[str],
        raw_text: str,
        total_pages: int,
        total_statements: int,
        parsed_statements: int,
        unparsed_statements: int,
        is_verified_official: Optional[bool],
        facts: List[dict],
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not row:
                return False
            new_filename = filename if filename else row["filename"]
            new_category = category if category else row["category"]
            new_verified = (
                (1 if is_verified_official else 0)
                if is_verified_official is not None
                else row["is_verified_official"]
            )
            conn.execute(
                """
                UPDATE documents
                SET filename = ?, category = ?, raw_text = ?,
                    total_pages = ?, total_statements = ?, parsed_statements = ?, unparsed_statements = ?,
                    is_verified_official = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    new_filename,
                    new_category,
                    raw_text,
                    total_pages,
                    total_statements,
                    parsed_statements,
                    unparsed_statements,
                    new_verified,
                    doc_id,
                ),
            )
            conn.execute("DELETE FROM facts WHERE document_id = ?", (doc_id,))
            self._insert_facts(conn, doc_id, facts)

        self.rebuild_inverted_index()
        return True

    def delete_document(self, doc_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            deleted = cur.rowcount > 0
        if deleted:
            self.rebuild_inverted_index()
        return deleted

    def _insert_facts(self, conn: sqlite3.Connection, doc_id: int, facts: List[dict]) -> None:
        seen_keys = set()
        for f in facts:
            key = (f["subject"], f["relation"], f["object"], f.get("page_number", 1))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            conn.execute(
                """
                INSERT OR IGNORE INTO facts (
                    document_id, category, entity, attribute, val,
                    subject, relation, object, subject_display, object_display,
                    source_statement, statement_number, page_number,
                    section_heading, rule_id, is_placeholder
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    f["category"],
                    f["entity"],
                    f["attribute"],
                    f["val"],
                    f["subject"],
                    f["relation"],
                    f["object"],
                    f["subject_display"],
                    f["object_display"],
                    f["source_statement"],
                    f.get("statement_number", 1),
                    f.get("page_number", 1),
                    f.get("section_heading", "General"),
                    f.get("rule_id", "BASE"),
                    1 if f.get("is_placeholder") else 0,
                ),
            )

    def rebuild_inverted_index(self) -> None:
        """Rebuild inverted_index and keyword_dictionary tables from stored facts."""
        with self._connect() as conn:
            conn.execute("DELETE FROM inverted_index;")
            conn.execute("DELETE FROM keyword_dictionary;")
            rows = conn.execute(
                "SELECT id, category, entity, attribute, val, source_statement, section_heading FROM facts"
            ).fetchall()

            fact_freq: Dict[str, int] = defaultdict(int)
            index_rows: List[Tuple[str, int, float, str]] = []

            for r in rows:
                fid = int(r["id"])
                seen_for_fact = set()
                fields = [
                    ("entity", r["entity"], 3.0),
                    ("attribute", r["attribute"], 2.5),
                    ("category", r["category"], 1.5),
                    ("section", r["section_heading"], 1.5),
                    ("value", r["val"], 2.0),
                    ("body", r["source_statement"], 1.0),
                ]
                for field_name, content, weight in fields:
                    kws, _ = extract_keywords(content)
                    for kw in kws:
                        index_rows.append((kw, fid, weight, field_name))
                        if kw not in seen_for_fact:
                            seen_for_fact.add(kw)
                            fact_freq[kw] += 1

            conn.executemany(
                "INSERT OR IGNORE INTO inverted_index (keyword, fact_id, weight, field) VALUES (?, ?, ?, ?)",
                index_rows,
            )
            conn.executemany(
                "INSERT OR IGNORE INTO keyword_dictionary (keyword, fact_freq) VALUES (?, ?)",
                sorted(fact_freq.items()),
            )

    def list_documents(self) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*, COUNT(f.id) AS fact_count
                FROM documents d
                LEFT JOIN facts f ON f.document_id = d.id
                GROUP BY d.id
                ORDER BY d.updated_at DESC, d.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_document(self, doc_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            return dict(row) if row else None

    def get_all_facts(self, include_placeholders: bool = True) -> List[dict]:
        with self._connect() as conn:
            where = "" if include_placeholders else "WHERE f.is_placeholder = 0"
            rows = conn.execute(
                f"""
                SELECT f.*, d.filename AS source_document, d.is_verified_official
                FROM facts f
                JOIN documents d ON d.id = f.document_id
                {where}
                ORDER BY f.is_placeholder ASC, f.id ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_categories_summary(self) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.name, c.description, c.display_order,
                       SUM(CASE WHEN f.id IS NOT NULL AND f.is_placeholder = 0 THEN 1 ELSE 0 END) AS verified_facts,
                       SUM(CASE WHEN f.id IS NOT NULL AND f.is_placeholder = 1 THEN 1 ELSE 0 END) AS placeholder_facts
                FROM categories c
                LEFT JOIN facts f ON f.category = c.name
                GROUP BY c.id
                ORDER BY c.display_order ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def query_inverted_index(
        self, keywords: List[str], category: Optional[str] = None
    ) -> List[dict]:
        """Return candidate facts matching any keyword in the SQLite inverted index."""
        if not keywords:
            return []
        placeholders = ",".join("?" for _ in keywords)
        params: List[object] = list(keywords)
        cat_clause = ""
        if category and category.lower() != "all":
            cat_clause = "AND f.category = ?"
            params.append(category)

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT f.*, d.filename AS source_document, d.is_verified_official,
                       SUM(idx.weight) AS index_score,
                       GROUP_CONCAT(DISTINCT idx.keyword) AS matched_keywords
                FROM inverted_index idx
                JOIN facts f ON f.id = idx.fact_id
                JOIN documents d ON d.id = f.document_id
                WHERE idx.keyword IN ({placeholders})
                  {cat_clause}
                GROUP BY f.id
                ORDER BY f.is_placeholder ASC, index_score DESC, f.id ASC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def log_search(
        self,
        question: str,
        classified_category: str,
        answer_type: str,
        matched_count: int,
        confidence_score: float,
        response_time_ms: float,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO search_history (
                    question, classified_category, answer_type,
                    matched_count, confidence_score, response_time_ms
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    question,
                    classified_category,
                    answer_type,
                    matched_count,
                    confidence_score,
                    response_time_ms,
                ),
            )

    def get_search_history(self, limit: int = 30) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM search_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_search_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM search_history;")

    def get_index_stats(self) -> dict:
        with self._connect() as conn:
            kw_count = conn.execute("SELECT COUNT(*) FROM keyword_dictionary").fetchone()[0]
            idx_count = conn.execute("SELECT COUNT(*) FROM inverted_index").fetchone()[0]
            doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            fact_count = conn.execute("SELECT COUNT(*) FROM facts WHERE is_placeholder = 0").fetchone()[0]
            ph_count = conn.execute("SELECT COUNT(*) FROM facts WHERE is_placeholder = 1").fetchone()[0]
            return {
                "documents": doc_count,
                "verified_facts": fact_count,
                "placeholder_facts": ph_count,
                "keywords": kw_count,
                "inverted_index_entries": idx_count,
            }
