# ADR-006: Đóng Gói Portfolio GitHub, Chế Độ 1-Lệnh `docker compose` & Minh Chứng Đo Thật

- **Ngày:** 2026-12-22
- **Trạng thái:** Accepted (Phase 5)

## 1. Bối cảnh (Context)

Sau 4 phase xây dựng kỹ thuật đầy đủ, dự án cần được đóng gói thành một Portfolio GitHub mà nhà tuyển dụng (HR) và Tech Lead có thể đánh giá năng lực Senior AI Systems Engineer chỉ trong 30 giây đầu tiên: thấy rõ bài toán kinh doanh, kiến trúc, số liệu benchmark đo thật (không ước lượng), ảnh chụp sản phẩm đang chạy thật, tài liệu phân tích đánh đổi kỹ thuật và có thể tự chạy thử toàn bộ hệ thống cục bộ bằng 1 lệnh `docker compose`.

## 2. Các phương án cân nhắc (Options)

1. **Cách đóng gói Docker Compose cho người dùng mới:**
   - *Phương án A:* Gộp toàn bộ 8 container (`core` + `api` + `mlops`) vào mặc định không dùng profile. Vi phạm ràng buộc 16 GB RAM ở `AGENTS.md` vì bật luôn MLflow/Prometheus/Grafana khi chỉ cần dev nhẹ.
   - *Phương án B (Chọn):* Giữ nguyên tách biệt 3 profile rõ ràng (`core` < 2 GB RAM, `app` chạy container `api` từ multi-stage `Dockerfile`, `mlops` cho MLflow/Prometheus/Grafana). Người xem Portfolio có thể chạy toàn bộ app + UI bằng đúng 1 lệnh `docker compose --profile core --profile app up -d --build`.
2. **Ảnh chụp minh họa trong `README.md`:**
   - *Phương án A:* Dùng ảnh wireframe/mockup vẽ tay hoặc bỏ trống. Kém thuyết phục khi phỏng vấn.
   - *Phương án B (Chọn):* Khởi chạy thật toàn bộ 8 container (`core` + `app` + `mlops`), gửi traffic thật để sinh metrics Prometheus và dùng Chrome Headless chụp trực tiếp 3 ảnh thật (`01-ui-sse-hitl.png`, `02-mlflow-comparison.png`, `03-grafana-observability.png`) lưu tại `docs/assets/`.

## 3. Quyết định (Decision)

- Thêm service `api` vào `docker-compose.yml` dưới profile `app` (`mem_limit: 512m`, mặc định cổng `8010`, kết nối sẵn mạng nội bộ tới `postgres`, `redis`, `qdrant`, `minio`), thêm `api:8000` vào `infra/monitoring/prometheus.yml` và bật anonymous Viewer cho local Grafana để mở xem ngay không cần đăng nhập.
- Hoàn thiện `README.md` theo chuẩn Portfolio Senior AI Engineer: bài toán kinh doanh, sơ đồ Mermaid trực tiếp, bảng Benchmark & Cost Analysis đo thật từ Phase 3, mục **Key Engineering Trade-offs**, bộ ảnh chụp thực tế, hướng dẫn chạy 1 lệnh.
- Bổ sung `docs/DEMO_SCRIPT.md` (kịch bản quay video demo 2 phút 40 giây) và `docs/PORTFOLIO_AND_INTERVIEW.md` (mẫu CV tiếng Anh/Việt với 100% số đo thực tế + câu trả lời chi tiết cho 5 câu hỏi phỏng vấn System Design).
- Bổ sung `tests/test_phase5_portfolio.py` kiểm tra tự động vệ sinh repo (không lộ API key/secret, `.env` không bị track, đủ tài liệu & manifest hợp lệ).

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Ảnh Langfuse Cloud & GitHub Actions Live PR:** Do dự án chưa gắn API key Langfuse Cloud cá nhân và chưa push lên remote GitHub public của chủ dự án, `README.md` chỉ nhúng 3 ảnh chụp thực tế đã đo tại local (UI SSE+HITL, MLflow, Grafana) và ghi rõ chỗ bổ sung link Live Demo / ảnh Langfuse / ảnh PR Eval Gate ngay sau khi chủ dự án push lên GitHub và chạy `terraform apply`.
- **Anonymous Viewer trên Grafana local:** `GF_AUTH_ANONYMOUS_ENABLED=true` chỉ đặt trong `docker-compose.yml` cho môi trường demo cục bộ; không đưa lên cụm Production công khai.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker `shortcut:`/`ponytail:` trong toàn repo).
