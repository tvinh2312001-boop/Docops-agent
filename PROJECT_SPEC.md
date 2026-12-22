# DocOps-Agent — Đặc Tả Dự Án Chi Tiết (Project Specification & Context Handoff)

> **Mục đích file này:** Làm tài liệu ngữ cảnh gốc (Single Source of Truth) cho dự án `DocOps-Agent`. Bất kỳ cuộc hội thoại mới hoặc AI assistant nào mở thư mục `D:\Working\Learning\docops-agent` chỉ cần đọc file này cùng [PROJECT_PHASES.md](./PROJECT_PHASES.md) là nắm trọn vẹn bài toán thực tế, kiến trúc, schema, ràng buộc phần cứng/chi phí và tiến độ hiện tại.

---

## 1. Bối Cảnh & Mục Tiêu Nghề Nghiệp

* **Chủ dự án:** Trần Thế Vinh — AI Engineer (nền tảng sẵn có: On-premise LLM/RAG, vLLM, Qdrant, Docling, Computer Vision/TensorRT, OCR/PaddleOCR, Python FastAPI, C#/.NET).
* **Mục tiêu dự án:** Xây dựng 1 hệ thống AI hoàn chỉnh chuẩn Production có GitHub public, live demo trên Cloud và số liệu benchmark **đo thật 100%** để lấp đầy 2 khoảng trống chính khi ứng tuyển vị trí **AI Engineer 2–3+ năm / 3+ năm**:
  1. **Agentic AI + Production Patterns:** LangGraph (stateful workflow, Corrective RAG, Human-in-the-Loop), MCP (Model Context Protocol), Guardrails (Prompt Injection + PII filtering), Hybrid LLM Routing + Auto-Fallback, Structured Outputs (Pydantic), SSE Streaming, Redis Cache & Async Queue (ARQ/Celery).
  2. **Cloud + MLOps cơ bản:** Deploy trên Cloud (GCP Cloud Run hoặc AWS ECS/EC2), Terraform + Kubernetes manifests, GitHub Actions CI/CD kèm **Automated Eval Gate**, MLflow Experiment Tracking, Langfuse Cloud tracing, Prometheus + Grafana.

---

## 2. Bài Toán Thực Tế Dự Án Giải Quyết

### Vấn đề ngoài doanh nghiệp
Phòng Pháp chế, Mua hàng và Kế toán của doanh nghiệp thường xuyên phải rà soát hợp đồng PDF dài (20–50 trang), đối chiếu với quy định nội bộ, đồng thời kiểm tra lịch sử giao dịch/phạt trễ hạn của nhà cung cấp trong cơ sở dữ liệu kế toán (SQL), rồi lập báo cáo rủi ro gửi cấp trên duyệt.

**RAG tĩnh truyền thống (Static RAG) không giải quyết được vì:**
1. Chỉ đọc được văn bản PDF, không truy vấn được dữ liệu có cấu trúc trong SQL Database.
2. Câu hỏi nhiều ý (multi-hop) tìm 1 lần hay bị thiếu ngữ cảnh → sinh ra hallucination.
3. Chỉ trả văn xuôi, không xuất được danh sách điều khoản rủi ro theo schema JSON/bảng chuẩn.
4. Không có cơ chế kiểm duyệt con người (Human-in-the-Loop) trước khi gửi cảnh báo/tạo ticket.
5. Không có lớp phòng thủ Prompt Injection / lọc PII trước khi gọi Cloud LLM, dễ nghẽn API khi upload nhiều PDF, và không có kiểm thử tự động (Eval Gate) khi sửa prompt/code.

### Kịch bản End-to-End tiêu biểu của `DocOps-Agent`
> **User (Pháp chế/Mua hàng):** *"Kiểm tra hợp đồng mới của nhà cung cấp ABC xem có điều khoản phạt nào bất lợi so với chính sách mua hàng không, tra lịch sử phạt trễ hạn 6 tháng qua của họ trong hệ thống kế toán, xuất danh sách rủi ro kèm trích dẫn trang và soạn cảnh báo gửi trưởng phòng duyệt."*

**Hệ thống xử lý qua 6 bước có kiểm soát:**
1. **Guardrail & PII Filter:** Chặn Prompt Injection; che thông tin nhạy cảm (SĐT, email, CCCD) trước khi gửi ra Cloud LLM.
2. **Intent Router + Hybrid LLM Router:** Phân loại tác vụ; câu dễ dùng model nhẹ/rẻ, câu phân tích sâu dùng model mạnh; tự động fallback sang nhà cung cấp dự phòng khi gặp lỗi 429/5xx/timeout.
3. **MCP Tool Calling:**
   - Gọi `search_enterprise_docs` tìm điều khoản trong hợp đồng mới & chính sách mua hàng trên Qdrant (Hybrid Search + phân quyền ACL).
   - Gọi `query_contract_db` truy vấn **read-only** PostgreSQL lấy lịch sử phạt trễ hạn 6 tháng của nhà cung cấp ABC.
   - Gọi `extract_contract_risks` bóc tách danh sách điều khoản rủi ro theo schema Pydantic có trích dẫn file + số trang.
4. **Corrective RAG (Self-Correction):** Đánh giá độ liên quan của bằng chứng tìm được; nếu thấp → tự viết lại truy vấn và tìm lại (giới hạn `max_retries=2`).
5. **SSE Streaming:** Đẩy tiến trình từng bước (`guardrail -> searching -> sql_lookup -> verifying -> answer`) theo thời gian thực lên giao diện.
6. **Human-in-the-Loop (HITL):** Khi cần gửi cảnh báo/tạo ticket, LangGraph tạm dừng bằng `interrupt` (lưu state vào PostgreSQL) chờ người dùng bấm **Approve / Reject**.

---

## 3. Ràng Buộc Phần Cứng, Chi Phí & Nguyên Tắc Thiết Kế (BẮT BUỘC TUÂN THỦ)

### Phần cứng máy dev hiện tại
* **OS:** Windows (PowerShell 5.1) + Docker Desktop (`v29.1.3`)
* **CPU:** Intel Core i5-14400F (10 nhân / 16 luồng)
* **RAM:** **16 GB (15.8 GB)** — *nút thắt duy nhất cần quản lý kỹ*
* **GPU:** NVIDIA GeForce RTX 3070 Ti (**8 GB VRAM**)
* **Ổ cứng trống:** C: ~235 GB, D: ~180 GB

### Nguyên tắc bắt buộc để không tràn 16 GB RAM & giữ chi phí ~\$0–\$5
1. **Không tự host LLM nặng ở local** trong luồng chính → dùng **Free Tier Cloud LLM APIs** (Google Gemini API làm Primary + Groq API làm Fallback). *(Chỉ chạy local Ollama 7B Q4 trên RTX 3070 Ti nếu làm test phụ.)*
2. **Không tự host Langfuse + ClickHouse ở local** (tốn 3–4 GB RAM) → dùng **Langfuse Cloud Free Tier** (50,000 events/tháng).
3. **Tách `docker-compose.yml` thành 2 profile rõ ràng:**
   * `core` (chạy hằng ngày khi dev, **< 2 GB RAM**): `postgres`, `redis`, `qdrant`, `minio`.
   * `mlops` (chỉ bật ở Phase 3–4 khi đo eval/chụp dashboard, **~1 GB RAM thêm**): `mlflow`, `prometheus`, `grafana`.
4. **Tách chiến lược Embedding giữa Local và Cloud:**
   * Local dev: có thể dùng **RTX 3070 Ti** cho Docling/Embedding hoặc dùng chung Embedding API.
   * Cloud deployment (không GPU): bắt buộc dùng **Embedding API** để container gọn (< 512 MB–1 GB RAM), chạy vừa gói Free Tier của Cloud Run / AWS ECS.
5. **An toàn dữ liệu & bí mật:**
   * Chỉ dùng **dữ liệu giả lập (mock data)** — không đưa tài liệu thật của công ty lên Free Tier API.
   * Không bao giờ commit `.env` chứa API keys lên Git.
6. **Trung thực về số liệu:** Không ghi số liệu phỏng đoán/"mục tiêu" vào README hay CV; toàn bộ benchmark phải là kết quả chạy đo thật từ Phase 3.

---

## 4. Kiến Trúc Hệ Thống (System Architecture)

```mermaid
flowchart TD
    U[Web UI / Client] -->|HTTPS + SSE Stream| API[FastAPI Gateway + Rate Limiter]
    API -->|Check Cache| REDIS[(Redis Cache & Broker)]
    API -->|Upload PDF| OBJ[(MinIO Local / S3 / GCS)]
    OBJ -->|Async Job| WORKER[ARQ / Celery Worker: Docling + Chunking + Embedding]
    WORKER -->|Upsert Hybrid Vectors + ACL| QDRANT[(Qdrant)]

    API -->|Run / Resume Thread| LG[LangGraph Agent Orchestrator]
    LG --> G1[1. Guardrail & PII Masking]
    G1 --> G2[2. Intent & Complexity Router]
    G2 --> G3[3. Tool-Calling Agent]
    G3 <-->|MCP Protocol| MCP[MCP Tool Server]
    MCP --> T1[search_enterprise_docs -> Qdrant]
    MCP --> T2[query_contract_db -> PostgreSQL Read-Only]
    MCP --> T3[extract_contract_risks -> Pydantic JSON]
    G3 --> G4[4. Evidence Grader & Query Rewriter]
    G4 -->|Relevance Low, retry <= 2| G3
    G4 -->|Verified| G5[5. Citation Formatter / HITL Interrupt]

    LG <-->|Primary + Fallback| LLM[Hybrid LLM Router: Gemini -> Groq]
    LG -.->|State Checkpoints + Audit| PG[(PostgreSQL)]
    LG -.->|Traces & Token Cost| LF[Langfuse Cloud]
    API -.->|/metrics| PROM[Prometheus + Grafana]
    GHA[GitHub Actions CI/CD] -->|Eval Gate + Runs| MLF[MLflow]
```

---

## 5. Thiết Kế Dữ Liệu, API & Thành Phần Cốt Lõi

### 5.1. PostgreSQL Schema (`src/db/`)
1. **`suppliers`**: `id`, `code`, `name`, `category`, `risk_tier`, `created_at`
2. **`contracts`**: `id`, `supplier_id`, `doc_id`, `title`, `department`, `allowed_roles` (text[]), `effective_date`, `expiry_date`, `contract_value`, `status`
3. **`penalty_history`**: `id`, `supplier_id`, `contract_id`, `incident_date`, `reason`, `delay_days`, `penalty_amount`, `resolved`
4. **`invoices`**: `id`, `supplier_id`, `contract_id`, `invoice_date`, `due_date`, `amount`, `payment_status`
5. **`ingestion_jobs`**: `job_id`, `doc_id`, `file_name`, `storage_uri`, `department`, `allowed_roles`, `status` (`PENDING | PROCESSING | COMPLETED | FAILED`), `error_message`, `chunks_count`, `created_at`, `updated_at`
6. **`audit_logs`**: `id`, `thread_id`, `user_id`, `user_role`, `query_redacted`, `tools_called`, `llm_provider`, `cache_hit`, `latency_ms`, `approval_status`, `created_at`
7. **LangGraph Checkpoint tables**: quản lý tự động qua `langgraph-checkpoint-postgres`.

### 5.2. Qdrant Collection & Payload Schema (`enterprise_docs`)
* **Vectors:**
  * `dense`: vector ngữ nghĩa (cosine distance)
  * `sparse`: BM25 / SPLADE sparse vector (Hybrid Search với RRF fusion)
* **Payload (bắt buộc để lọc ACL & trích dẫn nguồn):**
  ```json
  {
    "doc_id": "cnt_2026_abc_01",
    "file_name": "HopDong_ABC_2026.pdf",
    "department": "legal",
    "allowed_roles": ["legal", "procurement", "admin"],
    "page_number": 12,
    "section_title": "Điều 8: Phạt vi phạm và bồi thường",
    "chunk_type": "table | paragraph",
    "content": "..."
  }
  ```

### 5.3. REST & Streaming API Contract (`src/api/`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/health` | Kiểm tra kết nối Postgres, Redis, Qdrant |
| `GET` | `/metrics` | Prometheus metrics endpoint |
| `POST` | `/api/v1/documents/upload` | Upload PDF + `department` + `allowed_roles` → lưu MinIO/S3, đẩy job sang Worker, trả `job_id` |
| `GET` | `/api/v1/jobs/{job_id}` | Xem trạng thái xử lý tài liệu bất đồng bộ |
| `POST` | `/api/v1/chat/stream` | Gửi câu hỏi + `role` + `thread_id` → trả luồng **SSE** từng bước xử lý & token trả lời |
| `POST` | `/api/v1/approvals/{thread_id}` | Người dùng gửi quyết định `{"action": "approve" | "reject", "comment": "..."}` để tiếp tục LangGraph HITL |

### 5.4. LangGraph State & Quy Tắc An Toàn (`src/agent/`)
```python
class AgentState(TypedDict):
    thread_id: str
    user_id: str
    user_role: str
    original_query: str
    sanitized_query: str
    intent: Literal["simple_qa", "multi_hop_audit", "sql_lookup", "out_of_scope", "blocked"]
    retrieved_docs: list[dict]
    sql_results: list[dict]
    risk_report: list[dict] | None
    retry_count: int              # Tối đa 2 vòng lặp rewrite để chống infinite loop
    requires_approval: bool
    approval_status: Literal["pending", "approved", "rejected"] | None
    final_answer: str
    citations: list[dict]
```

### 5.5. MCP Server Tools (`src/mcp_server/`)
1. `search_enterprise_docs(query: str, user_role: str, top_k: int = 8)` — Bắt buộc truyền `user_role` xuống Qdrant payload filter; không bao giờ tin prompt tự khai báo role.
2. `query_contract_db(query_type: str, supplier_name: str, months: int = 6)` — Dùng parameterized/whitelisted read-only SQL (user Postgres chỉ cấp quyền `SELECT` trên 4 bảng nghiệp vụ).
3. `extract_contract_risks(doc_id: str, user_role: str)` — Trích xuất JSON theo schema Pydantic `ContractRiskReport` bắt buộc kèm `source_file` và `page_number`.

---

## 6. Bố Cục Thư Mục Dự Án (`D:\Working\Learning\docops-agent\`)

```text
docops-agent/
├── AGENTS.md                    # Hướng dẫn ngắn cho AI agent khi mở cuộc hội thoại mới
├── PROJECT_SPEC.md              # File đặc tả chi tiết này (Single Source of Truth)
├── PROJECT_PHASES.md            # Checklist chi tiết 6 Phase & Definition of Done
├── README.md                    # Tài liệu Portfolio chính cho GitHub
├── pyproject.toml               # Python 3.11+, uv, ruff, mypy, pytest
├── .env.example                 # Template biến môi trường
├── docker-compose.yml           # Profile `core` (< 2GB RAM) và `mlops`
├── Dockerfile                   # Multi-stage image nhẹ cho Cloud
├── data/
│   ├── mock_docs/               # 10-15 file PDF hợp đồng & chính sách giả lập
│   └── seed_db.sql              # Dữ liệu mẫu PostgreSQL (suppliers, contracts, penalties, invoices)
├── src/
│   ├── api/                     # FastAPI app, routes, SSE streaming, middlewares
│   ├── core/                    # Settings, structlog, Redis cache, rate limit, security/ACL
│   ├── db/                      # SQLAlchemy async models, session, repositories
│   ├── ingestion/               # Storage (MinIO/S3), Docling parser, chunker, Qdrant, ARQ worker
│   ├── mcp_server/              # MCP tool definitions & handlers
│   └── agent/                   # LangGraph state/nodes, guardrails, LLM router & fallback
├── ui/                          # Demo UI nhẹ (SSE streaming + HITL Approve/Reject)
├── eval/
│   ├── dataset/                 # golden_qa.jsonl (80-100 câu hỏi 4 nhóm)
│   ├── run_eval.py              # RAGAS + Tool Eval + MLflow logging
│   └── locustfile.py            # Load test 10-30 concurrent
├── tests/                       # Unit & Integration tests (pytest, mock LLM)
├── infra/
│   ├── terraform/               # IaC cơ bản cho Cloud (GCP hoặc AWS)
│   ├── k8s/                     # Deployment, Service, HPA, ConfigMap
│   └── monitoring/              # Prometheus config + Grafana dashboard JSON
└── .github/workflows/           # ci.yml, eval-gate.yml, cd.yml
```

---

## 7. Quy Chuẩn Kỹ Thuật (Engineering Conventions)

* **Python:** `3.11+`, quản lý gói bằng `uv`, bắt buộc type hints đầy đủ.
* **Async-first:** FastAPI, SQLAlchemy async, httpx async, Redis async, ARQ worker.
* **Code Quality:** `ruff check` + `ruff format` + `mypy` + `pytest` (unit test phải mock LLM để CI chạy miễn phí và không bị flaky).
* **Secrets & Config:** Dùng `pydantic-settings` đọc từ `.env`; không hardcode key/URL.
* **Observability:** Mọi request có `request_id` / `thread_id` gắn xuyên suốt log JSON, Langfuse trace và Prometheus metric.

---

## 8. Trạng Thái Hiện Tại (Live Progress Tracker)

> *Cập nhật mục này mỗi khi hoàn thành một Phase hoặc mốc quan trọng để cuộc hội thoại mới biết chính xác cần làm tiếp từ đâu.*

* **Phase hiện tại:** `Phase 5 — Hoàn thành đóng gói Portfolio, bộ ảnh chụp thực tế, kịch bản Demo & tài liệu CV/Interview (Hoàn tất lộ trình 6 Phase tại local & IaC)`
* **Cloud mục tiêu dự kiến:** **GCP Cloud Run** (`infra/terraform/` + `.github/workflows/cd.yml` sẵn sàng `terraform apply`)
* **Việc tiếp theo dành cho chủ dự án (cần tài khoản cá nhân):**
  1. Push repo lên GitHub public (`git remote add origin ... && git push -u origin main`) để kích hoạt live `ci.yml` + `eval-gate.yml` (thử 1 PR cố tình sửa prompt để chụp minh chứng Eval Gate chặn đỏ).
  2. Điền key thật (`GEMINI_API_KEY`, `GROQ_API_KEY`, `LANGFUSE_*`) vào `.env` / GitHub Secrets và chạy `terraform apply` trong `infra/terraform/` để lấy URL Cloud Run live + chụp ảnh Langfuse trace.
  3. Quay video demo 2–3 phút theo [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md) và dán mục *Selected Projects* từ [docs/PORTFOLIO_AND_INTERVIEW.md](./docs/PORTFOLIO_AND_INTERVIEW.md) vào CV.
