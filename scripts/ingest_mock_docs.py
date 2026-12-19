"""Ingest all 12 mock PDFs from data/mock_docs/ into local MinIO, PostgreSQL, and Qdrant."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.api.deps import build_container, close_container
from src.core.config import get_settings
from src.db.repositories import create_ingestion_job
from src.ingestion.worker import process_ingestion_job


async def ingest_all_mock_docs(parser_backend: str = "pypdf") -> int:
    root = Path(__file__).resolve().parent.parent
    mock_dir = root / "data" / "mock_docs"
    manifest = json.loads((mock_dir / "manifest.json").read_text(encoding="utf-8"))

    settings = get_settings()
    container = await build_container(settings)
    total_chunks = 0
    try:
        for item in manifest:
            pdf_path = mock_dir / item["file_name"]
            pdf_bytes = pdf_path.read_bytes()
            doc_id = item["doc_id"]
            department = item["department"]
            allowed_roles = item["allowed_roles"]
            job_id = f"seed_{uuid.uuid4().hex[:12]}"
            object_key = f"{department}/{doc_id}/{item['file_name']}"

            storage_uri = await container.storage.upload_bytes(object_key, pdf_bytes)
            async with container.session_factory() as session:
                await create_ingestion_job(
                    session,
                    job_id=job_id,
                    doc_id=doc_id,
                    file_name=item["file_name"],
                    storage_uri=storage_uri,
                    department=department,
                    allowed_roles=allowed_roles,
                )

            result = await process_ingestion_job(
                job_id,
                session_factory=container.session_factory,
                storage=container.storage,
                vector_store=container.vector_store,
                cache=container.cache,
                parser_backend="docling" if parser_backend == "docling" else "pypdf",
            )
            total_chunks += int(result["chunks_count"])
            print(
                f"[OK] {item['file_name']} -> {result['chunks_count']} chunks "
                f"(roles={allowed_roles})"
            )
    finally:
        await close_container(container)
    return total_chunks


def main() -> None:
    backend = sys.argv[1] if len(sys.argv) > 1 else "pypdf"
    total = asyncio.run(ingest_all_mock_docs(parser_backend=backend))
    print(f"Ingested 12 mock documents ({total} total chunks) into MinIO + PostgreSQL + Qdrant.")


if __name__ == "__main__":
    main()
