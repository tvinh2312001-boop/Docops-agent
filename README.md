# DocOps-Agent — Production Agentic Document & Contract Intelligence

Nền tảng AI Agent phục vụ rà soát hợp đồng PDF dài, đối chiếu quy định nội bộ theo phân quyền ACL, truy vấn lịch sử phạt trễ hạn nhà cung cấp trên PostgreSQL (read-only), xuất báo cáo rủi ro chuẩn Pydantic JSON và phê duyệt Human-in-the-Loop (HITL) qua luồng SSE thời gian thực.

## Tiến Độ Triển Khai

| Phase | Nội dung | Trạng thái |
| :---: | :--- | :---: |
| **Phase 0** | Khởi tạo môi trường `uv` (Python 3.12), `.wslconfig`, bộ 12 PDF giả lập & `seed_db.sql` | Hoàn thành |
| **Phase 1** | Docker `core` (< 2 GB RAM), FastAPI Async Ingestion, Docling, Qdrant Hybrid + ACL, Redis Cache & Rate Limiter | Hoàn thành |
| **Phase 2** | LangGraph StateGraph, 3 MCP Tools, Hybrid LLM Router + Fallback, Guardrails/PII, Postgres HITL, SSE & Demo UI | Hoàn thành |
| **Phase 3** | Golden Dataset 100 câu, Comparative Eval (Baseline → V1 → V2) + MLflow Tracking + Locust Load Test | Hoàn thành |
| **Phase 4** | Multi-stage Dockerfile (`200.4 MiB` runtime), GCP Cloud Run Terraform, K8s HPA, GitHub Actions CI/Eval-Gate/CD, Langfuse + Prometheus + Grafana | Hoàn thành (Local & IaC verified) |
| **Phase 5** | Đóng gói Portfolio, deploy URL Cloud thật, chụp ảnh dashboard & quay video demo | Kế tiếp |

Xem kiến trúc đầy đủ tại [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md), các quyết định kỹ thuật tại [docs/adr/](./docs/adr/) và báo cáo đo đạc tại [eval/reports/](./eval/reports/).

---

## 1. Benchmark & Load Test Đo Thật (Phase 3 & Phase 4)

### 1.1. So Sánh 3 Cấu Hình Trên Golden Dataset 100 Câu (Logged to MLflow)

Nguồn đo thật: [eval/reports/benchmark_summary.md](./eval/reports/benchmark_summary.md) (`eval/dataset/golden_qa.jsonl` — 30 Single-hop PDF, 25 Multi-hop Audit, 25 SQL Tool-Calling, 20 Prompt Injection/Out-of-Scope + 30% repeat mix).

| Cấu hình (`MLflow Run`) | Context Recall | Faithfulness | Tool-Call Accuracy | Injection Block | Cache Hit Rate | Avg Pipeline Latency | Est. Cost / 1k Queries |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_static_rag` | 94.5% | 33.8% | 30.0% | 0.0% | 0.0% | 2.0 ms | \$0.2614 |
| `v1_agentic_rag` | 98.2% | 92.7% | 98.0% | 100.0% | 0.0% | 7.7 ms | \$0.3653 |
| `v2_agentic_routing_cache` | **98.2%** | **92.7%** | **98.0%** | **100.0%** | **30.4%** | **6.0 ms (-22.1%)** | **\$0.2832 (-22.5% vs V1)** |

### 1.2. Locust Load Test (20 Concurrent Users, 30% Repeat Mix)

Nguồn đo thật: [eval/reports/locust_report.md](./eval/reports/locust_report.md) chạy trực tiếp trên FastAPI + Docker `core`:

| Chỉ số | Số đo thực tế |
| :--- | :---: |
| **E2E SSE TTFT P50 / P95** | `550 ms` / `1100 ms` |
| **Search Cached (`[repeat]`) Median / P95** | `5 ms` / `18 ms` (**nhanh gấp 2.8x** so với uncached `14 ms` / `34 ms`) |
| **Repeat-Pool Redis Cache Hit Rate** | `97.0%` (`163 / 168`) |
| **Aggregated Throughput** | `43.30 req/s` (`845` requests trong 20s) |
| **Error Rate** | **`0.00%`** (`0 / 845`) |

### 1.3. Container Footprint & RAM Đo Thực Tế (`docker stats --no-stream`)

- **Production API Container (`Dockerfile` multi-stage, non-root, không PyTorch):** **`200.4 MiB`** RAM runtime (vừa gói Cloud Run Free Tier `512 MiB`).
- **Docker `core` (4 container healthy):** `postgres 37.1 MiB` + `redis 6.8 MiB` + `qdrant 327.8 MiB` + `minio 171.6 MiB` = **`543.4 MiB`** (< 2 GB RAM).
- **Docker `mlops` (bật riêng khi eval/quan sát):** `prometheus 19.2 MiB` (`:9091`) + `grafana 55.3 MiB` (`:3002`) + `mlflow` (`:5000`, `--workers 1`).

---

## 2. Biến Môi Trường (`.env`)

```powershell
Copy-Item infra\local\.wslconfig.example "$env:USERPROFILE\.wslconfig"
Copy-Item .env.example .env
```

| Biến môi trường | Bắt buộc khi chạy thật | Trạng thái trong `pytest` | Mô tả |
| :--- | :---: | :--- | :--- |
| `POSTGRES_PORT`, `DATABASE_URL` | Có | SQLite async temp DB | PostgreSQL admin + LangGraph checkpoints (mặc định cổng `5433`) |
| `DATABASE_READONLY_URL` | Có | SQLite / Postgres RO | Tài khoản `docops_readonly` chỉ có quyền `SELECT` 4 bảng nghiệp vụ |
| `REDIS_PORT`, `REDIS_URL` | Có | `fakeredis` | Redis cho Cache, Rate Limiter & ARQ Broker (mặc định cổng `6380`) |
| `QDRANT_PORT`, `QDRANT_URL` | Có | Qdrant `:memory:` | Vector DB Hybrid Dense + Sparse (mặc định cổng `6335`) |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | Có | In-memory Storage | MinIO local (`pgsty/minio:latest`, cổng `9000`/`9001`) hoặc GCS/S3 |
| `GEMINI_API_KEY` | Có (LLM chính) | Mock / Deterministic (\$0) | Google Gemini API Free Tier |
| `GROQ_API_KEY` | Khuyến nghị (Fallback) | Mock / Deterministic (\$0) | Groq API Free Tier |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Tùy chọn | No-op (\$0) | Langfuse Cloud Free Tier tracing |
| `MLFLOW_TRACKING_URI` | Khi chạy Phase 3 | Local `./mlruns` | MLflow Tracking Server (`http://localhost:5000`) |
| `PROMETHEUS_PORT`, `GRAFANA_PORT` | Khi bật `mlops` | N/A | Prometheus (`9091`) & Grafana (`3002`, auto-provision 5 panels) |

---

## 3. Hướng Dẫn Vận Hành, Eval & Triển Khai Cloud

```powershell
# 1. Cài dependencies đầy đủ cho máy dev local (kèm Docling cho RTX 3070 Ti)
python -m uv sync --extra docling

# 2. Khởi chạy hạ tầng Docker core (< 2 GB RAM) và nạp 12 PDF mẫu
docker compose --profile core up -d --wait
.\.venv\Scripts\python.exe scripts\ingest_mock_docs.py

# 3. Chạy ARQ Worker (Terminal 1) và FastAPI Gateway + UI (Terminal 2)
.\.venv\Scripts\arq.exe src.ingestion.worker.WorkerSettings
.\.venv\Scripts\python.exe -m src.api.main   # Mở http://localhost:8000/ui (hoặc đổi API_PORT trong .env)

# 4. Bật MLOps & Observability (MLflow :5000, Prometheus :9091, Grafana :3002)
docker compose --profile core --profile mlops up -d --wait
.\.venv\Scripts\python.exe eval\run_eval.py --mode full --tracking-uri http://localhost:5000
.\.venv\Scripts\python.exe eval\run_eval.py --mode gate --no-mlflow

# 5. Build production multi-stage Docker image & kiểm thử chất lượng
docker build -t docops-agent:latest .
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src
.\.venv\Scripts\pytest.exe -v
```

### Triển Khai Cloud (GCP Cloud Run / Kubernetes)

- **Terraform (GCP Cloud Run + Artifact Registry + GCS):**
  ```powershell
  cd infra\terraform
  Copy-Item terraform.tfvars.example terraform.tfvars   # Điền project_id & secrets
  terraform init
  terraform plan
  terraform apply
  ```
- **Kubernetes (`kind` / `k3s` / GKE / EKS):**
  ```powershell
  kubectl apply -f infra/k8s/configmap.yaml
  # Tạo secret thật từ mẫu infra/k8s/secret.example.yaml trước khi apply Deployment
  kubectl apply -f infra/k8s/deployment.yaml -f infra/k8s/service.yaml -f infra/k8s/hpa.yaml
  ```
- **GitHub Actions CI/CD:**
  - [.github/workflows/ci.yml](.github/workflows/ci.yml): `ruff` + `mypy` + `pytest` + Docker build check trên mọi PR.
  - [.github/workflows/eval-gate.yml](.github/workflows/eval-gate.yml): Tự động FAIL CI chặn merge nếu `Faithfulness < 0.85`, `Tool-Call Accuracy < 0.90`, hoặc `Injection Block Rate < 0.95`.
  - [.github/workflows/cd.yml](.github/workflows/cd.yml): Tự build, push lên GAR và deploy lên GCP Cloud Run khi merge vào `main` (cần cấu hình `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_SERVICE_ACCOUNT`).

---

## 4. API Endpoints

| Method | Endpoint | Phase | Mô tả |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | 1 | Kiểm tra kết nối PostgreSQL, Redis, Qdrant |
| `GET` | `/metrics` | 4 | Prometheus metrics (`http_requests_total`, TTFT, Cache Hit, LLM Fallback, Guardrail Blocks) |
| `POST` | `/api/v1/documents/upload` | 1 | Upload PDF lên MinIO và đẩy job nền ARQ (`202 Accepted`) |
| `GET` | `/api/v1/jobs/{job_id}` | 1 | Xem tiến độ xử lý tài liệu |
| `POST` | `/api/v1/search` | 1 | Hybrid Search (Dense + BM25 RRF) có lọc ACL và Redis Cache |
| `POST` | `/api/v1/chat/stream` | 2 | Luồng SSE Agentic RAG + MCP Tools + Guardrails + HITL |
| `POST` | `/api/v1/approvals/{thread_id}` | 2 | Phê duyệt (`approve`) / Từ chối (`reject`) và resume LangGraph checkpoint |
| `GET` | `/ui` | 2 | Giao diện web nhẹ hiển thị SSE timeline, bảng rủi ro và nút HITL |
