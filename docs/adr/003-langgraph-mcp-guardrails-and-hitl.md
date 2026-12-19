# ADR-003: Kiến Trúc Agentic Core (LangGraph + MCP 2.x + Guardrails + Hybrid LLM Fallback + Postgres HITL)

- **Ngày:** 2026-12-20
- **Trạng thái:** Accepted (Phase 2)

## 1. Bối cảnh (Context)

RAG tĩnh không thể xử lý câu hỏi multi-hop kết hợp văn bản PDF hợp đồng với bảng dữ liệu phạt trễ hạn trong PostgreSQL, không đảm bảo định dạng JSON có trích dẫn trang, không tự sửa khi tìm sai tài liệu, và đặc biệt không thể tạm dừng chờ người dùng phê duyệt trước khi phát đi cảnh báo rủi ro. Ngoài ra, hệ thống cần chịu lỗi khi nhà cung cấp LLM chính (Gemini Free Tier) gặp giới hạn 429/5xx/timeout, đồng thời chặn Prompt Injection và che PII trước khi gửi prompt ra bên ngoài.

## 2. Các phương án cân nhắc (Options)

1. **Điều phối Agent & Checkpointing HITL:**
   - *Phương án A:* Viết vòng lặp `while` thủ công và tự lưu trạng thái hội thoại vào bảng tự chế. Khó đảm bảo tính nhất quán khi resume từ điểm dừng giữa chừng.
   - *Phương án B (Chọn):* **LangGraph `StateGraph`** kết hợp `interrupt()` + `Command(resume=...)` và `AsyncPostgresSaver` (`langgraph-checkpoint-postgres`), tự động quản lý bảng checkpoint trên PostgreSQL (`MemorySaver` cho SQLite test).
2. **Tích hợp Tool theo chuẩn MCP:**
   - *Phương án A:* Chỉ viết hàm Python rời rạc trong agent, không có giao thức chuẩn để các client khác kết nối.
   - *Phương án B (Chọn):* Xây `MCPToolset` dùng chung cả trong `MCPServer("docops-mcp")` (SDK `mcp==2.4.0`, hỗ trợ chạy độc lập qua `python -m src.mcp_server.server`) lẫn gọi trực tiếp in-process từ `agent_node` (giảm độ trễ IPC trong cùng container).
3. **Gọi Cloud LLM & Fallback:**
   - *Phương án A:* Kéo thêm bộ LangChain provider wrappers nặng nề cho từng hãng.
   - *Phương án B (Chọn):* `HybridLLMRouter` gọi trực tiếp Gemini REST API và Groq OpenAI-compatible API qua `httpx.AsyncClient` có timeout cấu hình, chia tầng `light`/`strong`, tự động chuyển sang Groq khi Primary lỗi và đếm metric `fallback_count`.
4. **Phòng thủ SQL Read-Only cho `query_contract_db`:**
   - *Giải pháp phòng thủ nhiều lớp (Chọn):* (1) Ưu tiên truy vấn parameterized theo whitelist (`supplier_penalties`, `supplier_contracts`, `supplier_invoices`, `supplier_overview`), (2) bộ lọc `validate_readonly_sql` chặn DML/DDL, multi-statement `;`, comment SQL, comma-join (`FROM a, b`) và bảng hệ thống/`audit_logs`, (3) chạy `SET TRANSACTION READ ONLY` bằng tài khoản PostgreSQL `docops_readonly` chỉ được `GRANT SELECT` trên đúng 4 bảng nghiệp vụ.

## 3. Quyết định (Decision)

- Triển khai đủ 6 node trong `src/agent/graph.py`: `guardrail_node` → `router_node` → `agent_node` → `grade_and_rewrite_node` (dùng cờ `should_retry` đảm bảo chạy đủ và tối đa `agent_max_retries=2` vòng rewrite) → `synthesize_node` → `hitl_approval_node`.
- Đảm bảo `ui/index.html` render bảng rủi ro và trích dẫn bằng `DOM createElement + textContent` (tuyệt đối không dùng `innerHTML` cho dữ liệu PDF/LLM để chống XSS).
- Kiểm chứng thực tế thành công luồng E2E hợp đồng ABC Corp + `AsyncPostgresSaver` checkpointing + `docops_readonly` PostgreSQL + Qdrant Hybrid ACL trên Docker `core`.

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Windows Event Loop khi chạy `uvicorn` với `psycopg` async:** Trên Windows, `psycopg` async (`AsyncConnectionPool`) yêu cầu `SelectorEventLoop` (`--loop asyncio` hoặc đặt `WindowsSelectorEventLoopPolicy` khi chạy trên Windows; trên Linux/Docker Production mặc định hoạt động tự nhiên). Trong `deps.py` đã có cơ chế fallback an toàn về `MemorySaver` kèm log cảnh báo nếu không mở được Postgres pool.
- **Deterministic Offline Synthesis & Risk Extraction:** Khi chưa có `GEMINI_API_KEY` / `GROQ_API_KEY` trong `.env`, hệ thống tự động dùng bộ trích xuất quy tắc + tổng hợp nội dung dựa trên chunks thật và SQL thật để `pytest` và demo cục bộ chạy ở mức \$0. Khi điền API key thật vào `.env`, `HybridLLMRouter` tự động kích hoạt Cloud LLM (`Gemini` → `Groq`).
- **Guardrails hiện tại:** Dùng rule-based song ngữ (Anh/Việt) + boundary ACL check + regex PII (`email`, `SĐT`, `CCCD 12 số`). Ở Phase 3 sẽ đo trực tiếp `Injection Block Rate (%)` trên bộ 20 câu adversarial trong Golden Dataset để tinh chỉnh thêm.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker `shortcut:`/`ponytail:` trong code).
