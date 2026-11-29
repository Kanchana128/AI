"""Rule-based multi-format document processor for PDF, DOCX, and TXT files.

Extracts page-by-page text, detects section headings, classifies content into
the 12 RUAS Knowledge Hub categories, and produces structured Entity-Attribute-Value
and (Subject, Relation, Object) facts while tracking unparsed statements.
"""

from dataclasses import dataclass
import io
import re
from typing import Dict, List, Optional, Tuple

from kb.extractor import EXTRACTION_RULES, normalize_entity
from kb.indexer import classify_category


@dataclass(frozen=True)
class ProcessedDocument:
    filename: str
    file_type: str
    category: str
    raw_text: str
    total_pages: int
    total_statements: int
    parsed_statements: int
    unparsed_statements: int
    facts: List[dict]
    unparsed: List[dict]


# Additional university policy rule patterns (Entity-Attribute-Value + triples)
POLICY_PATTERNS: List[Tuple[str, str, re.Pattern]] = [
    (
        "POL_KV_DASH",
        "has_policy",
        re.compile(r"^(?P<entity>[^:–-]{2,60}?)\s*[–-]\s*(?P<attr>[^:]{2,60}?)\s*:\s*(?P<val>.+)$"),
    ),
    (
        "POL_KV_COLON",
        "has_attribute",
        re.compile(r"^(?P<attr>[A-Za-z0-9 /&()-]{2,60}?)\s*:\s*(?P<val>.+)$"),
    ),
    (
        "POL_ELIGIBLE_FOR",
        "eligible_for",
        re.compile(
            r"^(?:(?:a|an|the)\s+)?(?P<subj>.+?)\s+(?:is|are)\s+eligible\s+for\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "POL_DEADLINE",
        "deadline_is",
        re.compile(
            r"^(?:the\s+)?(?P<subj>.+?)\s+deadline\s+is\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "POL_MINIMUM",
        "minimum_is",
        re.compile(
            r"^(?:the\s+)?minimum\s+(?P<subj>.+?)\s+(?:is|required\s+is)\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
    (
        "POL_MAXIMUM",
        "maximum_is",
        re.compile(
            r"^(?:the\s+)?maximum\s+(?P<subj>.+?)\s+(?:is|allowed\s+is)\s+(?P<obj>.+)$",
            re.IGNORECASE,
        ),
    ),
]

HEADING_PATTERN = re.compile(
    r"^(?:section\s+\d+[:.\s-]+|chapter\s+\d+[:.\s-]+|\d+(?:\.\d+)*[.)]\s+|#{1,4}\s+)(?P<title>.+)$",
    re.IGNORECASE,
)


def _is_heading(line: str, style_name: str = "") -> Optional[str]:
    clean = line.strip()
    if not clean or len(clean) > 90:
        return None
    if style_name.lower().startswith("heading"):
        return clean
    m = HEADING_PATTERN.match(clean)
    if m and not clean.endswith("."):
        return m.group("title").strip()
    if clean.isupper() and len(clean.split()) <= 7 and not clean.endswith("."):
        return clean.title()
    return None


def extract_pages_from_bytes(raw_bytes: bytes, filename: str) -> Tuple[str, List[Tuple[int, List[Tuple[str, str]]]]]:
    """Return (file_type, [(page_number, [(line_text, style_name), ...]), ...])."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        try:
            import pdfplumber

            pages: List[Tuple[int, List[Tuple[str, str]]]] = []
            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                for idx, page in enumerate(pdf.pages, start=1):
                    text = page.extract_text() or ""
                    lines = [(ln.strip(), "") for ln in text.splitlines() if ln.strip()]
                    pages.append((idx, lines))
            return "pdf", pages or [(1, [])]
        except ImportError:
            import fitz  # PyMuPDF fallback

            doc = fitz.open(stream=raw_bytes, filetype="pdf")
            pages = []
            for idx, page in enumerate(doc, start=1):
                lines = [(ln.strip(), "") for ln in page.get_text("text").splitlines() if ln.strip()]
                pages.append((idx, lines))
            doc.close()
            return "pdf", pages or [(1, [])]

    if lower.endswith(".docx"):
        import docx  # python-docx

        document = docx.Document(io.BytesIO(raw_bytes))
        pages = []
        current_lines: List[Tuple[str, str]] = []
        page_num = 1
        for para in document.paragraphs:
            text = para.text.strip()
            style = para.style.name if para.style else ""
            if text:
                current_lines.append((text, style))
            # Check explicit page break inside runs
            for run in para.runs:
                if "w:br" in run._element.xml and 'type="page"' in run._element.xml:
                    pages.append((page_num, current_lines))
                    page_num += 1
                    current_lines = []
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if len(cells) >= 2:
                    current_lines.append((f"{cells[0]}: {' | '.join(cells[1:])}", ""))
        if current_lines or not pages:
            pages.append((page_num, current_lines))
        return "docx", pages

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")
    return "txt", _split_txt_pages(text)


def _split_txt_pages(text: str) -> List[Tuple[int, List[Tuple[str, str]]]]:
    pages: List[Tuple[int, List[Tuple[str, str]]]] = []
    current_page = 1
    current_lines: List[Tuple[str, str]] = []
    page_marker = re.compile(r"^\[?\s*page\s+(\d+)\s*\]?$", re.IGNORECASE)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = page_marker.match(line)
        if m:
            if current_lines:
                pages.append((current_page, current_lines))
                current_lines = []
            current_page = int(m.group(1))
            continue
        current_lines.append((line, ""))
    if current_lines or not pages:
        pages.append((current_page, current_lines))
    return pages


def _relation_to_attribute(relation: str) -> str:
    mapping = {
        "is_a": "Category / Type",
        "teaches": "Teaches Course",
        "requires": "Prerequisite",
        "offered_in": "Semester Offered",
        "part_of": "Part Of",
        "located_in": "Location",
        "has": "Has Property",
        "eligible_for": "Eligibility",
        "deadline_is": "Deadline",
        "minimum_is": "Minimum Requirement",
        "maximum_is": "Maximum Limit",
    }
    return mapping.get(relation, relation.replace("_", " ").title())


def process_document_text(
    text: str,
    filename: str = "Pasted Text",
    file_type: str = "txt",
    override_category: Optional[str] = None,
) -> ProcessedDocument:
    pages = _split_txt_pages(text)
    return _process_pages(pages, text, filename, file_type, override_category)


def process_document_bytes(
    raw_bytes: bytes,
    filename: str,
    override_category: Optional[str] = None,
) -> ProcessedDocument:
    file_type, pages = extract_pages_from_bytes(raw_bytes, filename)
    raw_text = "\n".join(ln for _, lines in pages for ln, _ in lines)
    return _process_pages(pages, raw_text, filename, file_type, override_category)


def _process_pages(
    pages: List[Tuple[int, List[Tuple[str, str]]]],
    raw_text: str,
    filename: str,
    file_type: str,
    override_category: Optional[str] = None,
) -> ProcessedDocument:
    doc_category = override_category if override_category and override_category != "Auto-detect" else classify_category(f"{filename} {raw_text}")[0]

    facts: List[dict] = []
    unparsed: List[dict] = []
    seen_fact_keys = set()
    stmt_counter = 0
    current_heading = doc_category

    for page_num, lines in pages:
        for line_text, style_name in lines:
            heading = _is_heading(line_text, style_name)
            if heading:
                current_heading = heading
                continue

            # Split multi-sentence lines into individual statements
            sub_chunks = re.split(r"(?<=[.!?])\s+", line_text.strip())
            for chunk in sub_chunks:
                stmt = chunk.strip()
                if not stmt:
                    continue
                stmt_counter += 1
                body = re.sub(r"[.!?]+$", "", stmt).strip()
                if not body:
                    unparsed.append({"statement_number": stmt_counter, "page_number": page_num, "text": stmt})
                    continue

                extracted = _match_statement_rules(
                    body=body,
                    source_statement=stmt,
                    stmt_num=stmt_counter,
                    page_num=page_num,
                    section_heading=current_heading,
                    doc_category=doc_category,
                    override_category=override_category,
                )
                if extracted:
                    key = (extracted["subject"], extracted["relation"], extracted["object"], page_num)
                    if key not in seen_fact_keys:
                        seen_fact_keys.add(key)
                        facts.append(extracted)
                else:
                    unparsed.append({"statement_number": stmt_counter, "page_number": page_num, "text": stmt})

    parsed_count = stmt_counter - len(unparsed)
    return ProcessedDocument(
        filename=filename,
        file_type=file_type,
        category=doc_category,
        raw_text=raw_text,
        total_pages=len(pages),
        total_statements=stmt_counter,
        parsed_statements=parsed_count,
        unparsed_statements=len(unparsed),
        facts=facts,
        unparsed=unparsed,
    )


def _match_statement_rules(
    body: str,
    source_statement: str,
    stmt_num: int,
    page_num: int,
    section_heading: str,
    doc_category: str,
    override_category: Optional[str],
) -> Optional[dict]:
    def _pick_category(text_for_cat: str) -> str:
        if override_category and override_category != "Auto-detect":
            return override_category
        cat, scores = classify_category(f"{section_heading} {text_for_cat}", default_category=doc_category)
        return cat if scores else doc_category

    # 1. Check standard triple extraction rules (preserves KnowQ behavior 100%)
    for rule_id, relation, pattern in EXTRACTION_RULES:
        m = pattern.match(body)
        if m:
            subj_disp = re.sub(r"\s+", " ", m.group("subj").strip())
            obj_disp = re.sub(r"\s+", " ", m.group("obj").strip())
            subj_norm = normalize_entity(subj_disp)
            obj_norm = normalize_entity(obj_disp)
            if subj_norm and obj_norm:
                return {
                    "category": _pick_category(body),
                    "entity": subj_disp,
                    "attribute": _relation_to_attribute(relation),
                    "val": obj_disp,
                    "subject": subj_norm,
                    "relation": relation,
                    "object": obj_norm,
                    "subject_display": subj_disp,
                    "object_display": obj_disp,
                    "source_statement": source_statement,
                    "statement_number": stmt_num,
                    "page_number": page_num,
                    "section_heading": section_heading,
                    "rule_id": rule_id,
                    "is_placeholder": False,
                }

    # 2. Check RUAS policy & Key-Value extraction rules
    for rule_id, relation, pattern in POLICY_PATTERNS:
        m = pattern.match(body)
        if not m:
            continue
        gd = m.groupdict()
        if rule_id == "POL_KV_DASH":
            entity_disp = gd["entity"].strip()
            attr_disp = gd["attr"].strip()
            val_disp = gd["val"].strip()
            rel = normalize_entity(attr_disp).replace(" ", "_")
            subj_disp, obj_disp = entity_disp, val_disp
        elif rule_id == "POL_KV_COLON":
            entity_disp = section_heading or doc_category
            attr_disp = gd["attr"].strip()
            val_disp = gd["val"].strip()
            rel = normalize_entity(attr_disp).replace(" ", "_")
            subj_disp, obj_disp = entity_disp, val_disp
        else:
            subj_disp = re.sub(r"\s+", " ", gd["subj"].strip())
            obj_disp = re.sub(r"\s+", " ", gd["obj"].strip())
            entity_disp = subj_disp
            attr_disp = _relation_to_attribute(relation)
            val_disp = obj_disp
            rel = relation

        subj_norm = normalize_entity(subj_disp)
        obj_norm = normalize_entity(obj_disp)
        if subj_norm and obj_norm:
            return {
                "category": _pick_category(body),
                "entity": entity_disp,
                "attribute": attr_disp,
                "val": val_disp,
                "subject": subj_norm,
                "relation": rel,
                "object": obj_norm,
                "subject_display": subj_disp,
                "object_display": obj_disp,
                "source_statement": source_statement,
                "statement_number": stmt_num,
                "page_number": page_num,
                "section_heading": section_heading,
                "rule_id": rule_id,
                "is_placeholder": False,
            }

    return None
