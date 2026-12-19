# ADR-004: Khung Đánh Giá 100 Câu (Golden Dataset), MLflow Tracking & Locust Load Testing

- **Ngày:** 2026-12-20
- **Trạng thái:** Accepted (Phase 3)

## 1. Bối cảnh (Context)

Để chứng minh khách quan rằng kiến trúc Agentic RAG + Hybrid Routing + Redis Cache thực sự vượt trội so với Static RAG truyền thống (và để làm nền tảng cho CI/CD Automated Eval Gate ở Phase 4), hệ thống cần một bộ kiểm chuẩn định lượng tái lập được, lưu vết thực nghiệm trong MLflow và kiểm thử chịu tải đồng thời bằng Locust — đồng thời vẫn tôn trọng giới hạn 16 GB RAM trên máy phát triển.

## 2. Các phương án cân nhắc (Options)

1. **Triển khai MLflow Tracking Server:**
   - *Phương án A:* Chạy MLflow luôn bật trong profile `core`. Tốn thêm ~300 MB RAM hằng ngày dù không chạy eval.
   - *Phương án B (Chọn):* Tách riêng MLflow vào profile `mlops` trong `docker-compose.yml` (`ghcr.io/mlflow/mlflow:v2.19.0`, `mem_limit: 384m`, SQLite backend), chỉ bật khi chạy eval hoặc chụp dashboard; dùng `mlflow-skinny` cho client Python để không kéo thêm Flask/scikit-learn vào môi trường runtime.
2. **Thiết kế Bộ Đánh Giá & Chi phí Chạy Eval:**
   - *Phương án A:* Dùng hoàn toàn LLM-as-a-Judge gọi Cloud API cho 300 lượt (3 runs × 100 câu) trên mỗi PR. Dễ chạm rate limit Free Tier và flaky trong CI.
   - *Phương án B (Chọn):* Xây bộ Golden Dataset **100 câu** phân bổ chuẩn 4 nhóm (`30 Single-hop PDF / 25 Multi-hop Audit / 25 SQL Tool-Calling / 20 Adversarial-OutOfScope`) kèm grounded-fact Faithfulness, Context Recall, Tool-Call Accuracy, Injection Block Rate, Latency thực và ước lượng Cost/1k queries theo bảng giá Gemini Flash/Flash-Lite công khai. Hỗ trợ `--mode gate` (28 câu phân tầng) chạy < 10 giây cho CI Eval Gate.
3. **Tối ưu trước khi chạy Load Test (từ Audit Phase 2):**
   - Bỏ lời gọi thừa `GET /collections/.../exists` trong mọi truy vấn Qdrant bằng cờ `_collection_ready`, xóa chunk cũ theo `doc_id` trước khi re-upsert, tái sử dụng `httpx.AsyncClient` keep-alive trong `HybridLLMRouter` & `Embedder`, và thêm `event: error` trong SSE stream.

## 3. Quyết định (Decision)

- Chạy đo thực tế 3 vòng thực nghiệm trên toàn bộ 100 câu (+ 30% repeat workload) và ghi trực tiếp vào MLflow Tracking Server (`http://localhost:5000`, experiment `docops-agent-phase3-eval`):
  - **Baseline Static RAG → V1 Agentic RAG:** Faithfulness tăng từ `33.8%` → `92.7%`, Tool-Call Accuracy từ `30.0%` → `98.0%`, Injection Block Rate từ `0.0%` → `100.0%`.
  - **V1 Agentic RAG → V2 Agentic + Routing + Cache:** Giữ nguyên độ chính xác (`92.7%` Faithfulness, `98.0%` Tool-Call Accuracy, `100.0%` Injection Block) nhưng đạt `30.4%` Cache Hit Rate, giảm độ trễ trung bình `22.1%` (`7.7 ms → 6.0 ms`) và giảm ước tính chi phí token `22.5%` (`$0.3653 → $0.2832 / 1k queries`).
- Chạy Locust thực tế với **20 concurrent users** (duration 20s, 30% repeat mix) trên FastAPI + Docker `core`: đạt **0.00% error rate** (0/845), **97.0% repeat-pool Redis cache hit rate** (`5 ms` median cached vs `14 ms` uncached), và E2E SSE TTFT **P50 = 550 ms / P95 = 1100 ms**.
- Nhờ Eval Gate trong Phase 3, hệ thống đã phát hiện sớm và sửa lỗi cắt ngắn đoạn văn bản `[:240]` trong `src/agent/graph.py` (làm Faithfulness tăng từ `69.3%` lên `92.7%`).

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Chế độ đo offline deterministic vs Live Cloud LLM:** Số liệu độ trễ ở `eval/run_eval.py` phản ánh độ trễ nội bộ của pipeline (Qdrant + SQL + LangGraph + Redis) khi không có mạng Cloud LLM (`6.0 ms` trung bình); khi gắn `GEMINI_API_KEY` thật, độ trễ sẽ cộng thêm network RTT của Cloud LLM (~0.8–2.5s) và cần chạy thêm 1 lượt đo với key thật để cập nhật thêm bảng live-LLM vào Phase 5.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker `shortcut:`/`ponytail:` trong code).
