# DocOps-Agent — Production Agentic Document & Contract Intelligence

Nền tảng AI Agent phục vụ rà soát hợp đồng PDF dài, đối chiếu quy định nội bộ theo phân quyền ACL, truy vấn lịch sử phạt trễ hạn nhà cung cấp trên PostgreSQL (read-only), xuất báo cáo rủi ro chuẩn Pydantic JSON và phê duyệt Human-in-the-Loop (HITL).

## Tiến Độ Triển Khai

| Phase | Nội dung | Trạng thái |
| :---: | :--- | :---: |
| **Phase 0** | Khởi tạo môi trường `uv` (Python 3.12), `.wslconfig`, bộ 12 PDF giả lập & `seed_db.sql` | Hoàn thành |
| **Phase 1** | Docker `core` (< 2 GB RAM), FastAPI Async Ingestion, Docling, Qdrant Hybrid + ACL, Redis Cache & Rate Limiter | Kế tiếp |
| **Phase 2** | LangGraph StateGraph, 3 MCP Tools, Hybrid LLM Router + Fallback, Guardrails, HITL & SSE UI | Kế tiếp |

Xem thêm sơ đồ kiến trúc tại [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) và các quyết định kỹ thuật tại [docs/adr/](./docs/adr/).

---

## 1. Cấu Hình Giới Hạn RAM Cho Windows / Docker Desktop (Máy 16 GB RAM)

Copy file mẫu vào thư mục người dùng Windows để giới hạn WSL2 tối đa 6 GB RAM:

```powershell
Copy-Item infra\local\.wslconfig.example "$env:USERPROFILE\.wslconfig"
wsl --shutdown
```

---

## 2. Biến Môi Trường (`.env`)

Tạo file `.env` từ mẫu:

```powershell
Copy-Item .env.example .env
```

| Biến môi trường | Bắt buộc khi chạy thật | Trạng thái trong `pytest` | Mô tả |
| :--- | :---: | :--- | :--- |
| `DATABASE_URL` | Có | Mock / Local DB | Chuỗi kết nối PostgreSQL async (admin) |
| `DATABASE_READONLY_URL` | Có | Mock / Local DB | Chuỗi kết nối PostgreSQL quyền `SELECT` duy nhất (`docops_readonly`) |
| `REDIS_URL` | Có | FakeRedis / Local Redis | Redis cho Cache, Rate Limiter và ARQ Worker |
| `QDRANT_URL` | Có | In-memory / Local Qdrant | Endpoint Vector DB hỗ trợ Hybrid Dense + Sparse |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | Có | Mock / Local MinIO | Object Storage lưu PDF gốc |
| `GEMINI_API_KEY` | Có (LLM chính) | Mock (không tốn phí API) | Google Gemini API Free Tier (`gemini-2.0-flash`) |
| `GROQ_API_KEY` | Khuyến nghị (Fallback) | Mock (không tốn phí API) | Groq API Free Tier (`llama-3.3-70b-versatile`) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Tùy chọn | Mock / Skip | Langfuse Cloud Free Tier tracing |
| `EMBEDDING_PROVIDER` | Có | `local_hash` | `local_hash` (dev/test offline) hoặc `gemini` (Cloud API) |

---

## 3. Hướng Dẫn Cài Đặt & Kiểm Thử (Phase 0)

```powershell
# 1. Cài dependencies vào .venv (Python 3.12 qua uv)
python -m uv sync

# 2. Sinh lại 12 file PDF giả lập (hợp đồng, chính sách, phụ lục bảng biểu)
.\.venv\Scripts\python.exe scripts\generate_mock_docs.py

# 3. Chạy kiểm tra chất lượng code và test (không tốn phí API)
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src
.\.venv\Scripts\pytest.exe -v

# 4. (Tùy chọn) Kiểm tra kết nối tới Gemini / Groq / Langfuse khi đã điền .env
.\.venv\Scripts\python.exe scripts\check_providers.py
```

---

## 4. Danh Sách API Endpoints (Sẽ Mở Ở Phase 1–2)

| Method | Endpoint | Phase | Mô tả |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | Phase 1 | Kiểm tra tình trạng Postgres, Redis, Qdrant |
| `POST` | `/api/v1/documents/upload` | Phase 1 | Upload PDF bất đồng bộ lên MinIO và đưa vào hàng đợi ARQ |
| `GET` | `/api/v1/jobs/{job_id}` | Phase 1 | Tra cứu tiến độ xử lý tài liệu |
| `POST` | `/api/v1/search` | Phase 1 | Hybrid Search (Dense + BM25) có lọc ACL và Redis Cache |
| `POST` | `/api/v1/chat/stream` | Phase 2 | Luồng SSE Agentic RAG + MCP Tools + Guardrails |
| `POST` | `/api/v1/approvals/{thread_id}` | Phase 2 | Phê duyệt / Từ chối bước Human-in-the-Loop |
