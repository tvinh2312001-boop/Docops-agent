"""Database repository helpers for ingestion jobs and audit logs."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import AuditLog, IngestionJob


async def create_ingestion_job(
    session: AsyncSession,
    *,
    job_id: str,
    doc_id: str,
    file_name: str,
    storage_uri: str,
    department: str,
    allowed_roles: list[str],
) -> IngestionJob:
    job = IngestionJob(
        job_id=job_id,
        doc_id=doc_id,
        file_name=file_name,
        storage_uri=storage_uri,
        department=department,
        allowed_roles=allowed_roles,
        status="PENDING",
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def get_ingestion_job(session: AsyncSession, job_id: str) -> IngestionJob | None:
    result = await session.execute(select(IngestionJob).where(IngestionJob.job_id == job_id))
    return result.scalar_one_or_none()


async def update_ingestion_job(
    session: AsyncSession,
    job_id: str,
    *,
    status: str,
    chunks_count: int | None = None,
    error_message: str | None = None,
) -> IngestionJob | None:
    job = await get_ingestion_job(session, job_id)
    if job is None:
        return None
    job.status = status
    if chunks_count is not None:
        job.chunks_count = chunks_count
    job.error_message = error_message
    job.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    return job


async def create_audit_log(
    session: AsyncSession,
    *,
    thread_id: str,
    user_id: str,
    user_role: str,
    query_redacted: str,
    tools_called: list[str],
    llm_provider: str = "",
    cache_hit: bool = False,
    latency_ms: int = 0,
    approval_status: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        thread_id=thread_id,
        user_id=user_id,
        user_role=user_role,
        query_redacted=query_redacted,
        tools_called=tools_called,
        llm_provider=llm_provider,
        cache_hit=cache_hit,
        latency_ms=latency_ms,
        approval_status=approval_status,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return entry
