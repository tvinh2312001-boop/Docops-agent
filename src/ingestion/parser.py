"""Table-aware PDF parser using Docling (with pypdf fallback) and page-level chunking."""

from __future__ import annotations

import io
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pypdf import PdfReader

from src.core.logging import get_logger

logger = get_logger(__name__)

_HEADING_RE = re.compile(
    r"^(#{1,4}\s+.+|(Điều|Mục|Phụ lục|Phần|Chương|Section|Article)\s+\d*[:.\s].+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedChunk:
    page_number: int
    section_title: str
    chunk_type: Literal["table", "paragraph"]
    content: str


def _split_long_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Split long prose while preserving sentence/line boundaries where possible."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        if end < len(cleaned):
            split_at = cleaned.rfind("\n", start, end)
            if split_at <= start + max_chars // 2:
                split_at = cleaned.rfind(". ", start, end)
            if split_at > start + max_chars // 2:
                end = split_at + 1
        part = cleaned[start:end].strip()
        if part:
            chunks.append(part)
        if end >= len(cleaned):
            break
        start = max(start + 1, end - overlap)
    return chunks


def _extract_table_and_prose_blocks(
    page_text: str,
    page_number: int,
    initial_section: str,
) -> tuple[list[ParsedChunk], str]:
    """Separate Markdown/grid tables from prose paragraphs while tracking section titles."""
    chunks: list[ParsedChunk] = []
    current_section = initial_section
    prose_lines: list[str] = []
    table_lines: list[str] = []

    def flush_prose() -> None:
        if not prose_lines:
            return
        body = "\n".join(prose_lines).strip()
        prose_lines.clear()
        for part in _split_long_text(body):
            chunks.append(
                ParsedChunk(
                    page_number=page_number,
                    section_title=current_section,
                    chunk_type="paragraph",
                    content=part,
                )
            )

    def flush_table() -> None:
        if not table_lines:
            return
        body = "\n".join(table_lines).strip()
        table_lines.clear()
        chunks.append(
            ParsedChunk(
                page_number=page_number,
                section_title=current_section,
                chunk_type="table",
                content=body,
            )
        )

    for raw_line in page_text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_table()
            continue

        is_table_line = line.startswith("|") and line.count("|") >= 2
        if is_table_line:
            flush_prose()
            table_lines.append(line)
            continue

        flush_table()
        if _HEADING_RE.match(line):
            flush_prose()
            current_section = line.lstrip("# ").strip()[:160]
            prose_lines.append(current_section)
        else:
            prose_lines.append(line)

    flush_table()
    flush_prose()
    return chunks, current_section


def _parse_with_docling(pdf_bytes: bytes) -> list[ParsedChunk]:
    """Parse PDF via Docling DocumentConverter preserving tables and page provenance."""
    from docling.document_converter import DocumentConverter

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = Path(tmp.name)

    try:
        converter = DocumentConverter()
        result = converter.convert(str(tmp_path))
        doc: Any = result.document

        chunks: list[ParsedChunk] = []
        current_section = "General"
        page_texts: dict[int, list[str]] = {}

        if hasattr(doc, "iterate_items"):
            for item, _level in doc.iterate_items():
                page_no = 1
                prov = getattr(item, "prov", None)
                if prov and len(prov) > 0:
                    page_no = int(getattr(prov[0], "page_no", 1))

                label = str(getattr(item, "label", "")).lower()
                if "table" in label and hasattr(item, "export_to_markdown"):
                    table_md = str(item.export_to_markdown(doc)).strip()
                    if table_md:
                        chunks.append(
                            ParsedChunk(
                                page_number=page_no,
                                section_title=current_section,
                                chunk_type="table",
                                content=table_md,
                            )
                        )
                    continue

                text = str(getattr(item, "text", "")).strip()
                if not text:
                    continue
                if "section_header" in label or "title" in label or _HEADING_RE.match(text):
                    current_section = text[:160]
                page_texts.setdefault(page_no, []).append(text)

            prose_section = "General"
            for page_no in sorted(page_texts):
                combined = "\n".join(page_texts[page_no])
                page_chunks, prose_section = _extract_table_and_prose_blocks(
                    combined, page_no, prose_section
                )
                chunks.extend(page_chunks)
        else:
            markdown = str(doc.export_to_markdown())
            chunks, _ = _extract_table_and_prose_blocks(markdown, 1, current_section)

        return chunks
    finally:
        tmp_path.unlink(missing_ok=True)


def _parse_with_pypdf(pdf_bytes: bytes) -> list[ParsedChunk]:
    """Fast deterministic fallback parser using pypdf with page tracking."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    all_chunks: list[ParsedChunk] = []
    current_section = "General"
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        page_chunks, current_section = _extract_table_and_prose_blocks(text, idx, current_section)
        all_chunks.extend(page_chunks)
    return all_chunks


def parse_pdf_bytes(
    pdf_bytes: bytes,
    *,
    backend: Literal["docling", "pypdf"] = "docling",
) -> list[ParsedChunk]:
    """Parse PDF bytes into table-aware chunks with exact page numbers.

    Uses Docling by default for layout/table accuracy, falling back cleanly to pypdf
    if Docling model assets are unavailable in an offline environment.
    """
    if not pdf_bytes.startswith(b"%PDF"):
        raise ValueError("Uploaded file is not a valid PDF (missing %PDF header)")

    if backend == "pypdf":
        return _parse_with_pypdf(pdf_bytes)

    try:
        chunks = _parse_with_docling(pdf_bytes)
        if chunks:
            return chunks
    except Exception as exc:
        logger.warning("docling_parse_fallback_to_pypdf", error=str(exc))

    return _parse_with_pypdf(pdf_bytes)
