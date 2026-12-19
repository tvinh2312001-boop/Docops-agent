# ADR-002: Async Ingestion (ARQ + Docling), Qdrant Hybrid Search + ACL và Redis Versioned Cache

- **Ngày:** 2026-12-20
- **Trạng thái:** Accepted (Phase 1)

## 1. Bối cảnh (Context)

Việc parse PDF hợp đồng nhiều trang có bảng biểu (Docling) và tạo vector mất từ vài giây đến hàng chục giây mỗi file. Nếu xử lý đồng bộ trong request FastAPI, upload đồng thời 5 file sẽ gây timeout và treo API. Ngoài ra, hệ thống cần đảm bảo cô lập dữ liệu nghiêm ngặt giữa các phòng ban (HR không được thấy hợp đồng Pháp chế), giữ RAM Docker `core` dưới 2 GB trên máy 16 GB RAM, và xóa cache tức thì khi tài liệu mới được nạp mà không dùng lệnh `KEYS *` gây nghẽn Redis.

## 2. Các phương án cân nhắc (Options)

1. **Async Task Queue:**
   - *Phương án A:* Celery + RabbitMQ/Redis. Nặng cấu hình và không native `asyncio`.
   - *Phương án B (Chọn):* **ARQ** chạy trực tiếp trên Redis sẵn có, thuần `asyncio`, gọn nhẹ, tích hợp `max_tries = 3` tự retry.
2. **Cache Invalidation khi nạp tài liệu mới:**
   - *Phương án A:* Gọi `KEYS docops:cache:search:*role*` rồi `DEL`. Chặn single-thread Redis khi số lượng key lớn (`O(N)`).
   - *Phương án B (Chọn):* **Versioned Namespace Key** (`docops:cache:ver:{role}`). Khi worker nạp xong tài liệu thuộc danh sách `allowed_roles`, chỉ cần `INCR` version cho từng role (`O(len(roles))`), đồng thời `routes_documents.py` đọc `cache_version` trước khi chạy `hybrid_search` để tránh race condition ghi đè cache cũ lên version mới.
3. **MinIO Container Image & Host Ports:**
   - *Thực tế kiểm chứng:* MinIO đã ngưng cung cấp image community miễn phí công khai trên Docker Hub (`minio/minio`) và `quay.io` (trả về lỗi 401/pull access denied). Đồng thời các cổng mặc định `5432/6379/6333` có thể bị dịch vụ khác trên máy dev chiếm dụng.
   - *Giải pháp (Chọn):* Dùng community mirror ổn định `pgsty/minio:latest` cho local S3-compatible storage và cấu hình cổng mặc định không xung đột có thể override qua `.env` (`5433`, `6380`, `6335`, `9000`).

## 3. Quyết định (Decision)

- Dựng `docker-compose.yml` profile `core` gồm 4 service có `mem_limit` cứng tổng cộng **1,472 MiB** (`postgres: 384m`, `redis: 192m`, `qdrant: 512m`, `minio: 384m`). **Số liệu đo thực tế qua `docker stats --no-stream`:** tổng RAM sử dụng khi 4 container healthy là **179.45 MiB** (`postgres 30.07 MiB`, `redis 3.56 MiB`, `qdrant 75.02 MiB`, `minio 70.80 MiB`).
- Upload PDF qua `POST /api/v1/documents/upload` giới hạn tối đa 25 MB (đọc có giới hạn `file.read(MAX_UPLOAD_BYTES + 1)` để chống tràn RAM), kiểm tra magic bytes `%PDF` và regex `doc_id` chống path traversal, đẩy vào MinIO + PostgreSQL + ARQ và trả `202 Accepted` ngay lập tức.
- Truy vấn Qdrant luôn dùng `Prefetch(dense)` + `Prefetch(sparse BM25 IDF)` gộp bằng **RRF** kèm bắt buộc `FieldCondition(key="allowed_roles", match=MatchValue(value=role))` — không tin dữ liệu tự khai báo trong prompt.

## 4. Đánh đổi & Nợ kỹ thuật (Trade-offs & Tech Debt)

- **Rate Limiter Identity:** Hiện tại nhận diện user qua header `X-User-Id` (đã cắt tối đa 64 ký tự) hoặc IP client. Khi triển khai môi trường Production đa người dùng ở Phase 4, cần lấy `user_id` và `user_role` từ JWT đã xác thực thay vì tin header client gửi lên.
- **Embedding mặc định ở chế độ local/test:** Đặt mặc định `EMBEDDING_PROVIDER=local_hash` (384-dim deterministic hashing + BM25 sparse) để toàn bộ `pytest` và dev offline chạy ở mức \$0. Khi đánh giá RAGAS chất lượng cao (Phase 3) hoặc chạy Cloud (Phase 4), bật `EMBEDDING_PROVIDER=gemini` với `GEMINI_API_KEY`.
- **Qdrant Client vs Server minor version:** `qdrant-client 1.20.1` cảnh báo nhẹ khi kết nối `qdrant/qdrant:v1.13.4`; nên nâng tag server lên `v1.16+` ở Phase 4 nếu muốn đồng bộ hoàn toàn.
- **Nợ kỹ thuật (`ponytail-debt`):** `No shortcut debt. Clean ledger.` (0 marker `shortcut:`/`ponytail:` trong code).
