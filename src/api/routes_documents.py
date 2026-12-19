"""Document upload, ingestion job status, and hybrid ACL search endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from src.api.deps import AppContainer, get_container
from src.core.logging import get_logger
from src.core.observability import record_cache_outcome
from src.core.security import normalize_department, normalize_roles, validate_user_role
from src.db.repositories import create_ingestion_job, get_ingestion_job

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["documents"])

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety cap
_DOC_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


class UploadResponse(BaseModel):
    job_id: str
    doc_id: str
    file_name: str
    department: str
    allowed_roles: list[str]
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    doc_id: str
    file_name: str
    department: str
    allowed_roles: list[str]
    status: str
    chunks_count: int
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    user_role: str = Field(min_length=2, max_length=32)
    top_k: int = Field(default=8, ge=1, le=20)


class SearchResponse(BaseModel):
    user_role: str
    cache_hit: bool
    total: int
    results: list[dict[str, Any]]


@router.post(
    "/documents/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    file: UploadFile = File(...),
    department: str = Form(...),
    allowed_roles: str = Form(...),
    doc_id: str | None = Form(default=None),
    container: AppContainer = Depends(get_container),
) -> UploadResponse:
    """Store uploaded PDF in MinIO/S3, create PENDING DB job, and enqueue ARQ worker."""
    file_name = Path(file.filename or "document.pdf").name
    if not file_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files are supported",
        )

    try:
        clean_dept = normalize_department(department)
        roles = normalize_roles([r for r in allowed_roles.split(",")])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if not raw_bytes or len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF must be between 1 byte and {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
        )
    if not raw_bytes.startswith(b"%PDF"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF payload (missing %PDF magic header)",
        )

    resolved_doc_id = (doc_id or f"doc_{uuid.uuid4().hex[:12]}").strip()
    if not _DOC_ID_RE.match(resolved_doc_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid doc_id (allowed: letters, digits, '.', '_', '-', max 64 chars)",
        )
    job_id = f"job_{uuid.uuid4().hex[:16]}"
    object_key = f"{clean_dept}/{resolved_doc_id}/{file_name}"

    storage_uri = await container.storage.upload_bytes(
        key=object_key,
        data=raw_bytes,
        content_type="application/pdf",
    )

    async with container.session_factory() as session:
        job = await create_ingestion_job(
            session,
            job_id=job_id,
            doc_id=resolved_doc_id,
            file_name=file_name,
            storage_uri=storage_uri,
            department=clean_dept,
            allowed_roles=roles,
        )

    await container.enqueuer.enqueue_ingestion(job.job_id)
    logger.info(
        "document_upload_enqueued",
        job_id=job.job_id,
        doc_id=job.doc_id,
        department=clean_dept,
        allowed_roles=roles,
        size_bytes=len(raw_bytes),
    )

    return UploadResponse(
        job_id=job.job_id,
        doc_id=job.doc_id,
        file_name=job.file_name,
        department=job.department,
        allowed_roles=list(job.allowed_roles),
        status=job.status,
    )


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(
    job_id: str,
    container: AppContainer = Depends(get_container),
) -> JobStatusResponse:
    """Check asynchronous PDF ingestion progress."""
    async with container.session_factory() as session:
        job = await get_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    return JobStatusResponse(
        job_id=job.job_id,
        doc_id=job.doc_id,
        file_name=job.file_name,
        department=job.department,
        allowed_roles=list(job.allowed_roles),
        status=job.status,
        chunks_count=job.chunks_count,
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.post("/search", response_model=SearchResponse)
async def search_documents(
    body: SearchRequest,
    container: AppContainer = Depends(get_container),
) -> SearchResponse:
    """Hybrid Dense + BM25 search with mandatory ACL pre-filtering and Redis caching."""
    try:
        role = validate_user_role(body.user_role)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    cache_version = await container.cache.get_role_version(role)
    cached = await container.cache.get(
        role=role,
        query=body.query,
        top_k=body.top_k,
        version=cache_version,
    )
    if cached is not None:
        record_cache_outcome(hit=True)
        return SearchResponse(
            user_role=role,
            cache_hit=True,
            total=len(cached),
            results=cached,
        )

    record_cache_outcome(hit=False)
    hits = await container.vector_store.hybrid_search(
        query=body.query,
        user_role=role,
        top_k=body.top_k,
    )
    await container.cache.set(
        role=role,
        query=body.query,
        top_k=body.top_k,
        results=hits,
        version=cache_version,
    )
    return SearchResponse(
        user_role=role,
        cache_hit=False,
        total=len(hits),
        results=hits,
    )
