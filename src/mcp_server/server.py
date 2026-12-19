"""MCP Tool Server exposing enterprise search, read-only SQL, and contract risk extraction."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agent.llm_router import HybridLLMRouter
from src.core.cache import RetrievalCache
from src.core.config import get_settings
from src.core.logging import get_logger
from src.core.security import validate_user_role
from src.ingestion.embeddings import tokenize_text
from src.ingestion.vector_store import QdrantVectorStore
from src.mcp_server.schemas import ContractRiskItem, ContractRiskReport, SQLQueryResult

logger = get_logger(__name__)

ALLOWED_SQL_TABLES: frozenset[str] = frozenset(
    {"suppliers", "contracts", "penalty_history", "invoices"}
)
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|"
    r"copy|execute|call|merge|replace|pragma|attach)\b",
    re.IGNORECASE,
)
_SQL_COMMENT_RE = re.compile(r"(--|/\*|\*/)")
_FORBIDDEN_TABLES_RE = re.compile(
    r"\b(audit_logs|ingestion_jobs|checkpoints|checkpoint_blobs|checkpoint_writes|"
    r"pg_[a-z_]+|information_schema)\b",
    re.IGNORECASE,
)
_COMMA_JOIN_RE = re.compile(
    r"\bfrom\s+[^;]*?,(?![^()]*\))",
    re.IGNORECASE,
)

QueryType = Literal[
    "supplier_penalties",
    "supplier_contracts",
    "supplier_invoices",
    "supplier_overview",
]


_TABLE_REF_RE = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_.]*)", re.IGNORECASE)


def validate_readonly_sql(sql: str) -> str:
    """Strictly allow single-statement SELECT queries over the 4 whitelisted business tables."""
    cleaned = sql.strip()
    if not cleaned:
        raise ValueError("SQL query must not be empty")
    if _SQL_COMMENT_RE.search(cleaned):
        raise ValueError("SQL comments are forbidden in read-only queries")

    # Strip at most one trailing semicolon, then reject any remaining semicolon (multi-statement)
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are forbidden")

    if not re.match(r"^select\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only SELECT queries are permitted")

    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("DML/DDL statements (INSERT/UPDATE/DELETE/DROP/ALTER) are blocked")

    if _FORBIDDEN_TABLES_RE.search(cleaned):
        raise ValueError("Access to system or restricted tables is forbidden")

    from_clause = re.split(
        r"\b(where|group\s+by|order\s+by|limit|having)\b",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    if _COMMA_JOIN_RE.search(from_clause):
        raise ValueError("Comma-separated FROM joins are forbidden; use explicit JOIN")

    referenced_tables = {
        match.split(".")[-1].lower() for match in _TABLE_REF_RE.findall(cleaned)
    }
    if not referenced_tables:
        raise ValueError("Query must reference at least one permitted business table")

    disallowed = referenced_tables - ALLOWED_SQL_TABLES
    if disallowed:
        raise ValueError(
            f"Access to table(s) {sorted(disallowed)} is forbidden. "
            f"Allowed tables: {sorted(ALLOWED_SQL_TABLES)}"
        )
    return cleaned


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in row.items():
        if isinstance(val, Decimal):
            out[key] = float(val)
        elif isinstance(val, date):
            out[key] = val.isoformat()
        else:
            out[key] = val
    return out


def _rerank_hits(query: str, hits: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Lightweight lexical overlap reranker on top of Qdrant RRF scores."""
    q_tokens = set(tokenize_text(query))
    if not q_tokens:
        return hits[:top_k]

    scored: list[tuple[float, dict[str, Any]]] = []
    for hit in hits:
        content_tokens = set(
            tokenize_text(f"{hit.get('section_title', '')} {hit.get('content', '')}")
        )
        overlap = len(q_tokens & content_tokens) / max(1, len(q_tokens))
        base_score = float(hit.get("score", 0.0))
        combined = base_score + 0.5 * overlap
        scored.append((combined, {**hit, "rerank_score": round(combined, 4)}))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:top_k]]


def _extract_risks_deterministic(doc_id: str, chunks: list[dict[str, Any]]) -> ContractRiskReport:
    """Rule-based structured risk extractor over real PDF chunks with exact page citations."""
    risks: list[ContractRiskItem] = []
    seen_titles: set[str] = set()

    RiskRule = tuple[str, Literal["HIGH", "MEDIUM", "LOW"], re.Pattern[str], str, str]
    patterns: tuple[RiskRule, ...] = (
        (
            "Phạt đơn phương chấm dứt hợp đồng vượt trần 8%",
            "HIGH",
            re.compile(r"(15%|vượt trần 8%|chấm dứt hợp đồng)", re.IGNORECASE),
            "Mức phạt chấm dứt hợp đồng 15% vượt trần 8% của Chính sách Mua hàng 2026.",
            "Chính sách Mua hàng 2026 - Mục 2 (Trần phạt <= 8%)",
        ),
        (
            "Thời hạn thanh toán ngắn hơn chuẩn Net-30 & lãi phạt không trần",
            "HIGH",
            re.compile(r"(07 ngày|7 ngày|0\.5%/ngày|không giới hạn trần)", re.IGNORECASE),
            (
                "Yêu cầu thanh toán trong 07 ngày (ngắn hơn Net-30) kèm lãi phạt "
                "0.5%/ngày không giới hạn trần."
            ),
            "Chính sách Mua hàng 2026 - Mục 1 (Chuẩn Net-30)",
        ),
        (
            "Trần bồi thường thiệt hại nhà cung cấp dưới chuẩn 100%",
            "HIGH",
            re.compile(r"(20% giá trị|thấp hơn mức chuẩn 100%|50% phí năm)", re.IGNORECASE),
            (
                "Giới hạn trách nhiệm bồi thường của nhà cung cấp thấp hơn mức "
                "tối thiểu 100% giá trị hợp đồng."
            ),
            "Chính sách Mua hàng 2026 - Mục 2 (Trần bồi thường >= 100%)",
        ),
        (
            "Điều khoản tự động gia hạn tăng giá cao",
            "MEDIUM",
            re.compile(r"(tự động gia hạn|tăng 12%|trước 90 ngày)", re.IGNORECASE),
            (
                "Hợp đồng tự động gia hạn 12 tháng với mức tăng giá 12% (> trần 5%) "
                "và yêu cầu báo hủy sớm 90 ngày."
            ),
            "Chính sách Mua hàng 2026 - Mục 1 (Tăng giá <= 5%, báo hủy <= 30 ngày)",
        ),
        (
            "Thời gian phản hồi SLA chậm & loại trừ bảo hành độc quyền",
            "MEDIUM",
            re.compile(r"(72 giờ|từ chối bảo hành|độc quyền)", re.IGNORECASE),
            (
                "Thời gian phản hồi sự cố P1 là 72 giờ (chậm hơn chuẩn 24 giờ) "
                "và có điều khoản ràng buộc linh kiện độc quyền."
            ),
            "Chính sách Mua hàng 2026 & Phụ lục SLA",
        ),
    )

    for chunk in chunks:
        content = str(chunk.get("content", ""))
        source_file = str(chunk.get("file_name", f"{doc_id}.pdf"))
        page_number = max(1, int(chunk.get("page_number", 1)))
        for title, level, regex, reason, policy_ref in patterns:
            if title not in seen_titles and regex.search(content):
                seen_titles.add(title)
                risks.append(
                    ContractRiskItem(
                        clause_title=title,
                        risk_level=level,
                        reason=reason,
                        policy_reference=policy_ref,
                        source_file=source_file,
                        page_number=page_number,
                    )
                )

    if any(r.risk_level == "HIGH" for r in risks):
        overall: Literal["HIGH", "MEDIUM", "LOW", "NONE"] = "HIGH"
    elif any(r.risk_level == "MEDIUM" for r in risks):
        overall = "MEDIUM"
    elif risks:
        overall = "LOW"
    else:
        overall = "NONE"

    summary = (
        f"Phát hiện {len(risks)} điều khoản rủi ro trong tài liệu '{doc_id}' "
        f"(mức tổng thể: {overall})."
        if risks
        else f"Không phát hiện điều khoản rủi ro bất thường trong tài liệu '{doc_id}'."
    )
    return ContractRiskReport(
        doc_id=doc_id,
        overall_risk_level=overall,
        summary=summary,
        risks=risks,
    )


class MCPToolset:
    """In-process and MCP-exposed implementation of the 3 DocOps enterprise tools."""

    def __init__(
        self,
        *,
        vector_store: QdrantVectorStore,
        cache: RetrievalCache,
        readonly_session_factory: async_sessionmaker[AsyncSession],
        llm_router: HybridLLMRouter,
    ) -> None:
        self._vector_store = vector_store
        self._cache = cache
        self._readonly_session_factory = readonly_session_factory
        self._llm_router = llm_router

    async def search_enterprise_docs(
        self,
        *,
        query: str,
        user_role: str,
        top_k: int = 8,
    ) -> dict[str, Any]:
        """Tool 1: Hybrid Dense + BM25 search with mandatory ACL pre-filtering and reranking."""
        role = validate_user_role(user_role)
        clamped_k = max(1, min(top_k, 20))
        cache_version = await self._cache.get_role_version(role)
        cached = await self._cache.get(
            role=role,
            query=query,
            top_k=clamped_k,
            version=cache_version,
        )
        if cached is not None:
            return {"cache_hit": True, "user_role": role, "results": cached}

        raw_hits = await self._vector_store.hybrid_search(
            query=query,
            user_role=role,
            top_k=min(clamped_k * 2, 20),
        )
        reranked = _rerank_hits(query, raw_hits, clamped_k)
        await self._cache.set(
            role=role,
            query=query,
            top_k=clamped_k,
            results=reranked,
            version=cache_version,
        )
        return {"cache_hit": False, "user_role": role, "results": reranked}

    async def query_contract_db(
        self,
        *,
        query_type: QueryType = "supplier_penalties",
        supplier_name: str = "",
        months: int = 6,
        raw_sql: str | None = None,
    ) -> SQLQueryResult:
        """Tool 2: Read-only PostgreSQL query over whitelisted business tables only."""
        clamped_months = max(1, min(months, 60))
        cutoff = date.today() - timedelta(days=clamped_months * 30)
        supplier_like = f"%{supplier_name.strip()}%" if supplier_name.strip() else "%"

        if raw_sql is not None:
            safe_sql = validate_readonly_sql(raw_sql)
            params: dict[str, Any] = {}
        elif query_type == "supplier_penalties":
            safe_sql = (
                "SELECT s.code AS supplier_code, s.name AS supplier_name, s.risk_tier, "
                "c.doc_id, p.incident_date, p.reason, p.delay_days, p.penalty_amount, p.resolved "
                "FROM penalty_history p "
                "JOIN suppliers s ON s.id = p.supplier_id "
                "JOIN contracts c ON c.id = p.contract_id "
                "WHERE LOWER(s.name) LIKE LOWER(:supplier_like) "
                "AND p.incident_date >= :cutoff "
                "ORDER BY p.incident_date DESC LIMIT 50"
            )
            params = {"supplier_like": supplier_like, "cutoff": cutoff}
        elif query_type == "supplier_contracts":
            safe_sql = (
                "SELECT s.code AS supplier_code, s.name AS supplier_name, c.doc_id, c.title, "
                "c.department, c.effective_date, c.expiry_date, c.contract_value, c.status "
                "FROM contracts c "
                "JOIN suppliers s ON s.id = c.supplier_id "
                "WHERE LOWER(s.name) LIKE LOWER(:supplier_like) "
                "ORDER BY c.effective_date DESC LIMIT 50"
            )
            params = {"supplier_like": supplier_like}
        elif query_type == "supplier_invoices":
            safe_sql = (
                "SELECT s.code AS supplier_code, s.name AS supplier_name, c.doc_id, "
                "i.invoice_date, i.due_date, i.amount, i.payment_status "
                "FROM invoices i "
                "JOIN suppliers s ON s.id = i.supplier_id "
                "JOIN contracts c ON c.id = i.contract_id "
                "WHERE LOWER(s.name) LIKE LOWER(:supplier_like) "
                "ORDER BY i.invoice_date DESC LIMIT 50"
            )
            params = {"supplier_like": supplier_like}
        else:
            safe_sql = (
                "SELECT s.code AS supplier_code, s.name AS supplier_name, s.category, "
                "s.risk_tier, COUNT(p.id) AS penalty_count, "
                "COALESCE(SUM(p.penalty_amount), 0) AS total_penalty "
                "FROM suppliers s "
                "LEFT JOIN penalty_history p ON p.supplier_id = s.id "
                "AND p.incident_date >= :cutoff "
                "WHERE LOWER(s.name) LIKE LOWER(:supplier_like) "
                "GROUP BY s.id, s.code, s.name, s.category, s.risk_tier "
                "ORDER BY total_penalty DESC LIMIT 50"
            )
            params = {"supplier_like": supplier_like, "cutoff": cutoff}

        async with self._readonly_session_factory() as session:
            dialect_name = session.bind.dialect.name if session.bind is not None else ""
            if dialect_name == "postgresql":
                await session.execute(text("SET TRANSACTION READ ONLY"))
            elif "cutoff" in params and isinstance(params["cutoff"], date):
                params["cutoff"] = params["cutoff"].isoformat()
            result = await session.execute(text(safe_sql), params)
            rows = [_serialize_row(dict(mapping)) for mapping in result.mappings().all()]

        return SQLQueryResult(
            query_type=query_type if raw_sql is None else "custom_readonly_sql",
            supplier_filter=supplier_name.strip(),
            row_count=len(rows),
            rows=rows,
        )

    async def extract_contract_risks(
        self,
        *,
        doc_id: str,
        user_role: str,
    ) -> ContractRiskReport:
        """Tool 3: Extract Pydantic ContractRiskReport with source file & page citations."""
        role = validate_user_role(user_role)
        chunks = await self._vector_store.get_chunks_by_doc_id(doc_id=doc_id, user_role=role)
        if not chunks:
            return ContractRiskReport(
                doc_id=doc_id,
                overall_risk_level="NONE",
                summary=f"Không tìm thấy hoặc không có quyền truy cập tài liệu '{doc_id}'.",
                risks=[],
            )

        if self._llm_router.has_live_provider():
            context_lines = [
                f"[File: {c['file_name']} | Page: {c['page_number']} "
                f"| Section: {c['section_title']}]\n{c['content']}"
                for c in chunks[:15]
            ]
            system_prompt = (
                "You are a senior legal contract auditor. Return ONLY valid JSON matching:\n"
                '{"doc_id": str, "overall_risk_level": "HIGH"|"MEDIUM"|"LOW"|"NONE", '
                '"summary": str, "risks": [{"clause_title": str, '
                '"risk_level": "HIGH"|"MEDIUM"|"LOW", "reason": str, '
                '"policy_reference": str, "source_file": str, "page_number": int}]}.\n'
                "Every risk MUST cite exact source_file and page_number from context."
            )
            user_prompt = (
                f"Audit document '{doc_id}' for unfavorable clauses (penalty > 8%, "
                "payment < Net-30, liability cap < 100%, auto-renewal > 5%, slow SLA):\n\n"
                + "\n\n".join(context_lines)
            )
            try:
                resp = await self._llm_router.generate(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    tier="strong",
                )
                raw_json = resp.text.strip()
                if raw_json.startswith("```"):
                    raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.DOTALL)
                return ContractRiskReport.model_validate_json(raw_json)
            except Exception as exc:
                logger.warning(
                    "llm_risk_extraction_fallback_to_rules",
                    doc_id=doc_id,
                    error=str(exc),
                )

        return _extract_risks_deterministic(doc_id, chunks)


def create_mcp_server(toolset: MCPToolset) -> MCPServer:
    """Create an official MCP 2.x server registering all 3 DocOps tools."""
    mcp = MCPServer("docops-mcp")

    @mcp.tool()
    async def search_enterprise_docs(
        query: str,
        user_role: str,
        top_k: int = 8,
    ) -> str:
        """Search enterprise PDFs using Hybrid Dense + BM25 search with strict ACL filtering."""
        result = await toolset.search_enterprise_docs(
            query=query,
            user_role=user_role,
            top_k=top_k,
        )
        return json.dumps(result, ensure_ascii=False)

    @mcp.tool()
    async def query_contract_db(
        query_type: QueryType = "supplier_penalties",
        supplier_name: str = "",
        months: int = 6,
    ) -> str:
        """Query read-only PostgreSQL accounting/contract tables for supplier history."""
        result = await toolset.query_contract_db(
            query_type=query_type,
            supplier_name=supplier_name,
            months=months,
        )
        return result.model_dump_json()

    @mcp.tool()
    async def extract_contract_risks(doc_id: str, user_role: str) -> str:
        """Extract structured Pydantic ContractRiskReport with source file and page numbers."""
        report = await toolset.extract_contract_risks(doc_id=doc_id, user_role=user_role)
        return report.model_dump_json()

    return mcp


async def _run_stdio_server() -> None:
    from src.api.deps import build_container, close_container

    settings = get_settings()
    container = await build_container(settings)
    try:
        router = HybridLLMRouter(settings)
        toolset = MCPToolset(
            vector_store=container.vector_store,
            cache=container.cache,
            readonly_session_factory=container.readonly_session_factory,
            llm_router=router,
        )
        server = create_mcp_server(toolset)
        await server.run_stdio_async()
    finally:
        await close_container(container)


if __name__ == "__main__":
    asyncio.run(_run_stdio_server())
