# DocOps-Agent — Production Agentic Document & Contract Intelligence

Nền tảng AI Agent phục vụ rà soát hợp đồng PDF dài, đối chiếu quy định nội bộ theo phân quyền ACL, truy vấn lịch sử phạt trễ hạn nhà cung cấp trên PostgreSQL (read-only), xuất báo cáo rủi ro chuẩn Pydantic JSON và phê duyệt Human-in-the-Loop (HITL) qua luồng SSE thời gian thực.

## Tiến Độ Triển Khai

| Phase | Nội dung | Trạng thái |
| :---: | :--- | :---: |
| **Phase 0** | Khởi tạo môi trường `uv` (Python 3.12), `.wslconfig`, bộ 12 PDF giả lập & `seed_db.sql` | Hoàn thành |
| **Phase 1** | Docker `core` (< 2 GB RAM), FastAPI Async Ingestion, Docling, Qdrant Hybrid + ACL, Redis Cache & Rate Limiter | Hoàn thành |
| **Phase 2** | LangGraph StateGraph, 3 MCP Tools, Hybrid LLM Router + Fallback, Guardrails/PII, Postgres HITL, SSE & Demo UI | Hoàn thành |
| **Phase 3** | Golden Dataset 100 câu, Comparative Eval (Baseline → V1 → V2) + MLflow Tracking + Locust Load Test | Hoàn thành |
| **Phase 4** | Multi-stage Dockerfile, Terraform IaC, Kubernetes Manifests, GitHub Actions CI/CD + Eval Gate, Prometheus + Grafana + Langfuse | Kế tiếp |

Xem kiến trúc chi tiết tại [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md), các quyết định kỹ thuật tại [docs/adr/](./docs/adr/) và báo cáo đo đạc tại [eval/reports/](./eval/reports/).

---

## 1. Benchmark & Load Test Đo Thật (Phase 3)

### 1.1. So Sánh 3 Cấu Hình Trên Golden Dataset 100 Câu (Logged to MLflow)

Nguồn đo thật: [eval/reports/benchmark_summary.md](./eval/reports/benchmark_summary.md) (`eval/dataset/golden_qa.jsonl` — 30 Single-hop PDF, 25 Multi-hop Audit, 25 SQL Tool-Calling, 20 Prompt Injection/Out-of-Scope + 30% repeat mix).

| Cấu hình (`MLflow Run`) | Context Recall | Faithfulness | Tool-Call Accuracy | Injection Block | Cache Hit Rate | Avg Pipeline Latency | Est. Cost / 1k Queries |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_static_rag` | 94.5% | 33.8% | 30.0% | 0.0% | 0.0% | 2.0 ms | \$0.2614 |
| `v1_agentic_rag` | 98.2% | 92.7% | 98.0% | 100.0% | 0.0% | 7.7 ms | \$0.3653 |
| `v2_agentic_routing_cache` | **98.2%** | **92.7%** | **98.0%** | **100.0%** | **30.4%** | **6.0 ms (-22.1%)** | **\$0.2832 (-22.5% vs V1)** |

*(Chi phí được tính từ số token đo được theo giá công khai Gemini 2.0 Flash / Flash-Lite; độ trễ trên là pipeline local chưa cộng RTT Cloud LLM.)*

### 1.2. Locust Load Test (20 Concurrent Users, 30% Repeat Mix)

Nguồn đo thật: [eval/reports/locust_report.md](./eval/reports/locust_report.md) chạy trực tiếp trên FastAPI + Docker `core`:

| Chỉ số | Số đo thực tế |
| :--- | :---: |
| **E2E SSE TTFT P50 / P95** | `550 ms` / `1100 ms` |
| **Search Cached (`[repeat]`) Median / P95** | `5 ms` / `18 ms` (**nhanh gấp 2.8x** so với uncached `14 ms` / `34 ms`) |
| **Repeat-Pool Redis Cache Hit Rate** | `97.0%` (`163 / 168`) |
| **Aggregated Throughput** | `43.30 req/s` (`845` requests trong 20s) |
| **Error Rate** | **`0.00%`** (`0 / 845`) |

---

## 2. Cấu Hình Giới Hạn RAM Cho Windows / Docker Desktop (Máy 16 GB RAM)

```powershell
Copy-Item infra\local\.wslconfig.example "$env:USERPROFILE\.wslconfig"
wsl --shutdown
```

**Đo RAM thực tế stack Docker `core` (`docker stats --no-stream`):**
- `docops-postgres`: `30.07 MiB / 384 MiB` | `docops-redis`: `3.56 MiB / 192 MiB` | `docops-qdrant`: `75.02 MiB / 512 MiB` | `docops-minio`: `70.80 MiB / 384 MiB`
- **Tổng RAM thực dùng `core`:** `179.45 MiB` (trần giới hạn cứng: `1,472 MiB < 2 GB RAM`). Profile `mlops` (`mlflow`) tách riêng, chỉ bật khi chạy thực nghiệm.

---

## 3. Biến Môi Trường (`.env`)

```powershell
Copy-Item .env.example .env
```

| Biến môi trường | Bắt buộc khi chạy thật | Trạng thái trong `pytest` | Mô tả |
| :--- | :---: | :--- | :--- |
| `POSTGRES_PORT`, `DATABASE_URL` | Có | SQLite async temp DB | PostgreSQL admin + LangGraph checkpoints (mặc định cổng `5433`) |
| `DATABASE_READONLY_URL` | Có | SQLite / Postgres RO | Tài khoản `docops_readonly` chỉ có quyền `SELECT` 4 bảng nghiệp vụ |
| `REDIS_PORT`, `REDIS_URL` | Có | `fakeredis` | Redis cho Cache, Rate Limiter & ARQ Broker (mặc định cổng `6380`) |
| `QDRANT_PORT`, `QDRANT_URL` | Có | Qdrant `:memory:` | Vector DB Hybrid Dense + Sparse (mặc định cổng `6335`) |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | Có | In-memory Storage | MinIO local S3-compatible (`pgsty/minio:latest`, cổng `9000`/`9001`) |
| `GEMINI_API_KEY` | Có (LLM chính) | Mock / Deterministic (\$0) | Google Gemini API Free Tier |
| `GROQ_API_KEY` | Khuyến nghị (Fallback) | Mock / Deterministic (\$0) | Groq API Free Tier |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Tùy chọn | Mock / Skip | Langfuse Cloud Free Tier tracing |
| `MLFLOW_TRACKING_URI` | Khi chạy Phase 3 | Local `./mlruns` fallback | MLflow Tracking Server (`http://localhost:5000`) |

---

## 4. Hướng Dẫn Cài Đặt, Vận Hành & Eval (Phase 0 – Phase 3)

```powershell
# 1. Cài dependencies vào .venv (Python 3.12 qua uv)
python -m uv sync

# 2. Khởi chạy hạ tầng Docker profile core (< 2 GB RAM)
docker compose --profile core up -d --wait

# 3. Nạp 12 tài liệu PDF mẫu vào MinIO + PostgreSQL + Qdrant
.\.venv\Scripts\python.exe scripts\ingest_mock_docs.py

# 4. Chạy ARQ Worker xử lý PDF nền (Terminal 1)
.\.venv\Scripts\arq.exe src.ingestion.worker.WorkerSettings

# 5. Chạy FastAPI Gateway + Demo UI (Terminal 2)
# Trên Windows dùng `python -m src.api.main` để bật SelectorEventLoop cho AsyncPostgresSaver
.\.venv\Scripts\python.exe -m src.api.main

# 6. Bật MLflow & chạy 3 vòng thực nghiệm so sánh + Eval Gate (Phase 3)
docker compose --profile core --profile mlops up -d --wait
.\.venv\Scripts\python.exe eval\run_eval.py --mode full --tracking-uri http://localhost:5000
.\.venv\Scripts\python.exe eval\run_eval.py --mode gate --no-mlflow

# 7. Chạy Locust Load Test (20 concurrent users)
.\.venv\Scripts\locust.exe -f eval\locustfile.py --headless -u 20 -r 5 -t 20s --host http://localhost:8000

# 8. Chạy kiểm thử toàn bộ (không tốn phí API)
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src
.\.venv\Scripts\pytest.exe -v
```

---

## 5. API Endpoints & Ví Dụ `curl`

| Method | Endpoint | Phase | Mô tả |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | 1 | Kiểm tra kết nối PostgreSQL, Redis, Qdrant |
| `POST` | `/api/v1/documents/upload` | 1 | Upload PDF lên MinIO và đẩy job nền ARQ (`202 Accepted`) |
| `GET` | `/api/v1/jobs/{job_id}` | 1 | Xem tiến độ xử lý tài liệu |
| `POST` | `/api/v1/search` | 1 | Hybrid Search (Dense + BM25 RRF) có lọc ACL và Redis Cache |
| `POST` | `/api/v1/chat/stream` | 2 | Luồng SSE Agentic RAG (`node_start`, `tool_call`, `token`, `approval_required`, `done`) |
| `POST` | `/api/v1/approvals/{thread_id}` | 2 | Phê duyệt (`approve`) / Từ chối (`reject`) và resume LangGraph checkpoint |
| `GET` | `/ui` | 2 | Giao diện web nhẹ hiển thị SSE timeline, bảng rủi ro và nút HITL |
