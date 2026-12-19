# Kiến Trúc Hệ Thống — DocOps-Agent

> Tài liệu này được cập nhật cộng dồn sau mỗi Phase để mô tả chính xác mọi thành phần đang hoạt động mà không cần đọc code.

## 1. Sơ Đồ Kiến Trúc Tổng Quan (Tính đến Phase 0)

```mermaid
flowchart TD
    DEV["Developer Workstation (Windows + 16GB RAM + RTX 3070 Ti)"]
    WSL[".wslconfig (memory=6GB, swap=4GB)"]
    ENV[".env / pydantic-settings (src/core/config.py)"]
    GEN["scripts/generate_mock_docs.py"]
    PDFS["data/mock_docs/ (12 Enterprise PDFs + manifest.json)"]
    SQL["data/seed_db.sql (4 Business Tables + Read-Only Role)"]
    QA["Quality Gate: uv + ruff + mypy + pytest"]

    DEV --> WSL
    DEV --> ENV
    GEN --> PDFS
    DEV --> SQL
    ENV --> QA
    PDFS --> QA
    SQL --> QA
```

## 2. Luồng Khởi Tạo Dữ Liệu & Kiểm Thử Môi Trường (Phase 0)

```mermaid
sequenceDiagram
    participant Dev as Developer
    participant UV as uv (.venv Python 3.12)
    participant Gen as generate_mock_docs.py
    participant Tests as pytest / ruff / mypy

    Dev->>UV: python -m uv sync
    UV-->>Dev: Cài đặt dependencies & tạo .venv
    Dev->>Gen: Chạy script sinh dữ liệu mẫu
    Gen-->>Dev: Tạo 12 file PDF (hợp đồng, chính sách, bảng biểu) + manifest.json
    Dev->>Tests: Chạy ruff check, mypy src, pytest
    Tests-->>Dev: Xác nhận Settings, .gitignore, 12 PDF đọc được, seed_db.sql hợp lệ
```

## 3. Vai Trò Các Module Trong `src/`

| Thư mục / Module | Trạng thái | Vai trò |
| :--- | :---: | :--- |
| `src/core/config.py` | Hoạt động (Phase 0) | Đọc và kiểm tra cấu hình môi trường bằng `pydantic-settings` (không hardcode secret). |
| `src/api/` | Khung (Phase 1–2) | FastAPI routes: upload bất đồng bộ, trạng thái job, SSE streaming, HITL approval, `/health`, `/metrics`. |
| `src/db/` | Khung (Phase 1) | SQLAlchemy async models, engine & repository cho PostgreSQL. |
| `src/ingestion/` | Khung (Phase 1) | Lưu trữ MinIO/S3, parse PDF bằng Docling, table-aware chunking, embedding, Qdrant upsert & ARQ worker. |
| `src/mcp_server/` | Khung (Phase 2) | MCP Tool Server: `search_enterprise_docs`, `query_contract_db` (read-only), `extract_contract_risks`. |
| `src/agent/` | Khung (Phase 2) | LangGraph StateGraph (Guardrail, Router, Agent, Corrective RAG, HITL) và Hybrid LLM Router + Fallback. |
