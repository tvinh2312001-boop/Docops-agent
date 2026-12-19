# AGENTS.md — Hướng Dẫn Ngữ Cảnh Dự Án `DocOps-Agent`

Khi bắt đầu một cuộc hội thoại mới trong thư mục `D:\Working\Learning\docops-agent`:

1. **Đọc tài liệu gốc trước khi đề xuất hoặc sửa code:**
   - [PROJECT_SPEC.md](./PROJECT_SPEC.md): Nắm toàn bộ bài toán thực tế, kiến trúc hệ thống, schema DB/Qdrant, API contract, quy chuẩn kỹ thuật và mục **8. Trạng Thái Hiện Tại**.
   - [PROJECT_PHASES.md](./PROJECT_PHASES.md): Kiểm tra checklist `[x]` / `[ ]` để biết chính xác đang làm tới bước nào của Phase nào.

2. **Tuân thủ nghiêm các ràng buộc dự án:**
   - **Phần cứng dev:** Windows (PowerShell 5.1), i5-14400F, **16 GB RAM**, RTX 3070 Ti (8 GB VRAM), Docker Desktop.
   - **Tối ưu RAM:** Luôn tách `docker-compose.yml` theo profile (`core` < 2 GB RAM, `mlops` bật riêng); dùng **Langfuse Cloud Free Tier** và **Cloud LLM API Free Tier (Gemini + Groq fallback)** thay vì tự host service nặng RAM ở local.
   - **An toàn & Trung thực:** Chỉ dùng mock data, tuyệt đối không commit `.env`/API keys, không bịa hoặc ghi số liệu benchmark ước lượng.

3. **Cập nhật tiến độ sau mỗi mốc quan trọng:**
   - Khi hoàn thành hạng mục nào, nhớ tick `[x]` trong [PROJECT_PHASES.md](./PROJECT_PHASES.md) và cập nhật mục **8. Trạng Thái Hiện Tại** trong [PROJECT_SPEC.md](./PROJECT_SPEC.md) để các phiên làm việc sau nối tiếp liền mạch.
   - Trao đổi với người dùng bằng **tiếng Việt**, giữ nguyên các thuật ngữ chuyên ngành bằng tiếng Anh.
