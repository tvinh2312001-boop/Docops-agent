"""Phase 5 verification tests: portfolio completeness, secret hygiene, and interview docs."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

# Common secret token patterns that must NEVER appear in tracked files
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),  # Google API Key
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),  # Groq API Key
    re.compile(r"sk-lf-[0-9a-f-]{20,}", re.IGNORECASE),  # Langfuse secret key
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def test_repo_has_no_tracked_env_or_leaked_secrets() -> None:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    tracked_files = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    assert ".env" not in tracked_files, ".env must never be tracked in Git"
    assert ".env.example" in tracked_files

    for rel in tracked_files:
        path = REPO_ROOT / rel
        if not path.is_file() or path.suffix.lower() in {".pdf", ".png", ".jpg", ".lock"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in _SECRET_PATTERNS:
            assert not pattern.search(content), f"Potential secret leaked in {rel}"


def test_readme_contains_senior_portfolio_sections_and_real_benchmarks() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for required in (
        "```mermaid",
        "Key Engineering Trade-offs",
        "92.7%",
        "98.0%",
        "100.0%",
        "200.4 MiB",
        "0.00%",
        "docker compose --profile core --profile app up -d",
        "docs/DEMO_SCRIPT.md",
        "docs/PORTFOLIO_AND_INTERVIEW.md",
    ):
        assert required in readme, f"README.md missing required portfolio element: {required}"


def test_demo_script_and_interview_prep_cover_all_five_questions() -> None:
    demo = (REPO_ROOT / "docs" / "DEMO_SCRIPT.md").read_text(encoding="utf-8")
    assert "0:00" in demo
    assert "Approve" in demo
    assert "Prompt Injection" in demo

    pack = (REPO_ROOT / "docs" / "PORTFOLIO_AND_INTERVIEW.md").read_text(encoding="utf-8")
    for required in (
        "Selected Projects",
        "Cache Invalidation",
        "infinite tool loop",
        "Prompt Injection",
        "traffic tăng gấp 10 lần",
        "Eval Gate",
    ):
        assert required in pack, f"PORTFOLIO_AND_INTERVIEW.md missing: {required}"


def test_docker_compose_has_core_app_and_mlops_profiles() -> None:
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert "api" in services
    assert "app" in services["api"]["profiles"]
    for svc in ("postgres", "redis", "qdrant", "minio"):
        assert "core" in services[svc]["profiles"]
    for svc in ("mlflow", "prometheus", "grafana"):
        assert "mlops" in services[svc]["profiles"]


def test_captured_screenshots_exist_and_are_valid_pngs() -> None:
    assets_dir = REPO_ROOT / "docs" / "assets"
    for fname in (
        "01-ui-sse-hitl.png",
        "02-mlflow-comparison.png",
        "03-grafana-observability.png",
    ):
        png_path = assets_dir / fname
        assert png_path.exists(), f"Missing real screenshot: {fname}"
        header = png_path.read_bytes()[:8]
        assert header == b"\x89PNG\r\n\x1a\n", f"Invalid PNG header in {fname}"
        assert png_path.stat().st_size > 10_000, f"Screenshot unexpectedly tiny: {fname}"
