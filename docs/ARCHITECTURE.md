# Kiến Trúc Hệ Thống — DocOps-Agent

> Tài liệu này được cập nhật cộng dồn sau mỗi Phase để mô tả chính xác mọi thành phần đang hoạt động mà không cần đọc code.

## 1. Sơ Đồ Kiến Trúc Tổng Quan (Tính đến Phase 2)

```mermaid
flowchart TD
    UI["Demo UI (ui/index.html -> /ui)\nSSE Timeline + Risk Table + HITL Approve/Reject"]
    API["FastAPI Gateway (src/api/main.py)\nRequest-ID + Rate Limiter + /health + /api/v1/*"]
    REDIS[("Redis 7 (192MB cap)\nCache + Rate Limit + ARQ Queue")]
    MINIO[("MinIO S3 (384MB cap)\nRaw PDF Storage")]
    WORKER["ARQ Worker (src/ingestion/worker.py)\nDocling + Table-Aware Chunker + Embedder"]
    QDRANT[("Qdrant (512MB cap)\nHybrid Dense + BM25 Sparse + ACL")]
    PG[("PostgreSQL 16 (384MB cap)\n4 Business Tables + docops_readonly\n+ ingestion_jobs + audit_logs + LangGraph Checkpoints")]

    LG["LangGraph StateGraph (src/agent/graph.py)"]
    G1["1. guardrail_node\nPrompt Injection + PII Masking"]
    G2["2. router_node\nIntent & HITL Classification"]
    G3["3. agent_node\nMCP Tool Calling"]
    G4["4. grade_and_rewrite_node\nCorrective RAG (max 2 retries)"]
    G5["5. synthesize_node\nGrounded Answer & Citations"]
    G6["6. hitl_approval_node\nPostgres Checkpoint + interrupt()"]

    MCP["MCP Tool Server (src/mcp_server/server.py)"]
    T1["search_enterprise_docs"]
    T2["query_contract_db (Read-Only)"]
    T3["extract_contract_risks (Pydantic JSON)"]
    LLM["Hybrid LLM Router (src/agent/llm_router.py)\nLight/Strong Tier: Gemini Primary -> Groq Fallback"]

    UI -->|"POST /api/v1/chat/stream (SSE)"| API
    UI -->|"POST /api/v1/approvals/{thread_id}"| API
    API -->|"Upload PDF (202)"| MINIO
    API -->|"Enqueue / Cache / Rate Limit"| REDIS
    REDIS --> WORKER
    WORKER --> MINIO
    WORKER --> QDRANT
    WORKER --> PG

    API -->|"Run / Resume Thread"| LG
    LG --> G1 --> G2 --> G3 --> G4
    G4 -->|"Relevance < 0.25 & retry <= 2"| G3
    G4 -->|"Verified"| G5
    G5 -->|"requires_approval=true"| G6

    G3 <-->|"MCP Protocol / Toolset"| MCP
    MCP --> T1 --> QDRANT
    MCP --> T2 --> PG
    MCP --> T3 --> QDRANT
    T3 <--> LLM
    G5 <--> LLM
    G6 -.->|"AsyncPostgresSaver"| PG
    API -.->|"audit_logs"| PG
```

## 2. Luồng Agentic RAG + MCP Tools + Corrective RAG + HITL SSE (Phase 2)

```mermaid
sequenceDiagram
    participant U as User (Pháp chế / UI)
    participant API as FastAPI SSE Gateway
    participant GR as Guardrail Node
    participant AG as LangGraph Agent + Grader
    participant MCP as MCP Tool Server
    participant LLM as Hybrid LLM Router (Gemini -> Groq)
    participant PG as PostgreSQL (Checkpoints + RO DB)

    U->>API: POST /api/v1/chat/stream {query, user_role="legal", thread_id}
    API->>GR: Kiểm tra Prompt Injection & che PII (SĐT, email, CCCD)
    alt Phát hiện Prompt Injection / vượt quyền phòng ban
        GR-->>API: intent="blocked" (chặn ngay, không gọi Tool/LLM)
        API-->>U: SSE event: token + done (blocked)
    else An toàn
        GR->>AG: sanitized_query -> router_node (intent="multi_hop_audit")
        API-->>U: SSE event: node_start
        AG->>MCP: search_enterprise_docs(query, role="legal")
        API-->>U: SSE event: tool_call (search_enterprise_docs)
        AG->>MCP: query_contract_db(supplier="ABC", months=6)
        MCP->>PG: SELECT read-only (user docops_readonly)
        API-->>U: SSE event: tool_call (query_contract_db)
        AG->>MCP: extract_contract_risks(doc_id="cnt_2026_abc_01", role="legal")
        API-->>U: SSE event: tool_call (extract_contract_risks)
        AG->>AG: grade_and_rewrite_node (nếu relevance thấp -> rewrite tối đa 2 vòng)
        AG->>LLM: synthesize_node (tier="strong"; lỗi Primary -> tự fallback Groq)
        AG->>PG: hitl_approval_node lưu checkpoint & gọi interrupt()
        API-->>U: SSE event: token + approval_required + done
    end

    U->>API: POST /api/v1/approvals/{thread_id} {action: "approve", comment}
    API->>PG: Resume LangGraph Command(resume=...) từ checkpoint Postgres
    PG-->>API: Trả kết quả duyệt + ghi audit_logs
    API-->>U: 200 OK {approval_status: "approved", alert_sent: true}
```

## 3. Vai Trò Các Module Trong `src/` và `ui/`

| Thư mục / Module | Phase | Vai trò |
| :--- | :---: | :--- |
| `src/core/config.py` | 0 | Quản lý biến môi trường bằng `pydantic-settings`. |
| `src/core/logging.py`, `security.py`, `cache.py`, `rate_limit.py` | 1 | JSON logging gắn `request_id`, whitelist ACL, Redis versioned cache `O(1)` và rate limiter 20 req/phút. |
| `src/db/models.py`, `session.py`, `repositories.py` | 1 | SQLAlchemy 2.0 async ORM cho 6 bảng (`suppliers`, `contracts`, `penalty_history`, `invoices`, `ingestion_jobs`, `audit_logs`). |
| `src/ingestion/` (`storage.py`, `parser.py`, `embeddings.py`, `vector_store.py`, `worker.py`) | 1 | MinIO/S3 async storage, Docling table-aware parser, Dense+Sparse BM25 embeddings, Qdrant Hybrid RRF + ACL và ARQ worker. |
| `src/mcp_server/schemas.py`, `server.py` | 2 | Official MCP 2.x `MCPServer` + 3 tools (`search_enterprise_docs`, `query_contract_db` read-only, `extract_contract_risks` Pydantic Structured Output). |
| `src/agent/guardrails.py` | 2 | Chặn Prompt Injection (song ngữ Anh/Việt), SQL DML và che PII (email, SĐT, CCCD) trước khi gọi Cloud LLM. |
| `src/agent/llm_router.py` | 2 | Hybrid LLM Router theo độ phức tạp (`light`/`strong`) với cơ chế auto-fallback Gemini → Groq. |
| `src/agent/state.py`, `graph.py` | 2 | LangGraph `StateGraph` (6 nodes, Corrective RAG giới hạn `max_retries=2`, HITL `interrupt()` lưu checkpoint PostgreSQL). |
| `src/api/` (`main.py`, `deps.py`, `routes_documents.py`, `routes_chat.py`) | 1–2 | FastAPI Gateway phục vụ `/health`, upload/jobs/search, SSE `/api/v1/chat/stream`, `/api/v1/approvals/{thread_id}` và `/ui`. |
| `ui/index.html` | 2 | Giao diện web nhẹ (zero-build) hiển thị SSE real-time timeline, bảng rủi ro Pydantic, trích dẫn trang và nút Approve/Reject HITL. |
