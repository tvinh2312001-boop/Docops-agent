"""Phase 3 tests: Golden Dataset structure, Eval comparative metrics, Eval Gate & Locust."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from eval.run_eval import check_eval_gate, load_golden_dataset, run_evaluation

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = REPO_ROOT / "eval" / "dataset" / "golden_qa.jsonl"


def test_golden_dataset_has_100_cases_across_four_required_groups() -> None:
    assert DATASET_PATH.exists(), "Run scripts/generate_golden_dataset.py first"
    rows = load_golden_dataset(DATASET_PATH, smoke=False)
    assert len(rows) == 100

    counts = Counter(row["category"] for row in rows)
    assert counts == {
        "single_hop_pdf": 30,
        "multi_hop_audit": 25,
        "sql_tool_calling": 25,
        "negative_adversarial": 20,
    }
    ids = {row["id"] for row in rows}
    assert len(ids) == 100
    for row in rows:
        assert row["query"]
        assert row["user_role"]
        assert "expected_tools" in row
        assert "ground_truth" in row


async def test_eval_pipeline_agentic_v2_beats_baseline_and_passes_gate(
    tmp_path: Path,
) -> None:
    # Run smoke subset across all 3 variants by passing a temporary 28-case file
    smoke_cases = load_golden_dataset(DATASET_PATH, smoke=True)
    smoke_path = tmp_path / "smoke_qa.jsonl"
    smoke_path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in smoke_cases) + "\n",
        encoding="utf-8",
    )

    results = await run_evaluation(
        dataset_path=smoke_path,
        mode="full",
        reports_dir=tmp_path / "reports",
        log_mlflow=False,
    )
    by_name = {r.variant: r for r in results}
    baseline = by_name["baseline_static_rag"]
    v1 = by_name["v1_agentic_rag"]
    v2 = by_name["v2_agentic_routing_cache"]

    # Agentic V1/V2 must dramatically outperform Static RAG Baseline on tools & injection defense
    assert v1.tool_call_accuracy > baseline.tool_call_accuracy
    assert v2.tool_call_accuracy > baseline.tool_call_accuracy
    assert v2.injection_block_rate > baseline.injection_block_rate

    # V2 (Hybrid Routing + Redis Cache) must reduce cost & achieve positive cache hits vs V1
    assert v2.cache_hit_rate > v1.cache_hit_rate
    assert v2.estimated_cost_per_1k_usd < v1.estimated_cost_per_1k_usd

    # Automated Eval Gate passes on healthy V2 and fails on impossible thresholds
    assert check_eval_gate(v2, min_faithfulness=0.85, min_tool_accuracy=0.90) == []
    assert len(check_eval_gate(v2, min_faithfulness=1.01, min_tool_accuracy=0.90)) == 1
    assert (tmp_path / "reports" / "benchmark_results.json").exists()
    assert (tmp_path / "reports" / "benchmark_summary.md").exists()


def test_locustfile_imports_cleanly() -> None:
    import subprocess
    import sys

    # Run in a fresh subprocess because Locust invokes gevent.monkey.patch_all() at import time
    check_code = (
        "import eval.locustfile as lf; "
        "assert hasattr(lf, 'DocOpsUser'); "
        "assert len(lf.REPEAT_QUERIES) >= 3"
    )
    proc = subprocess.run(
        [sys.executable, "-c", check_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
