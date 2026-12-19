# Kiến Trúc Hệ Thống — DocOps-Agent

> Tài liệu này được cập nhật cộng dồn sau mỗi Phase để mô tả chính xác mọi thành phần đang hoạt động mà không cần đọc code.

## 1. Sơ Đồ Kiến Trúc Tổng Quan (Tính đến Phase 1)

```mermaid
flowchart TD
    Client["Client / cURL / Test Harness"]
    API["FastAPI Gateway (src/api/main.py)\nRequest-ID + Rate Limiter + /health"]
    REDIS[("Redis 7 (192MB cap)\nCache + Rate Limit + ARQ Queue")]
    PG[("PostgreSQL 16 (384MB cap)\nBusiness Tables + ingestion_jobs + audit_logs")]
    MINIO[("MinIO S3 (384MB cap)\nRaw PDF Storage")]
    WORKER["ARQ Async Worker (src/ingestion/worker.py)\nDocling Parser + Table-Aware Chunker + Embedder"]
    QDRANT[("Qdrant (512MB cap)\nHybrid Dense + BM25 Sparse + ACL Payload")]

    Client -->|"POST /api/v1/documents/upload (202)"| API
    Client -->|"GET /api/v1/jobs/{job_id}"| API
    Client -->|"POST /api/v1/search"| API

    API -->|"Rate limit & Cache check"| REDIS
    API -->|"Put PDF bytes"| MINIO
    API -->|"Create/Read job metadata"| PG
    API -->|"Enqueue job_id"| REDIS
    REDIS -->|"Dequeue job (max_tries=3)"| WORKER
    WORKER -->|"Download PDF"| MINIO
    WORKER -->|"Upsert Dense+Sparse+ACL"| QDRANT
    WORKER -->|"Invalidate role cache (O(1))"| REDIS
    WORKER -->|"Update status & chunks_count"| PG
    API -->|"Hybrid RRF Search + ACL filter"| QDRANT
```

## 2. Luồng Upload PDF Bất Đồng Bộ & Hybrid Search Có ACL (Phase 1)

```mermaid
sequenceDiagram
    participant U as User / Client
    participant API as FastAPI Gateway
    participant S3 as MinIO / S3
    participant PG as PostgreSQL
    participant R as Redis (Queue & Cache)
    participant W as ARQ Worker (Docling)
    participant Q as Qdrant

    U->>API: POST /api/v1/documents/upload (PDF, department, allowed_roles)
    API->>R: Kiểm tra Rate Limit (20 req/phút/user)
    API->>S3: Lưu file PDF gốc (async to_thread)
    API->>PG: Tạo ingestion_jobs (status=PENDING)
    API->>R: Enqueue ingest_document_job(job_id)
    API-->>U: 202 Accepted {job_id, status: PENDING}

    R->>W: Giao job nền
    W->>PG: Cập nhật status=PROCESSING
    W->>S3: Tải PDF
    W->>W: Parse bằng Docling (giữ bảng & số trang) + Embedding Dense/Sparse
    W->>Q: Upsert vectors + payload ACL (allowed_roles)
    W->>R: Tăng version cache cho các role bị ảnh hưởng (O(1))
    W->>PG: Cập nhật status=COMPLETED, chunks_count

    U->>API: POST /api/v1/search {query, user_role}
    API->>R: Đọc version & kiểm tra cache theo (version, role, query)
    alt Cache Hit
        R-->>API: Trả kết quả tức thì (cache_hit=true)
    else Cache Miss
        API->>Q: Hybrid Search (Dense + BM25 RRF) + bắt buộc pre-filter allowed_roles
        Q-->>API: Trả chunks hợp lệ kèm file_name, page_number
        API->>R: Lưu cache theo version đã đọc trước khi tìm
    end
    API-->>U: 200 OK {results, cache_hit}
```

## 3. Vai Trò Các Module Trong `src/`

| Thư mục / Module | Trạng thái | Vai trò |
| :--- | :---: | :--- |
| `src/core/config.py` | Hoạt động (Phase 0) | Cấu hình chuẩn hóa bằng `pydantic-settings`. |
| `src/core/logging.py` | Hoạt động (Phase 1) | Structured JSON logging qua `structlog` gắn `request_id` xuyên suốt request. |
| `src/core/security.py` | Hoạt động (Phase 1) | Chuẩn hóa và kiểm tra `user_role`, `allowed_roles`, `department` theo whitelist. |
| `src/core/cache.py` | Hoạt động (Phase 1) | Redis cache theo `(version, role, query)` với invalidation `O(1)` bằng version bump. |
| `src/core/rate_limit.py` | Hoạt động (Phase 1) | Rate limiter atomic `INCR + EXPIRE` trên Redis theo cửa sổ 60 giây. |
| `src/db/models.py`, `session.py`, `repositories.py` | Hoạt động (Phase 1) | Async SQLAlchemy 2.0 ORM cho 6 bảng nghiệp vụ/hệ thống + hỗ trợ dual-dialect (PostgreSQL/SQLite test). |
| `src/ingestion/storage.py` | Hoạt động (Phase 1) | Client MinIO/S3 bọc `asyncio.to_thread` để không block event loop. |
| `src/ingestion/parser.py` | Hoạt động (Phase 1) | Parse PDF giữ bảng & số trang qua Docling (fallback tự động sang `pypdf` khi thiếu model offline). |
| `src/ingestion/embeddings.py` | Hoạt động (Phase 1) | Dense Embedding (`gemini` API hoặc `local_hash` 384-dim) và Sparse BM25-style TF hashing. |
| `src/ingestion/vector_store.py` | Hoạt động (Phase 1) | Qdrant Hybrid Search (Dense + Sparse RRF) với bắt buộc ACL payload pre-filtering. |
| `src/ingestion/worker.py` | Hoạt động (Phase 1) | ARQ async worker (`max_tries=3`) thực thi ingestion và invalidate cache. |
| `src/api/main.py`, `deps.py`, `routes_documents.py` | Hoạt động (Phase 1) | FastAPI Gateway: `/health`, `/api/v1/documents/upload`, `/api/v1/jobs/{job_id}`, `/api/v1/search`. |
| `src/mcp_server/` | Khung (Phase 2) | MCP Tool Server (RAG, Read-Only SQL, Structured Risk Extraction). |
| `src/agent/` | Khung (Phase 2) | LangGraph StateGraph, Guardrails, Hybrid LLM Router + Fallback, HITL. |
