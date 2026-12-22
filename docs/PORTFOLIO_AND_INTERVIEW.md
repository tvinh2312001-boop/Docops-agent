# Tài Liệu Đóng Gói CV & Chuẩn Bị Phỏng Vấn System Design — DocOps-Agent

> **Nguyên tắc trung thực:** 100% con số trong tài liệu này đều là số đo thực tế từ Phase 1–4 (`eval/reports/benchmark_summary.md`, `eval/reports/locust_report.md`, `docker stats --no-stream`), không dùng số liệu ước lượng hay bịa đặt.

---

## 1. Mẫu Header & Mục Selected Projects Cho CV (Bản Tiếng Anh — Chuẩn JD AI Engineer 2–3+ Năm)

### Header Links
```text
GitHub: github.com/<your-username>/docops-agent | LinkedIn: linkedin.com/in/<your-handle> | Live Demo: <cloud-run-url>/ui
```

### Project Entry (Copy-paste trực tiếp lên đầu mục Selected Projects)
> **DocOps-Agent — Production Agentic Document & Contract Intelligence Platform**
> *Stack: Python 3.12, FastAPI, LangGraph, MCP (Model Context Protocol), Qdrant (Hybrid Dense+BM25+ACL), PostgreSQL, Redis, ARQ, Docling, MLflow, Locust, Prometheus, Grafana, Langfuse, Docker, Terraform (GCP Cloud Run), Kubernetes, GitHub Actions*
>
> - Architected an end-to-end multi-source **Agentic RAG** platform combining long-form PDF contract review, **read-only PostgreSQL** supplier penalty auditing, **Pydantic Structured Outputs**, **SSE streaming**, and **PostgreSQL-checkpointed Human-in-the-Loop (HITL)** approval workflows.
> - Built an asynchronous ingestion pipeline (**FastAPI → MinIO/S3 → ARQ Worker → Docling → Qdrant Hybrid RRF**) with strict role-based ACL payload pre-filtering and **O(1) versioned Redis cache invalidation**, keeping local infra under **543 MiB RAM** and Cloud Run container runtime at **200.4 MiB RAM**.
> - Implemented **MCP Tool Server** (3 tools: ACL hybrid search, whitelisted read-only SQL with defense-in-depth validation, Pydantic risk extractor), bilingual **Prompt Injection + PII masking guardrails**, **Corrective RAG** (`max_retries=2`), and **Hybrid LLM Router** with automatic **Gemini → Groq** failover.
> - Evaluated across a **100-case Golden Dataset** tracked in **MLflow**: improved **Faithfulness** from **33.8% → 92.7%**, **Tool-Call Accuracy** from **30.0% → 98.0%**, and **Injection Block Rate** from **0.0% → 100.0%** vs. Static RAG baseline; Hybrid Routing + Redis Cache reduced estimated token cost by **22.5%** and pipeline latency by **22.1%**.
> - Load-tested at **20 concurrent users** via **Locust** (**43.3 req/s**, **0.00% error rate**, **97.0%** repeat-pool Redis cache hit rate, **2.8x faster** median search latency `5ms vs 14ms`) and built **CI/CD Automated Eval Gate** in GitHub Actions blocking merges on quality regressions (`Faithfulness < 0.85` or `Tool Accuracy < 0.90`).

### Bản Tóm Tắt Tiếng Việt (Cho CV Tiếng Việt / Portfolio)
> **DocOps-Agent — Nền Tảng AI Agent Rà Soát Hợp Đồng & Đối Chiếu Dữ Liệu Nội Bộ (Production)**
> - Thiết kế hệ thống **Agentic AI** kết hợp **LangGraph** (Corrective RAG tối đa 2 vòng, HITL checkpoint PostgreSQL), **MCP Server** (3 công cụ: Hybrid Search có ACL, SQL Read-Only, trích xuất rủi ro Pydantic JSON), **Guardrails** (chặn Prompt Injection + che PII) và **Hybrid LLM Router** (tự fallback Gemini → Groq).
> - Đo kiểm thực tế trên **Golden Dataset 100 câu (MLflow)**: nâng Faithfulness từ **33.8% → 92.7%**, Tool-Call Accuracy **30.0% → 98.0%**, chặn **100%** Prompt Injection; giảm **22.5%** chi phí ước tính nhờ Routing + Redis Cache.
> - Chịu tải thực tế **20 người dùng đồng thời (Locust)** đạt **43.3 req/s**, **0.00% lỗi**, tốc độ search cache nhanh gấp **2.8x** (`5ms vs 14ms`), đóng gói Docker multi-stage chỉ tốn **200.4 MiB RAM** kèm Terraform GCP Cloud Run, Kubernetes HPA, CI/CD Eval Gate và Prometheus/Grafana.

---

## 2. Bộ 5 Câu Hỏi Xoáy Phỏng Vấn System Design & Trả Lời Chuẩn Senior

### Câu 1: Xử lý Cache Invalidation ra sao khi file hợp đồng cập nhật phiên bản mới?
- **Vấn đề nếu làm ngây thơ:** Nếu dùng `KEYS docops:cache:search:*legal*` rồi `DEL` trên Redis, lệnh `KEYS` khóa single-thread của Redis ở độ phức tạp `O(N)` gây treo toàn bộ traffic khi cache có hàng trăm nghìn key. Đồng thời còn 2 bẫy ẩn: (a) chunk dư từ file PDF cũ ngắn hơn còn sót trong Qdrant, (b) race condition khi một request đọc trước lúc cập nhật lại ghi kết quả cũ đè lên cache mới.
- **Cách DocOps-Agent xử lý thực tế trong code:**
  1. **O(1) Versioned Namespace Key (`src/core/cache.py`):** Mỗi role có 1 counter version `docops:cache:ver:{role}`. Key cache có dạng `docops:cache:search:v{version}:{role}:{sha256(role|top_k|normalized_query)}`. Khi ARQ Worker (`src/ingestion/worker.py`) nạp xong bản hợp đồng mới, worker chỉ gọi `INCR` trong 1 Redis pipeline cho đúng các role nằm trong `allowed_roles` — độ phức tạp `O(len(roles))`, không bao giờ scan key, các key version cũ tự hết hạn theo TTL (`600s`).
  2. **Chống race condition stale-write (`src/api/routes_documents.py`, `src/mcp_server/server.py`):** Request luôn đọc `cache_version = await cache.get_role_version(role)` **trước** khi truy vấn Qdrant và truyền chính `version=cache_version` đó khi ghi cache. Nếu trong lúc Qdrant đang chạy mà worker bump lên `v(n+1)`, kết quả cũ chỉ ghi vào `v(n)` đã bị bỏ qua, không đầu độc cache mới.
  3. **Chống chunk mồ côi trên Qdrant (`src/ingestion/vector_store.py`):** Trước khi `upsert` bản hợp đồng mới cùng `doc_id`, hệ thống gọi `delete` theo filter `doc_id` để dọn sạch toàn bộ chunk thừa của phiên bản cũ.

### Câu 2: Chống Agent lặp vô hạn (infinite tool loop) và kiểm soát chi phí token bằng cách nào?
- **Chống lặp vô hạn ở tầng kiến trúc Graph (`src/agent/graph.py`):**
  1. Dùng biến trạng thái `retry_count` cùng cờ rõ ràng `should_retry: bool` và giới hạn cứng `settings.agent_max_retries` (mặc định `2`, validate `0 <= max_retries <= 5` ở `pydantic-settings`).
  2. `grade_and_rewrite_node` chỉ đặt `should_retry = True` khi `relevance_score < 0.25` **và** `retry_count < max_retries`; các truy vấn thuần `sql_lookup` bỏ qua hoàn toàn vòng rewrite. (Lưu ý thực tế: trong lượt review Phase 2 chúng tôi từng phát hiện và sửa lỗi off-by-one khi kiểm tra điều kiện lặp trùng nhau ở cả node lẫn conditional edge).
  3. Mọi lời gọi LLM đều gắn cứng timeout (`LLM_TIMEOUT_SECONDS=15.0`) để không treo worker.
- **Kiểm soát chi phí token ở 4 lớp:**
  1. **Chặn sớm tại `guardrail_node` & `router_node`:** Câu Prompt Injection (`blocked`) hoặc `out_of_scope` dừng ngay trước khi gọi Tool/LLM → chi phí token = `\$0`.
  2. **Hybrid Complexity Routing (`src/agent/llm_router.py`):** `simple_qa` và `sql_lookup` định tuyến sang tầng `light` (`gemini-2.0-flash-lite` / `llama-3.1-8b-instant`), chỉ `multi_hop_audit` mới dùng tầng `strong` (`gemini-2.0-flash` / `llama-3.3-70b-versatile`).
  3. **Redis Cache + Giới hạn ngữ cảnh:** Câu hỏi lặp đánh trúng Redis Cache; số chunk đưa vào prompt giới hạn cố định (`top_k <= 8`, trích tối đa 15 chunk khi extract risk).
  4. **Rate Limiter theo user (`src/core/rate_limit.py`):** Redis atomic `INCR + EXPIRE` giới hạn mặc định `20 req/phút/user`, chống 1 client hoặc bot đốt sạch quota API.

### Câu 3: Chống Prompt Injection và SQL Injection ở những lớp nào?
Hệ thống áp dụng nguyên tắc **Defense-in-Depth (phòng thủ nhiều lớp — không tin LLM tự tuân thủ prompt)**:
- **Chống Prompt Injection & Rò rỉ PII:**
  1. *Lớp 1 — Input Guardrail (`src/agent/guardrails.py`):* Chuẩn hóa dấu tiếng Việt (`_fold_vietnamese`) và quét song ngữ Anh/Việt các mẫu override instruction, trích xuất system prompt, leo thang role (`act as admin`, `nâng quyền`), cùng kiểm tra biên phòng ban (`acl_boundary`). Đồng thời mask PII (`email`, `SĐT`, `CCCD 12 số`) trước khi bất kỳ chuỗi nào rời khỏi server ra Cloud LLM.
  2. *Lớp 2 — Data Isolation (`src/ingestion/vector_store.py`):* Không bao giờ tin role ghi trong nội dung prompt. `user_role` được validate theo whitelist (`src/core/security.py`) và truyền bắt buộc vào Qdrant `payload pre-filtering` (`allowed_roles == user_role`).
  3. *Lớp 3 — Output & UI Safety (`ui/index.html`, `src/agent/graph.py`):* Không dùng `innerHTML` cho dữ liệu LLM/PDF (dùng `textContent` chống XSS từ tài liệu độc hại); mọi hành động có tác động nghiệp vụ (gửi cảnh báo) bắt buộc dừng qua LangGraph `interrupt()` chờ người duyệt HITL.
- **Chống SQL Injection (4 lớp cho `query_contract_db`):**
  1. *Parameterized Whitelist Templates (`src/mcp_server/server.py`):* Ưu tiên 4 mẫu truy vấn cố định (`supplier_penalties`, `supplier_contracts`, `supplier_invoices`, `supplier_overview`) truyền biến qua SQLAlchemy bind parameters (`:supplier_like`, `:cutoff`), không nối chuỗi SQL.
  2. *Strict Read-Only SQL Validator (`validate_readonly_sql`):* Nếu có `raw_sql`, chặn tuyệt đối mọi lệnh không bắt đầu bằng `SELECT`, chặn đa câu lệnh `;`, chặn comment `--`/`/*`, chặn toàn bộ từ khóa DML/DDL (`INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/GRANT...`), chặn comma-join (`FROM a, b`) và chỉ cho phép đúng 4 bảng nghiệp vụ (`suppliers`, `contracts`, `penalty_history`, `invoices` — chặn `audit_logs`, `ingestion_jobs`, `pg_*`).
  3. *Transaction Read-Only:* Bật `SET TRANSACTION READ ONLY` trên phiên PostgreSQL.
  4. *Database Role Isolation (`data/seed_db.sql`):* Kết nối bằng tài khoản riêng `docops_readonly` chỉ được `GRANT SELECT` trên đúng 4 bảng; đã kiểm chứng thực tế trên PostgreSQL rằng lệnh `DELETE` bị từ chối ở tầng DB (`ERROR: permission denied for table suppliers`).

### Câu 4: Khi traffic tăng gấp 10 lần, thành phần nào nghẽn trước và scale theo chiều ngang thế nào?
Dựa trên kết quả load test thực tế (`Locust 20 users → 43.3 req/s`, `SSE TTFT P95 = 1100ms`), khi traffic tăng 10x (~200 concurrent users, ~400 req/s), nút thắt xuất hiện theo thứ tự sau:
1. **Nghẽn đầu tiên — Cloud LLM API Rate Limit (RPM/TPM) & Độ trễ mạng LLM:**
   - *Giải pháp:* Multi-provider routing + auto-fallback (`Gemini → Groq`, có thể mở rộng thêm OpenAI/Vertex AI provisioned throughput), tăng tỷ lệ Semantic/Exact Cache trên Redis (hiện giúp giảm 2.8x độ trễ search), và dùng **HTTP Keep-Alive** (`httpx.AsyncClient` dùng chung).
2. **Nghẽn thứ hai — CPU/GPU của ARQ Ingestion Worker khi nhiều user upload PDF nặng cùng lúc:**
   - *Giải pháp:* Vì ingestion đã tách hoàn toàn bất đồng bộ qua MinIO + Redis ARQ queue, API vẫn nhận `202 Accepted` không bị treo. Chỉ cần scale ngang số replica **ARQ Worker** (tách pool GPU cho Docling hoặc fallback nhẹ `pypdf` khi burst) dựa trên độ dài hàng đợi Redis (KEDA).
3. **Nghẽn thứ ba — Kết nối đồng thời tới PostgreSQL (Checkpoints + Read-Only SQL + Audit Logs):**
   - *Giải pháp:* Đặt **PgBouncer** trước PostgreSQL để gộp connection pool từ nhiều pod API, thêm **Read Replica** riêng cho `DATABASE_READONLY_URL`, và ghi `audit_logs` bất đồng bộ theo batch qua queue.
4. **Scale ngang tầng API & Vector DB:**
   - FastAPI hoàn toàn stateless (trạng thái HITL nằm ở PostgreSQL, cache/rate limit nằm ở Redis) nên scale ngang trực tiếp bằng **Cloud Run autoscaling** (`0 → N` instances) hoặc **Kubernetes HPA** (`infra/k8s/hpa.yaml`, `2 → 6+ pods` theo CPU/RPS); Qdrant scale bằng sharding + replication + quantization (scalar/binary) để giữ RAM thấp.

### Câu 5: Tại sao cần Eval Gate trong CI/CD thay vì chỉ viết unit test truyền thống?
- **Giới hạn của Unit Test truyền thống:** Unit test kiểm tra logic xác định (*deterministic*): HTTP trả 200, SQL chặn `DELETE`, regex mask được số điện thoại. Nhưng với hệ thống AI/RAG, bạn có thể sửa 1 dòng prompt, đổi ngưỡng `top_k`, hoặc đổi cách cắt chunk mà **100% unit test vẫn xanh**, trong khi chất lượng câu trả lời tụt mạnh (hallucination tăng, chọn sai MCP tool, hoặc bỏ lọt câu Prompt Injection dạng mới).
- **Minh chứng thật ngay trong dự án DocOps-Agent:** Ở Phase 3, toàn bộ unit test Phase 0–2 đều PASS 100%, nhưng ngay lần chạy đầu tiên của **Eval Gate**, hệ thống bị chặn đỏ với `Faithfulness = 0.693 < 0.850` vì hàm tổng hợp cắt ngắn đoạn chunk ở 240 ký tự (`[:240]`) làm mất số liệu phạt và bỏ sót tài liệu chính sách đối chiếu. Sau khi sửa đúng 12 dòng trong `src/agent/graph.py`, Faithfulness nhảy lên `92.7%` và Eval Gate chuyển xanh.
- **Cách triển khai thực tế (`.github/workflows/eval-gate.yml`):** Chạy tự động trên mọi PR chạm vào `src/agent/`, `src/mcp_server/`, `src/ingestion/`, `eval/` với tập **28 câu phân tầng** (chạy < 10 giây, \$0 trong CI), tự động **FAIL CI chặn merge** nếu `Faithfulness < 0.85`, `Tool-Call Accuracy < 0.90`, hoặc `Injection Block Rate < 0.95`.
