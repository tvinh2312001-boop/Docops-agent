"""Qdrant Hybrid Search (Dense + BM25 Sparse with RRF) and strict ACL payload pre-filtering."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from qdrant_client import QdrantClient, models

from src.core.security import normalize_roles, validate_user_role
from src.ingestion.embeddings import Embedder
from src.ingestion.parser import ParsedChunk


class QdrantVectorStore:
    """Manages enterprise_docs collection with hybrid dense+sparse vectors and ACL filters."""

    def __init__(
        self,
        client: QdrantClient,
        embedder: Embedder,
        collection_name: str = "enterprise_docs",
    ) -> None:
        self._client = client
        self._embedder = embedder
        self._collection = collection_name
        self._collection_ready = False

    def _ensure_collection_sync(self) -> None:
        if self._client.collection_exists(self._collection):
            return
        self._client.create_collection(
            collection_name=self._collection,
            vectors_config={
                "dense": models.VectorParams(
                    size=self._embedder.dim,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)
            },
        )

    async def ensure_collection(self) -> None:
        if self._collection_ready:
            return
        await asyncio.to_thread(self._ensure_collection_sync)
        self._collection_ready = True

    async def check_health(self) -> bool:
        try:
            await asyncio.to_thread(self._client.get_collections)
            return True
        except Exception:
            return False

    async def upsert_chunks(
        self,
        *,
        doc_id: str,
        file_name: str,
        department: str,
        allowed_roles: list[str],
        chunks: list[ParsedChunk],
    ) -> int:
        """Embed and upsert parsed chunks into Qdrant with ACL metadata payload."""
        if not chunks:
            return 0
        await self.ensure_collection()
        roles = normalize_roles(allowed_roles)

        points: list[models.PointStruct] = []
        for idx, chunk in enumerate(chunks):
            dense = await self._embedder.embed_dense(chunk.content)
            sparse_idx, sparse_val = self._embedder.embed_sparse(chunk.content)
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}:{idx}:{chunk.page_number}"))
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector={
                        "dense": dense,
                        "sparse": models.SparseVector(indices=sparse_idx, values=sparse_val),
                    },
                    payload={
                        "doc_id": doc_id,
                        "file_name": file_name,
                        "department": department,
                        "allowed_roles": roles,
                        "page_number": chunk.page_number,
                        "section_title": chunk.section_title,
                        "chunk_type": chunk.chunk_type,
                        "content": chunk.content,
                    },
                )
            )

        # Remove stale chunks from prior versions of the same doc_id before upserting
        await asyncio.to_thread(
            self._client.delete,
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="doc_id",
                            match=models.MatchValue(value=doc_id),
                        )
                    ]
                )
            ),
            wait=True,
        )
        await asyncio.to_thread(
            self._client.upsert,
            collection_name=self._collection,
            points=points,
            wait=True,
        )
        return len(points)

    async def hybrid_search(
        self,
        *,
        query: str,
        user_role: str,
        top_k: int = 8,
        doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Run Dense + Sparse RRF hybrid search with mandatory ACL pre-filtering."""
        role = validate_user_role(user_role)
        await self.ensure_collection()

        dense = await self._embedder.embed_dense(query)
        sparse_idx, sparse_val = self._embedder.embed_sparse(query)

        must_conditions: list[models.Condition] = [
            models.FieldCondition(
                key="allowed_roles",
                match=models.MatchValue(value=role),
            )
        ]
        if doc_id:
            must_conditions.append(
                models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))
            )
        acl_filter = models.Filter(must=must_conditions)

        prefetch = [
            models.Prefetch(
                query=dense,
                using="dense",
                filter=acl_filter,
                limit=max(top_k * 2, 16),
            ),
            models.Prefetch(
                query=models.SparseVector(indices=sparse_idx, values=sparse_val),
                using="sparse",
                filter=acl_filter,
                limit=max(top_k * 2, 16),
            ),
        ]

        response = await asyncio.to_thread(
            self._client.query_points,
            collection_name=self._collection,
            prefetch=prefetch,
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            query_filter=acl_filter,
            limit=top_k,
            with_payload=True,
        )

        hits: list[dict[str, Any]] = []
        for point in response.points:
            payload = dict(point.payload or {})
            hits.append(
                {
                    "id": str(point.id),
                    "score": float(point.score),
                    "doc_id": payload.get("doc_id", ""),
                    "file_name": payload.get("file_name", ""),
                    "department": payload.get("department", ""),
                    "allowed_roles": payload.get("allowed_roles", []),
                    "page_number": int(payload.get("page_number", 1)),
                    "section_title": payload.get("section_title", ""),
                    "chunk_type": payload.get("chunk_type", "paragraph"),
                    "content": payload.get("content", ""),
                }
            )
        return hits

    async def get_chunks_by_doc_id(
        self,
        *,
        doc_id: str,
        user_role: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Fetch all indexed chunks for a specific document respecting ACL."""
        role = validate_user_role(user_role)
        await self.ensure_collection()
        acl_filter = models.Filter(
            must=[
                models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id)),
                models.FieldCondition(key="allowed_roles", match=models.MatchValue(value=role)),
            ]
        )
        points, _ = await asyncio.to_thread(
            self._client.scroll,
            collection_name=self._collection,
            scroll_filter=acl_filter,
            limit=limit,
            with_payload=True,
        )
        results: list[dict[str, Any]] = []
        for pt in points:
            payload = dict(pt.payload or {})
            results.append(
                {
                    "doc_id": payload.get("doc_id", ""),
                    "file_name": payload.get("file_name", ""),
                    "page_number": int(payload.get("page_number", 1)),
                    "section_title": payload.get("section_title", ""),
                    "chunk_type": payload.get("chunk_type", "paragraph"),
                    "content": payload.get("content", ""),
                }
            )
        results.sort(key=lambda item: (item["page_number"], item["section_title"]))
        return results
