# ADR-001: Tối Ưu Môi Trường Local 16 GB RAM, `uv` + Python 3.12 và Bộ Dữ Liệu Giả Lập

- **Ngày:** 2026-12-20
- **Trạng thái:** Accepted (Phase 0)

## 1. Bối cảnh (Context)

Máy phát triển chạy Windows (PowerShell 5.1) với **16 GB RAM** và RTX 3070 Ti (8 GB VRAM). Nếu Docker Desktop/WSL2 không giới hạn RAM hoặc tự host LLM + Langfuse/ClickHouse tại local, hệ thống sẽ nhanh chóng cạn RAM. Đồng thời, Python mặc định trên máy là `3.14.3` — nhiều thư viện AI/Data (như Docling, LangGraph, Qdrant, asyncpg) có độ tương thích wheel ổn định nhất ở nhánh `3.11–3.12`. Ngoài ra, dự án cần bộ dữ liệu doanh nghiệp đủ phong phú (hợp đồng, bảng phạt, chính sách phân quyền HR/Finance) nhưng tuyệt đối không được dùng dữ liệu thật của công ty.

## 2. Các phương án cân nhắc (Options)

1. **Quản lý môi trường Python:**
   - *Phương án A:* Dùng trực tiếp Python 3.14 toàn cục + `pip` + `requirements.txt`. Rủi ro gãy build wheel C/Rust extension ở các phase sau và khó khóa phiên bản tái lập.
   - *Phương án B (Chọn):* Dùng `uv` + `.python-version` (`3.12`) + `pyproject.toml` kèm `ruff`, `mypy --strict`, `pytest`.
2. **Cấu hình giới hạn RAM WSL2:**
   - *Phương án A:* Ghi trực tiếp vào `C:\Users\<user>\.wslconfig`. Có thể vướng quyền truy cập ngoài workspace và không theo dõi được trong Git.
   - *Phương án B (Chọn):* Lưu bản mẫu chuẩn tại `infra/local/.wslconfig.example` (`memory=6GB`, `swap=4GB`) kèm hướng dẫn copy trong `README.md`.
3. **Bộ tài liệu kiểm thử PDF:**
   - *Phương án A:* Tải PDF ngẫu nhiên trên mạng. Không có cấu trúc điều khoản phạt, bảng SLA và nhãn phòng ban ACL đồng nhất với `seed_db.sql`.
   - *Phương án B (Chọn):* Sinh tự động 12 file PDF có cấu trúc bảng + nhiều trang bằng `scripts/generate_mock_docs.py` khớp 1-1 với `doc_id` trong `data/seed_db.sql`.

## 3. Quyết định (Decision)

- Sử dụng `uv` quản lý virtual environment `.venv` cố định trên Python `3.12`, khai báo cấu hình `ruff`, `mypy` (strict) và `pytest` trong `pyproject.toml`.
- Lưu cấu hình giới hạn RAM tại `infra/local/.wslconfig.example` để người dùng áp dụng lên `C:\Users\<user>\.wslconfig`.
- Sinh 12 tài liệu PDF giả lập (bao gồm hợp đồng ABC Corp có điều khoản bất lợi, Chính sách Mua hàng 2026, tài liệu riêng phòng HR và Tài chính cho bài test ACL/Prompt Injection) và tạo `data/seed_db.sql` có sẵn role PostgreSQL chỉ đọc `docops_readonly`.

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Chưa cấu hình API Key thật trong `.env`:** `GEMINI_API_KEY`, `GROQ_API_KEY`, `LANGFUSE_*` được để trống trong `.env.example` và `scripts/check_providers.py` tự động bỏ qua khi thiếu key. Người dùng cần điền key thật vào `.env` khi chạy tích hợp Cloud LLM thực tế.
- **Font Unicode cho PDF giả lập:** Script ưu tiên font hệ thống (`arial.ttf` trên Windows hoặc `DejaVuSans.ttf` trên Linux); nếu chạy trong container tối giản không cài font, script tự động rơi về ASCII không dấu (`_ascii_fallback`) để không gãy quy trình sinh dữ liệu.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker trong Phase 0).
