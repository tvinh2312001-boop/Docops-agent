"""Pydantic Structured Output schemas for MCP tools."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ContractRiskItem(BaseModel):
    """Single contractual risk clause grounded with file & page citation."""

    clause_title: str = Field(min_length=1)
    risk_level: Literal["HIGH", "MEDIUM", "LOW"]
    reason: str = Field(min_length=1)
    policy_reference: str = Field(default="Chính sách Mua hàng 2026")
    source_file: str = Field(min_length=1)
    page_number: int = Field(ge=1)


class ContractRiskReport(BaseModel):
    """Structured contract risk report returned by extract_contract_risks MCP tool."""

    doc_id: str
    overall_risk_level: Literal["HIGH", "MEDIUM", "LOW", "NONE"]
    summary: str
    risks: list[ContractRiskItem] = Field(default_factory=list)


class SQLQueryResult(BaseModel):
    """Structured read-only SQL query result returned by query_contract_db MCP tool."""

    query_type: str
    supplier_filter: str
    row_count: int
    rows: list[dict[str, Any]] = Field(default_factory=list)
