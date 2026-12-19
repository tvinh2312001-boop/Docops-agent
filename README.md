# DocOps-Agent — Production Agentic Document & Contract Intelligence

Nền tảng AI Agent phục vụ rà soát hợp đồng PDF dài, đối chiếu quy định nội bộ theo phân quyền ACL, truy vấn lịch sử phạt trễ hạn nhà cung cấp trên PostgreSQL (read-only), xuất báo cáo rủi ro chuẩn Pydantic JSON và phê duyệt Human-in-the-Loop (HITL) qua luồng SSE thời gian thực.

## Tiến Độ Triển Khai

| Phase | Nội dung | Trạng thái |
| :---: | :--- | :---: |
| **Phase 0** | Khởi tạo môi trường `uv` (Python 3.12), `.wslconfig`, bộ 12 PDF giả lập & `seed_db.sql` | Hoàn thành |
| **Phase 1** | Docker `core` (< 2 GB RAM), FastAPI Async Ingestion, Docling, Qdrant Hybrid + ACL, Redis Cache & Rate Limiter | Hoàn thành |
| **Phase 2** | LangGraph StateGraph, 3 MCP Tools, Hybrid LLM Router + Fallback, Guardrails/PII, Postgres HITL, SSE & Demo UI | Hoàn thành |
| **Phase 3** | Golden Dataset (80–100 câu), RAGAS + Tool Eval, MLflow Experiment Tracking & Locust Load Testing | Kế tiếp |

Xem sơ đồ kiến trúc đầy đủ tại [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) và các quyết định kỹ thuật tại [docs/adr/](./docs/adr/).

---

## 1. Cấu Hình Giới Hạn RAM Cho Windows / Docker Desktop (Máy 16 GB RAM)

Copy file mẫu vào thư mục người dùng Windows để giới hạn WSL2 tối đa 6 GB RAM:

```powershell
Copy-Item infra\local\.wslconfig.example "$env:USERPROFILE\.wslconfig"
wsl --shutdown
```

**Đo RAM thực tế stack Docker `core` (`docker stats --no-stream`):**
- `docops-postgres`: `30.07 MiB / 384 MiB`
- `docops-redis`: `3.56 MiB / 192 MiB`
- `docops-qdrant`: `75.02 MiB / 512 MiB`
- `docops-minio`: `70.80 MiB / 384 MiB`
- **Tổng RAM thực dùng:** `179.45 MiB` (trần giới hạn cứng: `1,472 MiB < 2 GB RAM`).

---

## 2. Biến Môi Trường (`.env`)

Tạo file `.env` từ mẫu:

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
| `GEMINI_API_KEY` | Có (LLM chính) | Mock / Deterministic (\$0) | Google Gemini API Free Tier (`gemini-2.0-flash-lite` / `gemini-2.0-flash`) |
| `GROQ_API_KEY` | Khuyến nghị (Fallback) | Mock / Deterministic (\$0) | Groq API Free Tier (`llama-3.1-8b-instant` / `llama-3.3-70b-versatile`) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Tùy chọn | Mock / Skip | Langfuse Cloud Free Tier tracing |
| `EMBEDDING_PROVIDER` | Có | `local_hash` | `local_hash` (offline/test) hoặc `gemini` (Cloud Embedding API) |
| `AGENT_MAX_RETRIES` | Không (mặc định `2`) | `2` | Giới hạn tối đa số vòng rewrite Corrective RAG |

---

## 3. Hướng Dẫn Cài Đặt & Vận Hành (Phase 0 + Phase 1 + Phase 2)

```powershell
# 1. Cài dependencies vào .venv (Python 3.12 qua uv)
python -m uv sync

# 2. Khởi chạy hạ tầng Docker profile core (postgres + redis + qdrant + minio)
# PostgreSQL tự động nạp data/seed_db.sql khi khởi tạo volume lần đầu
docker compose --profile core up -d --wait
docker compose --profile core ps

# 3. Nạp 12 tài liệu PDF mẫu vào MinIO + PostgreSQL + Qdrant
.\.venv\Scripts\python.exe scripts\ingest_mock_docs.py

# 4. Chạy ARQ Worker xử lý PDF nền (Terminal 1)
.\.venv\Scripts\arq.exe src.ingestion.worker.WorkerSettings

# 5. Chạy FastAPI Gateway + Demo UI (Terminal 2)
# Trên Windows dùng `python -m src.api.main` để bật SelectorEventLoop cho AsyncPostgresSaver
.\.venv\Scripts\python.exe -m src.api.main

# 6. Mở giao diện Demo SSE + HITL trên trình duyệt:
# http://localhost:8000/ui

# 7. (Tùy chọn) Chạy MCP Tool Server độc lập qua stdio
.\.venv\Scripts\python.exe -m src.mcp_server.server

# 8. Chạy kiểm thử toàn bộ (không tốn phí API)
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src
.\.venv\Scripts\pytest.exe -v
```

---

## 4. API Endpoints & Ví Dụ `curl`

| Method | Endpoint | Phase | Mô tả |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | 1 | Kiểm tra kết nối PostgreSQL, Redis, Qdrant |
| `POST` | `/api/v1/documents/upload` | 1 | Upload PDF lên MinIO và đẩy job nền ARQ (`202 Accepted`) |
| `GET` | `/api/v1/jobs/{job_id}` | 1 | Xem tiến độ xử lý tài liệu (`PENDING -> PROCESSING -> COMPLETED/FAILED`) |
| `POST` | `/api/v1/search` | 1 | Hybrid Search (Dense + BM25 RRF) có lọc ACL và Redis Cache |
| `POST` | `/api/v1/chat/stream` | 2 | Luồng SSE Agentic RAG (`node_start`, `tool_call`, `token`, `approval_required`, `done`) |
| `POST` | `/api/v1/approvals/{thread_id}` | 2 | Phê duyệt (`approve`) / Từ chối (`reject`) và resume LangGraph checkpoint |
| `GET` | `/ui` | 2 | Giao diện web nhẹ hiển thị SSE timeline, bảng rủi ro và nút HITL |

```bash
# 1. Kiểm tra sức khỏe hệ thống
curl -s http://localhost:8000/health

# 2. Upload PDF bất đồng bộ với phân quyền phòng Pháp chế & Mua hàng
curl -s -X POST http://localhost:8000/api/v1/documents/upload \
  -H "X-User-Id: legal-01" \
  -F "file=@data/mock_docs/01_HopDong_ABC_2026.pdf" \
  -F "department=legal" \
  -F "allowed_roles=legal,procurement,admin" \
  -F "doc_id=cnt_2026_abc_01"

# 3. Chạy kịch bản E2E Audit hợp đồng ABC Corp (SSE Streaming + dừng chờ HITL)
curl -N -X POST http://localhost:8000/api/v1/chat/stream \
  -H "Content-Type: application/json" \
  -H "X-User-Id: legal-01" \
  -d '{
    "query": "Kiểm tra hợp đồng mới của nhà cung cấp ABC xem có điều khoản phạt nào bất lợi so với chính sách mua hàng không, tra lịch sử phạt trễ hạn 6 tháng qua của họ trong hệ thống kế toán, xuất danh sách rủi ro kèm trích dẫn trang và soạn cảnh báo gửi trưởng phòng duyệt.",
    "user_role": "legal",
    "user_id": "legal-01",
    "thread_id": "thr_demo_abc_01"
  }'

# 4. Trưởng phòng bấm duyệt (Approve) để resume LangGraph checkpoint
curl -s -X POST http://localhost:8000/api/v1/approvals/thr_demo_abc_01 \
  -H "Content-Type: application/json" \
  -H "X-User-Id: legal-manager" \
  -d '{"action": "approve", "comment": "Đồng ý gửi cảnh báo yêu cầu đàm phán lại."}'
```
