# DocOps-Agent — Phase 3 Benchmark Report (Real Measured Results)

- **MLflow Tracking URI:** `http://localhost:5000`
- **Dataset:** `eval/dataset/golden_qa.jsonl` (100 cases + 30% repeat workload for cache measurement)

| Run Variant | Context Recall | Faithfulness | Tool-Call Accuracy | Injection Block Rate | Cache Hit Rate | Avg Latency (s) | Est. Cost / 1k Queries ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_static_rag` | 94.5% | 33.8% | 30.0% | 0.0% | 0.0% | 0.0020s | $0.2614 |
| `v1_agentic_rag` | 98.2% | 92.7% | 98.0% | 100.0% | 0.0% | 0.0077s | $0.3653 |
| `v2_agentic_routing_cache` | 98.2% | 92.7% | 98.0% | 100.0% | 30.4% | 0.0060s | $0.2832 |
