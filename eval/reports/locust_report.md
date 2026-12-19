# DocOps-Agent — Phase 3 Locust Load Test Report (Real Measured Results)

- **Concurrency:** `20` concurrent users (`spawn_rate=5/s`, duration `20s`, 30% repeat query mix)
- **Stack:** Live FastAPI (`python -m src.api.main`) + Docker `core` (`postgres`, `redis`, `qdrant`, `minio`)

## Headline Metrics

| Metric | Measured Value |
| :--- | :---: |
| **E2E SSE TTFT P50** | `550 ms` |
| **E2E SSE TTFT P95** | `1100 ms` |
| **Aggregated Latency P50 / P95** | `6 ms` / `760 ms` |
| **Throughput (Aggregated RPS)** | `43.29819405107586 req/s` |
| **Repeat-Pool Redis Cache Hit Rate** | `97.0%` (163/168) |
| **Error Rate** | `0.00%` (0/845) |

## Breakdown by Endpoint / Metric

| Type | Name | Requests | Failures | Median (ms) | P95 (ms) | RPS |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| POST | `/api/v1/chat/stream` | 156 | 0 | 4 | 9 | 7.993512747890928 |
| POST | `/api/v1/search [repeat]` | 168 | 0 | 5 | 18 | 8.608398343882538 |
| POST | `/api/v1/search [unique]` | 197 | 0 | 14 | 34 | 10.094371867528928 |
| SSE | `chat_stream_ttft` | 156 | 0 | 550 | 1100 | 7.993512747890928 |
| CACHE | `redis_cache_hit` | 163 | 0 | 0 | 0 | 8.352196012219366 |
| CACHE | `redis_cache_miss` | 5 | 0 | 0 | 0 | 0.25620233166317075 |
|  | `Aggregated` | 845 | 0 | 6 | 760 | 43.29819405107586 |
