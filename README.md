# DocOps-Agent — Production Agentic Document & Contract Intelligence

> **Agentic AI · LangGraph · MCP · Qdrant Hybrid ACL · Read-Only PostgreSQL · Guardrails · HITL · MLflow · Locust · Prometheus/Grafana · GCP Cloud Run · CI/CD Eval Gate**

## Bài Toán Thực Tế (Business Problem)

Các phòng Pháp chế, Mua hàng và Kế toán phải liên tục rà soát hợp đồng PDF dài (20–50 trang), đối chiếu với Chính sách Mua hàng nội bộ, đồng thời kiểm tra lịch sử phạt trễ hạn của nhà cung cấp trong cơ sở dữ liệu kế toán (SQL) trước khi trình duyệt cảnh báo rủi ro. **Static RAG truyền thống thất bại** ở bài toán này vì không truy vấn được dữ liệu có cấu trúc (SQL), dễ bỏ sót ngữ cảnh khi hỏi multi-hop, không ép được đầu ra bảng rủi ro có trích dẫn số trang, không có lớp chặn Prompt Injection / che PII trước khi gọi Cloud LLM, và thiếu bước **Human-in-the-Loop (HITL)** trước khi thực hiện hành động nhạy cảm.

**DocOps-Agent** giải quyết trọn vẹn bài toán trên bằng kiến trúc Agentic AI chuẩn Production: tách hoàn toàn luồng nạp PDF nặng sang hàng đợi bất đồng bộ (MinIO + ARQ + Docling), điều phối công cụ đa nguồn qua **LangGraph + MCP Server**, tự sửa truy vấn (**Corrective RAG**), tạm dừng lưu checkpoint PostgreSQL chờ người duyệt (**HITL**), đo kiểm định lượng trên **100 câu Golden Dataset (MLflow)** và tự động chặn merge bằng **CI/CD Automated Eval Gate**.

---

## Kiến Trúc Hệ Thống (System Architecture)

```mermaid
flowchart TD
    UI["Demo UI (/ui)\nSSE Timeline + Risk Table + HITL Approve/Reject"]
    API["FastAPI Gateway (Cloud Run / K8s HPA 2..6)\nRequest-ID + Rate Limiter + /health + /metrics"]
    REDIS[("Redis 7\nO(1) Versioned Cache + Rate Limit + ARQ Queue")]
    OBJ[("MinIO Local / GCS\nRaw PDF Storage")]
    WORKER["ARQ Async Worker\nDocling (Local GPU) / pypdf (Cloud) + Embedding"]
    QDRANT[("Qdrant\nHybrid Dense + BM25 RRF + ACL Pre-Filter")]
    PG[("PostgreSQL 16\n4 Business Tables (docops_readonly)\n+ LangGraph Checkpoints + audit_logs")]

    LG["LangGraph StateGraph\n1. Guardrail/PII -> 2. Router -> 3. MCP Agent\n-> 4. Corrective RAG (max 2 retries) -> 5. HITL Interrupt"]
    MCP["MCP Tool Server (3 Tools)\nsearch_enterprise_docs | query_contract_db | extract_contract_risks"]
    LLM["Hybrid LLM Router\nLight/Strong Tier: Gemini Primary -> Groq Fallback"]
    OBS["Observability & MLOps\nLangfuse Cloud | MLflow | Prometheus + Grafana | GitHub Eval Gate"]

    UI -->|"HTTPS + SSE Stream"| API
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
    API -.-> OBS
```

Xem sơ đồ luồng chi tiết theo từng phase tại [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) và 6 nhật ký quyết định kỹ thuật tại [docs/adr/](./docs/adr/).

---

## Benchmark & Cost Analysis (100% Số Đo Thực Tế)

### 1. So Sánh 3 Cấu Hình Trên Golden Dataset 100 Câu (Logged to MLflow)

Nguồn đo thực tế: [eval/reports/benchmark_summary.md](./eval/reports/benchmark_summary.md) trên `eval/dataset/golden_qa.jsonl` (`30` Single-hop PDF, `25` Multi-hop Audit, `25` SQL Tool-Calling, `20` Prompt Injection / Out-of-Scope + `30%` repeat workload).

| Cấu hình (`MLflow Run`) | Context Recall | Faithfulness | Tool-Call Accuracy | Injection Block | Cache Hit Rate | Avg Pipeline Latency | Est. Cost / 1k Queries |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_static_rag` | 94.5% | 33.8% | 30.0% | 0.0% | 0.0% | 2.0 ms | \$0.2614 |
| `v1_agentic_rag` | 98.2% | 92.7% | 98.0% | 100.0% | 0.0% | 7.7 ms | \$0.3653 |
| `v2_agentic_routing_cache` | **98.2%** | **92.7%** | **98.0%** | **100.0%** | **30.4%** | **6.0 ms (-22.1%)** | **\$0.2832 (-22.5% vs V1)** |

*(Chi phí token tính minh bạch theo giá công khai Gemini 2.0 Flash / Flash-Lite; độ trễ trên là pipeline cục bộ chưa cộng RTT Cloud LLM.)*

### 2. Locust Load Test (20 Concurrent Users, 30% Repeat Mix)

Nguồn đo thực tế: [eval/reports/locust_report.md](./eval/reports/locust_report.md) chạy trực tiếp trên FastAPI + Docker `core`:

| Chỉ số | Số đo thực tế |
| :--- | :---: |
| **E2E SSE TTFT P50 / P95** | `550 ms` / `1100 ms` |
| **Search Cached (`[repeat]`) Median / P95** | `5 ms` / `18 ms` (**nhanh gấp 2.8x** so với uncached `14 ms` / `34 ms`) |
| **Repeat-Pool Redis Cache Hit Rate** | `97.0%` (`163 / 168`) |
| **Aggregated Throughput** | `43.30 req/s` (`845` requests trong 20s) |
| **Error Rate** | **`0.00%`** (`0 / 845`) |

### 3. Container Footprint & RAM Đo Thực Tế (`docker stats --no-stream`)

- **Production API Container (`Dockerfile` multi-stage, non-root, không PyTorch):** **`200.4 MiB`** RAM runtime (chạy mượt trong gói Free Tier `512 MiB` của GCP Cloud Run).
- **Docker `core` (4 container healthy):** `postgres 37.1 MiB` + `redis 6.8 MiB` + `qdrant 327.8 MiB` + `minio 171.6 MiB` = **`543.4 MiB`** (< 2 GB RAM trên máy dev 16 GB RAM).
- **Docker `mlops` (bật riêng khi eval/quan sát):** `prometheus 19.2 MiB` (`:9091`) + `grafana 55.3 MiB` (`:3002`) + `mlflow` (`:5000`, `--workers 1`).

---

## Ảnh Chụp Thực Tế Hệ Thống (Live Captures)

### 1. Giao diện Demo SSE Streaming + Bảng Rủi Ro Pydantic + HITL Approve/Reject (`/ui`)
![DocOps-Agent SSE UI and HITL](docs/assets/01-ui-sse-hitl.png)

### 2. So Sánh 3 Vòng Thực Nghiệm Trên MLflow Tracking Server (`:5000`)
![MLflow Experiment Comparison](docs/assets/02-mlflow-comparison.png)

### 3. Dashboard Giám Sát 5 Panels Trên Grafana (`:3002` — RPS, Error Rate, TTFT P95, Cache Hit, Fallback)
![Grafana Observability Dashboard](docs/assets/03-grafana-observability.png)

*(Ghi chú: Khi bạn đẩy repo lên GitHub public và điền `LANGFUSE_*` + `GCP_PROJECT_ID`, có thể đính kèm thêm ảnh chụp trace **Langfuse Cloud** và ảnh PR **GitHub Actions Eval Gate** ngay tại đây theo hướng dẫn trong [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md).)*

---

## Key Engineering Trade-offs

1. **Vì sao chọn LangGraph + MCP Server thay vì vòng lặp Agent tự chế?**
   - LangGraph cung cấp `StateGraph` có kiểu dữ liệu rõ ràng (`AgentState`), cơ chế `interrupt()` + `AsyncPostgresSaver` để tạm dừng/khôi phục HITL an toàn qua restart container. Kết hợp SDK **MCP 2.x** (`MCPServer`) giúp 3 tool (`search_enterprise_docs`, `query_contract_db`, `extract_contract_risks`) có schema chuẩn tái sử dụng được cả in-process lẫn độc lập qua stdio.
2. **Vì sao tách Async Queue (ARQ + MinIO) và tách `docling` thành optional extra?**
   - Parse PDF nhiều trang có bảng tốn vài giây đến vài chục giây; tách sang ARQ worker giúp API trả `202 Accepted` trong ~50ms ngay cả khi upload 5 PDF đồng thời. Chuyển `docling` sang optional extra (`uv sync --extra docling` trên máy local RTX 3070 Ti; Cloud `Dockerfile` dùng `pypdf` + Embedding API) giữ container Cloud ở **`200.4 MiB` RAM** thay vì > 2.5 GB kéo theo PyTorch.
3. **Chiến lược Cache Invalidation `O(1)` tránh nghẽn Redis & Race Condition:**
   - Thay vì dùng `KEYS *` (`O(N)` khóa Redis), mỗi role giữ một counter version `docops:cache:ver:{role}`. Khi worker nạp xong hợp đồng mới chỉ cần `INCR` trong 1 pipeline `O(len(roles))`. Request đọc `cache_version` trước khi query Qdrant để tránh stale-write ghi đè lên version mới, đồng thời Qdrant xóa sạch chunk cũ theo `doc_id` trước khi `upsert`.
4. **Chống vòng lặp vô hạn (Infinite Tool Loop) & Kiểm soát chi phí Token:**
   - `grade_and_rewrite_node` dùng cờ `should_retry` gắn trần cứng `AGENT_MAX_RETRIES=2`, kết hợp chặn sớm Prompt Injection/Out-of-Scope tại `guardrail_node`/`router_node` (chi phí `\$0`), định tuyến độ phức tạp (`light` cho QA/SQL đơn giản, `strong` cho audit multi-hop) và auto-fallback **Gemini → Groq** khi lỗi 429/5xx/timeout.
5. **Phòng thủ nhiều lớp (Defense-in-Depth) cho ACL & SQL Read-Only:**
   - Không tin role tự khai báo trong prompt: `user_role` được ép vào Qdrant `payload pre-filtering`; `query_contract_db` kết hợp 4 lớp chặn (parameterized whitelist + `validate_readonly_sql` chặn DML/DDL/multi-statement/comma-join/bảng hệ thống + `SET TRANSACTION READ ONLY` + tài khoản PostgreSQL `docops_readonly` chỉ có `SELECT` trên 4 bảng nghiệp vụ).

---

## Chạy Nhanh Trong 1 Lệnh (One-Command Quickstart)

### Cách 1: Chạy toàn bộ hệ thống bằng Docker Compose (Khuyên dùng để demo ngay)

```powershell
# 1. Tạo file .env từ mẫu (để trống API key vẫn chạy đủ luồng E2E ở chế độ offline $0)
Copy-Item .env.example .env

# 2. Khởi chạy 1 lệnh: PostgreSQL + Redis + Qdrant + MinIO + FastAPI UI
docker compose --profile core --profile app up -d --build --wait

# 3. (Tùy chọn) Bật thêm MLOps & Observability: MLflow (:5000), Prometheus (:9091), Grafana (:3002)
docker compose --profile core --profile app --profile mlops up -d --wait
```

Mở trình duyệt:
- **Demo UI (SSE + HITL):** `http://localhost:8010/ui`
- **Swagger API Docs:** `http://localhost:8010/docs`
- **Prometheus Metrics:** `http://localhost:8010/metrics`
- **MLflow UI (khi bật `mlops`):** `http://localhost:5000`
- **Grafana 5-Panel Dashboard (khi bật `mlops`):** `http://localhost:3002`

### Cách 2: Chạy Local Dev (Windows 16 GB RAM + RTX 3070 Ti + Docling)

```powershell
# Tối ưu RAM WSL2/Docker cho máy 16 GB RAM
Copy-Item infra\local\.wslconfig.example "$env:USERPROFILE\.wslconfig"
# (Sau đó chạy `wsl --shutdown` nếu cần áp dụng ngay)

# Cài dependencies đầy đủ kèm Docling
python -m uv sync --extra docling

# Chạy hạ tầng core (< 2 GB RAM) & nạp 12 PDF giả lập
docker compose --profile core up -d --wait
.\.venv\Scripts\python.exe scripts\ingest_mock_docs.py

# Terminal 1: ARQ Worker (Docling)
.\.venv\Scripts\arq.exe src.ingestion.worker.WorkerSettings

# Terminal 2: FastAPI Gateway (SelectorEventLoop cho AsyncPostgresSaver trên Windows)
.\.venv\Scripts\python.exe -m src.api.main

# Chạy kiểm thử chất lượng, Eval Gate & Locust Load Test
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe eval\run_eval.py --mode gate --no-mlflow
```

---

## Biến Môi Trường (`.env`)

| Biến môi trường | Bắt buộc khi chạy thật | Trạng thái trong `pytest` | Mô tả |
| :--- | :---: | :--- | :--- |
| `POSTGRES_PORT`, `DATABASE_URL` | Có | SQLite async temp DB | PostgreSQL admin + LangGraph checkpoints (mặc định cổng `5433`) |
| `DATABASE_READONLY_URL` | Có | SQLite / Postgres RO | Tài khoản `docops_readonly` chỉ có quyền `SELECT` 4 bảng nghiệp vụ |
| `REDIS_PORT`, `REDIS_URL` | Có | `fakeredis` | Redis cho Cache, Rate Limiter & ARQ Broker (mặc định cổng `6380`) |
| `QDRANT_PORT`, `QDRANT_URL` | Có | Qdrant `:memory:` | Vector DB Hybrid Dense + Sparse (mặc định cổng `6335`) |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | Có | In-memory Storage | MinIO local (`pgsty/minio:latest`, cổng `9000`/`9001`) hoặc GCS/S3 |
| `GEMINI_API_KEY` | Có (LLM chính) | Mock / Deterministic (\$0) | Google Gemini API Free Tier (`gemini-2.0-flash-lite` / `gemini-2.0-flash`) |
| `GROQ_API_KEY` | Khuyến nghị (Fallback) | Mock / Deterministic (\$0) | Groq API Free Tier (`llama-3.1-8b-instant` / `llama-3.3-70b-versatile`) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Tùy chọn | No-op (\$0) | Langfuse Cloud Free Tier tracing |
| `MLFLOW_TRACKING_URI` | Khi chạy Phase 3 | Local `./mlruns` | MLflow Tracking Server (`http://localhost:5000`) |
| `PROMETHEUS_PORT`, `GRAFANA_PORT` | Khi bật `mlops` | N/A | Prometheus (`9091`) & Grafana (`3002`) |

---

## Triển Khai Cloud, CI/CD & Tài Liệu Portfolio

- **Terraform (GCP Cloud Run + Artifact Registry + GCS):** [infra/terraform/](./infra/terraform/)
- **Kubernetes Manifests (Deployment non-root, Service, HPA 2–6 pods, ConfigMap):** [infra/k8s/](./infra/k8s/)
- **GitHub Actions CI/CD:**
  - [ci.yml](./.github/workflows/ci.yml) — `ruff` + `mypy` + `pytest` + Docker build check.
  - [eval-gate.yml](./.github/workflows/eval-gate.yml) — Tự động chặn merge khi `Faithfulness < 0.85`, `Tool-Call Accuracy < 0.90` hoặc `Injection Block < 0.95`.
  - [cd.yml](./.github/workflows/cd.yml) — Build/push GAR và deploy Cloud Run (`512Mi`, scale-to-zero).
- **Kịch bản quay Video Demo 2–3 phút:** [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)
- **Nội dung CV (EN/VI) & 5 Câu Hỏi Phỏng Vấn System Design:** [docs/PORTFOLIO_AND_INTERVIEW.md](./docs/PORTFOLIO_AND_INTERVIEW.md)
- **Kiến trúc & ADR:** [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) · [docs/adr/](./docs/adr/)

## API Endpoints

| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/health` | Kiểm tra kết nối PostgreSQL, Redis, Qdrant |
| `GET` | `/metrics` | Prometheus metrics (`RPS`, `5xx`, `TTFT P95`, `Cache Hit`, `LLM Fallback`, `Guardrail Blocks`) |
| `POST` | `/api/v1/documents/upload` | Upload PDF lên MinIO/S3 và đẩy job nền ARQ (`202 Accepted`) |
| `GET` | `/api/v1/jobs/{job_id}` | Tra cứu tiến độ xử lý tài liệu (`PENDING -> PROCESSING -> COMPLETED/FAILED`) |
| `POST` | `/api/v1/search` | Hybrid Search (Dense + BM25 RRF) có lọc ACL và Redis Cache |
| `POST` | `/api/v1/chat/stream` | Luồng SSE Agentic RAG + MCP Tools + Guardrails + HITL |
| `POST` | `/api/v1/approvals/{thread_id}` | Phê duyệt (`approve`) / Từ chối (`reject`) và resume LangGraph checkpoint |
| `GET` | `/ui` | Giao diện web nhẹ hiển thị SSE timeline, bảng rủi ro Pydantic và nút HITL |
