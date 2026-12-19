"""LangGraph AgentState definition matching PROJECT_SPEC.md section 5.4."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

IntentType = Literal["simple_qa", "multi_hop_audit", "sql_lookup", "out_of_scope", "blocked"]
ApprovalStatus = Literal["pending", "approved", "rejected"] | None


class AgentState(TypedDict, total=False):
    thread_id: str
    user_id: str
    user_role: str
    original_query: str
    sanitized_query: str
    active_query: str
    intent: IntentType
    retrieved_docs: list[dict[str, Any]]
    sql_results: list[dict[str, Any]]
    risk_report: list[dict[str, Any]] | None
    retry_count: int
    should_retry: bool
    relevance_score: float
    requires_approval: bool
    approval_status: ApprovalStatus
    approval_comment: str
    alert_draft: str
    guardrail_reason: str
    pii_masked_count: int
    tools_called: list[str]
    llm_provider: str
    fallback_used: bool
    cache_hit: bool
    final_answer: str
    citations: list[dict[str, Any]]
