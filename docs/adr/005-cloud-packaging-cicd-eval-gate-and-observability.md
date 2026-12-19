# ADR-005: Đóng Gói Cloud Container Gọn Nhẹ, IaC GCP Cloud Run, CI/CD Automated Eval Gate & Observability

- **Ngày:** 2026-12-20
- **Trạng thái:** Accepted (Phase 4)

## 1. Bối cảnh (Context)

Ở local dev (RTX 3070 Ti), worker dùng Docling (kéo theo PyTorch/OpenCV ~1.5 GB) để parse PDF có bảng. Tuy nhiên khi đưa lên Cloud Free Tier không GPU (Cloud Run giới hạn 512 MiB RAM), image nặng sẽ khởi động chậm và vượt ngưỡng RAM. Đồng thời, sửa prompt hoặc logic agent mà chỉ chạy unit test truyền thống không thể phát hiện suy giảm chất lượng trả lời hay sai tool-calling; hệ thống cũng cần giám sát real-time (RPS, Error Rate, TTFT P95, Cache Hit Ratio, LLM Fallback) nhưng vẫn giữ chi phí Cloud gần \$0.

## 2. Các phương án cân nhắc (Options)

1. **Chiến lược Dependency cho Local vs Cloud `Dockerfile`:**
   - *Phương án A:* Đóng gói toàn bộ `docling` + `torch` vào container Cloud. Image > 2.5 GB, cold start lâu, vượt 512 MiB RAM trên Cloud Run Free Tier.
   - *Phương án B (Chọn):* Chuyển `docling` sang optional extra `[project.optional-dependencies] docling` trong `pyproject.toml`. Local dev cài `uv sync --extra docling` để tận dụng Docling + RTX 3070 Ti; Cloud `Dockerfile` multi-stage chỉ chạy `uv sync --frozen --no-dev --no-editable` + `EMBEDDING_PROVIDER=gemini` (API embedding) + `pypdf`, chạy user non-root `appuser` (UID 10001).
2. **Nền tảng Cloud IaC & Orchestration:**
   - *Phương án A:* Tự quản lý VM EC2 + cài tay Nginx/Postgres/Qdrant. Tốn công vận hành và dễ phát sinh phí.
   - *Phương án B (Chọn):* Viết Terraform chuẩn cho **GCP Cloud Run + Artifact Registry + GCS** (`scale-to-zero`, `512Mi`, kết hợp Neon Postgres / Upstash Redis / Qdrant Cloud Free Tier), đồng thời cung cấp đầy đủ **Kubernetes manifests** (`ConfigMap`, `Secret` template, `Deployment` non-root, `Service`, `HPA` 2–6 pods) để portable sang EKS/GKE/kind.
3. **LLM Observability & Metrics:**
   - *Phương án A:* Tự host Langfuse + ClickHouse ở local (tốn 3–4 GB RAM).
   - *Phương án B (Chọn):* Viết `LangfuseTracer` async siêu nhẹ gửi trực tiếp tới **Langfuse Cloud Free Tier** (`/api/public/ingestion`, tự động no-op khi chưa có key), kết hợp `prometheus-fastapi-instrumentator` + custom metrics (`docops_cache_requests_total`, `docops_llm_fallback_total`, `docops_chat_ttft_seconds`, `docops_guardrail_blocks_total`) và stack `prometheus` + `grafana` (auto-provision 5 panels) nằm trong profile `mlops`.

## 3. Quyết định (Decision)

- **Kiểm chứng thực tế container `docops-agent:phase4`:**
  - Multi-stage `Dockerfile` build thành công, khởi chạy thực tế kết nối mạng Docker `core` và trả về `GET /health` (`200 OK`), `GET /metrics` (đủ `http_requests_total` và custom metrics).
  - **Đo RAM thực tế của container API qua `docker stats --no-stream`: `200.4 MiB`** — vừa vặn gói Free Tier `512 MiB` của Cloud Run.
- **Kiểm chứng thực tế stack `core` + `mlops` (7 container healthy đồng thời):**
  - `core` (`postgres`, `redis`, `qdrant`, `minio`): `543.4 MiB` (< 2 GB RAM).
  - `mlops` (`mlflow` với `--workers 1`, `prometheus:9091`, `grafana:3002`): `prometheus 19.24 MiB`, `grafana 55.26 MiB`, `mlflow` được giới hạn 1 worker để giữ RAM gọn nhẹ.
- Thiết lập 3 workflow GitHub Actions trong `.github/workflows/`: `ci.yml`, `eval-gate.yml` (tự động chặn merge khi `Faithfulness < 0.85`, `Tool-Call Accuracy < 0.90` hoặc `Injection Block < 0.95`), và `cd.yml` (deploy tự động lên Cloud Run qua Workload Identity Federation).

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Triển khai Cloud thật & GitHub Actions Live Run:** Toàn bộ mã Terraform (`infra/terraform/`), K8s (`infra/k8s/`), `Dockerfile` và 3 workflow `.github/workflows/` đã hoàn thiện và kiểm thử cú pháp/container tại local. Việc chạy `terraform apply` lên GCP project cá nhân và mở PR trên GitHub public yêu cầu thông tin xác thực tài khoản GCP/GitHub của chủ dự án (sẽ hoàn tất cùng ảnh chụp dashboard ở Phase 5).
- **Xác thực JWT cho endpoint public Cloud:** Như đã ghi nhận ở Audit Phase 2, khi bật `--allow-unauthenticated` trên Cloud Run để demo công khai, cần lưu ý chỉ dùng dữ liệu giả lập (mock data) hoặc bật JWT auth trước khi mở cho người dùng thật.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker `shortcut:`/`ponytail:` trong code).
