---
name: build-phase
description: Triển khai tuần tự các phase của DocOps-Agent theo PROJECT_PHASES.md kèm kiểm thử thực tế, kỷ luật Ponytail và tự động cập nhật bộ 3 tài liệu ARCHITECTURE.md, ADR, README.md.
---

# Quy trình triển khai theo Phase (Build → Verify → Document → Commit)

Đóng vai Senior AI Systems Engineer, đọc kỹ `@PROJECT_PHASES.md` và thực hiện tự động, tuần tự các phase được yêu cầu (mặc định: Phase 0 → Phase 1 → Phase 2).

## Ràng buộc hệ thống bắt buộc

- **Môi trường local:** Windows + WSL2/Docker Desktop, 16 GB RAM, RTX 3070 Ti (8 GB VRAM). Cấu hình `docker-compose.yml` (profile `core`) phải giữ tổng RAM nhẹ (< 2 GB RAM).
- **File ngoài workspace:** Với `.wslconfig` (nằm ở `C:\Users\<user>\.wslconfig`), không cố ghi ra ngoài workspace nếu bị chặn quyền; thay vào đó tạo sẵn `infra/local/.wslconfig.example` kèm hướng dẫn copy trong `README.md`.
- **Trung thực khi kiểm thử:** Tuyệt đối không bỏ qua lỗi hoặc báo PASS khi lệnh thực tế FAIL. Nếu lỗi xảy ra, tự chẩn đoán và sửa cho đến khi pass 100%.
- **Xử lý thiếu API Key thật:** Nếu `.env` chưa có key thật (Gemini, Groq, Langfuse), tạo đầy đủ `.env.example`, viết mock/fixtures để toàn bộ `pytest` pass 100% không tốn phí API, và ghi chú danh sách biến cần điền vào `README.md` thay vì dừng lại chờ người dùng.
- **Tự động chuyển tiếp:** Không dừng hỏi xác nhận giữa các phase. Chỉ sang phase tiếp theo khi phase hiện tại đã vượt qua đủ cả 4 bước bên dưới.

---

## Quy trình 4 bước BẮT BUỘC cho từng Phase

### Bước 1: Triển khai Code (Build + `/ponytail lite`)

- Kích hoạt kỷ luật `/ponytail lite`.
- Toàn bộ kiến trúc, cấu trúc thư mục (`src/api`, `src/core`, `src/ingestion`, `src/mcp_server`, `src/agent`, `src/db`, `ui`, `tests`) và công nghệ trong `@PROJECT_PHASES.md` là yêu cầu bắt buộc (_explicit floor_), không được tự ý bỏ qua hay gộp bớt.
- Chỉ dùng Ponytail để giữ code bên trong từng module tối giản, tận dụng thư viện đã cài, tránh sinh lớp trừu tượng thừa nhưng vẫn giữ chặt validation, xử lý lỗi và bảo mật.

### Bước 2: Kiểm thử Code & Môi trường (Verify Gate + `/ponytail-review`)

Chạy lệnh trực tiếp trên terminal để kiểm chứng trước khi viết tài liệu:

- **Phase 0:** Kiểm tra Python 3.11+, `uv`, `pyproject.toml`, `.gitignore`, `.env.example`. Sinh 10–15 file PDF giả lập (hợp đồng, chính sách, phụ lục bảng biểu) bằng script Python và tạo `seed_db.sql` (4 bảng: `suppliers`, `contracts`, `invoices`, `penalty_history`). Chạy `ruff check .`, `mypy src`, `pytest` pass 100%.
- **Phase 1:** Chạy `docker compose --profile core up -d` và xác minh 4 container (`postgres`, `redis`, `qdrant`, `minio`) healthy, kiểm tra RAM bằng `docker stats --no-stream`. Nạp `seed_db.sql`, kiểm tra FastAPI + ARQ/Celery worker + Docling + Qdrant Hybrid/ACL + Redis Cache + Rate Limiter. Chạy `ruff check .`, `mypy src`, `pytest` (upload async không block, cô lập ACL phòng HR vs Pháp chế, cache hit/miss, rate limit) pass 100%.
- **Phase 2:** Kiểm tra đủ 3 MCP tools (`search_enterprise_docs`, `query_contract_db` chỉ đọc/chặn DML-DDL, `extract_contract_risks` trả về Pydantic Structured Output), Hybrid LLM Router + Fallback, LangGraph StateGraph (`guardrail_node`, `router_node`, `agent_node`, `grade_and_rewrite_node` tối đa 2 vòng, `hitl_approval_node` checkpoint Postgres + `interrupt` + `/api/v1/approvals/{thread_id}`), SSE `/api/v1/chat/stream` và `ui/`. Chạy `ruff check .`, `mypy src`, `pytest` (kịch bản E2E, test fallback khi primary lỗi, test chặn Prompt Injection + mask PII) pass 100%.
- **Review bắt buộc cuối Bước 2:** Chạy `/ponytail-review` trên toàn bộ thay đổi của phase. Tự sửa các lỗi logic, lỗ hổng bảo mật (ACL, SQL read-only, Prompt Injection), thiếu test hoặc code thừa, rồi chạy lại `pytest` cho đến khi pass 100%.

### Bước 3: Cập nhật bộ 3 Tài liệu (Document Gate + `/ponytail-debt`)

Viết/cập nhật đủ 3 loại tài liệu sao cho người đọc hiểu toàn bộ hệ thống mà **không cần đọc code**:

1. **`docs/ARCHITECTURE.md`** _(cập nhật cộng dồn)_:
   - Sơ đồ kiến trúc tổng quan bằng **Mermaid** (`flowchart`/`graph TD`) thể hiện mọi thành phần đang hoạt động tính đến phase hiện tại.
   - Sơ đồ luồng dữ liệu bằng **Mermaid `sequenceDiagram`** cho các luồng chính vừa xây ở phase này.
   - Bảng mô tả ngắn vai trò từng thư mục/module trong `src/`.
2. **Nhật ký Quyết định Kỹ thuật — `docs/adr/00X-<slug>.md`** _(tạo mới 1–2 file mỗi phase)_:
   - Chạy `/ponytail-debt` để gom các điểm làm tạm (nếu có) đưa vào mục đánh đổi/nợ kỹ thuật.
   - Xóa sạch mọi comment chứa từ khóa `ponytail:` trong code trước khi commit.
   - Mỗi file ADR có đủ 4 mục: **1. Bối cảnh (Context)**, **2. Các phương án cân nhắc (Options)**, **3. Quyết định (Decision)**, **4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)**.
3. **Hướng dẫn Vận hành — `README.md`** _(cập nhật cộng dồn)_:
   - Bảng biến môi trường `.env` (rõ biến nào bắt buộc, biến nào đang mock trong test).
   - Lệnh từng bước cài đặt, chạy Docker `core`, seed DB, chạy API/worker/UI và chạy `pytest`.
   - Danh sách API endpoints kèm ví dụ `curl` và tiến độ hoàn thành theo từng phase.

### Bước 4: Chốt Phase & Chuyển tiếp

- Đối chiếu toàn bộ Definition of Done của phase trong `@PROJECT_PHASES.md`.
- Tạo 1 git commit sạch (ví dụ: `feat(phase-1): async ingestion pipeline, hybrid search ACL and docs`).
- In bảng báo cáo ngắn: **Kết quả lệnh Verify** + **Danh sách 3 tài liệu đã tạo/cập nhật**, rồi **tự động chuyển ngay sang Phase tiếp theo**.
- **Sau khi hoàn tất Phase 2:** Chạy thêm 1 lượt `/ponytail-audit` toàn repo và tóm tắt các điểm cần tối ưu trước khi bước sang Phase 3.
