"""Phase 0 verification tests: repo setup, settings, mock PDFs, and seed_db.sql."""

from __future__ import annotations

import json
from pathlib import Path

from pypdf import PdfReader

from src.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_settings_loads_defaults_without_env_file() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.app_name == "docops-agent"
    assert settings.agent_max_retries == 2
    assert settings.qdrant_collection == "enterprise_docs"


def test_repo_hygiene_and_templates_exist() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore
    assert ".venv/" in gitignore

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for key in ("GEMINI_API_KEY=", "GROQ_API_KEY=", "LANGFUSE_PUBLIC_KEY=", "DATABASE_URL="):
        assert key in env_example

    wslconfig = REPO_ROOT / "infra" / "local" / ".wslconfig.example"
    assert wslconfig.exists()
    assert "memory=6GB" in wslconfig.read_text(encoding="utf-8")


def test_mock_pdfs_generated_and_readable() -> None:
    mock_dir = REPO_ROOT / "data" / "mock_docs"
    manifest_path = mock_dir / "manifest.json"
    assert manifest_path.exists(), "Run scripts/generate_mock_docs.py first"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert 10 <= len(manifest) <= 15

    for item in manifest:
        pdf_path = mock_dir / item["file_name"]
        assert pdf_path.exists(), f"Missing mock PDF: {pdf_path.name}"
        reader = PdfReader(str(pdf_path))
        assert len(reader.pages) >= 1
        full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert item["doc_id"] in full_text


def test_seed_db_sql_contains_required_tables_and_readonly_role() -> None:
    sql = (REPO_ROOT / "data" / "seed_db.sql").read_text(encoding="utf-8")
    for table in (
        "suppliers",
        "contracts",
        "invoices",
        "penalty_history",
        "ingestion_jobs",
        "audit_logs",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
    assert (
        "GRANT SELECT ON TABLE suppliers, contracts, penalty_history, invoices TO docops_readonly"
        in sql
    )
    assert "ABC Corp" in sql
