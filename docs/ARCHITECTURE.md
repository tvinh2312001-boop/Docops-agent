# Kiến Trúc Hệ Thống — DocOps-Agent

> Tài liệu này được cập nhật cộng dồn sau mỗi Phase để mô tả chính xác mọi thành phần đang hoạt động mà không cần đọc code.

## 1. Sơ Đồ Kiến Trúc Tổng Quan (Tính đến Phase 4 — Production Cloud + MLOps)

```mermaid
flowchart TD
    UI["Demo UI (ui/index.html -> /ui)\nSSE Timeline + Risk Table + HITL"]
    GHA["GitHub Actions CI/CD\nci.yml | eval-gate.yml | cd.yml"]
    GAR["Google Artifact Registry (GAR)\nMulti-stage Image (~200MiB runtime)"]

    API["FastAPI Gateway (Cloud Run / K8s HPA 2..6)\nRequest-ID + Rate Limit + /health + /metrics"]
    REDIS[("Redis / Upstash\nCache + Rate Limit + ARQ Queue")]
    OBJ[("MinIO Local / GCS Bucket\nRaw PDF Storage")]
    WORKER["ARQ Worker (Local Docling / Cloud pypdf)\nChunker + Embedding API"]
    QDRANT[("Qdrant / Qdrant Cloud\nHybrid Dense + BM25 + ACL")]
    PG[("PostgreSQL / Neon\n4 Business Tables + docops_readonly\n+ Checkpoints + audit_logs")]

    LG["LangGraph StateGraph\nGuardrail -> Router -> MCP Agent -> Corrective RAG -> HITL"]
    MCP["MCP Tool Server (3 Tools)\nRAG | Read-Only SQL | Pydantic Risk Extractor"]
    LLM["Hybrid LLM Router\nLight/Strong: Gemini Primary -> Groq Fallback"]

    LF["Langfuse Cloud Free Tier\nTraces + Tool Calls + Latency"]
    PROM["Prometheus (:9091)\nScrapes /metrics"]
    GRAF["Grafana (:3002)\n5-Panel Production Dashboard"]
    MLF["MLflow (:5000, profile mlops)\nExperiment Tracking (Baseline -> V1 -> V2)"]

    GHA -->|"Eval Gate PASS -> Build & Push"| GAR
    GAR -->|"Deploy"| API
    UI --> API
    API --> REDIS
    API --> OBJ
    REDIS --> WORKER
    WORKER --> OBJ
    WORKER --> QDRANT
    WORKER --> PG

    API --> LG
    LG <--> MCP
    MCP --> QDRANT
    MCP --> PG
    LG <--> LLM
    LG -.->|"AsyncPostgresSaver"| PG

    API -.->|"Async Batch Trace"| LF
    PROM -->|"GET /metrics"| API
    GRAF --> PROM
    GHA -.->|"eval/run_eval.py"| MLF
```

## 2. Luồng CI/CD Automated Eval Gate & Observability (Phase 4)

```mermaid
sequenceDiagram
    participant Dev as Developer (PR)
    participant CI as GitHub Actions (ci.yml + eval-gate.yml)
    participant CD as GitHub Actions (cd.yml)
    participant Cloud as GCP Artifact Registry + Cloud Run
    participant Prom as Prometheus + Grafana
    participant LF as Langfuse Cloud

    Dev->>CI: Mở Pull Request sửa src/agent/ hoặc prompt
    CI->>CI: ruff check + mypy src + pytest (22 tests) + docker build
    CI->>CI: eval/run_eval.py --mode gate (28 câu phân tầng)
    alt Faithfulness < 0.85 hoặc Tool-Call < 0.90 hoặc Block < 0.95
        CI-->>Dev: FAIL CI — Chặn merge tự động
    else Eval Gate PASS
        CI-->>Dev: PASS — Cho phép merge vào main
        Dev->>CD: Merge PR vào main
        CD->>Cloud: Build & Push multi-stage image -> Deploy Cloud Run (512Mi)
    end

    Cloud-->>Prom: Expose /metrics (RPS, 5xx, TTFT P95, Cache Hit Ratio, LLM Fallback)
    Cloud-->>LF: Gửi async trace batch cho từng phiên chat/HITL
```

## 3. Vai Trò Toàn Bộ Module Trong Dự Án

| Thư mục / Module | Phase | Vai trò |
| :--- | :---: | :--- |
| `src/core/` (`config`, `logging`, `security`, `cache`, `rate_limit`, `observability`) | 0–4 | Cấu hình, JSON logging, ACL, Redis cache `O(1)`, rate limiter, Prometheus metrics & Langfuse Cloud tracer. |
| `src/db/` (`models`, `session`, `repositories`) | 1 | Async SQLAlchemy 2.0 ORM cho 6 bảng nghiệp vụ/hệ thống. |
| `src/ingestion/` (`storage`, `parser`, `embeddings`, `vector_store`, `worker`) | 1 | MinIO/S3 async storage, Docling/pypdf parser, Dense+Sparse BM25 embeddings, Qdrant Hybrid RRF + ACL, ARQ worker. |
| `src/mcp_server/` (`schemas`, `server`) | 2 | Official MCP 2.x `MCPServer` + 3 tools (`search_enterprise_docs`, `query_contract_db` read-only, `extract_contract_risks`). |
| `src/agent/` (`guardrails`, `llm_router`, `state`, `graph`) | 2 | Guardrails/PII, Hybrid LLM Router + Fallback, LangGraph StateGraph (Corrective RAG max 2 vòng, Postgres HITL). |
| `src/api/` (`main`, `deps`, `routes_documents`, `routes_chat`) & `ui/index.html` | 1–4 | FastAPI Gateway (`/health`, `/metrics`, `/api/v1/*`, `/ui`). |
| `eval/` (`dataset/golden_qa.jsonl`, `run_eval.py`, `locustfile.py`, `reports/`) | 3 | Golden Dataset 100 câu, pipeline eval MLflow + Eval Gate + Locust load test. |
| `Dockerfile`, `infra/terraform/`, `infra/k8s/`, `infra/monitoring/`, `.github/workflows/` | 4 | Multi-stage Cloud container (`200.4 MiB` runtime RAM), GCP Cloud Run Terraform, K8s HPA, Prometheus + Grafana 5-panel dashboard & GitHub Actions CI/Eval-Gate/CD. |
| `docker-compose.yml` (profile `app`), `docs/assets/`, `docs/DEMO_SCRIPT.md`, `docs/PORTFOLIO_AND_INTERVIEW.md` | 5 | Đóng gói 1 lệnh `docker compose --profile core --profile app up -d`, 3 ảnh chụp thực tế (UI SSE+HITL, MLflow, Grafana), kịch bản demo 2–3 phút, mẫu CV & 5 câu hỏi phỏng vấn System Design. |
