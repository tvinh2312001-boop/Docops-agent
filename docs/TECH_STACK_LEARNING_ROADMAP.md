# Lộ Trình Tổng Hợp Công Nghệ Cần Học Để Nắm Vững `DocOps-Agent`

> **Mục đích:** Bản đồ tổng hợp **100% công nghệ** đang chạy trong `docops-agent`, sắp xếp theo thứ tự học hợp lý và cá nhân hóa theo nền tảng sẵn có của bạn (*FastAPI, Qdrant, Docling, On-premise LLM/RAG, Python*). Mỗi công nghệ đều chỉ rõ **Bản chất (Why/How)**, **vị trí chính xác trong repo**, **kiến thức cốt lõi cần nắm** và **lệnh thực hành ngay trên máy**.

---

## 1. Bản Đồ 6 Khối Công Nghệ & Mức Độ Ưu Tiên Học

```mermaid
flowchart LR
    B1["Khối 1: Python Engineering\nuv, Pydantic v2, ruff, mypy, pytest"]
    B2["Khối 2: Async Backend & Data\nFastAPI, SQLAlchemy Async, PostgreSQL RO,\nRedis, ARQ, MinIO/S3"]
    B3["Khối 3: Retrieval & Parsing\nDocling, Qdrant Hybrid RRF + ACL"]
    B4["Khối 4: Agentic AI Core\nLangGraph, MCP 2.x, Guardrails/PII,\nHybrid LLM Router, SSE, HITL"]
    B5["Khối 5: AI Eval & Performance\nGolden Dataset, RAGAS Metrics,\nMLflow, Locust"]
    B6["Khối 6: Cloud, DevOps & Observability\nMulti-stage Docker, Terraform (GCP Cloud Run),\nKubernetes/HPA, GitHub Actions Eval Gate,\nPrometheus, Grafana, Langfuse"]

    B1 --> B2 --> B3 --> B4 --> B5 --> B6
```

### Phân Loại Ưu Tiên Dựa Trên Nền Tảng Sẵn Có Của Bạn

| Mức ưu tiên | Nhóm công nghệ | Lý do |
| :---: | :--- | :--- |
| **P0 — Học sâu nhất (Trọng tâm JD 3+ năm)** | **LangGraph** (`StateGraph`, `interrupt`, Postgres Checkpointer), **MCP 2.x**, **Guardrails & PII**, **Hybrid LLM Router + Fallback**, **SSE Streaming** | Đây là lõi Agentic AI phân biệt AI Engineer 3+ năm với Static RAG cơ bản. |
| **P0 — Học sâu nhất (Lấp khoảng trống Cloud/MLOps)** | **MLflow**, **Locust**, **GitHub Actions CI/CD + Automated Eval Gate**, **Terraform (GCP Cloud Run)**, **Kubernetes + HPA**, **Prometheus + Grafana + Langfuse** | Lấp trực tiếp khoảng trống Cloud + MLOps mà các JD Senior AI Engineer đòi hỏi. |
| **P1 — Đào sâu Production Patterns** | **Redis** (O(1) Versioned Cache Invalidation, Atomic Rate Limiter), **ARQ Async Worker**, **PostgreSQL Read-Only Role & SQLAlchemy 2.0 Async**, **Multi-stage Docker** | Biết viết code chạy được là chưa đủ — phỏng vấn sẽ hỏi rất xoáy về race condition, memory cap, security và scale. |
| **P2 — Ôn nhanh điểm nâng cao trong repo** | **FastAPI**, **Qdrant** (Hybrid Dense+BM25 RRF + ACL Pre-filter), **Docling** (tách optional extra), **`uv` / `ruff` / `mypy` / `pytest`** | Bạn đã có nền tảng; chỉ cần nắm đúng các kỹ thuật nâng cao áp dụng trong dự án này. |

---

## 2. Chi Tiết Từng Công Nghệ Trong Dự Án

### Khối 1: Python Engineering & Code Quality (Nền Tảng Kỹ Sư Phần Mềm)

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **`uv`** | Trình quản lý Python + package viết bằng Rust, nhanh gấp 10–100x `pip`, khóa chính xác toàn bộ cây phụ thuộc qua `uv.lock`. | `pyproject.toml`, `.python-version`, `uv.lock`, `Dockerfile` | Khác biệt `uv sync --dev`, `--extra docling`, `--frozen --no-dev`; cách tách optional dependency để container Cloud không kéo PyTorch. |
| **`Pydantic v2` & `pydantic-settings`** | Validate dữ liệu đầu vào/ra ở biên tin cậy (API request, `.env`, Structured Output của LLM) với lõi Rust siêu nhanh. | `src/core/config.py`, `src/mcp_server/schemas.py`, `src/api/routes_*.py` | `BaseModel`, `Field(ge=..., le=...)`, `Literal`, `model_validate_json()`, `BaseSettings` + `@lru_cache`, không hardcode secret. |
| **`ruff` & `mypy --strict`** | `ruff` kiểm tra lint/format/import; `mypy` kiểm tra kiểu tĩnh trước khi chạy để bắt lỗi `None` / sai kiểu sớm. | `pyproject.toml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml` | Type hints hiện đại Python 3.11+ (`X \| None`, `Protocol`, `TypedDict`, `TypeDecorator`), hiểu `mypy` strict và `ignore_missing_imports` cho lib ngoài. |
| **`pytest` + `pytest-asyncio` + `httpx.ASGITransport`** | Kiểm thử tự động toàn bộ luồng async (FastAPI, DB, Redis, Qdrant, LangGraph) ở mức **\$0** không tốn API key. | `tests/test_phase0_*.py` → `tests/test_phase5_*.py` | Fixtures `tmp_path`, `AsyncIterator`, `fakeredis`, `sqlite+aiosqlite`, `QdrantClient(location=":memory:")`, dependency injection thay vì monkeypatch bừa bãi. |
| **`structlog`** | Ghi log dạng **JSON có cấu trúc** gắn `request_id` (qua `ContextVar`) để truy vết 1 request đi qua nhiều tầng. | `src/core/logging.py`, `src/api/main.py` | Tại sao Production dùng JSON log thay `print()`; cách `ContextVar` truyền `request_id` an toàn giữa các coroutine đồng thời. |

---

### Khối 2: Production Async Backend, Storage & Caching

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **FastAPI + Uvicorn + Lifespan + Middleware** | Cổng API bất đồng bộ; dùng `lifespan` quản lý vòng đời connection pool (DB/Redis/Qdrant/HTTP) và Middleware gắn `request_id` + Rate Limit. | `src/api/main.py`, `src/api/deps.py`, `src/api/routes_documents.py` | `asyncio` event loop (lỗi `ProactorEventLoop` vs `SelectorEventLoop` trên Windows với `psycopg3`!), `asyncio.to_thread` để bọc hàm blocking (`boto3`, `qdrant-client`, `docling`), `UploadFile.read(MAX_BYTES + 1)` chống tràn RAM. |
| **PostgreSQL 16 + SQLAlchemy 2.0 Async (`asyncpg`)** | Lưu dữ liệu nghiệp vụ (`suppliers`, `contracts`, `penalty_history`, `invoices`), trạng thái job (`ingestion_jobs`), `audit_logs` và LangGraph checkpoints. | `data/seed_db.sql`, `src/db/models.py`, `src/db/session.py`, `src/db/repositories.py` | `async_sessionmaker`, `Mapped`/`mapped_column`, `TypeDecorator` hỗ trợ dual-dialect (PostgreSQL `TEXT[]` vs SQLite test), và **phân quyền DB user `docops_readonly` chỉ có `GRANT SELECT` trên 4 bảng**. |
| **Redis 7 (Cache + Rate Limit + Queue Broker)** | 3 vai trò trên 1 dịch vụ nhẹ (~5 MiB RAM): cache truy vấn, đếm quota rate limit và làm hàng đợi cho ARQ worker. | `src/core/cache.py`, `src/core/rate_limit.py`, `docker-compose.yml` | **Versioned Namespace Cache (`docops:cache:ver:{role}`)** xóa cache `O(1)` không dùng `KEYS *`; phòng race condition stale-write; atomic pipeline `INCR + EXPIRE`; chính sách `maxmemory allkeys-lru`. |
| **ARQ (Async Redis Queue)** | Hàng đợi tác vụ nền thuần `asyncio` (nhẹ hơn Celery nhiều) để tách bước parse PDF nặng ra khỏi HTTP request. | `src/ingestion/worker.py`, `src/api/deps.py` | Mô hình `202 Accepted` + polling `GET /api/v1/jobs/{job_id}`, quản lý vòng đời `PENDING → PROCESSING → COMPLETED/FAILED`, tự retry `max_tries = 3`. |
| **MinIO / S3 (`boto3`)** | Lưu trữ file PDF gốc dạng Object Storage (tương thích hoàn toàn giữa MinIO local và AWS S3 / GCS). | `src/ingestion/storage.py`, `docker-compose.yml` | Tại sao không lưu file nhị phân trong PostgreSQL; kiểm tra magic bytes `%PDF` và regex `doc_id` chống path traversal key S3. |

---

### Khối 3: Document Parsing & Hybrid Vector Retrieval

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **Docling + `pypdf` Fallback** | Parse PDF phức tạp giữ nguyên cấu trúc bảng (Markdown table) và số trang (`prov[0].page_no`); tự fallback sang `pypdf` khi chạy container Cloud nhẹ. | `src/ingestion/parser.py` | Table-aware chunking (không cắt đứt giữa bảng biểu), trích xuất metadata (`page_number`, `section_title`, `chunk_type`), chiến lược tách `docling` sang optional extra. |
| **Qdrant (Hybrid Dense + BM25 Sparse + RRF + ACL)** | Vector DB kết hợp tìm kiếm ngữ nghĩa (**Dense Cosine**) và khớp từ khóa chính xác (**Sparse BM25 IDF** — rất quan trọng cho mã hợp đồng `cnt_2026_abc_01`, `Net-30`, `Điều 8`). | `src/ingestion/embeddings.py`, `src/ingestion/vector_store.py` | `Prefetch(dense) + Prefetch(sparse)` gộp bằng **RRF (Reciprocal Rank Fusion)**; **Payload Pre-Filtering** bắt buộc theo `allowed_roles` (cô lập HR vs Pháp chế); xóa chunk cũ theo `doc_id` trước khi re-upsert. |

---

### Khối 4: Agentic AI Core (Trọng Tâm Phỏng Vấn AI Engineer 3+ Năm)

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **LangGraph (`StateGraph` + Checkpointer + `interrupt`)** | Khung điều phối Agent có trạng thái dạng đồ thị có hướng — kiểm soát chính xác vòng lặp, rẽ nhánh và dừng chờ con người duyệt. | `src/agent/state.py`, `src/agent/graph.py`, `src/api/deps.py` | `AgentState(TypedDict)`, `add_node` / `add_conditional_edges`, **Corrective RAG** (`grade_and_rewrite_node` với cờ `should_retry` + trần `max_retries=2`), **HITL** bằng `interrupt()` + `Command(resume=...)` + `AsyncPostgresSaver` (`psycopg_pool`). |
| **MCP — Model Context Protocol (`mcp==2.4.0`)** | Giao thức chuẩn hóa kết nối Agent với công cụ/nguồn dữ liệu ngoài (tách biệt định nghĩa Tool với LLM Orchestrator). | `src/mcp_server/server.py`, `src/mcp_server/schemas.py` | Kiến trúc `MCPServer`, đăng ký `@mcp.tool()`, 3 tool thực chiến (`search_enterprise_docs`, `query_contract_db` read-only 4 lớp phòng thủ SQL, `extract_contract_risks` trả Pydantic JSON), chạy stdio vs gọi in-process. |
| **AI Guardrails & PII Masking** | Lớp tường lửa trước khi gửi prompt ra Cloud LLM: chặn Prompt Injection, SQL Injection, vượt biên ACL và che PII. | `src/agent/guardrails.py` | Chuẩn hóa Unicode tiếng Việt (`NFKD`), phòng thủ nhiều lớp (Input Guardrail + Qdrant ACL + PostgreSQL Read-Only + UI `textContent` chống XSS), regex che SĐT/email/CCCD 12 số. |
| **Hybrid LLM Router & Auto-Fallback (`httpx`)** | Phân luồng câu dễ sang model rẻ (`light`), câu phân tích sâu sang model mạnh (`strong`), và tự chuyển nhà cung cấp **Gemini → Groq** khi lỗi 429/5xx/timeout. | `src/agent/llm_router.py` | Gọi trực tiếp REST API (không kéo wrapper thừa), HTTP Keep-Alive (dùng chung `httpx.AsyncClient`), đo `fallback_count` qua Prometheus Counter. |
| **SSE Streaming (`text/event-stream`) & Frontend nhẹ** | Đẩy tiến trình suy luận từng bước (`node_start`, `tool_call`, `token`, `approval_required`, `done`, `error`) về trình duyệt theo thời gian thực để giảm TTFT cảm nhận. | `src/api/routes_chat.py`, `ui/index.html` | So sánh SSE vs WebSocket (vì sao LLM streaming chuộng SSE), `StreamingResponse`, bọc `try/except` phát `event: error`, `ReadableStream` trên JS, render DOM bằng `textContent` chống XSS. |

---

### Khối 5: AI Evaluation, Experiment Tracking & Load Testing

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **Golden Dataset & RAGAS-style Eval** | Bộ kiểm chuẩn 100 câu (4 nhóm) đo định lượng 6 chỉ số thay vì "nhìn bằng mắt": Context Recall, Faithfulness, Tool-Call Accuracy, Injection Block Rate, Latency, Cost/1k. | `eval/dataset/golden_qa.jsonl`, `scripts/generate_golden_dataset.py`, `eval/run_eval.py` | Cách thiết kế bộ test phân tầng (Single-hop / Multi-hop / Tool-SQL / Adversarial), cách tách `--mode full` (100 câu) và `--mode gate` (28 câu chạy CI < 10s). |
| **MLflow Tracking Server** | Lưu vết có hệ thống params, metrics, artifacts giữa các vòng thực nghiệm (`Baseline → V1 → V2`) để so sánh khoa học. | `docker-compose.yml` (`mlflow`), `eval/run_eval.py` | Khác biệt `mlflow-skinny` (client nhẹ) vs MLflow server container (`--workers 1` để nhẹ RAM), `set_tracking_uri`, `start_run`, `log_params`, `log_metrics`. |
| **Locust Load Testing** | Mô phỏng 10–30+ người dùng đồng thời để đo thực tế RPS, Error Rate, Cache Hit Rate và **E2E SSE TTFT P50/P95**. | `eval/locustfile.py`, `eval/reports/locust_report.md` | `HttpUser`, `@task(weight)`, custom metric `events.request.fire` để đo riêng TTFT và Redis Cache Hit; lưu ý `gevent.monkey.patch_all()` không import chung tiến trình `pytest`. |

---

### Khối 6: Cloud, Container, CI/CD & Observability (MLOps / Production)

| Công nghệ | Vai trò & Bản chất (Why → How) | File trong repo | Kiến thức cốt lõi cần nắm |
| :--- | :--- | :--- | :--- |
| **Docker Multi-Stage & Docker Compose Profiles** | Đóng gói ảnh runtime gọn (`200.4 MiB` RAM, user non-root `appuser`, `HEALTHCHECK`) và tách hạ tầng theo profile (`core` / `app` / `mlops`) cho máy 16 GB RAM. | `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `infra/local/.wslconfig.example` | Multi-stage build (`builder` vs `runtime`), `mem_limit`, `healthcheck` + `depends_on: condition: service_healthy`, quản lý `.wslconfig`. |
| **Terraform (IaC — GCP Cloud Run)** | Khai báo hạ tầng Cloud bằng code tái lập được: GCS bucket, Artifact Registry (`GAR`), Cloud Run v2 (`512Mi`, `scale-to-zero`). | `infra/terraform/*.tf` | Luồng `terraform init → plan → apply`, `variables` (`sensitive = true`), `outputs`, tại sao Cloud Run `scale-to-zero` giúp chi phí Portfolio ~\$0. |
| **Kubernetes Manifests & HPA** | Chuẩn triển khai container trên cụm K8s (GKE/EKS/kind/k3s) với khả năng tự mở rộng theo tải CPU. | `infra/k8s/*.yaml` | Quan hệ giữa `ConfigMap`, `Secret`, `Deployment` (`requests`/`limits`, `readinessProbe`/`livenessProbe`, `runAsNonRoot`), `Service` (`ClusterIP`), và `HorizontalPodAutoscaler` (`autoscaling/v2`). |
| **GitHub Actions (CI + Automated Eval Gate + CD)** | Tự động kiểm tra code, **chặn merge nếu sửa prompt làm tụt chất lượng AI**, và tự deploy khi merge vào `main`. | `.github/workflows/ci.yml`, `eval-gate.yml`, `cd.yml` | Trigger theo `paths`, Exit code khác 0 để chặn PR, xác thực Cloud không lưu JSON key tĩnh bằng **Workload Identity Federation (OIDC `id-token: write`)**. |
| **Prometheus + Grafana** | Thu thập time-series metrics từ `/metrics` và trực quan hóa 5 chỉ số sống còn của hệ thống AI Production. | `src/core/observability.py`, `infra/monitoring/` | 3 kiểu metric cơ bản (`Counter`, `Histogram`, `Gauge`), viết PromQL (`rate()`, `histogram_quantile(0.95, ...)`, `or vector(0)`), auto-provisioning datasource & dashboard JSON. |
| **Langfuse Cloud** | Tracing chuyên biệt cho LLM/Agent (khác Prometheus chỉ đo số): xem chi tiết từng prompt đã mask PII, tool calls, latency từng bước và token cost. | `src/core/observability.py`, `src/api/routes_chat.py` | Phân biệt **Metrics** (Prometheus/Grafana) vs **Logs** (structlog) vs **LLM Traces** (Langfuse); tại sao chọn Cloud Free Tier thay vì tự host ClickHouse ở local. |

---

## 3. Lộ Trình Tự Học Thực Chiến 4 Tuần (1.5 – 2 Giờ / Ngày)

| Tuần | Mục tiêu chính | Công nghệ tập trung | Bài thực hành trực tiếp trên repo |
| :---: | :--- | :--- | :--- |
| **Tuần 1** | Nắm vững tầng Async Backend, Data Security & Retrieval | `uv`, `Pydantic v2`, `SQLAlchemy Async`, `PostgreSQL RO`, `Redis Cache/RateLimit`, `ARQ`, `Qdrant Hybrid RRF + ACL` | Đọc `src/core/`, `src/db/`, `src/ingestion/`; chạy `pytest tests/test_phase1_pipeline.py -v` và thử tự phá 1 rule ACL để xem test bắt lỗi. |
| **Tuần 2** | Làm chủ Agentic AI Core & Guardrails | **LangGraph**, **MCP 2.x**, **Guardrails/PII**, **Hybrid LLM Router**, **SSE + HITL** | Đọc `src/agent/`, `src/mcp_server/`, `src/api/routes_chat.py`; bật `/ui`, chạy đủ 3 mẫu và trace từng dòng state qua `AsyncPostgresSaver`. |
| **Tuần 3** | Làm chủ AI Evaluation & Performance Engineering | **Golden Dataset**, **RAGAS metrics**, **MLflow**, **Locust** | Đọc `eval/run_eval.py` & `eval/locustfile.py`; cố tình sửa `src/agent/graph.py` để thấy Eval Gate báo đỏ; chạy Locust 20 users và đọc báo cáo TTFT/Cache Hit. |
| **Tuần 4** | Làm chủ Cloud, CI/CD & Observability + Luyện Phỏng Vấn | **Multi-stage Docker**, **Terraform**, **K8s HPA**, **GitHub Actions**, **Prometheus/Grafana**, **Langfuse** | Đọc `Dockerfile`, `infra/`, `.github/workflows/`, 6 file `docs/adr/001..006`; tập trả lời trôi chảy 5 câu hỏi xoáy trong `docs/PORTFOLIO_AND_INTERVIEW.md`. |

---

## 4. Checklist Tự Kiểm Tra "Đã Làm Chủ Hoàn Toàn Dự Án"

Hãy chỉ coi là nắm vững một công nghệ khi bạn có thể **giải thích bằng lời mình trong 60 giây** mà không cần nhìn code:

- [ ] Giải thích được vì sao dùng **Versioned Cache (`INCR`)** thay vì `KEYS *`, và làm sao tránh stale-write race condition.
- [ ] Vẽ lại được trên bảng trắng 6 node của **LangGraph StateGraph**, vòng lặp **Corrective RAG** tối đa 2 vòng và cơ chế **HITL `interrupt()` + PostgreSQL checkpoint**.
- [ ] Nêu đủ **4 lớp phòng thủ SQL Read-Only** của `query_contract_db` và **3 lớp phòng thủ Prompt Injection + ACL**.
- [ ] Giải thích vì sao tách `docling` ra optional extra và dùng Cloud Embedding API để giữ container ở **200.4 MiB RAM**.
- [ ] Đọc hiểu và viết lại được 5 truy vấn PromQL trong `infra/monitoring/grafana/dashboards/docops-dashboard.json` (`RPS`, `5xx %`, `TTFT P95`, `Cache Hit %`, `LLM Fallback`).
- [ ] Giải thích vì sao cần **CI/CD Automated Eval Gate** (kể lại ví dụ thật: lỗi cắt ngắn `[:240]` làm Faithfulness tụt còn `69.3%` dù 100% unit test vẫn pass).
- [ ] Trả lời trôi chảy toàn bộ 5 câu hỏi System Design trong [docs/PORTFOLIO_AND_INTERVIEW.md](./PORTFOLIO_AND_INTERVIEW.md).

---

> **Gợi ý bước học tiếp theo:** Nếu bạn muốn học sâu từng công nghệ một theo phong cách **hiểu bản chất (First Principles) + code demo chạy riêng + câu hỏi phỏng vấn kèm đáp án**, hãy nói ví dụ: *"Dạy tôi bản chất LangGraph + HITL Checkpointing"* hoặc *"Dạy tôi bản chất Prometheus/PromQL & Grafana trong dự án này"*.
