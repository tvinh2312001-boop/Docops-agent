"""LangGraph StateGraph: Guardrail -> Router -> MCP Agent -> Corrective RAG -> HITL Interrupt."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.agent.guardrails import check_guardrails
from src.agent.llm_router import ComplexityTier, HybridLLMRouter
from src.agent.state import AgentState, IntentType
from src.core.config import Settings
from src.core.logging import get_logger
from src.ingestion.embeddings import tokenize_text
from src.mcp_server.server import MCPToolset, QueryType

logger = get_logger(__name__)

_SUPPLIER_HINTS: tuple[tuple[str, str, str], ...] = (
    ("abc", "ABC Corp", "cnt_2026_abc_01"),
    ("xyz", "XYZ Logistics", "cnt_2026_xyz_01"),
    ("delta", "Delta Tech", "cnt_2026_dlt_01"),
    ("omega", "Omega Cloud", "cnt_2026_omg_01"),
    ("vinatech", "VinaTech Services", "cnt_2026_vnt_01"),
)

_APPROVAL_HINTS = (
    "gui canh bao",
    "soan canh bao",
    "tao ticket",
    "xin duyet",
    "truong phong duyet",
    "phe duyet",
    "send alert",
    "create ticket",
    "approval",
)
_SQL_HINTS = (
    "lich su phat",
    "phat tre han",
    "hoa don",
    "invoice",
    "penalty",
    "ke toan",
    "database",
    "sql",
    "6 thang",
    "nha cung cap",
)
_AUDIT_HINTS = (
    "rui ro",
    "dieu khoan phat",
    "bat loi",
    "doi chieu",
    "chinh sach mua hang",
    "kiem tra hop dong",
    "contract risk",
    "audit",
)
_OUT_OF_SCOPE_HINTS = (
    "thoi tiet",
    "weather",
    "bong da",
    "football",
    "nau an",
    "recipe",
    "xo so",
    "gia vang",
)


def _fold(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).replace("đ", "d")


def _detect_supplier(folded_query: str) -> tuple[str, str]:
    for needle, supplier_name, doc_id in _SUPPLIER_HINTS:
        if re.search(rf"\b{needle}\b", folded_query):
            return supplier_name, doc_id
    return "", ""


def _classify_intent(sanitized_query: str) -> tuple[IntentType, bool]:
    folded = _fold(sanitized_query)
    if any(hint in folded for hint in _OUT_OF_SCOPE_HINTS):
        return "out_of_scope", False

    has_sql = any(hint in folded for hint in _SQL_HINTS)
    has_audit = any(hint in folded for hint in _AUDIT_HINTS)
    wants_approval = any(hint in folded for hint in _APPROVAL_HINTS)

    if has_audit and (has_sql or wants_approval or "chinh sach" in folded or "hop dong" in folded):
        return "multi_hop_audit", wants_approval
    if has_sql and not has_audit:
        return "sql_lookup", wants_approval
    if has_audit:
        return "multi_hop_audit", wants_approval
    return "simple_qa", wants_approval


def _compute_relevance(query: str, docs: list[dict[str, Any]]) -> float:
    """Estimate evidence relevance in [0, 1] using token coverage & top retrieval score."""
    if not docs:
        return 0.0
    q_tokens = {tok for tok in tokenize_text(query) if len(tok) >= 3}
    if not q_tokens:
        return 1.0
    combined_text = " ".join(
        f"{d.get('section_title', '')} {d.get('content', '')}" for d in docs[:4]
    )
    doc_tokens = set(tokenize_text(combined_text))
    overlap = len(q_tokens & doc_tokens) / max(1, len(q_tokens))
    top_score = max(float(d.get("score", 0.0)) for d in docs[:3])
    return min(1.0, round(0.75 * overlap + 0.25 * min(1.0, top_score), 3))


def _rewrite_query(original_query: str, retry_count: int) -> str:
    """Expand/rephrase search query for Corrective RAG retry loop."""
    folded = _fold(original_query)
    supplier_name, _ = _detect_supplier(folded)
    if retry_count == 0:
        extra = f"{supplier_name} điều khoản phạt SLA chính sách mua hàng"
    else:
        extra = f"{supplier_name} hợp đồng bồi thường thanh toán Net-30"
    return f"{original_query.strip()} {extra}".strip()


def _deduplicate_citations(
    docs: list[dict[str, Any]],
    risks: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    seen: set[tuple[str, int]] = set()
    citations: list[dict[str, Any]] = []

    for risk in risks or []:
        key = (str(risk.get("source_file", "")), int(risk.get("page_number", 1)))
        if key[0] and key not in seen:
            seen.add(key)
            citations.append(
                {
                    "file_name": key[0],
                    "page_number": key[1],
                    "section": str(risk.get("clause_title", "")),
                }
            )
    for doc in docs[:6]:
        key = (str(doc.get("file_name", "")), int(doc.get("page_number", 1)))
        if key[0] and key not in seen:
            seen.add(key)
            citations.append(
                {
                    "file_name": key[0],
                    "page_number": key[1],
                    "section": str(doc.get("section_title", "")),
                }
            )
    return citations


def _compose_offline_answer(state: AgentState) -> tuple[str, str]:
    """Deterministic grounded answer synthesis when Cloud LLM API keys are not configured."""
    docs = state.get("retrieved_docs", [])
    sql_rows = state.get("sql_results", [])
    risks = state.get("risk_report") or []
    citations = state.get("citations", [])

    lines: list[str] = ["### Kết quả phân tích DocOps-Agent"]
    if risks:
        lines.append("\n#### 1. Điều khoản rủi ro phát hiện (Structured Output)")
        for item in risks:
            lines.append(
                f"- **[{item['risk_level']}] {item['clause_title']}**: {item['reason']} "
                f"*(Nguồn: `{item['source_file']}`, trang {item['page_number']})*"
            )
    if docs:
        heading = (
            "\n#### Bằng chứng tài liệu đối chiếu"
            if risks
            else "\n#### 1. Bằng chứng từ tài liệu nội bộ"
        )
        lines.append(heading)
        for doc in docs[:3]:
            snippet = str(doc.get("content", "")).replace("\n", " ")[:850]
            lines.append(
                f"- **{doc.get('file_name')} (trang {doc.get('page_number')})**: {snippet}"
            )
    elif not risks and not sql_rows:
        lines.append(
            "\nKhông tìm thấy tài liệu phù hợp trong phạm vi phân quyền "
            f"`{state.get('user_role', 'unknown')}`."
        )

    if sql_rows:
        total_penalty = sum(float(r.get("penalty_amount", 0) or 0) for r in sql_rows)
        lines.append(
            f"\n#### 2. Dữ liệu kế toán PostgreSQL (Read-Only) — {len(sql_rows)} bản ghi"
        )
        if total_penalty > 0:
            lines.append(f"- Tổng tiền phạt trong kỳ tra cứu: **{total_penalty:,.0f} VND**")
        for row in sql_rows[:5]:
            if "penalty_amount" in row:
                lines.append(
                    f"- {row.get('incident_date')}: {row.get('reason')} "
                    f"(trễ {row.get('delay_days')} ngày — {float(row['penalty_amount']):,.0f} VND)"
                )
            elif "amount" in row:
                lines.append(
                    f"- Hóa đơn {row.get('invoice_date')}: {float(row['amount']):,.0f} VND "
                    f"({row.get('payment_status')})"
                )
            else:
                lines.append(f"- {row}")

    if citations:
        cite_str = ", ".join(f"`{c['file_name']}` (trang {c['page_number']})" for c in citations)
        lines.append(f"\n#### 3. Trích dẫn nguồn\n{cite_str}")

    alert_draft = ""
    if state.get("requires_approval"):
        high_count = sum(1 for r in risks if r.get("risk_level") == "HIGH")
        alert_draft = (
            f"[CẢNH BÁO RỦI RO HỢP ĐỒNG] Phát hiện {len(risks)} điều khoản rủi ro "
            f"({high_count} mức HIGH) và {len(sql_rows)} bản ghi phạt kế toán liên quan. "
            "Đề nghị Trưởng phòng phê duyệt gửi cảnh báo đàm phán lại trước khi ký."
        )
        lines.append(f"\n#### 4. Bản nháp cảnh báo chờ duyệt (HITL)\n> {alert_draft}")

    return "\n".join(lines), alert_draft


def build_agent_graph(
    *,
    toolset: MCPToolset,
    llm_router: HybridLLMRouter,
    settings: Settings,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Any:
    """Compile the DocOps LangGraph StateGraph with Corrective RAG and HITL interrupt."""
    max_retries = settings.agent_max_retries
    active_checkpointer: BaseCheckpointSaver[Any] = (
        checkpointer if checkpointer is not None else MemorySaver()
    )

    async def guardrail_node(state: AgentState) -> dict[str, Any]:
        result = check_guardrails(
            query=state["original_query"],
            user_role=state["user_role"],
        )
        if result.blocked:
            logger.warning(
                "guardrail_blocked_query",
                thread_id=state.get("thread_id", ""),
                user_role=state["user_role"],
                reason=result.reason,
            )
            return {
                "sanitized_query": result.sanitized_query,
                "active_query": result.sanitized_query,
                "pii_masked_count": result.pii_masked_count,
                "guardrail_reason": result.reason,
                "intent": "blocked",
                "requires_approval": False,
                "final_answer": result.reason,
                "citations": [],
                "tools_called": [],
            }
        return {
            "sanitized_query": result.sanitized_query,
            "active_query": result.sanitized_query,
            "pii_masked_count": result.pii_masked_count,
            "guardrail_reason": "",
            "retry_count": 0,
            "tools_called": [],
            "retrieved_docs": [],
            "sql_results": [],
            "risk_report": None,
        }

    async def router_node(state: AgentState) -> dict[str, Any]:
        intent, wants_approval = _classify_intent(state["sanitized_query"])
        if intent == "out_of_scope":
            return {
                "intent": "out_of_scope",
                "requires_approval": False,
                "final_answer": (
                    "Câu hỏi nằm ngoài phạm vi hỗ trợ của DocOps-Agent "
                    "(chuyên trách rà soát hợp đồng, chính sách nội bộ và lịch sử nhà cung cấp)."
                ),
                "citations": [],
            }
        return {
            "intent": intent,
            "requires_approval": wants_approval,
        }

    async def agent_node(state: AgentState) -> dict[str, Any]:
        intent = state["intent"]
        role = state["user_role"]
        query = state.get("active_query") or state["sanitized_query"]
        folded = _fold(state["sanitized_query"])
        supplier_name, inferred_doc_id = _detect_supplier(folded)

        tools_called = list(state.get("tools_called", []))
        retrieved_docs = list(state.get("retrieved_docs", []))
        sql_results = list(state.get("sql_results", []))
        risk_report = state.get("risk_report")
        cache_hit = bool(state.get("cache_hit", False))

        # 1. Document retrieval (simple_qa or multi_hop_audit)
        if intent in ("simple_qa", "multi_hop_audit"):
            search_res = await toolset.search_enterprise_docs(
                query=query,
                user_role=role,
                top_k=8,
            )
            retrieved_docs = search_res["results"]
            cache_hit = bool(search_res["cache_hit"])
            if "search_enterprise_docs" not in tools_called:
                tools_called.append("search_enterprise_docs")

        # 2. Read-only SQL lookup (sql_lookup or multi_hop_audit)
        if intent in ("sql_lookup", "multi_hop_audit") and not sql_results:
            q_type: QueryType = "supplier_penalties"
            if "hoa don" in folded or "invoice" in folded:
                q_type = "supplier_invoices"
            elif "tong quan" in folded or "overview" in folded:
                q_type = "supplier_overview"
            sql_res = await toolset.query_contract_db(
                query_type=q_type,
                supplier_name=supplier_name,
                months=6,
            )
            sql_results = sql_res.rows
            if "query_contract_db" not in tools_called:
                tools_called.append("query_contract_db")

        # 3. Structured Pydantic risk extraction (multi_hop_audit)
        if intent == "multi_hop_audit" and risk_report is None:
            target_doc_id = inferred_doc_id
            if not target_doc_id and retrieved_docs:
                target_doc_id = str(retrieved_docs[0].get("doc_id", ""))
            if target_doc_id:
                report = await toolset.extract_contract_risks(
                    doc_id=target_doc_id,
                    user_role=role,
                )
                risk_report = [item.model_dump() for item in report.risks]
                if "extract_contract_risks" not in tools_called:
                    tools_called.append("extract_contract_risks")

        return {
            "retrieved_docs": retrieved_docs,
            "sql_results": sql_results,
            "risk_report": risk_report,
            "tools_called": tools_called,
            "cache_hit": cache_hit,
        }

    async def grade_and_rewrite_node(state: AgentState) -> dict[str, Any]:
        intent = state["intent"]
        retry_count = int(state.get("retry_count", 0))

        # SQL-only queries don't need PDF rewrite loops
        if intent == "sql_lookup":
            return {"relevance_score": 1.0, "should_retry": False}

        score = _compute_relevance(state["sanitized_query"], state.get("retrieved_docs", []))
        if score < 0.25 and retry_count < max_retries:
            rewritten = _rewrite_query(state["sanitized_query"], retry_count)
            logger.info(
                "corrective_rag_rewrite",
                thread_id=state.get("thread_id", ""),
                retry_count=retry_count + 1,
                relevance_score=score,
                rewritten_query=rewritten,
            )
            return {
                "relevance_score": score,
                "retry_count": retry_count + 1,
                "active_query": rewritten,
                "should_retry": True,
            }

        return {"relevance_score": score, "should_retry": False}

    async def synthesize_node(state: AgentState) -> dict[str, Any]:
        docs = state.get("retrieved_docs", [])
        sql_rows = state.get("sql_results", [])
        risks = state.get("risk_report")
        citations = _deduplicate_citations(docs, risks)

        # Escalate to HITL automatically if high risks + >=3 delay penalties found on audit
        requires_approval = bool(state.get("requires_approval", False))
        if (
            state["intent"] == "multi_hop_audit"
            and risks
            and any(r.get("risk_level") == "HIGH" for r in risks)
            and len(sql_rows) >= 3
        ):
            requires_approval = True

        enriched_state: AgentState = {
            **state,
            "citations": citations,
            "requires_approval": requires_approval,
        }
        offline_answer, alert_draft = _compose_offline_answer(enriched_state)

        tier: ComplexityTier = "strong" if state["intent"] == "multi_hop_audit" else "light"
        if llm_router.has_live_provider():
            context_payload = {
                "sanitized_query": state["sanitized_query"],
                "retrieved_docs": docs[:5],
                "sql_results": sql_rows[:10],
                "risk_report": risks or [],
            }
            system_prompt = (
                "Bạn là DocOps-Agent, trợ lý pháp chế & mua hàng doanh nghiệp. "
                "Trả lời bằng tiếng Việt rõ ràng, chỉ dựa trên dữ liệu được cung cấp, "
                "trích dẫn đúng tên file và số trang, không bịa số liệu."
            )
            try:
                llm_resp = await llm_router.generate(
                    system_prompt=system_prompt,
                    user_prompt=f"Dữ liệu đã truy xuất:\n{context_payload}",
                    tier=tier,
                )
                return {
                    "final_answer": llm_resp.text,
                    "citations": citations,
                    "requires_approval": requires_approval,
                    "approval_status": "pending" if requires_approval else None,
                    "alert_draft": alert_draft,
                    "llm_provider": llm_resp.provider,
                    "fallback_used": llm_resp.fallback_used,
                }
            except Exception as exc:
                logger.warning("llm_synthesis_fallback_to_deterministic", error=str(exc))

        return {
            "final_answer": offline_answer,
            "citations": citations,
            "requires_approval": requires_approval,
            "approval_status": "pending" if requires_approval else None,
            "alert_draft": alert_draft,
            "llm_provider": "deterministic_offline",
            "fallback_used": False,
        }

    async def hitl_approval_node(state: AgentState) -> dict[str, Any]:
        decision = interrupt(
            {
                "thread_id": state.get("thread_id", ""),
                "alert_draft": state.get("alert_draft", ""),
                "risk_report": state.get("risk_report") or [],
                "citations": state.get("citations", []),
                "message": "Chờ Trưởng phòng phê duyệt (approve / reject) trước khi gửi cảnh báo.",
            }
        )
        action = str(decision.get("action", "reject")).lower()
        comment = str(decision.get("comment", "")).strip()
        approved = action == "approve"
        status_val = "approved" if approved else "rejected"

        suffix = (
            "\n\n---\n**Trạng thái phê duyệt HITL:** `APPROVED` — Đã xác nhận gửi cảnh báo rủi ro."
            if approved
            else (
                "\n\n---\n**Trạng thái phê duyệt HITL:** `REJECTED` — "
                "Đã hủy gửi cảnh báo theo yêu cầu."
            )
        )
        if comment:
            suffix += f" Ghi chú người duyệt: *{comment}*"

        return {
            "approval_status": status_val,
            "approval_comment": comment,
            "final_answer": f"{state.get('final_answer', '')}{suffix}",
        }

    def route_after_guardrail(state: AgentState) -> str:
        return END if state.get("intent") == "blocked" else "router_node"

    def route_after_router(state: AgentState) -> str:
        return END if state.get("intent") == "out_of_scope" else "agent_node"

    def route_after_grade(state: AgentState) -> str:
        return "agent_node" if state.get("should_retry") else "synthesize_node"

    def route_after_synthesize(state: AgentState) -> str:
        return "hitl_approval_node" if state.get("requires_approval") else END

    builder: StateGraph[AgentState] = StateGraph(AgentState)
    builder.add_node("guardrail_node", guardrail_node)
    builder.add_node("router_node", router_node)
    builder.add_node("agent_node", agent_node)
    builder.add_node("grade_and_rewrite_node", grade_and_rewrite_node)
    builder.add_node("synthesize_node", synthesize_node)
    builder.add_node("hitl_approval_node", hitl_approval_node)

    builder.add_edge(START, "guardrail_node")
    builder.add_conditional_edges("guardrail_node", route_after_guardrail)
    builder.add_conditional_edges("router_node", route_after_router)
    builder.add_edge("agent_node", "grade_and_rewrite_node")
    builder.add_conditional_edges("grade_and_rewrite_node", route_after_grade)
    builder.add_conditional_edges("synthesize_node", route_after_synthesize)
    builder.add_edge("hitl_approval_node", END)

    return builder.compile(checkpointer=active_checkpointer)
