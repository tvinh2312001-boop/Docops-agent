# Kiến Trúc Hệ Thống — DocOps-Agent

> Tài liệu này được cập nhật cộng dồn sau mỗi Phase để mô tả chính xác mọi thành phần đang hoạt động mà không cần đọc code.

## 1. Sơ Đồ Kiến Trúc Tổng Quan (Tính đến Phase 3)

```mermaid
flowchart TD
    UI["Demo UI (ui/index.html -> /ui)\nSSE Timeline + Risk Table + HITL"]
    LOCUST["Locust Load Test (eval/locustfile.py)\n20 Concurrent Users + 30% Repeat Mix"]
    EVAL["Eval Pipeline (eval/run_eval.py)\n100 Golden Cases: Baseline vs V1 vs V2 + Eval Gate"]

    API["FastAPI Gateway (src/api/main.py)\nRequest-ID + Rate Limiter + SSE + HITL"]
    REDIS[("Redis 7 (192MB)\nCache + Rate Limit + ARQ Queue")]
    MINIO[("MinIO S3 (384MB)\nRaw PDF Storage")]
    WORKER["ARQ Worker (src/ingestion/worker.py)\nDocling + Chunker + Embedder"]
    QDRANT[("Qdrant (512MB)\nHybrid Dense + BM25 + ACL")]
    PG[("PostgreSQL 16 (384MB)\nBusiness Tables + docops_readonly + Checkpoints + Audit")]

    LG["LangGraph StateGraph (src/agent/graph.py)\nGuardrail -> Router -> MCP Agent -> Corrective RAG -> HITL"]
    MCP["MCP Tool Server (src/mcp_server/server.py)\nsearch_enterprise_docs | query_contract_db | extract_contract_risks"]
    LLM["Hybrid LLM Router (src/agent/llm_router.py)\nLight/Strong: Gemini Primary -> Groq Fallback"]
    MLF[("MLflow Server (profile mlops, 384MB)\nExperiment Tracking & Benchmark Runs")]

    UI --> API
    LOCUST -->|"HTTP + SSE Load"| API
    API --> REDIS
    API --> MINIO
    REDIS --> WORKER
    WORKER --> MINIO
    WORKER --> QDRANT
    WORKER --> PG

    API --> LG
    LG <--> MCP
    MCP --> QDRANT
    MCP --> PG
    LG <--> LLM
    LG -.->|"AsyncPostgresSaver"| PG

    EVAL -->|"Run 1/2/3 & Gate"| LG
    EVAL -->|"Log Metrics & Params"| MLF
```

## 2. Luồng Thực Nghiệm Đánh Giá, MLflow Tracking & Locust Load Test (Phase 3)

```mermaid
sequenceDiagram
    participant Dev as Engineer / CI Runner
    participant Eval as eval/run_eval.py
    participant Sys as DocOps Harness (Qdrant + SQL + Redis + LangGraph)
    participant MLF as MLflow Tracking Server (:5000)
    participant Loc as Locust (20 Users)
    participant API as Live FastAPI + Docker Core

    Dev->>Eval: Chạy --mode full trên 100 câu (golden_qa.jsonl + 30% repeat)
    loop 3 Variants (Baseline -> V1 -> V2)
        Eval->>Sys: Thực thi từng câu hỏi, đo Recall/Faithfulness/Tools/Injection/Latency/Cost
        Sys-->>Eval: Kết quả thật từng variant
        Eval->>MLF: mlflow.start_run() + log_params() + log_metrics()
    end
    Eval-->>Dev: Xuất eval/reports/benchmark_summary.md & benchmark_results.json

    Dev->>Loc: locust --headless -u 20 -r 5 -t 20s
    Loc->>API: Gửi hỗn hợp Search (30% lặp Redis Cache) + SSE Chat Stream
    API-->>Loc: Trả kết quả + SSE TTFT P50/P95 + cache_hit
    Loc-->>Dev: Xuất eval/reports/locust_report.md (0% error rate)
```

## 3. Vai Trò Các Module Trong Dự Án

| Thư mục / Module | Phase | Vai trò |
| :--- | :---: | :--- |
| `src/core/` (`config`, `logging`, `security`, `cache`, `rate_limit`) | 0–1 | Cấu hình `pydantic-settings`, JSON logging, whitelist ACL, Redis versioned cache `O(1)` và rate limiter. |
| `src/db/` (`models`, `session`, `repositories`) | 1 | Async SQLAlchemy 2.0 ORM cho 6 bảng nghiệp vụ/hệ thống. |
| `src/ingestion/` (`storage`, `parser`, `embeddings`, `vector_store`, `worker`) | 1 | MinIO/S3 async storage, Docling table-aware parser, Dense+Sparse BM25 embeddings, Qdrant Hybrid RRF + ACL (tự xóa chunk cũ khi re-upload & cache trạng thái collection), ARQ worker. |
| `src/mcp_server/` (`schemas`, `server`) | 2 | Official MCP 2.x `MCPServer` + 3 tools (`search_enterprise_docs`, `query_contract_db` read-only, `extract_contract_risks` Pydantic JSON). |
| `src/agent/` (`guardrails`, `llm_router`, `state`, `graph`) | 2 | Prompt Injection + PII Masking, Hybrid LLM Router (tái sử dụng `httpx.AsyncClient`) + Fallback, LangGraph StateGraph (Corrective RAG max 2 vòng, Postgres HITL). |
| `src/api/` (`main`, `deps`, `routes_documents`, `routes_chat`) & `ui/index.html` | 1–2 | FastAPI Gateway (có `event: error` trong SSE và `SelectorEventLoop` trên Windows) + Demo UI. |
| `eval/` (`dataset/golden_qa.jsonl`, `run_eval.py`, `locustfile.py`, `reports/`) | 3 | Golden Dataset 100 câu, pipeline so sánh 3 runs + Eval Gate + MLflow logging + Locust load test. |
