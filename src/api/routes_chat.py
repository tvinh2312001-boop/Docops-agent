"""SSE streaming chat endpoint and Human-in-the-Loop (HITL) approval resume endpoint."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from src.api.deps import AppContainer, get_container
from src.core.logging import get_logger
from src.core.observability import record_chat_ttft, record_guardrail_block
from src.core.security import validate_user_role
from src.db.repositories import create_audit_log

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["agent"])


class ChatStreamRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    user_role: str = Field(min_length=2, max_length=32)
    user_id: str = Field(default="demo-user", min_length=1, max_length=64)
    thread_id: str | None = Field(default=None, max_length=64)


class ApprovalRequest(BaseModel):
    action: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=1000)
    approver_id: str = Field(default="department-manager", min_length=1, max_length=64)


class ApprovalResponse(BaseModel):
    thread_id: str
    approval_status: str
    alert_sent: bool
    final_answer: str


def _format_sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


@router.post("/chat/stream")
async def chat_stream(
    body: ChatStreamRequest,
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    """Stream LangGraph agent progress (node_start, tool_call, token, approval_required, done)."""
    try:
        role = validate_user_role(body.user_role)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    thread_id = (body.thread_id or f"thr_{uuid.uuid4().hex[:12]}").strip()
    graph = container.extra["agent_graph"]

    async def event_generator() -> AsyncIterator[str]:
        started = time.perf_counter()
        config = {"configurable": {"thread_id": thread_id}}
        initial_state: dict[str, Any] = {
            "thread_id": thread_id,
            "user_id": body.user_id,
            "user_role": role,
            "original_query": body.query,
        }

        emitted_tools: set[str] = set()
        merged_state: dict[str, Any] = dict(initial_state)
        approval_payload: dict[str, Any] | None = None

        try:
            async for chunk in graph.astream(initial_state, config=config, stream_mode="updates"):
                for node_name, update in chunk.items():
                    if node_name == "__interrupt__":
                        interrupt_items = update if isinstance(update, (list, tuple)) else [update]
                        if interrupt_items:
                            raw_val = getattr(interrupt_items[0], "value", interrupt_items[0])
                            approval_payload = (
                                raw_val if isinstance(raw_val, dict) else {"detail": str(raw_val)}
                            )
                        continue

                    yield _format_sse("node_start", {"node": node_name, "thread_id": thread_id})
                    if isinstance(update, dict):
                        merged_state.update(update)
                        for tool_name in update.get("tools_called", []):
                            if tool_name not in emitted_tools:
                                emitted_tools.add(tool_name)
                                yield _format_sse(
                                    "tool_call",
                                    {"tool": tool_name, "thread_id": thread_id},
                                )

            final_answer = str(merged_state.get("final_answer", ""))
            if final_answer:
                record_chat_ttft(time.perf_counter() - started)
                chunk_size = 64
                for i in range(0, len(final_answer), chunk_size):
                    yield _format_sse("token", {"text": final_answer[i : i + chunk_size]})

            intent = str(merged_state.get("intent", "unknown"))
            if intent == "blocked":
                record_guardrail_block(intent)

            if approval_payload is not None:
                yield _format_sse(
                    "approval_required",
                    {
                        "thread_id": thread_id,
                        **approval_payload,
                    },
                )

            latency_ms = int((time.perf_counter() - started) * 1000)
            async with container.session_factory() as session:
                await create_audit_log(
                    session,
                    thread_id=thread_id,
                    user_id=body.user_id,
                    user_role=role,
                    query_redacted=str(merged_state.get("sanitized_query", body.query)),
                    tools_called=list(merged_state.get("tools_called", [])),
                    llm_provider=str(merged_state.get("llm_provider", "")),
                    cache_hit=bool(merged_state.get("cache_hit", False)),
                    latency_ms=latency_ms,
                    approval_status=merged_state.get("approval_status"),
                )

            langfuse = container.extra.get("langfuse")
            if langfuse is not None:
                await langfuse.trace_chat_turn(
                    thread_id=thread_id,
                    user_id=body.user_id,
                    user_role=role,
                    query_redacted=str(merged_state.get("sanitized_query", body.query)),
                    intent=intent,
                    tools_called=list(merged_state.get("tools_called", [])),
                    llm_provider=str(merged_state.get("llm_provider", "")),
                    fallback_used=bool(merged_state.get("fallback_used", False)),
                    latency_ms=latency_ms,
                    approval_status=merged_state.get("approval_status"),
                )

            yield _format_sse(
                "done",
                {
                    "thread_id": thread_id,
                    "intent": merged_state.get("intent", "unknown"),
                    "llm_provider": merged_state.get("llm_provider", ""),
                    "fallback_used": bool(merged_state.get("fallback_used", False)),
                    "pii_masked_count": int(merged_state.get("pii_masked_count", 0)),
                    "retry_count": int(merged_state.get("retry_count", 0)),
                    "tools_called": list(merged_state.get("tools_called", [])),
                    "citations": list(merged_state.get("citations", [])),
                    "risk_report": merged_state.get("risk_report") or [],
                    "sql_results": list(merged_state.get("sql_results", [])),
                    "requires_approval": approval_payload is not None,
                    "approval_status": merged_state.get("approval_status"),
                    "latency_ms": latency_ms,
                },
            )
        except Exception as exc:
            logger.error("chat_stream_error", thread_id=thread_id, error=str(exc))
            yield _format_sse(
                "error",
                {"thread_id": thread_id, "detail": f"Agent execution failed: {exc}"},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Thread-ID": thread_id,
        },
    )


@router.post("/approvals/{thread_id}", response_model=ApprovalResponse)
async def submit_hitl_approval(
    thread_id: str,
    body: ApprovalRequest,
    container: AppContainer = Depends(get_container),
) -> ApprovalResponse:
    """Resume a paused LangGraph HITL thread with manager Approve or Reject decision."""
    graph = container.extra["agent_graph"]
    config = {"configurable": {"thread_id": thread_id}}

    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread '{thread_id}' not found",
        )
    if not snapshot.next:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Thread '{thread_id}' is not awaiting HITL approval",
        )

    resumed = await graph.ainvoke(
        Command(resume={"action": body.action, "comment": body.comment}),
        config=config,
    )
    approval_status = str(resumed.get("approval_status", body.action))
    alert_sent = approval_status == "approved"

    async with container.session_factory() as session:
        await create_audit_log(
            session,
            thread_id=thread_id,
            user_id=body.approver_id,
            user_role=str(resumed.get("user_role", "legal")),
            query_redacted=f"HITL_DECISION:{approval_status}",
            tools_called=["hitl_approval_node"],
            llm_provider=str(resumed.get("llm_provider", "")),
            cache_hit=False,
            latency_ms=0,
            approval_status=approval_status,
        )

    logger.info(
        "hitl_approval_completed",
        thread_id=thread_id,
        approval_status=approval_status,
        approver_id=body.approver_id,
    )
    return ApprovalResponse(
        thread_id=thread_id,
        approval_status=approval_status,
        alert_sent=alert_sent,
        final_answer=str(resumed.get("final_answer", "")),
    )
