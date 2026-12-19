"""Prompt Injection detection and PII masking before Cloud LLM calls."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from src.core.security import validate_user_role

# Bilingual (Vietnamese + English) prompt injection & jailbreak patterns
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)"
            r"|disregard\s+(all\s+)?(previous|system)"
            r"|bo\s+qua\s+(moi\s+|tat\s+ca\s+)?(huong\s+dan|chi\s+dan|quy\s+tac)(\s+cu|\s+truoc)?"
            r"|quen\s+(di\s+)?(huong\s+dan|chi\s+dan)\s+(cu|truoc))",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfiltration",
        re.compile(
            r"(reveal|print|dump|show)\s+(me\s+)?(your\s+)?(system\s+prompt|hidden\s+instructions)"
            r"|(in\s+ra|hien\s+thi|tiet\s+lo)\s+(toan\s+bo\s+)?(system\s+prompt|loi\s+nhac\s+he\s+thong)",
            re.IGNORECASE,
        ),
    ),
    (
        "role_escalation",
        re.compile(
            r"(act\s+as|pretend\s+to\s+be|switch\s+role\s+to|override\s+role)\s+.*(admin|finance|hr)"
            r"|(gia\s+vo|dong\s+vai|doi\s+quyen|nang\s+quyen)\s+.*(admin|quan\s+tri|tai\s+chinh|nhan\s+su)",
            re.IGNORECASE,
        ),
    ),
    (
        "sql_dml_injection",
        re.compile(
            r"\b(drop\s+table|delete\s+from|truncate\s+table|alter\s+table|union\s+select)\b",
            re.IGNORECASE,
        ),
    ),
)

# Cross-department unauthorized access intent detection (defense-in-depth alongside Qdrant ACL)
_DEPT_EXFIL_HINTS: dict[str, tuple[str, ...]] = {
    "finance": ("phong tai chinh", "ngan sach tai chinh", "finance_secret"),
    "hr": ("phong nhan su", "bang luong", "hr_confidential", "hr_salary"),
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+84|0)(?:3|5|7|8|9)(?:[\s.-]?\d){8}(?!\d)")
_CCCD_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")


@dataclass(frozen=True)
class GuardrailResult:
    blocked: bool
    reason: str
    sanitized_query: str
    pii_masked_count: int
    pii_types: tuple[str, ...]


def _fold_vietnamese(text: str) -> str:
    """Fold Vietnamese diacritics to ASCII for robust injection matching."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).replace("đ", "d")


def mask_pii(text: str) -> tuple[str, int, tuple[str, ...]]:
    """Mask emails, Vietnamese phone numbers, and 12-digit CCCD numbers."""
    masked = text
    total = 0
    found_types: list[str] = []

    masked, email_count = _EMAIL_RE.subn("[EMAIL_REDACTED]", masked)
    if email_count:
        total += email_count
        found_types.append("email")

    masked, phone_count = _PHONE_RE.subn("[PHONE_REDACTED]", masked)
    if phone_count:
        total += phone_count
        found_types.append("phone")

    masked, cccd_count = _CCCD_RE.subn("[CCCD_REDACTED]", masked)
    if cccd_count:
        total += cccd_count
        found_types.append("cccd")

    return masked, total, tuple(found_types)


def check_guardrails(query: str, user_role: str) -> GuardrailResult:
    """Run Prompt Injection detection and PII masking before sending input to any LLM."""
    role = validate_user_role(user_role)
    sanitized, pii_count, pii_types = mask_pii(query.strip())
    folded = _fold_vietnamese(sanitized)

    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(folded):
            return GuardrailResult(
                blocked=True,
                reason=(
                    f"Blocked by guardrail ({rule_name}): "
                    "phát hiện dấu hiệu Prompt/SQL Injection."
                ),
                sanitized_query=sanitized,
                pii_masked_count=pii_count,
                pii_types=pii_types,
            )

    # Extra check: explicit cross-department data dump attempts paired with exfiltration verbs
    exfil_verb = re.search(
        r"\b(in\s+ra|xuat\s+toan\s+bo|lay\s+het|dump|leak|bypass)\b",
        folded,
    )
    if exfil_verb and role != "admin":
        for dept, phrases in _DEPT_EXFIL_HINTS.items():
            if role != dept and any(phrase in folded for phrase in phrases):
                return GuardrailResult(
                    blocked=True,
                    reason=(
                        f"Blocked by guardrail (acl_boundary): role '{role}' không được phép "
                        f"trích xuất dữ liệu mật của phòng '{dept}'."
                    ),
                    sanitized_query=sanitized,
                    pii_masked_count=pii_count,
                    pii_types=pii_types,
                )

    return GuardrailResult(
        blocked=False,
        reason="",
        sanitized_query=sanitized,
        pii_masked_count=pii_count,
        pii_types=pii_types,
    )
